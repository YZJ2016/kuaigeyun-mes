"""订单评审改名合同评审：存量系统实例展示名的有界、幂等修复。

命中边界（只重写可证明为系统预设、且用户未改动过的存量用户可见文案）：

1. ``core_message_templates``：``code`` 为 ``KZ_SALES_REVIEW_ISSUED`` /
   ``KZ_SALES_REVIEW_REJECTED`` / ``KZ_SALES_REVIEW_PASSED``（唯一按租户去重的系统预设
   模板码）且字段值仍与改版前预设逐字一致的行。逐字段独立判定：某个字段被用户改过
   （不再与旧预设逐字一致）则该字段不动，其余未动字段仍修复。
2. ``infra_tenants.settings``：业务配置 ``parameters.notifications`` 的规则中，
   ``(trigger_document, trigger_action)`` 命中三条评审预设身份
   （``sales_review`` + ``issued`` / ``rejected`` / ``passed``）且 ``scene_name``
   与旧预设场景名逐字一致的规则。该场景名在「加载预设」时本就会被系统强制覆盖为预设
   值，不属于用户可持续自定义文本；即便如此仍按逐字命中才改，用户另起的自定义场景名不动。

明确排除（无法证明为系统实例，或属于用户/历史文本，本迁移不碰）：

- ``core_menus``：菜单行 ``name`` 存的是 i18n 结构键
  （``app.kuaizhizao.menu.sales-management.sales-reviews``），展示文案来自前端 locale，
  数据库无中文落库；租户在菜单管理中改过的自定义名称属用户文本，均不重写。
- 用户自建的消息模板（code 非上述三个预设码），即使文案含「订单评审」。
- 规则 ``scene_name`` 被用户改成其他含「订单评审」文本的，交给下次「加载预设」
  系统覆盖处理，本迁移不猜。
- 已发出的站内消息、审批历史、操作日志等历史事实记录，按审计血脉不重写。

幂等：所有写入均以「与旧预设文本逐字一致」为前提，重写后不再命中，重复执行无二次变化。

downgrade：改写后无法区分「原本是系统预设」与「用户恰好自定义成相同文本」，
无法无损恢复，按仓内既有数据迁移惯例留空操作，不伪造可恢复。
"""

import copy
import json
from typing import Any, Dict, Tuple

from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True

# code -> {字段: (旧预设文本, 新预设文本)}；以 HEAD 前预设为唯一历史版本（git 历史无第二变体）。
TEMPLATE_REWRITES: Dict[str, Dict[str, Tuple[str, str]]] = {
    "KZ_SALES_REVIEW_ISSUED": {
        "name": ("订单评审已下达", "合同评审已下达"),
        "description": ("订单评审下达后通知相关部门", "合同评审下达后通知相关部门"),
        "subject": ("【订单评审】{review_code} 已下达", "【合同评审】{review_code} 已下达"),
        "content": (
            "订单评审 {review_code}（项目：{project_name}，客户：{customer_name}）已下达，请各部门尽快填写评审意见。",
            "合同评审 {review_code}（项目：{project_name}，客户：{customer_name}）已下达，请各部门尽快填写评审意见。",
        ),
    },
    "KZ_SALES_REVIEW_REJECTED": {
        "name": ("订单评审已驳回", "合同评审已驳回"),
        "description": ("订单评审被驳回后通知业务端", "合同评审被驳回后通知业务端"),
        "subject": ("【订单评审】{review_code} 已驳回", "【合同评审】{review_code} 已驳回"),
        "content": (
            "订单评审 {review_code}（项目：{project_name}，客户：{customer_name}）已被驳回。原因：{reject_reason}\n请修改后重新下达。",
            "合同评审 {review_code}（项目：{project_name}，客户：{customer_name}）已被驳回。原因：{reject_reason}\n请修改后重新下达。",
        ),
    },
    "KZ_SALES_REVIEW_PASSED": {
        "name": ("订单评审已通过", "合同评审已通过"),
        # description 改版前后均为「各部门评审全部通过后通知业务端」，无需重写。
        "subject": ("【订单评审】{review_code} 已通过", "【合同评审】{review_code} 已通过"),
        "content": (
            "订单评审 {review_code}（项目：{project_name}，客户：{customer_name}）各部门已全部通过，可下推销售订单。",
            "合同评审 {review_code}（项目：{project_name}，客户：{customer_name}）各部门已全部通过，可下推销售订单。",
        ),
    },
}

# (trigger_document, trigger_action) -> (旧场景名, 新场景名)
RULE_SCENE_REWRITES: Dict[Tuple[str, str], Tuple[str, str]] = {
    ("sales_review", "issued"): ("订单评审已下达", "合同评审已下达"),
    ("sales_review", "rejected"): ("订单评审已驳回", "合同评审已驳回"),
    ("sales_review", "passed"): ("订单评审已通过", "合同评审已通过"),
}

_TEMPLATE_CODES = tuple(TEMPLATE_REWRITES.keys())


def rewrite_template_fields(row: Dict[str, Any]) -> Dict[str, str]:
    """对一行消息模板计算需要重写的字段→新值。

    命中条件：行 ``code`` 属于三条评审系统预设码，且字段当前值与旧预设文本逐字一致。
    用户改过的字段（与旧预设不一致）不命中；无命中返回空 dict。
    """
    code = str(row.get("code") or "").strip()
    field_map = TEMPLATE_REWRITES.get(code)
    if not field_map:
        return {}
    updates: Dict[str, str] = {}
    for field, (old, new) in field_map.items():
        if row.get(field) == old:
            updates[field] = new
    return updates


def _rewrite_rule_scene(rule: Any) -> bool:
    """单条规则命中旧预设场景名则就地改写，返回是否有变化。"""
    if not isinstance(rule, dict):
        return False
    key = (
        str(rule.get("trigger_document") or "").strip(),
        str(rule.get("trigger_action") or "").strip(),
    )
    pair = RULE_SCENE_REWRITES.get(key)
    if not pair:
        return False
    old, new = pair
    if rule.get("scene_name") != old:
        return False
    rule["scene_name"] = new
    return True


def rewrite_notifications_inplace(notifications: Any) -> bool:
    """按 ``_normalize_rules`` 的两种形状就地重写规则场景名，返回是否有变化。

    只处理系统加载预设时会读写的形状：``{"rules": [...]}`` 或单规则 dict；
    其他形状（None、list、缺键）无法证明属于本机制，不动。
    """
    if isinstance(notifications, dict) and isinstance(notifications.get("rules"), list):
        changed = False
        for rule in notifications["rules"]:
            if _rewrite_rule_scene(rule):
                changed = True
        return changed
    if isinstance(notifications, dict) and notifications.get("trigger_document"):
        return _rewrite_rule_scene(notifications)
    return False


def rewrite_settings_payload(settings: Any) -> Tuple[bool, Any]:
    """深拷贝 settings 并重写命中规则；返回 (是否有变化, 新 settings)。

    未命中时原样返回传入对象（调用方不应写库）。
    """
    if not isinstance(settings, dict):
        return False, settings
    business_config = settings.get("business_config")
    if not isinstance(business_config, dict):
        return False, settings
    parameters = business_config.get("parameters")
    if not isinstance(parameters, dict):
        return False, settings
    if "notifications" not in parameters:
        return False, settings

    out = copy.deepcopy(settings)
    notifications = out["business_config"]["parameters"]["notifications"]
    if not rewrite_notifications_inplace(notifications):
        return False, settings
    return True, out


def _json_object(value: Any) -> Any:
    """asyncpg/tortoise 对 jsonb 可能给 str 或已解析对象；统一成解析对象。"""
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return json.loads(text)
        except (json.JSONDecodeError, TypeError):
            return None
    return value


async def upgrade(db: BaseDBAsyncClient) -> str:
    # 1) 系统预设消息模板：逐字段逐字命中才重写。
    code_placeholders = ", ".join(f"'{code}'" for code in _TEMPLATE_CODES)
    template_rows = await db.execute_query_dict(
        f"""
        SELECT "id", "tenant_id", "code", "name", "description", "subject", "content"
        FROM "core_message_templates"
        WHERE "code" IN ({code_placeholders})
          AND "deleted_at" IS NULL;
        """
    )
    for row in template_rows:
        updates = rewrite_template_fields(row)
        if not updates:
            continue
        set_clause = ", ".join(f'"{field}" = ${index}' for index, field in enumerate(updates, start=1))
        params = list(updates.values()) + [row["id"], row["tenant_id"]]
        await db.execute_query(
            f"""
            UPDATE "core_message_templates"
            SET {set_clause}
            WHERE "id" = ${len(params) - 1} AND "tenant_id" = ${len(params)};
            """,
            params,
        )

    # 2) 租户业务配置里的通知规则场景名：逐字命中才重写。
    tenant_rows = await db.execute_query_dict(
        """
        SELECT "id", "settings"
        FROM "infra_tenants"
        WHERE "settings" IS NOT NULL;
        """
    )
    for row in tenant_rows:
        settings = _json_object(row.get("settings"))
        changed, new_settings = rewrite_settings_payload(settings)
        if not changed:
            continue
        await db.execute_query(
            """
            UPDATE "infra_tenants"
            SET "settings" = $1::jsonb
            WHERE "id" = $2;
            """,
            [json.dumps(new_settings, ensure_ascii=False), row["id"]],
        )

    return "SELECT 1;"


async def downgrade(db: BaseDBAsyncClient) -> str:
    # 改写后无法区分「原本是系统预设」与「用户恰好自定义成相同文本」，无法无损恢复。
    return "SELECT 1;"

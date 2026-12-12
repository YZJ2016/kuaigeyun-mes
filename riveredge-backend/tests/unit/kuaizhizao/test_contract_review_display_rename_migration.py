"""20261212150000_contract_review_display_rename 迁移的有界性与幂等性结构测试。

不连真实库：直接构造行/配置负载验证命中条件与幂等性。
"""

import asyncio
import importlib.util
from pathlib import Path


def _load_migration_module():
    path = (
        Path(__file__).resolve().parents[3]
        / "migrations"
        / "models"
        / "20261212150000_contract_review_display_rename.py"
    )
    spec = importlib.util.spec_from_file_location("contract_review_display_rename", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MIGRATION = _load_migration_module()

OLD_CONTENT_ISSUED = (
    "订单评审 {review_code}（项目：{project_name}，客户：{customer_name}）已下达，请各部门尽快填写评审意见。"
)


def _template_row(**overrides):
    row = {
        "id": 1,
        "tenant_id": 1,
        "code": "KZ_SALES_REVIEW_ISSUED",
        "name": "订单评审已下达",
        "description": "订单评审下达后通知相关部门",
        "subject": "【订单评审】{review_code} 已下达",
        "content": OLD_CONTENT_ISSUED,
    }
    row.update(overrides)
    return row


# ---------- 消息模板命中边界 ----------


def test_template_exact_preset_row_rewrites_all_fields():
    updates = MIGRATION.rewrite_template_fields(_template_row())
    assert updates == {
        "name": "合同评审已下达",
        "description": "合同评审下达后通知相关部门",
        "subject": "【合同评审】{review_code} 已下达",
        "content": OLD_CONTENT_ISSUED.replace("订单评审", "合同评审"),
    }


def test_template_user_customized_field_is_preserved():
    row = _template_row(name="我的评审通知")  # 用户改过 name
    updates = MIGRATION.rewrite_template_fields(row)
    assert "name" not in updates
    assert updates["subject"] == "【合同评审】{review_code} 已下达"


def test_template_fully_custom_row_untouched():
    row = _template_row(
        name="自定义模板",
        description="自定义描述",
        subject="自定义主题",
        content="自定义内容 订单评审",
    )
    assert MIGRATION.rewrite_template_fields(row) == {}


def test_template_non_preset_code_untouched_even_with_old_text():
    row = _template_row(code="USER_DEFINED_CODE")
    assert MIGRATION.rewrite_template_fields(row) == {}


def test_template_passed_code_has_no_description_rewrite():
    # PASSED 预设的 description 改版前后一致，重写表不应包含该字段，
    # 避免把「与旧值相同」当成命中依据造成误覆盖判断噪声。
    passed_map = MIGRATION.TEMPLATE_REWRITES["KZ_SALES_REVIEW_PASSED"]
    assert "description" not in passed_map


def test_template_rewrite_is_idempotent():
    row = _template_row()
    first = MIGRATION.rewrite_template_fields(row)
    assert first
    row.update(first)  # 模拟已写入
    assert MIGRATION.rewrite_template_fields(row) == {}


# ---------- 租户通知规则命中边界 ----------


def _settings_with_rules(rules):
    return {
        "business_config": {
            "parameters": {
                "notifications": {"rules": rules},
                "sales": {"x": 1},
            }
        },
        "other_key": {"keep": True},
    }


def _rule(doc="sales_review", action="issued", scene="订单评审已下达", **extra):
    rule = {
        "id": f"kz_preset_sales_review_{action}",
        "trigger_document": doc,
        "trigger_action": action,
        "scene_name": scene,
        "enabled": False,
    }
    rule.update(extra)
    return rule


def test_rules_exact_preset_scene_rewritten():
    settings = _settings_with_rules([_rule()])
    changed, out = MIGRATION.rewrite_settings_payload(settings)
    assert changed is True
    rules = out["business_config"]["parameters"]["notifications"]["rules"]
    assert rules[0]["scene_name"] == "合同评审已下达"
    # 其余字段与无关配置原样保留
    assert rules[0]["enabled"] is False
    assert out["other_key"] == {"keep": True}
    assert out["business_config"]["parameters"]["sales"] == {"x": 1}


def test_rules_all_three_identities_covered():
    settings = _settings_with_rules([
        _rule(action="issued", scene="订单评审已下达"),
        _rule(action="rejected", scene="订单评审已驳回"),
        _rule(action="passed", scene="订单评审已通过"),
    ])
    changed, out = MIGRATION.rewrite_settings_payload(settings)
    assert changed is True
    scenes = [
        r["scene_name"]
        for r in out["business_config"]["parameters"]["notifications"]["rules"]
    ]
    assert scenes == ["合同评审已下达", "合同评审已驳回", "合同评审已通过"]


def test_rules_user_custom_scene_untouched():
    settings = _settings_with_rules([_rule(scene="我的订单评审提醒")])
    changed, out = MIGRATION.rewrite_settings_payload(settings)
    assert changed is False
    assert out is settings  # 未命中必须原样返回，调用方不得写库


def test_rules_other_document_untouched():
    settings = _settings_with_rules([
        _rule(doc="sales_order", action="issued", scene="订单评审已下达"),
        _rule(doc="purchase_order", action="approved", scene="采购订单已审核"),
    ])
    changed, _ = MIGRATION.rewrite_settings_payload(settings)
    assert changed is False


def test_rules_malformed_payloads_untouched():
    for payload in (
        None,
        {},
        {"business_config": {}},
        {"business_config": {"parameters": {}}},
        {"business_config": {"parameters": {"notifications": None}}},
        {"business_config": {"parameters": {"notifications": {"rules": "not-a-list"}}}},
        "not-a-dict",
    ):
        changed, _ = MIGRATION.rewrite_settings_payload(payload)
        assert changed is False, payload


def test_rules_single_rule_dict_shape_supported():
    # _normalize_rules 承认的单规则 dict 形状（无 rules 键、直接挂 trigger_document）
    settings = {
        "business_config": {
            "parameters": {
                "notifications": {
                    "trigger_document": "sales_review",
                    "trigger_action": "issued",
                    "scene_name": "订单评审已下达",
                }
            }
        }
    }
    changed, out = MIGRATION.rewrite_settings_payload(settings)
    assert changed is True
    assert out["business_config"]["parameters"]["notifications"]["scene_name"] == "合同评审已下达"


def test_rules_rewrite_is_idempotent():
    settings = _settings_with_rules([_rule()])
    changed, out = MIGRATION.rewrite_settings_payload(settings)
    assert changed is True
    changed2, out2 = MIGRATION.rewrite_settings_payload(out)
    assert changed2 is False
    assert out2 is out


def test_rules_original_payload_not_mutated_when_hit():
    settings = _settings_with_rules([_rule()])
    changed, out = MIGRATION.rewrite_settings_payload(settings)
    assert changed is True
    # 深拷贝语义：原对象保持旧值，避免调用方误用
    assert settings["business_config"]["parameters"]["notifications"]["rules"][0][
        "scene_name"
    ] == "订单评审已下达"


# ---------- upgrade() 全链路仿真（假 db，验证参数化 SQL 接线与整体幂等） ----------


import json as _json


class _FakeDB:
    """按迁移的两段查询模拟最小库：内存行 + 参数化 UPDATE 回放。"""

    def __init__(self, template_rows, tenant_rows):
        self.templates = [dict(r) for r in template_rows]
        self.tenants = [dict(r) for r in tenant_rows]
        self.template_updates = []
        self.tenant_updates = []

    async def execute_query_dict(self, sql, params=None):
        if 'FROM "core_message_templates"' in sql:
            codes = set(MIGRATION.TEMPLATE_REWRITES.keys())
            return [
                dict(r)
                for r in self.templates
                if r["code"] in codes and r.get("deleted_at") is None
            ]
        if 'FROM "infra_tenants"' in sql:
            return [dict(r) for r in self.tenants if r.get("settings") is not None]
        raise AssertionError(f"unexpected query: {sql}")

    async def execute_query(self, sql, params=None):
        if 'UPDATE "core_message_templates"' in sql:
            # 解析 '"field" = $n' 并按占位符回填，验证参数索引接线正确
            row_id = params[-2]
            tenant_id = params[-1]
            import re

            set_part = sql.split("SET", 1)[1].split("WHERE", 1)[0]
            assignments = re.findall(r'"(\w+)" = \$(\d+)', set_part)
            assert assignments, sql
            target = next(
                r for r in self.templates if r["id"] == row_id and r["tenant_id"] == tenant_id
            )
            for field, index in assignments:
                target[field] = params[int(index) - 1]
            self.template_updates.append((row_id, sorted(f for f, _ in assignments)))
            return
        if 'UPDATE "infra_tenants"' in sql:
            payload, row_id = params[0], params[1]
            target = next(r for r in self.tenants if r["id"] == row_id)
            target["settings"] = _json.loads(payload)
            self.tenant_updates.append(row_id)
            return
        raise AssertionError(f"unexpected update: {sql}")


def test_upgrade_end_to_end_hit_and_idempotent():
    template_rows = [
        _template_row(id=1, tenant_id=1),
        # 用户改过 name：只重写其余三个字段
        _template_row(id=2, tenant_id=1, name="我的模板"),
        # 完全自定义：整行不动
        _template_row(
            id=3, tenant_id=2, name="自定义", description="自定义", subject="自定义", content="自定义"
        ),
        # 非预设 code：不动
        _template_row(id=4, tenant_id=2, code="USER_X"),
        # 软删除：不动
        _template_row(id=5, tenant_id=2, deleted_at="2026-01-01"),
    ]
    tenant_rows = [
        {"id": 1, "settings": _json.dumps(_settings_with_rules([_rule()]), ensure_ascii=False)},
        {"id": 2, "settings": _settings_with_rules([_rule(scene="用户自定义场景")])},
        {"id": 3, "settings": {"business_config": {"parameters": {}}}},
    ]
    db = _FakeDB(template_rows, tenant_rows)
    result = asyncio.run(MIGRATION.upgrade(db=db))
    assert result == "SELECT 1;"

    # 模板：行 1 四字段全改；行 2 不改 name；行 3/4/5 无更新
    assert (1, ["content", "description", "name", "subject"]) in db.template_updates
    assert (2, ["content", "description", "subject"]) in db.template_updates
    assert len(db.template_updates) == 2
    row1 = next(r for r in db.templates if r["id"] == 1)
    assert row1["name"] == "合同评审已下达"
    row2 = next(r for r in db.templates if r["id"] == 2)
    assert row2["name"] == "我的模板"
    assert row2["subject"] == "【合同评审】{review_code} 已下达"
    row4 = next(r for r in db.templates if r["id"] == 4)
    assert row4["name"] == "订单评审已下达"  # 非预设 code 不动

    # 租户：只有租户 1 写库，且场景名已改
    assert db.tenant_updates == [1]
    tenant1 = next(r for r in db.tenants if r["id"] == 1)
    settings = tenant1["settings"]
    if isinstance(settings, str):
        settings = _json.loads(settings)
    assert settings["business_config"]["parameters"]["notifications"]["rules"][0][
        "scene_name"
    ] == "合同评审已下达"

    # 二次执行：无任何更新（幂等）
    db2 = _FakeDB(db.templates, db.tenants)
    asyncio.run(MIGRATION.upgrade(db=db2))
    assert db2.template_updates == []
    assert db2.tenant_updates == []


# ---------- 迁移文件结构与降级契约 ----------


def test_migration_structure_and_downgrade_contract():
    assert MIGRATION.RUN_IN_TRANSACTION is True
    assert callable(MIGRATION.upgrade)
    assert callable(MIGRATION.downgrade)
    # downgrade 不伪造可恢复：按仓内惯例返回空操作 SQL
    assert asyncio.run(MIGRATION.downgrade(db=None)) == "SELECT 1;"


def test_migration_filename_timestamp_ordering():
    path = (
        Path(__file__).resolve().parents[3] / "migrations" / "models"
    )
    timestamps = [
        int(p.name.split("_", 1)[0])
        for p in path.glob("*.py")
        if p.name.split("_", 1)[0].isdigit() and len(p.name.split("_", 1)[0]) == 14
    ]
    assert 20261212150000 in timestamps
    assert 20261212150000 > 20261212140000

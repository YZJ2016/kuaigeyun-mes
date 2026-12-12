"""物料默认采购/销售单位归主。

仅修复可证明非空且不等于本物料主单位的默认单位；空值、缺省键与价格配置保持原样。
"""

import json
from typing import Any, Dict, Optional, Tuple

from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True

TRADE_DEFAULT_KEY_GROUPS = (
    ("defaultPurchaseUnit", "default_purchase_unit"),
    ("defaultSaleUnit", "default_sale_unit"),
)
TRADE_SCENARIO_KEYS = ("purchase", "sale")


def _json_object(value: Any) -> Optional[Dict[str, Any]]:
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            value = json.loads(text)
        except (json.JSONDecodeError, TypeError):
            return None
    return value if isinstance(value, dict) else None


def _non_main_to_base(value: Any, base_unit: str) -> Tuple[bool, Any]:
    """非空且与主单位不同则返回主单位；空值与缺省语义不补齐。"""
    if value is None:
        return False, value
    text = str(value).strip()
    if not text or text == base_unit:
        return False, value
    return True, base_unit


def _normalize_defaults(defaults: Any, base_unit: str) -> Tuple[bool, Optional[Dict[str, Any]]]:
    obj = _json_object(defaults)
    if obj is None:
        return False, None
    changed = False
    out = dict(obj)
    for keys in TRADE_DEFAULT_KEY_GROUPS:
        for key in keys:
            if key not in out:
                continue
            hit, value = _non_main_to_base(out.get(key), base_unit)
            if hit:
                out[key] = value
                changed = True
    return changed, out if changed else None


def _normalize_units(units: Any, base_unit: str) -> Tuple[bool, Optional[Dict[str, Any]]]:
    obj = _json_object(units)
    if obj is None:
        return False, None
    scenarios = obj.get("scenarios")
    if not isinstance(scenarios, dict):
        return False, None
    changed = False
    next_scenarios = dict(scenarios)
    for key in TRADE_SCENARIO_KEYS:
        if key not in next_scenarios:
            continue
        hit, value = _non_main_to_base(next_scenarios.get(key), base_unit)
        if hit:
            next_scenarios[key] = value
            changed = True
    if not changed:
        return False, None
    out = dict(obj)
    out["scenarios"] = next_scenarios
    return True, out


async def upgrade(db: BaseDBAsyncClient) -> str:
    rows = await db.execute_query_dict(
        """
        SELECT "id", "tenant_id", "base_unit", "defaults", "units"
        FROM "apps_master_data_materials"
        WHERE "deleted_at" IS NULL
          AND ("defaults" IS NOT NULL OR "units" IS NOT NULL);
        """
    )
    for row in rows:
        base_unit = str(row.get("base_unit") or "").strip()
        if not base_unit:
            continue

        defaults_changed, defaults = _normalize_defaults(row.get("defaults"), base_unit)
        if defaults_changed:
            await db.execute_query(
                """
                UPDATE "apps_master_data_materials"
                SET "defaults" = $1::jsonb
                WHERE "id" = $2 AND "tenant_id" = $3;
                """,
                [json.dumps(defaults, ensure_ascii=False), row["id"], row["tenant_id"]],
            )

        units_changed, units = _normalize_units(row.get("units"), base_unit)
        if units_changed:
            await db.execute_query(
                """
                UPDATE "apps_master_data_materials"
                SET "units" = $1::jsonb
                WHERE "id" = $2 AND "tenant_id" = $3;
                """,
                [json.dumps(units, ensure_ascii=False), row["id"], row["tenant_id"]],
            )

    return "SELECT 1;"


async def downgrade(db: BaseDBAsyncClient) -> str:
    return "SELECT 1;"

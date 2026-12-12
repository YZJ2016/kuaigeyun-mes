"""默认采购/销售单位归主的数据修复与写入规范化测试。"""

import importlib.util
from pathlib import Path

from apps.master_data.services.material_defaults_pricing import (
    normalize_material_default_trade_units,
)


def _load_migration_module():
    path = (
        Path(__file__).resolve().parents[4]
        / "migrations"
        / "models"
        / "20261212040000_material_trade_default_units_to_base.py"
    )
    spec = importlib.util.spec_from_file_location("material_trade_default_units_migration", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_normalize_material_default_trade_units_only_rewrites_non_empty_non_main():
    defaults = {
        "defaultPurchaseUnit": "箱",
        "defaultSaleUnit": "件",
        "defaultPurchaseLeadTime": 3,
        "purchase": {"purchase_price": 50},
    }

    normalized = normalize_material_default_trade_units(defaults, "个")

    assert normalized["defaultPurchaseUnit"] == "个"
    assert normalized["defaultSaleUnit"] == "个"
    assert normalized["purchase"] == {"purchase_price": 50}
    assert "default_purchase_unit" not in normalized
    assert "default_sale_unit" not in normalized


def test_normalize_material_default_trade_units_keeps_empty_and_missing():
    defaults = {
        "defaultPurchaseUnit": "",
        "defaultSaleUnit": None,
    }

    normalized = normalize_material_default_trade_units(defaults, "个")

    assert normalized["defaultPurchaseUnit"] == ""
    assert normalized["defaultSaleUnit"] is None
    assert "default_purchase_unit" not in normalized
    assert "default_sale_unit" not in normalized


def test_migration_helpers_are_idempotent_and_do_not_backfill_empty_values():
    migration = _load_migration_module()

    changed, defaults = migration._normalize_defaults(
        {
            "defaultPurchaseUnit": "箱",
            "defaultSaleUnit": "",
            "default_sale_unit": None,
            "purchase": {"purchase_price": 50},
        },
        "个",
    )
    assert changed is True
    assert defaults == {
        "defaultPurchaseUnit": "个",
        "defaultSaleUnit": "",
        "default_sale_unit": None,
        "purchase": {"purchase_price": 50},
    }
    changed_again, _ = migration._normalize_defaults(defaults, "个")
    assert changed_again is False

    changed, units = migration._normalize_units(
        {
            "units": [{"unit": "箱", "numerator": 10, "denominator": 1}],
            "scenarios": {"purchase": "箱", "sale": "", "production": "箱"},
        },
        "个",
    )
    assert changed is True
    assert units["scenarios"] == {"purchase": "个", "sale": "", "production": "箱"}
    assert units["units"] == [{"unit": "箱", "numerator": 10, "denominator": 1}]
    changed_again, _ = migration._normalize_units(units, "个")
    assert changed_again is False


def test_write_path_normalizes_non_main_trade_unit_scenarios_without_backfill():
    from apps.master_data.services.material_service import (
        _normalize_trade_unit_scenarios_on_write,
    )

    units = {
        "units": [{"unit": "箱", "numerator": 10, "denominator": 1}],
        "scenarios": {"purchase": "箱", "sale": "", "production": "箱"},
    }

    normalized = _normalize_trade_unit_scenarios_on_write(units, "个")

    assert normalized["scenarios"] == {
        "purchase": "个",
        "sale": "",
        "production": "箱",
    }
    assert units["scenarios"]["purchase"] == "箱"

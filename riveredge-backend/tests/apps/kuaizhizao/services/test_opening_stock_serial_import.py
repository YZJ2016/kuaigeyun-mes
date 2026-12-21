"""期初库存按件导入：序列号、日期与数量列别名（spec 457 / 18-54）。"""

from datetime import date

import pytest

from apps.kuaizhizao.services.initial_data_service import (
    parse_opening_inventory_date,
    parse_opening_inventory_serials,
)
from infra.exceptions.exceptions import ValidationError


def test_parse_opening_inventory_serials_splits_common_separators():
    assert parse_opening_inventory_serials("SN1,SN2，SN3;SN4；SN5") == [
        "SN1",
        "SN2",
        "SN3",
        "SN4",
        "SN5",
    ]


def test_parse_opening_inventory_serials_empty():
    assert parse_opening_inventory_serials("") == []
    assert parse_opening_inventory_serials(None) == []


def test_parse_opening_inventory_date_accepts_common_formats():
    assert parse_opening_inventory_date("2026-01-20") == date(2026, 1, 20)
    assert parse_opening_inventory_date("2026/01/20") == date(2026, 1, 20)
    assert parse_opening_inventory_date("2026.01.20") == date(2026, 1, 20)
    assert parse_opening_inventory_date("") is None


def test_parse_opening_inventory_date_rejects_unknown_format():
    with pytest.raises(ValueError):
        parse_opening_inventory_date("20-01-2026")


def test_opening_inventory_header_map_accepts_quantity_and_remark_aliases():
    from apps.kuaizhizao.services.initial_data_service import InitialDataService

    # 通过导入入口的表头识别：缺仓库列时应报缺少仓库，而不是把库存数当成未知列丢掉。
    service = InitialDataService()
    with pytest.raises(ValidationError) as exc:
        import asyncio

        asyncio.run(
            service.import_initial_inventory(
                tenant_id=1,
                data=[
                    ["物料编码", "库存数", "特殊事项"],
                    ["MAT001", "1", "示例"],
                    ["MAT001", "1", "备注"],
                ],
            )
        )
    assert "warehouse_code" in str(exc.value)

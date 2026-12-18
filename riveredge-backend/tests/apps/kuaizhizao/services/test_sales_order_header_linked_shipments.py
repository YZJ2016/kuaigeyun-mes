"""销售订单物料页：表头已挂、明细未写订单行的发货通知和出库。"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from apps.kuaizhizao.services.sales_order_service import SalesOrderService


def test_header_supplement_keeps_lines_without_order_item_id():
    lines = [{"sales_order_item_id": None}, {"sales_order_item_id": 0}]
    assert SalesOrderService._header_supplement_lines(lines) == lines


def test_header_supplement_skips_when_any_line_has_order_item_id():
    lines = [{"sales_order_item_id": None}, {"sales_order_item_id": 9}]
    assert SalesOrderService._header_supplement_lines(lines) is None
    assert SalesOrderService._header_supplement_lines([]) is None


class _ValuesQuery:
    def __init__(self, rows: list[dict]):
        self.rows = rows

    async def values(self, *fields: str):
        return [{field: row.get(field) for field in fields} for row in self.rows]


def _install_queries(monkeypatch: pytest.MonkeyPatch, store: dict) -> None:
    def order_items(**kwargs):
        assert kwargs.get("deleted_at__isnull") is True
        rows = [
            row for row in store["order_items"]
            if row["sales_order_id"] == kwargs["sales_order_id"] and row["tenant_id"] == kwargs["tenant_id"]
        ]
        return _ValuesQuery(rows)

    def notices(**kwargs):
        rows = [row for row in store["notices"] if row["tenant_id"] == kwargs["tenant_id"] and row["deleted_at"] is None]
        if "sales_order_id" in kwargs:
            rows = [row for row in rows if row["sales_order_id"] == kwargs["sales_order_id"]]
        if "id__in" in kwargs:
            rows = [row for row in rows if row["id"] in kwargs["id__in"]]
        return _ValuesQuery(rows)

    def notice_items(**kwargs):
        rows = [row for row in store["notice_items"] if row["tenant_id"] == kwargs["tenant_id"]]
        if "sales_order_item_id__in" in kwargs:
            rows = [row for row in rows if row["sales_order_item_id"] in kwargs["sales_order_item_id__in"]]
        if "notice_id__in" in kwargs:
            rows = [row for row in rows if row["notice_id"] in kwargs["notice_id__in"]]
        return _ValuesQuery(rows)

    def deliveries(**kwargs):
        rows = [row for row in store["deliveries"] if row["tenant_id"] == kwargs["tenant_id"] and row["deleted_at"] is None]
        if "sales_order_id" in kwargs:
            rows = [row for row in rows if row["sales_order_id"] == kwargs["sales_order_id"]]
        if "id__in" in kwargs:
            rows = [row for row in rows if row["id"] in kwargs["id__in"]]
        return _ValuesQuery(rows)

    def delivery_items(**kwargs):
        assert kwargs.get("deleted_at__isnull") is True
        rows = [
            row for row in store["delivery_items"]
            if row["tenant_id"] == kwargs["tenant_id"] and row["deleted_at"] is None
        ]
        if "sales_order_item_id__in" in kwargs:
            rows = [row for row in rows if row["sales_order_item_id"] in kwargs["sales_order_item_id__in"]]
        if "delivery_id__in" in kwargs:
            rows = [row for row in rows if row["delivery_id"] in kwargs["delivery_id__in"]]
        return _ValuesQuery(rows)

    monkeypatch.setattr("apps.kuaizhizao.models.sales_order_item.SalesOrderItem.filter", order_items)
    monkeypatch.setattr("apps.kuaizhizao.models.shipment_notice.ShipmentNotice.filter", notices)
    monkeypatch.setattr("apps.kuaizhizao.models.shipment_notice_item.ShipmentNoticeItem.filter", notice_items)
    monkeypatch.setattr("apps.kuaizhizao.models.sales_delivery.SalesDelivery.filter", deliveries)
    monkeypatch.setattr("apps.kuaizhizao.models.sales_delivery_item.SalesDeliveryItem.filter", delivery_items)


@pytest.mark.asyncio
async def test_material_shipments_include_header_only_and_exclude_other_order_lines(monkeypatch):
    when = datetime(2026, 12, 15, 2, 0, tzinfo=timezone.utc)
    store = {
        "order_items": [
            {"tenant_id": 1, "sales_order_id": 100, "id": 11},
        ],
        "notices": [
            {"tenant_id": 1, "id": 21, "sales_order_id": 100, "deleted_at": None, "notice_code": "FH-H", "status": "待发货", "planned_ship_date": None},
            {"tenant_id": 1, "id": 22, "sales_order_id": 100, "deleted_at": None, "notice_code": "FH-O", "status": "待发货", "planned_ship_date": None},
            {"tenant_id": 1, "id": 23, "sales_order_id": 200, "deleted_at": None, "notice_code": "FH-L", "status": "待发货", "planned_ship_date": None},
        ],
        "notice_items": [
            {"tenant_id": 1, "notice_id": 21, "sales_order_item_id": None, "material_id": 10, "material_code": "A", "material_name": "甲", "notice_quantity": 2},
            {"tenant_id": 1, "notice_id": 22, "sales_order_item_id": 99, "material_id": 10, "material_code": "A", "material_name": "甲", "notice_quantity": 3},
            {"tenant_id": 1, "notice_id": 23, "sales_order_item_id": 11, "material_id": 10, "material_code": "A", "material_name": "甲", "notice_quantity": 4},
        ],
        "deliveries": [
            {"tenant_id": 1, "id": 31, "sales_order_id": 100, "deleted_at": None, "delivery_code": "CK-H", "status": "已出库", "delivery_time": when},
            {"tenant_id": 1, "id": 32, "sales_order_id": 100, "deleted_at": None, "delivery_code": "CK-M", "status": "已出库", "delivery_time": when},
            {"tenant_id": 1, "id": 33, "sales_order_id": 100, "deleted_at": None, "delivery_code": "CK-O", "status": "已出库", "delivery_time": when},
        ],
        "delivery_items": [
            {"tenant_id": 1, "delivery_id": 31, "sales_order_item_id": None, "material_id": 10, "material_code": "A", "material_name": "甲", "delivery_quantity": 6, "deleted_at": None},
            {"tenant_id": 1, "delivery_id": 32, "sales_order_item_id": 11, "material_id": 10, "material_code": "A", "material_name": "甲", "delivery_quantity": 1, "deleted_at": None},
            {"tenant_id": 1, "delivery_id": 32, "sales_order_item_id": None, "material_id": 10, "material_code": "A", "material_name": "甲", "delivery_quantity": 9, "deleted_at": None},
            {"tenant_id": 1, "delivery_id": 33, "sales_order_item_id": 99, "material_id": 10, "material_code": "A", "material_name": "甲", "delivery_quantity": 8, "deleted_at": None},
        ],
    }
    _install_queries(monkeypatch, store)

    rows = await SalesOrderService()._sales_order_material_shipments(1, 100)
    codes = [(row.document_type, row.document_code, row.sales_order_item_id, row.quantity) for row in rows]

    assert ("shipment_notice", "FH-H", None, 2.0) in codes
    assert ("shipment_notice", "FH-L", 11, 4.0) in codes
    assert ("sales_delivery", "CK-H", None, 6.0) in codes
    assert ("sales_delivery", "CK-M", 11, 1.0) in codes
    assert all(code != "FH-O" for _, code, _, _ in codes)
    assert all(code != "CK-O" for _, code, _, _ in codes)
    assert sum(1 for _, code, _, _ in codes if code == "CK-M") == 1

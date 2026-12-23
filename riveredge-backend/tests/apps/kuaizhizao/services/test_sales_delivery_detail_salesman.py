"""销售出库明细：销售人员列与筛选（spec 552 / 需求 39 22-04）。

销售人员按出库行的订单行 id 找到所属销售订单取 salesman_name；出库人仍是仓管。
筛选走报表统一的列筛选收尾（与接口 _execute_report 同一路径），总数按筛选后的全部行计算。
"""

from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from unittest.mock import patch

import pytest
import pytest_asyncio
from tortoise import Tortoise
from tortoise.backends.base.executor import EXECUTOR_CACHE
from tortoise.backends.sqlite.schema_generator import SqliteSchemaGenerator

from apps.kuaizhizao.models.sales_delivery import SalesDelivery
from apps.kuaizhizao.models.sales_delivery_item import SalesDeliveryItem
from apps.kuaizhizao.models.sales_order import SalesOrder
from apps.kuaizhizao.models.sales_order_item import SalesOrderItem
from apps.kuaizhizao.services.report_service import ReportService
from infra.domain.tenant_context import with_tenant

TENANT = 1
OTHER_TENANT = 2


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def seeded():
    # 与 tests/perf/query_budget.init_sqlite_models 同法：清执行器缓存；枚举默认值 sqlite 建表不认，造数显式写值
    EXECUTOR_CACHE.clear()
    await Tortoise.init(
        db_url="sqlite://:memory:",
        modules={
            "models": [
                "apps.kuaizhizao.models.sales_delivery",
                "apps.kuaizhizao.models.sales_delivery_item",
                "apps.kuaizhizao.models.sales_order",
                "apps.kuaizhizao.models.sales_order_item",
            ]
        },
    )
    with patch.object(SqliteSchemaGenerator, "_escape_default_value", return_value="NULL"):
        await Tortoise.generate_schemas()

    async def order(tenant_id: int, code: str, salesman: str | None) -> SalesOrder:
        return await SalesOrder.create(
            tenant_id=tenant_id,
            order_code=code,
            customer_id=1,
            customer_name="客户一",
            order_date=date(2026, 12, 1),
            delivery_date=date(2026, 12, 31),
            salesman_name=salesman,
        )

    async def order_item(o: SalesOrder, material_code: str) -> SalesOrderItem:
        return await SalesOrderItem.create(
            tenant_id=o.tenant_id,
            sales_order_id=o.id,
            material_id=1,
            material_code=material_code,
            material_name=material_code,
            material_unit="件",
            order_quantity=Decimal("10"),
            remaining_quantity=Decimal("10"),
            unit_price=Decimal("1"),
            total_amount=Decimal("10"),
            delivery_date=date(2026, 12, 31),
        )

    async def delivery(
        code: str,
        *,
        deliverer: str,
        customer_name: str,
        day: int,
        sales_order: SalesOrder | None = None,
    ) -> SalesDelivery:
        return await SalesDelivery.create(
            tenant_id=TENANT,
            delivery_code=code,
            sales_order_id=sales_order.id if sales_order else None,
            sales_order_code=sales_order.order_code if sales_order else None,
            customer_id=1,
            customer_name=customer_name,
            warehouse_id=1,
            warehouse_name="成品仓",
            delivery_time=datetime(2026, 12, day, 10, 0, 0),
            deliverer_name=deliverer,
            status="已出库",
        )

    async def delivery_item(d: SalesDelivery, material_code: str, so_item: SalesOrderItem | None):
        return await SalesDeliveryItem.create(
            tenant_id=TENANT,
            delivery_id=d.id,
            sales_order_item_id=so_item.id if so_item else None,
            material_id=1,
            material_code=material_code,
            material_name=material_code,
            material_unit="件",
            delivery_quantity=Decimal("1"),
            unit_price=Decimal("1"),
            total_amount=Decimal("1"),
        )

    so_a = await order(TENANT, "SO-A", "甲")
    so_b = await order(TENANT, "SO-B", "乙")
    so_c = await order(TENANT, "SO-C", None)
    so_other = await order(OTHER_TENANT, "SO-X", "丙")
    a1 = await order_item(so_a, "A1")
    a2 = await order_item(so_a, "A2")
    a3 = await order_item(so_a, "A3")
    b1 = await order_item(so_b, "B1")
    c1 = await order_item(so_c, "C1")
    x1 = await order_item(so_other, "X1")

    # 订单 A 的销售人员是甲，出库人是乙；一张出库单两行都来自 A（多行订单）
    d1 = await delivery("CK-1", deliverer="乙", customer_name="客户一", day=10, sales_order=so_a)
    await delivery_item(d1, "A1", a1)
    await delivery_item(d1, "A2", a2)
    d2 = await delivery("CK-2", deliverer="乙", customer_name="客户二", day=11, sales_order=so_b)
    await delivery_item(d2, "B1", b1)
    d3 = await delivery("CK-3", deliverer="甲", customer_name="客户一", day=12)
    await delivery_item(d3, "N1", None)
    d4 = await delivery("CK-4", deliverer="乙", customer_name="客户一", day=13, sales_order=so_c)
    await delivery_item(d4, "C1", c1)
    d5 = await delivery("CK-5", deliverer="乙", customer_name="客户一", day=14)
    await delivery_item(d5, "X1", x1)
    d6 = await delivery("CK-6", deliverer="乙", customer_name="客户一", day=25, sales_order=so_a)
    await delivery_item(d6, "A3", a3)

    yield {"so_b": so_b}
    await Tortoise.close_connections()


@pytest.fixture
def no_customer_codes(monkeypatch: pytest.MonkeyPatch):
    async def _empty(tenant_id, customer_ids):
        return {}

    monkeypatch.setattr(ReportService, "_customer_code_map", staticmethod(_empty))


async def _run(
    *,
    report_type: str = "sales-delivery-detail",
    salesman: str | None = None,
    date_start: datetime | None = None,
    date_end: datetime | None = None,
    customer_keyword: str | None = None,
    skip: int = 0,
    limit: int = 100,
):
    service = ReportService()
    async with with_tenant(TENANT, reason="销售出库明细销售人员测试"):
        payload = await service.get_sales_report(
            tenant_id=TENANT,
            report_type=report_type,
            date_start=date_start,
            date_end=date_end,
            customer_keyword=customer_keyword,
            skip=skip,
            limit=limit,
        )
    column_filters = (
        json.dumps([{"field": "salesman_name", "op": "contains", "value": salesman}], ensure_ascii=False)
        if salesman
        else None
    )
    return service.apply_report_list_query(
        payload,
        order_by="material_code",
        column_filters=column_filters,
        skip=skip,
        limit=limit,
    )


def _by_material(result) -> dict:
    return {row["material_code"]: row for row in result["data"]}


@pytest.mark.asyncio(loop_scope="module")
async def test_unfiltered_rows_keep_salesman_and_deliverer_separately(seeded, no_customer_codes):
    result = await _run()
    rows = _by_material(result)

    assert result["total"] == 7
    assert set(rows) == {"A1", "A2", "A3", "B1", "C1", "N1", "X1"}
    # 多行订单：每行各自是甲，不因联表放大行数
    assert rows["A1"]["salesman_name"] == "甲"
    assert rows["A2"]["salesman_name"] == "甲"
    assert rows["A1"]["deliverer_name"] == "乙"
    assert rows["B1"]["salesman_name"] == "乙"
    # 无订单出库、订单未填销售人员、订单行属于其他租户：保留且留空，不用出库人补
    assert rows["N1"]["salesman_name"] == ""
    assert rows["N1"]["deliverer_name"] == "甲"
    assert rows["C1"]["salesman_name"] == ""
    assert rows["X1"]["salesman_name"] == ""


@pytest.mark.asyncio(loop_scope="module")
async def test_filter_by_salesman_does_not_match_deliverer(seeded, no_customer_codes):
    result = await _run(salesman="乙")

    assert result["total"] == 1
    assert [row["material_code"] for row in result["data"]] == ["B1"]


@pytest.mark.asyncio(loop_scope="module")
async def test_filter_combined_with_date_and_customer_keeps_total_across_pages(seeded, no_customer_codes):
    common = dict(
        salesman="甲",
        date_start=datetime(2026, 12, 1),
        date_end=datetime(2026, 12, 20),
        customer_keyword="客户一",
        limit=1,
    )
    page1 = await _run(skip=0, **common)
    page2 = await _run(skip=1, **common)

    assert page1["total"] == 2
    assert page2["total"] == 2
    assert [r["material_code"] for r in page1["data"]] == ["A1"]
    assert [r["material_code"] for r in page2["data"]] == ["A2"]

    cleared = await _run(
        date_start=datetime(2026, 12, 1),
        date_end=datetime(2026, 12, 20),
        customer_keyword="客户一",
    )
    assert cleared["total"] == 5
    assert set(_by_material(cleared)) == {"A1", "A2", "C1", "N1", "X1"}


@pytest.mark.asyncio(loop_scope="module")
async def test_delivery_detail_alias_returns_salesman(seeded, no_customer_codes):
    result = await _run(report_type="delivery_detail", salesman="甲")

    assert result["total"] == 3
    assert {r["material_code"] for r in result["data"]} == {"A1", "A2", "A3"}


@pytest.mark.asyncio(loop_scope="module")
async def test_orders_outside_visible_scope_leave_salesman_blank(seeded, no_customer_codes, monkeypatch):
    so_b_id = seeded["so_b"].id

    async def scoped(self, tenant_id, current_user=None):
        return SalesOrder.filter(tenant_id=tenant_id, deleted_at__isnull=True).exclude(id=so_b_id)

    monkeypatch.setattr(ReportService, "_scoped_sales_order_query", scoped)
    rows = _by_material(await _run())

    assert rows["B1"]["salesman_name"] == ""
    assert rows["A1"]["salesman_name"] == "甲"

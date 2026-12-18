"""销售出库确认/撤回：已交数量只回写到唯一候选行。"""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from apps.kuaizhizao.services.warehouse_service import SalesDeliveryService


class _OrderLine:
    def __init__(self, line_id: int, material_id: int, order_quantity: str, delivered: str = "0"):
        self.id = line_id
        self.material_id = material_id
        self.order_quantity = Decimal(order_quantity)
        self.delivered_quantity = Decimal(delivered)
        self.remaining_quantity = self.order_quantity - self.delivered_quantity
        self.delivery_status = "待交货"
        self.deleted_at = None
        self.save = AsyncMock()


class _Query:
    def __init__(self, rows: list[_OrderLine], kwargs: dict):
        self.rows = rows
        self.kwargs = kwargs

    def order_by(self, *args):
        return self

    async def all(self):
        assert self.kwargs.get("deleted_at__isnull") is True
        return [row for row in self.rows if row.deleted_at is None]


def _delivery_line(
    line_id: int,
    material_id: int,
    quantity: str,
    sales_order_item_id: int | None,
) -> SimpleNamespace:
    return SimpleNamespace(
        id=line_id,
        material_id=material_id,
        delivery_quantity=Decimal(quantity),
        sales_order_item_id=sales_order_item_id,
    )


@pytest.fixture
def service() -> SalesDeliveryService:
    return SalesDeliveryService()


@pytest.fixture
def patch_order_lines(monkeypatch: pytest.MonkeyPatch):
    def install(rows: list[_OrderLine]):
        def _filter(**kwargs):
            return _Query(rows, kwargs)

        monkeypatch.setattr(
            "apps.kuaizhizao.models.sales_order_item.SalesOrderItem.filter",
            _filter,
        )
        return rows

    return install


@pytest.mark.asyncio
async def test_confirm_writes_full_qty_when_material_has_one_live_line(service, patch_order_lines):
    line = _OrderLine(1, 10, "3")
    patch_order_lines([line])
    delivery = _delivery_line(7, 10, "5", None)

    await service._apply_confirmed_delivery_to_sales_order_items(
        tenant_id=1,
        sales_order_id=100,
        delivery_items=[delivery],
    )

    assert line.delivered_quantity == Decimal("5")
    assert line.remaining_quantity == Decimal("0")
    assert line.delivery_status == "已交货"
    line.save.assert_awaited()
    assert delivery.sales_order_item_id is None


@pytest.mark.asyncio
async def test_confirm_does_not_allocate_when_same_material_has_many_lines(service, patch_order_lines):
    first = _OrderLine(1, 10, "8", "1")
    second = _OrderLine(2, 10, "0", "2")
    patch_order_lines([first, second])

    await service._apply_confirmed_delivery_to_sales_order_items(
        tenant_id=1,
        sales_order_id=100,
        delivery_items=[_delivery_line(7, 10, "4", None)],
    )

    assert first.delivered_quantity == Decimal("1")
    assert second.delivered_quantity == Decimal("2")
    first.save.assert_not_awaited()
    second.save.assert_not_awaited()


@pytest.mark.asyncio
async def test_confirm_with_order_line_id_writes_only_that_line(service, patch_order_lines):
    target = _OrderLine(1, 10, "8")
    other = _OrderLine(2, 10, "8")
    patch_order_lines([target, other])

    await service._apply_confirmed_delivery_to_sales_order_items(
        tenant_id=1,
        sales_order_id=100,
        delivery_items=[_delivery_line(7, 10, "4", 1)],
    )

    assert target.delivered_quantity == Decimal("4")
    assert target.delivery_status == "部分交货"
    assert other.delivered_quantity == Decimal("0")
    other.save.assert_not_awaited()


@pytest.mark.asyncio
async def test_confirm_does_not_move_qty_when_target_line_is_deleted(service, patch_order_lines):
    deleted = _OrderLine(1, 10, "8")
    deleted.deleted_at = object()
    live = _OrderLine(2, 10, "8")
    patch_order_lines([deleted, live])

    await service._apply_confirmed_delivery_to_sales_order_items(
        tenant_id=1,
        sales_order_id=100,
        delivery_items=[_delivery_line(7, 10, "4", 1)],
    )

    assert live.delivered_quantity == Decimal("0")
    live.save.assert_not_awaited()
    deleted.save.assert_not_awaited()


@pytest.mark.asyncio
async def test_zero_quantity_line_still_counts_as_a_candidate(service, patch_order_lines):
    only = _OrderLine(1, 10, "0")
    patch_order_lines([only])

    await service._apply_confirmed_delivery_to_sales_order_items(
        tenant_id=1,
        sales_order_id=100,
        delivery_items=[_delivery_line(7, 10, "2", None)],
    )

    assert only.delivered_quantity == Decimal("2")
    assert only.delivery_status == "已交货"


@pytest.mark.asyncio
async def test_rollback_uses_the_same_unique_line_and_multi_line_skips(service, patch_order_lines):
    only = _OrderLine(1, 10, "8", "5")
    patch_order_lines([only])
    delivery = _delivery_line(7, 10, "5", None)

    await service._rollback_confirmed_delivery_from_sales_order_items(
        tenant_id=1,
        sales_order_id=100,
        delivery_items=[delivery],
    )

    assert only.delivered_quantity == Decimal("0")
    assert only.delivery_status == "待交货"
    assert delivery.sales_order_item_id is None

    first = _OrderLine(1, 10, "8", "5")
    second = _OrderLine(2, 10, "8", "5")
    patch_order_lines([first, second])
    await service._rollback_confirmed_delivery_from_sales_order_items(
        tenant_id=1,
        sales_order_id=100,
        delivery_items=[_delivery_line(8, 10, "5", None)],
    )
    assert first.delivered_quantity == Decimal("5")
    assert second.delivered_quantity == Decimal("5")
    first.save.assert_not_awaited()
    second.save.assert_not_awaited()


@pytest.mark.asyncio
async def test_rollback_with_deleted_target_does_not_subtract_another_line(service, patch_order_lines):
    deleted = _OrderLine(1, 10, "8", "4")
    deleted.deleted_at = object()
    live = _OrderLine(2, 10, "8", "4")
    patch_order_lines([deleted, live])

    await service._rollback_confirmed_delivery_from_sales_order_items(
        tenant_id=1,
        sales_order_id=100,
        delivery_items=[_delivery_line(7, 10, "4", 1)],
    )

    assert live.delivered_quantity == Decimal("4")
    live.save.assert_not_awaited()

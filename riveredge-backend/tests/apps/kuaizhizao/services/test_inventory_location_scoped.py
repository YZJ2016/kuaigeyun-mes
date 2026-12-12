"""出库库位过滤边界：真实货架严格本位，空库位与同仓金蝶无货架双向等价。"""

from __future__ import annotations

from contextlib import ExitStack, asynccontextmanager
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from tortoise.queryset import Q

from apps.kuaizhizao.services.inventory_service import InventoryService
from infra.exceptions.exceptions import BusinessLogicError


def test_whole_warehouse_location_code_patterns() -> None:
    assert InventoryService.is_whole_warehouse_location_code("CK0009-整仓")
    assert InventoryService.is_whole_warehouse_location_code("整仓")
    assert not InventoryService.is_whole_warehouse_location_code("CK0009-A01")
    assert not InventoryService.is_whole_warehouse_location_code("")


def test_kingdee_no_shelf_location_code_patterns() -> None:
    assert InventoryService.is_kingdee_no_shelf_location_code("无货架")
    assert InventoryService.is_kingdee_no_shelf_location_code("WH1_无货架")
    assert not InventoryService.is_kingdee_no_shelf_location_code("WH-NS")
    assert not InventoryService.is_kingdee_no_shelf_location_code("A-01")


def test_line_item_location_scoped_whole_warehouse_is_false() -> None:
    item = SimpleNamespace(location_code="CK0009-整仓", location_id=99)
    assert InventoryService.line_item_location_scoped(item) is False


def test_line_item_location_scoped_real_location_is_true() -> None:
    item = SimpleNamespace(location_code="CK0009-A01", location_id=12)
    assert InventoryService.line_item_location_scoped(item) is True
    assert InventoryService.line_item_real_location_scoped(item) is True


def test_line_item_location_scoped_explicit_blank_location_is_true() -> None:
    item = SimpleNamespace(location_code="", location_id=0)
    assert InventoryService.line_item_location_scoped(item) is True
    # 撤回仍按原出库流水回补：显式空库位不是真实库位
    assert InventoryService.line_item_real_location_scoped(item) is False


def test_line_item_location_scoped_unselected_blank_location_is_false() -> None:
    item = SimpleNamespace(location_code="", location_id=None)
    assert InventoryService.line_item_location_scoped(item) is False
    assert InventoryService.line_item_real_location_scoped(item) is False


def _match_filter_value(row, key: str, expected) -> bool:
    parts = key.split("__")
    field = parts[0]
    op = parts[1] if len(parts) > 1 else "exact"
    value = getattr(row, field, None)
    if op == "exact":
        return value == expected
    if op == "isnull":
        return (value is None) is bool(expected)
    if op == "gt":
        return value is not None and value > expected
    if op == "gte":
        return value is not None and value >= expected
    if op == "in":
        return value in expected
    if op == "iendswith":
        return str(value or "").lower().endswith(str(expected or "").lower())
    raise AssertionError(f"测试桩未支持过滤条件: {key}")


def _match_q(row, q: Q) -> bool:
    own = all(_match_filter_value(row, key, value) for key, value in q.filters.items())
    if not q.children:
        matched = own
    else:
        child_results = [_match_q(row, child) for child in q.children]
        if q.join_type == "OR":
            matched = own and any(child_results)
        else:
            matched = own and all(child_results)
    return not matched if getattr(q, "_is_negated", False) else matched


class _MemoryBatchQuery:
    def __init__(self, rows, filters=None):
        filters = filters or {}
        self.rows = [
            row
            for row in rows
            if all(_match_filter_value(row, key, value) for key, value in filters.items())
        ]

    def filter(self, *args, **kwargs):
        rows = list(self.rows)
        for condition in args:
            if isinstance(condition, Q):
                rows = [row for row in rows if _match_q(row, condition)]
            else:
                raise AssertionError(f"测试桩未支持位置过滤参数: {condition!r}")
        if kwargs:
            rows = [
                row
                for row in rows
                if all(_match_filter_value(row, key, value) for key, value in kwargs.items())
            ]
        return _MemoryBatchQuery(rows)

    def select_for_update(self):
        return self

    def order_by(self, *_args):
        return self

    def group_by(self, *_args):
        return self

    def annotate(self, **_kwargs):
        return self

    async def values(self, *fields):
        if "qty" in fields and "material_id" in fields:
            grouped = {}
            for row in self.rows:
                key = getattr(row, "material_id", None)
                grouped[key] = grouped.get(key, Decimal("0")) + getattr(row, "quantity", Decimal("0"))
            return [
                {"material_id": material_id, "qty": qty}
                for material_id, qty in grouped.items()
            ]
        rows = []
        for row in self.rows:
            rows.append({field: getattr(row, field, None) for field in fields})
        return rows

    async def values_list(self, *fields, flat=False):
        if flat:
            return [getattr(row, fields[0], None) for row in self.rows]
        return [tuple(getattr(row, field, None) for field in fields) for row in self.rows]

    async def all(self):
        return list(self.rows)

    async def first(self):
        return self.rows[0] if self.rows else None


def _batch_row(row_id: int, warehouse_id: int, location_code, location_id, quantity: str):
    qty = Decimal(quantity)
    return SimpleNamespace(
        id=row_id,
        tenant_id=1,
        material_id=10,
        warehouse_id=warehouse_id,
        location_code=location_code,
        location_id=location_id,
        batch_no="DEFAULT",
        quantity=qty,
        base_quantity=qty,
        aux_quantity=qty,
        deleted_at=None,
        status="in_stock",
        quality_status="qualified",
        ownership_type="company_owned",
        customer_id=0,
        expiry_date=None,
        production_date=None,
        save=AsyncMock(),
    )


def _mixed_location_rows():
    return {
        "a01": _batch_row(1, 6, "A-01", 12, "9"),
        "null_blank": _batch_row(2, 6, None, None, "1"),
        "blank": _batch_row(3, 6, "", None, "2"),
        "lexical_no_shelf": _batch_row(4, 6, "WH1_无货架", 87, "2"),
        "mapped_no_shelf": _batch_row(5, 6, "WH-NS", 88, "2"),
        "other_warehouse": _batch_row(6, 7, "WH2_无货架", 89, "99"),
    }


@asynccontextmanager
async def _noop_posting_tx():
    conn = MagicMock()
    conn.execute_query = AsyncMock(return_value=None)
    yield conn


async def _run_scoped_decrease(
    rows: dict[str, SimpleNamespace],
    *,
    quantity: str,
    location_id,
    location_code: str,
    batch_no: str | None = None,
):
    row_list = list(rows.values())
    movement_query = MagicMock()
    movement_query.using_db.return_value = movement_query
    movement_query.values_list = AsyncMock(return_value=[])
    cfg_service = MagicMock()
    cfg_service.return_value.get_business_config = AsyncMock(
        return_value={"parameters": {"warehouse": {"lifo": False, "fifo_mode": "batch_id"}}}
    )
    with ExitStack() as stack:
        stack.enter_context(patch(
            "apps.kuaizhizao.utils.stock_posting.reuse_or_begin_transaction",
            _noop_posting_tx,
        ))
        stack.enter_context(patch(
            "apps.kuaizhizao.utils.stock_posting._lock",
            new=AsyncMock(),
        ))
        stack.enter_context(patch(
            "apps.kuaizhizao.models.material_stock_movement.MaterialStockMovement.filter",
            return_value=movement_query,
        ))
        stack.enter_context(patch.object(
            InventoryService,
            "_get_allow_negative_inventory",
            new=AsyncMock(return_value=False),
        ))
        stack.enter_context(patch.object(
            InventoryService,
            "_get_warehouse_management_flags",
            new=AsyncMock(return_value=(False, False)),
        ))
        stack.enter_context(patch(
            "apps.master_data.models.warehouse.Warehouse.get_or_none",
            new=AsyncMock(return_value=SimpleNamespace(warehouse_type="normal")),
        ))
        stack.enter_context(patch(
            "apps.master_data.models.material.Material.get_or_none",
            new=AsyncMock(return_value=None),
        ))
        stack.enter_context(patch(
            "apps.kuaizhizao.services.inventory_service.BusinessConfigService",
            cfg_service,
        ))
        stack.enter_context(patch(
            "apps.master_data.services.warehouse_service.WarehouseService.resolve_kingdee_default_storage_location",
            new=AsyncMock(return_value=(88, "WH-NS")),
        ))
        stack.enter_context(patch(
            "apps.master_data.models.material_batch.MaterialBatch.filter",
            side_effect=lambda *args, **kwargs: _MemoryBatchQuery(row_list, kwargs),
        ))
        stack.enter_context(patch(
            "apps.kuaizhizao.utils.inventory_helper._material_default_warehouse_ids",
            new=AsyncMock(return_value={10: 6}),
        ))
        stack.enter_context(patch(
            "apps.kuaizhizao.models.line_side_inventory.LineSideInventory.filter",
            side_effect=lambda *args, **kwargs: _MemoryBatchQuery([], kwargs),
        ))
        stack.enter_context(patch.object(
            InventoryService,
            "_record_stock_movement",
            new=AsyncMock(),
        ))
        stack.enter_context(patch.object(
            InventoryService,
            "_mark_serials_out_stock",
            new=AsyncMock(),
        ))
        stack.enter_context(patch(
            "apps.kuaizhizao.services.work_order_readiness_service.notify_inventory_changed",
            MagicMock(),
        ))
        return await InventoryService._decrease_stock_no_atomic(
            tenant_id=1,
            material_id=10,
            quantity=Decimal(quantity),
            warehouse_id=6,
            batch_no=batch_no,
            location_id=location_id,
            location_code=location_code,
            location_scoped=True,
            movement_type="other_outbound",
            source_type="other_outbound",
            source_doc_id=5,
            operator_id=7,
            idempotency_key=f"other_outbound:5:test:{location_id}:{location_code}",
        )


@pytest.mark.asyncio
async def test_blank_location_sentinel_deducts_same_warehouse_no_shelf_scope() -> None:
    rows = _mixed_location_rows()

    await _run_scoped_decrease(
        rows,
        quantity="6",
        location_id=0,
        location_code="",
    )

    assert rows["null_blank"].quantity == Decimal("0")
    assert rows["blank"].quantity == Decimal("0")
    assert rows["lexical_no_shelf"].quantity == Decimal("0")
    assert rows["mapped_no_shelf"].quantity == Decimal("1")
    assert rows["a01"].quantity == Decimal("9")
    assert rows["other_warehouse"].quantity == Decimal("99")


@pytest.mark.asyncio
async def test_kingdee_default_no_shelf_location_deducts_blank_location_scope() -> None:
    rows = _mixed_location_rows()

    await _run_scoped_decrease(
        rows,
        quantity="6",
        location_id=88,
        location_code="WH-NS",
    )

    assert rows["null_blank"].quantity == Decimal("0")
    assert rows["blank"].quantity == Decimal("0")
    assert rows["lexical_no_shelf"].quantity == Decimal("0")
    assert rows["mapped_no_shelf"].quantity == Decimal("1")
    assert rows["a01"].quantity == Decimal("9")
    assert rows["other_warehouse"].quantity == Decimal("99")


@pytest.mark.asyncio
async def test_batch_scoped_blank_sentinel_uses_same_no_shelf_scope() -> None:
    rows = _mixed_location_rows()
    for row in rows.values():
        row.batch_no = "B1"

    await _run_scoped_decrease(
        rows,
        quantity="6",
        location_id=0,
        location_code="",
        batch_no="B1",
    )

    assert rows["null_blank"].quantity == Decimal("0")
    assert rows["blank"].quantity == Decimal("0")
    assert rows["lexical_no_shelf"].quantity == Decimal("0")
    assert rows["mapped_no_shelf"].quantity == Decimal("1")
    assert rows["a01"].quantity == Decimal("9")
    assert rows["other_warehouse"].quantity == Decimal("99")


@pytest.mark.asyncio
async def test_real_location_still_deducts_only_that_location() -> None:
    rows = _mixed_location_rows()

    await _run_scoped_decrease(
        rows,
        quantity="2",
        location_id=12,
        location_code="A-01",
    )

    assert rows["a01"].quantity == Decimal("7")
    assert rows["null_blank"].quantity == Decimal("1")
    assert rows["blank"].quantity == Decimal("2")
    assert rows["lexical_no_shelf"].quantity == Decimal("2")
    assert rows["mapped_no_shelf"].quantity == Decimal("2")
    assert rows["other_warehouse"].quantity == Decimal("99")


@pytest.mark.asyncio
async def test_real_location_does_not_expand_when_itself_is_short() -> None:
    rows = _mixed_location_rows()
    rows["a01"].quantity = Decimal("1")
    rows["a01"].base_quantity = Decimal("1")

    with pytest.raises(BusinessLogicError, match="库存不足"):
        await _run_scoped_decrease(
            rows,
            quantity="2",
            location_id=12,
            location_code="A-01",
        )

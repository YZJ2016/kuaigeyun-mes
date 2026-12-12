"""采购申请部分下推拆行/合并的主副数量与身份边界。"""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

from apps.kuaizhizao.models.purchase_requisition import PurchaseRequisitionItem
from apps.kuaizhizao.services.purchase_requisition_service import PurchaseRequisitionService


class _Query:
    def __init__(self, rows):
        self._rows = list(rows)

    def order_by(self, *_fields):
        self._rows.sort(key=lambda row: row.id)
        return self

    def select_for_update(self):
        return self

    async def all(self):
        return list(self._rows)


def _updatable_row(**values):
    row = SimpleNamespace(**values)

    def update_from_dict(update):
        row.updates = dict(update)
        for key, value in update.items():
            setattr(row, key, value)
        return row

    row.update_from_dict = Mock(side_effect=update_from_dict)
    row.save = AsyncMock()
    row.delete = AsyncMock()
    return row


@pytest.mark.asyncio
async def test_partial_push_split_copies_dual_quantity_and_snapshots_proportionally():
    service = PurchaseRequisitionService()
    item = _updatable_row(
        id=21,
        requisition_id=7,
        line_no=3,
        material_id=31,
        material_code="MAT-31",
        material_name="物料31",
        material_spec="S1",
        unit="件",
        quantity=Decimal("10"),
        aux_quantity=Decimal("100"),
        aux_unit="kg",
        unit_conversion_rate=Decimal("0.1"),
        suggested_unit_price=Decimal("12.5"),
        required_date="2026-12-20",
        demand_computation_item_id=41,
        sales_forecast_item_id=42,
        work_order_id=43,
        work_order_code="WO-43",
        supplier_id=51,
        notes="第一批",
        attachments=[{"uuid": "att-1", "name": "图纸.pdf"}],
        partner_material_code="SUP-31",
        partner_material_name="供应商料31",
        material_model="M-31",
    )
    create_mock = AsyncMock()

    with patch.object(PurchaseRequisitionItem, "create", new=create_mock):
        returned = await service._maybe_split_requisition_item_for_qty(
            1,
            item,
            Decimal("4"),
            7,
        )

    assert returned is item
    assert item.updates == {
        "quantity": Decimal("4"),
        "aux_quantity": Decimal("40"),
    }
    kwargs = create_mock.await_args.kwargs
    assert kwargs["quantity"] == Decimal("6")
    assert kwargs["aux_quantity"] == Decimal("60")
    assert kwargs["aux_unit"] == "kg"
    assert kwargs["unit_conversion_rate"] == Decimal("0.1")
    assert kwargs["attachments"] == [
        {
            "uid": "att-1",
            "name": "图纸.pdf",
            "status": "done",
            "url": "/api/v1/core/files/att-1/download",
        }
    ]
    assert kwargs["partner_material_code"] == "SUP-31"
    assert kwargs["partner_material_name"] == "供应商料31"
    assert kwargs["material_model"] == "M-31"


@pytest.mark.asyncio
async def test_merge_split_rows_requires_same_lineage_and_sums_aux_quantity():
    service = PurchaseRequisitionService()
    original = _updatable_row(
        id=1,
        tenant_id=1,
        requisition_id=7,
        line_no=3,
        material_id=31,
        unit="件",
        quantity=Decimal("4"),
        aux_quantity=Decimal("40"),
        required_date="2026-12-20",
        notes="第一批",
        supplier_id=51,
        demand_computation_item_id=41,
        sales_forecast_item_id=42,
        work_order_id=43,
        work_order_code="WO-43",
    )
    remainder = _updatable_row(
        id=2,
        tenant_id=1,
        requisition_id=7,
        line_no=3,
        material_id=31,
        unit="件",
        quantity=Decimal("6"),
        aux_quantity=Decimal("60"),
        required_date="2026-12-20",
        notes="第一批",
        supplier_id=51,
        demand_computation_item_id=41,
        sales_forecast_item_id=42,
        work_order_id=43,
        work_order_code="WO-43",
    )
    separate_line = _updatable_row(
        id=3,
        tenant_id=1,
        requisition_id=7,
        line_no=4,
        material_id=31,
        unit="件",
        quantity=Decimal("5"),
        aux_quantity=Decimal("50"),
        required_date="2026-12-20",
        notes="第一批",
        supplier_id=51,
        demand_computation_item_id=41,
        sales_forecast_item_id=42,
        work_order_id=43,
        work_order_code="WO-43",
    )

    with patch.object(
        PurchaseRequisitionItem,
        "filter",
        lambda **_kwargs: _Query([remainder, separate_line, original]),
    ):
        await service.merge_split_requisition_items(1, 7)

    assert original.quantity == Decimal("10")
    assert original.aux_quantity == Decimal("100")
    assert original.updates == {
        "quantity": Decimal("10"),
        "aux_quantity": Decimal("100"),
    }
    remainder.delete.assert_awaited_once()
    separate_line.delete.assert_not_awaited()
    assert separate_line.quantity == Decimal("5")
    assert separate_line.aux_quantity == Decimal("50")


def test_finalize_guard_rejects_existing_occupancy_overquantity_and_duplicate_source_lines():
    from infra.exceptions.exceptions import BusinessLogicError
    from apps.kuaizhizao.services.purchase_requisition_service import (
        _assert_requisition_lines_open_for_purchase_order_finalize,
    )

    row = SimpleNamespace(id=21, quantity=Decimal("10"))

    def po_line(quantity: str):
        return SimpleNamespace(
            source_type="purchase_requisition",
            source_id=21,
            ordered_quantity=Decimal(quantity),
        )

    _assert_requisition_lines_open_for_purchase_order_finalize(
        [row], [po_line("4")], {}
    )

    with pytest.raises(BusinessLogicError, match="已被其他采购订单占用"):
        _assert_requisition_lines_open_for_purchase_order_finalize(
            [row], [po_line("4")], {21: Decimal("1")}
        )

    with pytest.raises(BusinessLogicError, match="剩余可转数量不足"):
        _assert_requisition_lines_open_for_purchase_order_finalize(
            [row], [po_line("12")], {}
        )

    with pytest.raises(BusinessLogicError, match="重复引用同一采购申请行"):
        _assert_requisition_lines_open_for_purchase_order_finalize(
            [row], [po_line("2"), po_line("2")], {}
        )


@pytest.mark.asyncio
async def test_finalize_validates_latest_occupancy_excluding_current_order_before_writeback():
    service = PurchaseRequisitionService()
    item = _updatable_row(
        id=21,
        requisition_id=7,
        material_id=31,
        quantity=Decimal("4"),
        purchase_order_id=None,
        purchase_order_item_id=None,
    )
    req = SimpleNamespace(
        id=7,
        requisition_code="PR-7",
        requisition_name="申请7",
        status="已通过",
    )
    po_item = SimpleNamespace(
        id=91,
        source_type="purchase_requisition",
        source_id=21,
        ordered_quantity=Decimal("4"),
    )
    occupied_mock = AsyncMock(return_value=({}, {}))
    active_inquiry_mock = AsyncMock()
    recalc_mock = AsyncMock()

    with (
        patch.object(PurchaseRequisitionItem, "filter", lambda **_kw: _Query([item])),
        patch.object(
            PurchaseRequisitionService,
            "_occupied_purchase_order_qty_by_requisition_item_ids",
            new=occupied_mock,
        ),
        patch(
            "apps.kuaizhizao.services.purchase_inquiry_service.PurchaseInquiryService._assert_requisition_items_not_in_active_inquiry",
            new=active_inquiry_mock,
        ),
        patch(
            "apps.kuaizhizao.services.purchase_requisition_service.PurchaseOrder.get",
            new=AsyncMock(return_value=SimpleNamespace(supplier_id=5)),
        ),
        patch(
            "apps.kuaizhizao.services.purchase_requisition_service.PurchaseOrder.get_or_none",
            new=AsyncMock(return_value=SimpleNamespace(
                source_type="purchase_requisition",
                source_id=7,
            )),
        ),
        patch(
            "apps.kuaizhizao.services.purchase_requisition_service.Supplier.get_or_none",
            new=AsyncMock(return_value=SimpleNamespace(name="供应商A")),
        ),
        patch(
            "apps.kuaizhizao.services.purchase_requisition_service.PurchaseRequisition.filter",
            lambda **_kw: _Query([req]),
        ),
        patch(
            "apps.kuaizhizao.services.document_relation_new_service.DocumentRelationNewService.create_relation",
            new=AsyncMock(),
        ),
        patch(
            "apps.kuaizhizao.services.purchase_requisition_service.BusinessConfigService",
            return_value=SimpleNamespace(get_push_default_mode=AsyncMock(return_value="draft")),
        ),
        patch.object(
            PurchaseRequisitionService,
            "_recalc_conversion_status",
            new=recalc_mock,
        ),
    ):
        await service.finalize_requisition_items_after_purchase_order_created(
            tenant_id=1,
            purchase_order_id=901,
            purchase_order_code="PO-901",
            po_items=[po_item],
            created_by=9,
            requisition_item_ids=[21],
            convert_data=SimpleNamespace(persist_default_supplier_to_material=False),
        )

    active_inquiry_mock.assert_awaited_once_with(1, [21])
    occupied_mock.assert_awaited_once_with(1, [21], exclude_order_id=901)
    assert item.updates["purchase_order_id"] == 901
    assert item.updates["purchase_order_item_id"] == 91
    recalc_mock.assert_awaited_once_with(1, req)

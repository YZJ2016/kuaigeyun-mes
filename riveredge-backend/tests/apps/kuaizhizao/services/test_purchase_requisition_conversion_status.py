"""采购申请转单状态回写契约（占用真源，无 DB）。"""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from apps.kuaizhizao.constants import DocumentStatus
from apps.kuaizhizao.models.purchase_inquiry import PurchaseInquiryItem
from apps.kuaizhizao.models.purchase_order import PurchaseOrder, PurchaseOrderItem
from apps.kuaizhizao.services.downstream_draft_occupancy import (
    occupied_purchase_order_qty_breakdown_by_requisition_item_ids,
)
from apps.kuaizhizao.services.purchase_requisition_service import (
    compute_requisition_conversion_status_from_occupancy,
)


def test_full_converted_when_all_lines_fully_occupied():
    lines = [(Decimal("2"), Decimal("2")), (Decimal("3"), Decimal("3"))]
    assert (
        compute_requisition_conversion_status_from_occupancy("已通过", lines)
        == DocumentStatus.FULL_CONVERTED.value
    )


def test_partial_when_one_line_not_fully_occupied():
    lines = [(Decimal("2"), Decimal("2")), (Decimal("5"), Decimal("0"))]
    assert (
        compute_requisition_conversion_status_from_occupancy("已通过", lines)
        == DocumentStatus.PARTIAL_CONVERTED.value
    )


def test_partial_when_one_line_partially_occupied():
    lines = [(Decimal("10"), Decimal("2"))]
    assert (
        compute_requisition_conversion_status_from_occupancy("已通过", lines)
        == DocumentStatus.PARTIAL_CONVERTED.value
    )


def test_no_full_convert_when_link_without_occupancy():
    """仅有挂链、占用为 0 时不得视为全部转单。"""
    assert (
        compute_requisition_conversion_status_from_occupancy(
            "全部转单", [(Decimal("2"), Decimal("0")), (Decimal("1"), Decimal("0"))]
        )
        == "已通过"
    )


def test_heal_back_to_approved_when_no_occupancy():
    assert (
        compute_requisition_conversion_status_from_occupancy(
            DocumentStatus.FULL_CONVERTED.value,
            [(Decimal("2"), Decimal("0")), (Decimal("1"), Decimal("0"))],
        )
        == "已通过"
    )
    assert (
        compute_requisition_conversion_status_from_occupancy(
            DocumentStatus.PARTIAL_CONVERTED.value,
            [(Decimal("2"), Decimal("0"))],
        )
        == "已通过"
    )


def test_draft_and_pending_not_rewritten_when_no_occupancy():
    assert (
        compute_requisition_conversion_status_from_occupancy(
            "草稿", [(Decimal("2"), Decimal("0"))]
        )
        == "草稿"
    )
    assert (
        compute_requisition_conversion_status_from_occupancy(
            "待审核", [(Decimal("2"), Decimal("0"))]
        )
        == "待审核"
    )

class _AllQuery:
    def __init__(self, rows):
        self._rows = rows

    async def all(self):
        return self._rows


class _ValuesQuery:
    def __init__(self, rows):
        self._rows = rows

    async def values(self, *_fields):
        return self._rows


@pytest.mark.asyncio
async def test_requisition_po_occupancy_accumulates_multiple_orders_and_splits_status():
    pois = [
        SimpleNamespace(
            order_id=11,
            source_type="purchase_requisition",
            source_id=21,
            ordered_quantity=Decimal("2"),
            aux_quantity=Decimal("4"),
        ),
        SimpleNamespace(
            order_id=12,
            source_type="PurchaseRequisition",
            source_id=21,
            ordered_quantity=Decimal("3"),
            aux_quantity=Decimal("6"),
        ),
        # 已删除/不存在订单头不占来源量
        SimpleNamespace(
            order_id=13,
            source_type="purchase_requisition",
            source_id=21,
            ordered_quantity=Decimal("20"),
            aux_quantity=Decimal("40"),
        ),
        # 非申请来源不参与申请占用
        SimpleNamespace(
            order_id=11,
            source_type="PurchaseInquiry",
            source_id=21,
            ordered_quantity=Decimal("30"),
            aux_quantity=Decimal("60"),
        ),
    ]
    order_rows = [
        {"id": 11, "status": DocumentStatus.DRAFT.value},
        {"id": 12, "status": DocumentStatus.CONFIRMED.value},
    ]
    with (
        patch.object(PurchaseInquiryItem, "filter", lambda **_kw: _AllQuery([])),
        patch.object(PurchaseOrderItem, "filter", lambda **_kw: _AllQuery(pois)),
        patch.object(PurchaseOrder, "filter", lambda **_kw: _ValuesQuery(order_rows)),
    ):
        breakdown = await occupied_purchase_order_qty_breakdown_by_requisition_item_ids(1, [21])

    bucket = breakdown[21]
    assert bucket["total"] == Decimal("5")
    assert bucket["draft"] == Decimal("2")
    assert bucket["confirmed"] == Decimal("3")
    assert bucket["aux"] == Decimal("10")
    assert bucket["aux_draft"] == Decimal("4")
    assert bucket["aux_confirmed"] == Decimal("6")


@pytest.mark.asyncio
async def test_requisition_po_occupancy_follows_inquiry_item_lineage():
    inquiry_rows = [
        SimpleNamespace(
            id=31,
            inquiry_id=41,
            source_requisition_item_id=21,
        )
    ]
    pois = [
        SimpleNamespace(
            order_id=12,
            source_type="PurchaseInquiry",
            source_id=31,
            ordered_quantity=Decimal("3"),
            aux_quantity=Decimal("6"),
        )
    ]
    order_rows = [{"id": 12, "status": DocumentStatus.CONFIRMED.value}]
    with (
        patch.object(PurchaseInquiryItem, "filter", lambda **_kw: _AllQuery(inquiry_rows)),
        patch.object(PurchaseOrderItem, "filter", lambda **_kw: _AllQuery(pois)),
        patch.object(PurchaseOrder, "filter", lambda **_kw: _ValuesQuery(order_rows)),
    ):
        breakdown = await occupied_purchase_order_qty_breakdown_by_requisition_item_ids(1, [21])

    bucket = breakdown[21]
    assert bucket["total"] == Decimal("3")
    assert bucket["draft"] == Decimal("0")
    assert bucket["confirmed"] == Decimal("3")
    assert bucket["aux"] == Decimal("6")
    assert bucket["aux_confirmed"] == Decimal("6")


@pytest.mark.asyncio
async def test_requisition_po_occupancy_can_exclude_current_order_during_finalize():
    pois = [
        SimpleNamespace(
            order_id=12,
            source_type="purchase_requisition",
            source_id=21,
            ordered_quantity=Decimal("3"),
            aux_quantity=Decimal("6"),
        )
    ]
    order_rows = [{"id": 12, "status": DocumentStatus.CONFIRMED.value}]
    with (
        patch.object(PurchaseInquiryItem, "filter", lambda **_kw: _AllQuery([])),
        patch.object(PurchaseOrderItem, "filter", lambda **_kw: _AllQuery(pois)),
        patch.object(PurchaseOrder, "filter", lambda **_kw: _ValuesQuery(order_rows)),
    ):
        breakdown = await occupied_purchase_order_qty_breakdown_by_requisition_item_ids(
            1, [21], exclude_order_id=12
        )

    assert breakdown == {}


@pytest.mark.asyncio
async def test_requisition_po_occupancy_pending_order_counts_as_unconfirmed_draft_bucket():
    pois = [
        SimpleNamespace(
            order_id=11,
            source_type="purchase_requisition",
            source_id=21,
            ordered_quantity=Decimal("2"),
            aux_quantity=None,
        )
    ]
    order_rows = [{"id": 11, "status": DocumentStatus.PENDING_REVIEW.value}]
    with (
        patch.object(PurchaseInquiryItem, "filter", lambda **_kw: _AllQuery([])),
        patch.object(PurchaseOrderItem, "filter", lambda **_kw: _AllQuery(pois)),
        patch.object(PurchaseOrder, "filter", lambda **_kw: _ValuesQuery(order_rows)),
    ):
        breakdown = await occupied_purchase_order_qty_breakdown_by_requisition_item_ids(1, [21])

    assert breakdown[21]["total"] == Decimal("2")
    assert breakdown[21]["draft"] == Decimal("2")
    assert breakdown[21]["confirmed"] == Decimal("0")


@pytest.mark.asyncio
async def test_po_delete_recalculates_requisition_even_when_single_link_points_to_other_order():
    from unittest.mock import AsyncMock

    from apps.kuaizhizao.models.purchase_requisition import (
        PurchaseRequisition,
        PurchaseRequisitionItem,
    )
    from apps.kuaizhizao.services.purchase_requisition_service import PurchaseRequisitionService
    from apps.kuaizhizao.services.purchase_service import PurchaseService

    affected_item = SimpleNamespace(
        id=21,
        requisition_id=31,
        purchase_order_id=99,
        purchase_order_item_id=9901,
    )
    req = SimpleNamespace(id=31, status=DocumentStatus.PARTIAL_CONVERTED.value)
    merge_mock = AsyncMock()
    recalc_mock = AsyncMock()
    with (
        patch.object(PurchaseRequisitionItem, "filter", lambda *args, **kw: _AllQuery([affected_item])),
        patch.object(PurchaseRequisition, "get_or_none", new=AsyncMock(return_value=req)),
        patch.object(PurchaseRequisitionService, "merge_split_requisition_items", new=merge_mock),
        patch.object(PurchaseRequisitionService, "_recalc_conversion_status", new=recalc_mock),
    ):
        await PurchaseService()._sync_requisition_on_po_delete(
            1,
            50,
            requisition_item_ids=[21],
        )

    assert merge_mock.await_count == 1
    assert recalc_mock.await_count == 1
    assert recalc_mock.await_args.args[:2] == (1, req)


@pytest.mark.asyncio
async def test_requisition_inquiry_occupancy_excludes_cancelled_but_keeps_converted():
    from apps.kuaizhizao.models.purchase_inquiry import PurchaseInquiry, PurchaseInquiryItem
    from apps.kuaizhizao.services.downstream_draft_occupancy import (
        occupied_inquiry_qty_by_requisition_item_ids,
    )

    rows = [
        SimpleNamespace(
            inquiry_id=11,
            source_requisition_item_id=21,
            quantity=Decimal("2"),
            aux_quantity=Decimal("4"),
        ),
        SimpleNamespace(
            inquiry_id=12,
            source_requisition_item_id=21,
            quantity=Decimal("3"),
            aux_quantity=Decimal("6"),
        ),
    ]
    inquiry_rows = [
        {"id": 11, "status": "CONVERTED"},
        {"id": 12, "status": "CANCELLED"},
    ]
    with (
        patch.object(PurchaseInquiryItem, "filter", lambda **_kw: _AllQuery(rows)),
        patch.object(PurchaseInquiry, "filter", lambda **_kw: _ValuesQuery(inquiry_rows)),
    ):
        occupied, occupied_aux = await occupied_inquiry_qty_by_requisition_item_ids(1, [21])

    assert occupied[21] == Decimal("2")
    assert occupied_aux[21] == Decimal("4")

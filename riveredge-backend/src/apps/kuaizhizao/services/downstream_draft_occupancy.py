"""下游草稿占用。哪些状态占用来源行数量，只在这里判断。查询仍按单据边分开。"""

from __future__ import annotations

from decimal import Decimal
from typing import Dict, List, Tuple


def _receipt_sets():
    from apps.kuaizhizao.services.warehouse_service import (
        _PURCHASE_RECEIPT_CONFIRMED_STATUSES,
        _PURCHASE_RECEIPT_VOID_STATUSES,
    )

    return _PURCHASE_RECEIPT_VOID_STATUSES, _PURCHASE_RECEIPT_CONFIRMED_STATUSES


def _delivery_void_statuses():
    from apps.kuaizhizao.services.warehouse_service import _SALES_DELIVERY_VOID_STATUSES

    return _SALES_DELIVERY_VOID_STATUSES


def purchase_receipt_draft_occupies(status: str) -> bool:
    """未完成采购入库占用来源数量。已入库和作废不计。"""
    void_statuses, confirmed_statuses = _receipt_sets()
    text = str(status or "").strip()
    return text not in void_statuses and text not in confirmed_statuses


def purchase_receipt_not_void(status: str) -> bool:
    """未作废采购入库都占用，含已入库。"""
    void_statuses, _confirmed = _receipt_sets()
    return str(status or "").strip() not in void_statuses


def sales_delivery_not_void(status: str) -> bool:
    """未作废销售出库都占用，含已出库。"""
    return str(status or "").strip() not in _delivery_void_statuses()


async def occupied_purchase_order_qty_by_requisition_item_ids(
    tenant_id: int,
    item_ids: List[int],
) -> Tuple[Dict[int, Decimal], Dict[int, Decimal]]:
    """申请行被未删除采购订单占用的主数量和副数量，含草稿。"""
    if not item_ids:
        return {}, {}
    from apps.kuaizhizao.models.purchase_order import PurchaseOrder, PurchaseOrderItem
    from apps.kuaizhizao.utils.document_source_types import is_purchase_requisition_source_type

    pois = await PurchaseOrderItem.filter(
        tenant_id=tenant_id,
        source_id__in=item_ids,
        deleted_at__isnull=True,
    ).all()
    if not pois:
        return {}, {}
    order_ids = {int(pi.order_id) for pi in pois if pi.order_id}
    live_order_ids = set(
        await PurchaseOrder.filter(
            tenant_id=tenant_id,
            id__in=list(order_ids),
            deleted_at__isnull=True,
        ).values_list("id", flat=True)
    )
    occupied: Dict[int, Decimal] = {}
    occupied_aux: Dict[int, Decimal] = {}
    for pi in pois:
        if int(pi.order_id or 0) not in live_order_ids:
            continue
        if not is_purchase_requisition_source_type(getattr(pi, "source_type", None)):
            continue
        sid = int(pi.source_id or 0)
        if sid <= 0:
            continue
        occupied[sid] = occupied.get(sid, Decimal("0")) + Decimal(str(pi.ordered_quantity or 0))
        if getattr(pi, "aux_quantity", None) is not None:
            occupied_aux[sid] = occupied_aux.get(sid, Decimal("0")) + Decimal(str(pi.aux_quantity or 0))
    return occupied, occupied_aux


async def occupied_inquiry_qty_by_requisition_item_ids(
    tenant_id: int,
    item_ids: List[int],
) -> Tuple[Dict[int, Decimal], Dict[int, Decimal]]:
    """申请行被未删除询价占用的主数量和副数量，含草稿。"""
    if not item_ids:
        return {}, {}
    from apps.kuaizhizao.models.purchase_inquiry import PurchaseInquiry, PurchaseInquiryItem

    rows = await PurchaseInquiryItem.filter(
        tenant_id=tenant_id,
        source_requisition_item_id__in=item_ids,
    ).all()
    if not rows:
        return {}, {}
    inquiry_ids = {int(r.inquiry_id) for r in rows if r.inquiry_id}
    live_inquiry_ids = set(
        await PurchaseInquiry.filter(
            tenant_id=tenant_id,
            id__in=list(inquiry_ids),
            deleted_at__isnull=True,
        ).values_list("id", flat=True)
    )
    occupied: Dict[int, Decimal] = {}
    occupied_aux: Dict[int, Decimal] = {}
    for row in rows:
        if int(row.inquiry_id or 0) not in live_inquiry_ids:
            continue
        sid = int(row.source_requisition_item_id or 0)
        if sid <= 0:
            continue
        occupied[sid] = occupied.get(sid, Decimal("0")) + Decimal(str(row.quantity or 0))
        if getattr(row, "aux_quantity", None) is not None:
            occupied_aux[sid] = occupied_aux.get(sid, Decimal("0")) + Decimal(str(row.aux_quantity or 0))
    return occupied, occupied_aux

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

async def _sum_pending_purchase_receipt_qty_for_po_item(
    tenant_id: int,
    purchase_order_item_id: int,
    *,
    exclude_receipt_id: Optional[int] = None,
) -> Decimal:
    """统计采购订单行被其他未完成入库单占用的数量（草稿/待入库，不含已入库与作废）。"""
    historical_items = await PurchaseReceiptItem.filter(
        tenant_id=tenant_id,
        purchase_order_item_id=purchase_order_item_id,
    ).all()
    if not historical_items:
        return Decimal("0")

    receipt_ids = {int(h.receipt_id) for h in historical_items}
    if exclude_receipt_id is not None:
        receipt_ids.discard(int(exclude_receipt_id))
    if not receipt_ids:
        return Decimal("0")

    receipts = await PurchaseReceipt.filter(
        tenant_id=tenant_id,
        id__in=list(receipt_ids),
        deleted_at__isnull=True,
    ).values("id", "status")
    pending_receipt_ids: set[int] = set()
    for row in receipts:
        rid = row.get("id")
        if rid is None:
            continue
        status = str(row.get("status") or "").strip()
        if not purchase_receipt_draft_occupies(status):
            continue
        pending_receipt_ids.add(int(rid))

    total = Decimal("0")
    for historical in historical_items:
        rid = int(historical.receipt_id)
        if rid not in pending_receipt_ids:
            continue
        total += Decimal(str(historical.receipt_quantity or 0))
    return total

async def query_occupied_purchase_receipt_qty_by_po_item_ids(
    tenant_id: int,
    order_ids: List[int],
) -> dict[int, Decimal]:
    """
    统计采购订单行被未完成入库单占用的数量（草稿/待入库等，不含已入库与作废）。
    对齐销售出库下推预览：避免重复下推生成多张占用同一余量的入库草稿。
    除表头 purchase_order_id 外，亦按明细 purchase_order_item_id 关联，避免表头丢链后重复下推。
    """
    from apps.kuaizhizao.models.purchase_order import PurchaseOrderItem
    from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt
    from apps.kuaizhizao.models.purchase_receipt_item import PurchaseReceiptItem

    if not order_ids:
        return {}

    po_item_ids = [
        int(x)
        for x in await PurchaseOrderItem.filter(
            tenant_id=tenant_id,
            order_id__in=order_ids,
        ).values_list("id", flat=True)
    ]
    if not po_item_ids:
        return {}

    receipt_id_set: set[int] = set()
    header_rows = await PurchaseReceipt.filter(
        tenant_id=tenant_id,
        purchase_order_id__in=order_ids,
        deleted_at__isnull=True,
    ).values("id", "status")
    item_linked_rows = await PurchaseReceiptItem.filter(
        tenant_id=tenant_id,
        purchase_order_item_id__in=po_item_ids,
    ).values_list("receipt_id", flat=True)
    receipt_id_set.update(int(x) for x in item_linked_rows if x is not None)

    status_by_receipt_id: dict[int, str] = {}
    for row in header_rows:
        rid = row.get("id")
        if rid is None:
            continue
        receipt_id_set.add(int(rid))
        status_by_receipt_id[int(rid)] = str(row.get("status") or "").strip()

    missing_ids = receipt_id_set - set(status_by_receipt_id)
    if missing_ids:
        extra_rows = await PurchaseReceipt.filter(
            tenant_id=tenant_id,
            id__in=list(missing_ids),
            deleted_at__isnull=True,
        ).values("id", "status")
        for row in extra_rows:
            rid = row.get("id")
            if rid is None:
                continue
            status_by_receipt_id[int(rid)] = str(row.get("status") or "").strip()

    occupying_receipt_ids: List[int] = []
    for rid in receipt_id_set:
        status = status_by_receipt_id.get(rid, "")
        if not purchase_receipt_draft_occupies(status):
            continue
        occupying_receipt_ids.append(rid)

    if not occupying_receipt_ids:
        return {}

    occupied_by_po_item: dict[int, Decimal] = {}
    item_rows = await PurchaseReceiptItem.filter(
        tenant_id=tenant_id,
        receipt_id__in=occupying_receipt_ids,
        purchase_order_item_id__in=po_item_ids,
    ).values("purchase_order_item_id", "receipt_quantity")
    for row in item_rows:
        po_item_id = int(row.get("purchase_order_item_id") or 0)
        if po_item_id <= 0:
            continue
        qty = Decimal(str(row.get("receipt_quantity") or 0))
        if qty <= 0:
            continue
        occupied_by_po_item[po_item_id] = occupied_by_po_item.get(po_item_id, Decimal("0")) + qty
    return occupied_by_po_item

async def query_occupied_purchase_receipt_aux_qty_by_po_item_ids(
    tenant_id: int,
    order_ids: List[int],
) -> dict[int, Decimal]:
    """采购订单行被未完成入库单占用的副数量（规则与 occupied_purchase_receipt_qty_by_po_item_ids 一致）。

    仅草稿/待入库；已入库那批的副数量不在此处。开口取单的「已转副数量」必须再叠加
    received_aux_qty_by_purchase_order_item_ids（见 list_purchase_order_receipt_pull_lines），
    否则分批入库第二次取单会漏掉已入库批次。
    """
    from apps.kuaizhizao.models.purchase_order import PurchaseOrderItem
    from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt
    from apps.kuaizhizao.models.purchase_receipt_item import PurchaseReceiptItem

    if not order_ids:
        return {}

    po_item_ids = [
        int(x)
        for x in await PurchaseOrderItem.filter(
            tenant_id=tenant_id,
            order_id__in=order_ids,
        ).values_list("id", flat=True)
    ]
    if not po_item_ids:
        return {}

    receipt_id_set: set[int] = set()
    header_rows = await PurchaseReceipt.filter(
        tenant_id=tenant_id,
        purchase_order_id__in=order_ids,
        deleted_at__isnull=True,
    ).values("id", "status")
    item_linked_rows = await PurchaseReceiptItem.filter(
        tenant_id=tenant_id,
        purchase_order_item_id__in=po_item_ids,
    ).values_list("receipt_id", flat=True)
    receipt_id_set.update(int(x) for x in item_linked_rows if x is not None)

    status_by_receipt_id: dict[int, str] = {}
    for row in header_rows:
        rid = row.get("id")
        if rid is None:
            continue
        receipt_id_set.add(int(rid))
        status_by_receipt_id[int(rid)] = str(row.get("status") or "").strip()

    missing_ids = receipt_id_set - set(status_by_receipt_id)
    if missing_ids:
        extra_rows = await PurchaseReceipt.filter(
            tenant_id=tenant_id,
            id__in=list(missing_ids),
            deleted_at__isnull=True,
        ).values("id", "status")
        for row in extra_rows:
            rid = row.get("id")
            if rid is None:
                continue
            status_by_receipt_id[int(rid)] = str(row.get("status") or "").strip()

    occupying_receipt_ids: List[int] = []
    for rid in receipt_id_set:
        status = status_by_receipt_id.get(rid, "")
        if not purchase_receipt_draft_occupies(status):
            continue
        occupying_receipt_ids.append(rid)

    if not occupying_receipt_ids:
        return {}

    occupied_by_po_item: dict[int, Decimal] = {}
    item_rows = await PurchaseReceiptItem.filter(
        tenant_id=tenant_id,
        receipt_id__in=occupying_receipt_ids,
        purchase_order_item_id__in=po_item_ids,
    ).values("purchase_order_item_id", "aux_quantity")
    for row in item_rows:
        po_item_id = int(row.get("purchase_order_item_id") or 0)
        if po_item_id <= 0:
            continue
        aux = row.get("aux_quantity")
        if aux is None:
            continue
        qty = Decimal(str(aux))
        if qty <= 0:
            continue
        occupied_by_po_item[po_item_id] = occupied_by_po_item.get(po_item_id, Decimal("0")) + qty
    return occupied_by_po_item

async def query_occupied_purchase_receipt_qty_by_notice_item_ids(
    tenant_id: int,
    notice_item_ids: List[int],
) -> dict[int, Decimal]:
    """收货通知行被未作废采购入库占用的数量（草稿与已入库都计入）。"""
    from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt
    from apps.kuaizhizao.models.purchase_receipt_item import PurchaseReceiptItem

    selected_ids = [int(v) for v in notice_item_ids if v is not None]
    if not selected_ids:
        return {}
    item_rows = await PurchaseReceiptItem.filter(
        tenant_id=tenant_id,
        receipt_notice_item_id__in=selected_ids,
    ).values("receipt_id", "receipt_notice_item_id", "receipt_quantity")
    receipt_ids = sorted({int(row["receipt_id"]) for row in item_rows if row.get("receipt_id")})
    if not receipt_ids:
        return {}
    status_rows = await PurchaseReceipt.filter(
        tenant_id=tenant_id,
        id__in=receipt_ids,
        deleted_at__isnull=True,
    ).values("id", "status")
    occupying_ids = {
        int(row["id"])
        for row in status_rows
        if purchase_receipt_not_void(str(row.get("status") or ""))
    }
    occupied: dict[int, Decimal] = {}
    for row in item_rows:
        notice_item_id = int(row.get("receipt_notice_item_id") or 0)
        receipt_id = int(row.get("receipt_id") or 0)
        if notice_item_id <= 0 or receipt_id not in occupying_ids:
            continue
        qty = Decimal(str(row.get("receipt_quantity") or 0))
        if qty <= 0:
            continue
        occupied[notice_item_id] = occupied.get(notice_item_id, Decimal("0")) + qty
    return occupied

async def query_occupied_purchase_receipt_aux_qty_by_notice_item_ids(
    tenant_id: int,
    notice_item_ids: List[int],
) -> dict[int, Decimal]:
    """收货通知行被未作废采购入库占用的副数量。"""
    from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt
    from apps.kuaizhizao.models.purchase_receipt_item import PurchaseReceiptItem

    selected_ids = [int(v) for v in notice_item_ids if v is not None]
    if not selected_ids:
        return {}
    item_rows = await PurchaseReceiptItem.filter(
        tenant_id=tenant_id,
        receipt_notice_item_id__in=selected_ids,
    ).values("receipt_id", "receipt_notice_item_id", "aux_quantity")
    receipt_ids = sorted({int(row["receipt_id"]) for row in item_rows if row.get("receipt_id")})
    if not receipt_ids:
        return {}
    status_rows = await PurchaseReceipt.filter(
        tenant_id=tenant_id,
        id__in=receipt_ids,
        deleted_at__isnull=True,
    ).values("id", "status")
    occupying_ids = {
        int(row["id"])
        for row in status_rows
        if purchase_receipt_not_void(str(row.get("status") or ""))
    }
    occupied: dict[int, Decimal] = {}
    for row in item_rows:
        notice_item_id = int(row.get("receipt_notice_item_id") or 0)
        receipt_id = int(row.get("receipt_id") or 0)
        if notice_item_id <= 0 or receipt_id not in occupying_ids:
            continue
        aux = row.get("aux_quantity")
        if aux is None:
            continue
        qty = Decimal(str(aux))
        if qty <= 0:
            continue
        occupied[notice_item_id] = occupied.get(notice_item_id, Decimal("0")) + qty
    return occupied

async def query_occupied_sales_delivery_qty_by_notice_item_ids(
    tenant_id: int,
    notice_item_ids: List[int],
) -> dict[int, Decimal]:
    """发货通知行被未作废销售出库占用的数量（待出库与已出库都计入）。"""
    from apps.kuaizhizao.models.sales_delivery import SalesDelivery
    from apps.kuaizhizao.models.sales_delivery_item import SalesDeliveryItem

    selected_ids = [int(v) for v in notice_item_ids if v is not None]
    if not selected_ids:
        return {}
    item_rows = await SalesDeliveryItem.filter(
        tenant_id=tenant_id,
        shipment_notice_item_id__in=selected_ids,
    ).values("delivery_id", "shipment_notice_item_id", "delivery_quantity")
    delivery_ids = sorted({int(row["delivery_id"]) for row in item_rows if row.get("delivery_id")})
    if not delivery_ids:
        return {}
    status_rows = await SalesDelivery.filter(
        tenant_id=tenant_id,
        id__in=delivery_ids,
        deleted_at__isnull=True,
    ).values("id", "status")
    occupying_ids = {
        int(row["id"])
        for row in status_rows
        if sales_delivery_not_void(str(row.get("status") or ""))
    }
    occupied: dict[int, Decimal] = {}
    for row in item_rows:
        notice_item_id = int(row.get("shipment_notice_item_id") or 0)
        delivery_id = int(row.get("delivery_id") or 0)
        if notice_item_id <= 0 or delivery_id not in occupying_ids:
            continue
        qty = Decimal(str(row.get("delivery_quantity") or 0))
        if qty <= 0:
            continue
        occupied[notice_item_id] = occupied.get(notice_item_id, Decimal("0")) + qty
    return occupied

async def query_occupied_sales_delivery_aux_qty_by_notice_item_ids(
    tenant_id: int,
    notice_item_ids: List[int],
) -> dict[int, Decimal]:
    """发货通知行被未作废销售出库占用的副数量。"""
    from apps.kuaizhizao.models.sales_delivery import SalesDelivery
    from apps.kuaizhizao.models.sales_delivery_item import SalesDeliveryItem

    selected_ids = [int(v) for v in notice_item_ids if v is not None]
    if not selected_ids:
        return {}
    item_rows = await SalesDeliveryItem.filter(
        tenant_id=tenant_id,
        shipment_notice_item_id__in=selected_ids,
    ).values("delivery_id", "shipment_notice_item_id", "aux_quantity")
    delivery_ids = sorted({int(row["delivery_id"]) for row in item_rows if row.get("delivery_id")})
    if not delivery_ids:
        return {}
    status_rows = await SalesDelivery.filter(
        tenant_id=tenant_id,
        id__in=delivery_ids,
        deleted_at__isnull=True,
    ).values("id", "status")
    occupying_ids = {
        int(row["id"])
        for row in status_rows
        if sales_delivery_not_void(str(row.get("status") or ""))
    }
    occupied: dict[int, Decimal] = {}
    for row in item_rows:
        notice_item_id = int(row.get("shipment_notice_item_id") or 0)
        delivery_id = int(row.get("delivery_id") or 0)
        if notice_item_id <= 0 or delivery_id not in occupying_ids:
            continue
        qty = Decimal(str(row.get("aux_quantity") or 0))
        if qty <= 0:
            continue
        occupied[notice_item_id] = occupied.get(notice_item_id, Decimal("0")) + qty
    return occupied

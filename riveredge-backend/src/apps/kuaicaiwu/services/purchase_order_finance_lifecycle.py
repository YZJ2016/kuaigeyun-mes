"""采购订单账款发票生命周期：开票/付款进度与追溯关联（真源：发票、应付、DocumentRelation）。"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from apps.common.app_orm import finance_orm_ready

_EXCLUDED_INVOICE_STATUSES = frozenset({"已作废", "已红冲"})
_RECEIPT_PAYABLE_SOURCE_TYPES = frozenset(
    {
        "采购入库",
        "purchase_receipt",
        "PurchaseReceipt",
    }
)


@dataclass(frozen=True)
class PurchaseOrderFinanceLifecycleSnapshot:
    has_purchase_invoice: bool
    invoice_amount_progress: float
    payment_progress: float
    effective_paid_total: Decimal = Decimal("0")
    obligation_total: Decimal = Decimal("0")
    payment_settlement: Optional[str] = None


_MONEY_EPSILON = Decimal("0.01")


def resolve_purchase_order_payment_settlement(
    paid: Decimal,
    obligation: Decimal,
) -> Optional[str]:
    """付款状态：未付款 unpaid / 部分付款 partial / 已付款 paid（相对订单结算总额）。"""
    paid = paid.quantize(_money_scale())
    obligation = obligation.quantize(_money_scale())
    if obligation <= _MONEY_EPSILON:
        if paid <= _MONEY_EPSILON:
            return None
        return "paid"
    if paid <= _MONEY_EPSILON:
        return "unpaid"
    if paid + _MONEY_EPSILON >= obligation:
        return "paid"
    return "partial"


def purchase_order_shows_payment_settlement(order: object) -> bool:
    """审核通过后才展示付款状态（与付款申请列表一致）。"""
    from apps.kuaizhizao.services.document_lifecycle_service import _is_approved

    return _is_approved(getattr(order, "review_status", None))


async def _sum_prepayment_unsettled_for_order(tenant_id: int, order_id: int) -> Decimal:
    """采购订单关联已确认预付付款单的待核销余额（未核销=已付现金尚未冲应付）。"""
    from apps.kuaicaiwu.models.payment import Payment
    from apps.kuaizhizao.models.document_relation import DocumentRelation

    payment_ids = await DocumentRelation.filter(
        tenant_id=tenant_id,
        source_type="purchase_order",
        source_id=int(order_id),
        target_type="payment",
    ).values_list("target_id", flat=True)
    ids = [int(x) for x in payment_ids if x]
    if not ids:
        return Decimal("0")
    rows = await Payment.filter(
        tenant_id=tenant_id,
        id__in=ids,
        settlement_type="prepayment",
        status="Confirmed",
        deleted_at__isnull=True,
    ).values_list("unsettled_amount", flat=True)
    total = sum((Decimal(str(x or 0)) for x in rows), Decimal("0"))
    return max(Decimal("0"), total.quantize(_money_scale()))


async def batch_sum_prepayment_unsettled_by_order_ids(
    tenant_id: int,
    order_ids: List[int],
) -> Dict[int, Decimal]:
    """批量：订单 → 预付付款单待核销合计。"""
    from apps.kuaicaiwu.models.payment import Payment
    from apps.kuaizhizao.models.document_relation import DocumentRelation

    if not order_ids:
        return {}
    result: Dict[int, Decimal] = {int(oid): Decimal("0") for oid in order_ids}
    rel_rows = await DocumentRelation.filter(
        tenant_id=tenant_id,
        source_type="purchase_order",
        source_id__in=[int(x) for x in order_ids],
        target_type="payment",
    ).values_list("source_id", "target_id")
    if not rel_rows:
        return result
    payment_ids = sorted({int(tid) for _, tid in rel_rows if tid})
    unsettled_by_payment: Dict[int, Decimal] = {}
    if payment_ids:
        pay_rows = await Payment.filter(
            tenant_id=tenant_id,
            id__in=payment_ids,
            settlement_type="prepayment",
            status="Confirmed",
            deleted_at__isnull=True,
        ).values_list("id", "unsettled_amount")
        for pid, unsettled in pay_rows:
            unsettled_by_payment[int(pid)] = Decimal(str(unsettled or 0))
    for source_id, target_id in rel_rows:
        oid = int(source_id or 0)
        pid = int(target_id or 0)
        if oid not in result or pid not in unsettled_by_payment:
            continue
        result[oid] += unsettled_by_payment[pid]
    scale = _money_scale()
    return {oid: max(Decimal("0"), amt.quantize(scale)) for oid, amt in result.items()}


async def batch_purchase_order_payment_settlement(
    tenant_id: int,
    orders: Sequence[object],
) -> Dict[int, Optional[str]]:
    """列表批量解析付款状态（含预付付款单，未入库也可展示）。"""
    if not finance_orm_ready():
        return {}
    from apps.kuaicaiwu.services.purchase_settlement import (
        purchase_order_settlement_gross,
    )

    eligible = [o for o in orders if purchase_order_shows_payment_settlement(o)]
    if not eligible:
        return {}
    order_ids = [int(o.id) for o in eligible]
    prepay_unsettled_map = await batch_sum_prepayment_unsettled_by_order_ids(
        tenant_id, order_ids
    )
    snapshots = await batch_compute_purchase_order_finance_lifecycle(
        tenant_id,
        [
            (int(o.id), purchase_order_settlement_gross(o), prepay_unsettled_map.get(int(o.id)))
            for o in eligible
        ],
    )
    # 审核通过与否在整批计算期间可能变化，以返回时的状态为准
    return {
        int(o.id): snapshots[int(o.id)].payment_settlement
        if purchase_order_shows_payment_settlement(o)
        else None
        for o in eligible
    }


def _money_scale() -> Decimal:
    return Decimal("0.01")


async def purchase_order_has_linked_purchase_receipt(tenant_id: int, order_id: int) -> bool:
    """采购订单是否已有入库（表头 purchase_order_id 或 PO→入库 单据关联）。"""
    from apps.kuaizhizao.models.document_relation import DocumentRelation
    from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt

    if await PurchaseReceipt.filter(
        tenant_id=tenant_id,
        purchase_order_id=int(order_id),
        deleted_at__isnull=True,
    ).exists():
        return True
    return await DocumentRelation.filter(
        tenant_id=tenant_id,
        source_type="purchase_order",
        source_id=int(order_id),
        target_type="purchase_receipt",
    ).exists()


async def _receipt_ids_for_purchase_order(tenant_id: int, order_id: int) -> Set[int]:
    from apps.kuaizhizao.models.document_relation import DocumentRelation
    from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt

    ids: Set[int] = set()
    rows = await PurchaseReceipt.filter(
        tenant_id=tenant_id,
        purchase_order_id=int(order_id),
        deleted_at__isnull=True,
    ).values_list("id", flat=True)
    ids.update(int(x) for x in rows)
    rel_rows = await DocumentRelation.filter(
        tenant_id=tenant_id,
        source_type="purchase_order",
        source_id=int(order_id),
        target_type="purchase_receipt",
    ).values_list("target_id", flat=True)
    ids.update(int(x) for x in rel_rows if x)
    return ids


async def _invoice_ids_for_purchase_order(tenant_id: int, order_id: int) -> Set[int]:
    from apps.kuaicaiwu.models.purchase_invoice import PurchaseInvoice
    from apps.kuaizhizao.models.document_relation import DocumentRelation

    ids: Set[int] = set()
    rows = await PurchaseInvoice.filter(
        tenant_id=tenant_id,
        purchase_order_id=int(order_id),
        deleted_at__isnull=True,
    ).exclude(status__in=list(_EXCLUDED_INVOICE_STATUSES)).values_list("id", flat=True)
    ids.update(int(x) for x in rows)

    rel_rows = await DocumentRelation.filter(
        tenant_id=tenant_id,
        source_type="purchase_order",
        source_id=int(order_id),
        target_type="purchase_invoice",
    ).values_list("target_id", flat=True)
    if rel_rows:
        valid = await PurchaseInvoice.filter(
            tenant_id=tenant_id,
            id__in=list(rel_rows),
            deleted_at__isnull=True,
        ).exclude(status__in=list(_EXCLUDED_INVOICE_STATUSES)).values_list("id", flat=True)
        ids.update(int(x) for x in valid)
    return ids


async def batch_compute_purchase_order_finance_lifecycle(
    tenant_id: int,
    items: Sequence[Tuple[int, Decimal, Optional[Decimal]]],
) -> Dict[int, PurchaseOrderFinanceLifecycleSnapshot]:
    """一批采购订单的生命周期快照：SQL 条数固定（最多 7 条），不随订单数增长。

    items 元素为 (order_id, 订单价税合计, 预付待核销)；预付待核销传 None 时按订单单独取，
    调用方通常已用 batch_sum_prepayment_unsettled_by_order_ids 整批取好。

    此前 batch_purchase_order_payment_settlement 名为批量、实则逐单调
    compute_purchase_order_finance_lifecycle，每张订单 5~7 条 SQL——采购订单列表 20 行曾发出 166 条。
    """
    scale = _money_scale()
    if not finance_orm_ready():
        return {
            int(order_id): PurchaseOrderFinanceLifecycleSnapshot(
                has_purchase_invoice=False,
                invoice_amount_progress=0.0,
                payment_progress=0.0,
                obligation_total=Decimal("0"),
            )
            for order_id, _, _ in items
        }
    from apps.kuaicaiwu.models.payable import Payable
    from apps.kuaicaiwu.models.purchase_invoice import PurchaseInvoice
    from apps.kuaicaiwu.services.purchase_invoice_amounts import (
        purchase_invoice_occupancy_amount,
    )
    from apps.kuaizhizao.models.document_relation import DocumentRelation
    from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt

    excluded = list(_EXCLUDED_INVOICE_STATUSES)
    gross_by_order: Dict[int, Decimal] = {}
    prepay_by_order: Dict[int, Decimal] = {}
    for order_id, order_gross, prepayment_unsettled in items:
        oid = int(order_id)
        gross_by_order[oid] = Decimal(str(order_gross)).quantize(scale)
        if prepayment_unsettled is None:
            prepayment_unsettled = await _sum_prepayment_unsettled_for_order(tenant_id, oid)
        prepay_by_order[oid] = Decimal(str(prepayment_unsettled or 0)).quantize(scale)
    order_ids = list(gross_by_order)
    if not order_ids:
        return {}

    # ---- 发票：表头直连 + 单据关联。候选 ID 一次取回有效行（未删除、未作废/红冲），
    # 关联目标是否有效以取回的行是否存在为准，与逐单版一致
    direct_pairs = await PurchaseInvoice.filter(
        tenant_id=tenant_id,
        purchase_order_id__in=order_ids,
        deleted_at__isnull=True,
    ).exclude(status__in=excluded).values_list("purchase_order_id", "id")
    linked_pairs = await DocumentRelation.filter(
        tenant_id=tenant_id,
        source_type="purchase_order",
        source_id__in=order_ids,
        target_type="purchase_invoice",
    ).values_list("source_id", "target_id")
    candidate_invoice_ids = {int(invoice_id) for _, invoice_id in direct_pairs}
    candidate_invoice_ids.update(int(target_id) for _, target_id in linked_pairs if target_id)
    invoice_by_id: Dict[int, Any] = {}
    if candidate_invoice_ids:
        invoice_by_id = {
            int(row.id): row
            for row in await PurchaseInvoice.filter(
                tenant_id=tenant_id,
                id__in=sorted(candidate_invoice_ids),
                deleted_at__isnull=True,
            ).exclude(status__in=excluded)
        }
    invoice_ids_by_order: Dict[int, Set[int]] = {oid: set() for oid in order_ids}
    for po_id, invoice_id in direct_pairs:
        if int(invoice_id) in invoice_by_id:
            invoice_ids_by_order.setdefault(int(po_id), set()).add(int(invoice_id))
    for source_id, target_id in linked_pairs:
        if int(target_id) in invoice_by_id:
            invoice_ids_by_order.setdefault(int(source_id), set()).add(int(target_id))

    # ---- 入库：只对订单金额 > 0 的订单取（与单订单版一致）
    positive_ids = [oid for oid in order_ids if gross_by_order[oid] > 0]
    receipt_ids_by_order: Dict[int, Set[int]] = {oid: set() for oid in positive_ids}
    if positive_ids:
        for po_id, receipt_id in await PurchaseReceipt.filter(
            tenant_id=tenant_id,
            purchase_order_id__in=positive_ids,
            deleted_at__isnull=True,
        ).values_list("purchase_order_id", "id"):
            receipt_ids_by_order.setdefault(int(po_id), set()).add(int(receipt_id))
        for source_id, target_id in await DocumentRelation.filter(
            tenant_id=tenant_id,
            source_type="purchase_order",
            source_id__in=positive_ids,
            target_type="purchase_receipt",
        ).values_list("source_id", "target_id"):
            if target_id:
                receipt_ids_by_order.setdefault(int(source_id), set()).add(int(target_id))

    payable_total: Dict[int, Decimal] = {oid: Decimal("0") for oid in order_ids}
    paid_total: Dict[int, Decimal] = {oid: Decimal("0") for oid in order_ids}
    all_receipt_ids = sorted({rid for ids in receipt_ids_by_order.values() for rid in ids})
    if all_receipt_ids:
        receipt_payables = await Payable.filter(
            tenant_id=tenant_id,
            source_id__in=all_receipt_ids,
            deleted_at__isnull=True,
        ).values_list("source_type", "source_id", "total_amount", "paid_amount")
        for source_type, source_id, total_amount, paid_amount in receipt_payables:
            if str(source_type or "").strip() not in _RECEIPT_PAYABLE_SOURCE_TYPES:
                continue
            for oid, receipt_ids in receipt_ids_by_order.items():
                if int(source_id) in receipt_ids:
                    payable_total[oid] += Decimal(str(total_amount or 0))
                    paid_total[oid] += Decimal(str(paid_amount or 0))
    # 入库应付为空时回看进项发票应付（仅对有发票的订单）
    invoice_fallback_orders = [
        oid
        for oid in positive_ids
        if payable_total[oid] <= 0 and invoice_ids_by_order.get(oid)
    ]
    if invoice_fallback_orders:
        fallback_invoice_ids = sorted(
            {iid for oid in invoice_fallback_orders for iid in invoice_ids_by_order[oid]}
        )
        invoice_payables = await Payable.filter(
            tenant_id=tenant_id,
            source_type__in=("PurchaseInvoice", "purchase_invoice"),
            source_id__in=fallback_invoice_ids,
            deleted_at__isnull=True,
        ).values_list("source_id", "total_amount", "paid_amount")
        for source_id, total_amount, paid_amount in invoice_payables:
            for oid in invoice_fallback_orders:
                if int(source_id) in invoice_ids_by_order[oid]:
                    payable_total[oid] += Decimal(str(total_amount or 0))
                    paid_total[oid] += Decimal(str(paid_amount or 0))

    snapshots: Dict[int, PurchaseOrderFinanceLifecycleSnapshot] = {}
    for oid in order_ids:
        order_gross = gross_by_order[oid]
        invoice_ids = invoice_ids_by_order.get(oid, set())
        invoiced_total = sum(
            (purchase_invoice_occupancy_amount(invoice_by_id[iid]) for iid in invoice_ids if iid in invoice_by_id),
            Decimal("0"),
        )
        prepayment_unsettled = prepay_by_order[oid]
        if order_gross <= 0:
            effective_paid = prepayment_unsettled
            snapshots[oid] = PurchaseOrderFinanceLifecycleSnapshot(
                has_purchase_invoice=False,
                invoice_amount_progress=0.0,
                payment_progress=0.0,
                effective_paid_total=effective_paid,
                obligation_total=order_gross,
                payment_settlement=resolve_purchase_order_payment_settlement(
                    effective_paid, order_gross
                ),
            )
            continue

        invoiced_total = invoiced_total.quantize(scale)
        invoice_amount_progress = float(
            min(Decimal("100"), (invoiced_total / order_gross) * Decimal("100"))
        )
        order_payable = payable_total[oid].quantize(scale)
        order_paid = paid_total[oid].quantize(scale)
        effective_paid = (order_paid + prepayment_unsettled).quantize(scale)
        payment_progress = float(
            min(Decimal("100"), (effective_paid / order_gross) * Decimal("100"))
        )
        snapshots[oid] = PurchaseOrderFinanceLifecycleSnapshot(
            has_purchase_invoice=invoiced_total > 0 or bool(invoice_ids),
            invoice_amount_progress=round(invoice_amount_progress, 1),
            payment_progress=round(payment_progress, 1),
            effective_paid_total=effective_paid,
            obligation_total=order_gross,
            payment_settlement=resolve_purchase_order_payment_settlement(
                effective_paid, order_gross
            ),
        )
    return snapshots


async def compute_purchase_order_finance_lifecycle(
    tenant_id: int,
    order_id: int,
    order_gross: Decimal,
    *,
    prepayment_unsettled: Optional[Decimal] = None,
) -> PurchaseOrderFinanceLifecycleSnapshot:
    """单张采购订单的生命周期快照；算法与批量版共用同一段实现。"""
    if not finance_orm_ready():
        return PurchaseOrderFinanceLifecycleSnapshot(
            has_purchase_invoice=False,
            invoice_amount_progress=0.0,
            payment_progress=0.0,
            obligation_total=Decimal("0"),
        )
    if prepayment_unsettled is None:
        prepayment_unsettled = await _sum_prepayment_unsettled_for_order(tenant_id, int(order_id))
    return (
        await batch_compute_purchase_order_finance_lifecycle(
            tenant_id, [(int(order_id), order_gross, prepayment_unsettled)]
        )
    )[int(order_id)]


async def _collect_receipt_invoice_evidence(
    tenant_id: int,
    receipt_ids: Sequence[int],
    *,
    candidate_invoice_ids: Optional[Sequence[int]] = None,
) -> Tuple[Set[int], Dict[Tuple[int, int], Decimal], Set[Tuple[int, int]]]:
    """按入库单收集既有发票证据；返回发票 ID、(发票, 入库) 精确归属金额与归属证据。"""
    from apps.kuaicaiwu.models.purchase_invoice_item import PurchaseInvoiceItem
    from apps.kuaicaiwu.services.invoice_source_allocation import parse_relation_allocated_amount
    from apps.kuaizhizao.models.document_relation import DocumentRelation

    ids = sorted({int(x) for x in receipt_ids if int(x or 0) > 0})
    invoice_ids: Set[int] = set()
    allocated: Dict[Tuple[int, int], Decimal] = {}
    evidence_pairs: Set[Tuple[int, int]] = set()
    if not ids:
        return invoice_ids, allocated, evidence_pairs

    detail_query = PurchaseInvoiceItem.filter(
        tenant_id=tenant_id,
        source_doc_type__in=["purchase_receipt", "PurchaseReceipt", "采购入库"],
        deleted_at__isnull=True,
    )
    if candidate_invoice_ids is None:
        detail_query = detail_query.filter(source_doc_id__in=ids)
    else:
        detail_query = detail_query.filter(
            purchase_invoice_id__in=[int(x) for x in candidate_invoice_ids]
        )
    detail_rows = await detail_query.all()
    detail_keys: Set[Tuple[int, int]] = set()
    for row in detail_rows:
        invoice_id = int(getattr(row, "purchase_invoice_id", 0) or 0)
        receipt_id = int(getattr(row, "source_doc_id", 0) or 0)
        if invoice_id <= 0 or receipt_id <= 0:
            continue
        invoice_ids.add(invoice_id)
        key = (invoice_id, receipt_id)
        evidence_pairs.add(key)
        detail_keys.add(key)
        gross = Decimal(str(getattr(row, "amount", 0) or 0)) + Decimal(
            str(getattr(row, "tax_amount", 0) or 0)
        )
        allocated[key] = allocated.get(key, Decimal("0")) + gross

    rel_query = DocumentRelation.filter(
        tenant_id=tenant_id,
        source_type="purchase_receipt",
        target_type="purchase_invoice",
    )
    if candidate_invoice_ids is None:
        rel_query = rel_query.filter(source_id__in=ids)
    else:
        rel_query = rel_query.filter(
            target_id__in=[int(x) for x in candidate_invoice_ids]
        )
    rel_rows = await rel_query.all()
    for rel in rel_rows:
        invoice_id = int(getattr(rel, "target_id", 0) or 0)
        receipt_id = int(getattr(rel, "source_id", 0) or 0)
        if invoice_id <= 0 or receipt_id <= 0:
            continue
        invoice_ids.add(invoice_id)
        key = (invoice_id, receipt_id)
        evidence_pairs.add(key)
        explicit = parse_relation_allocated_amount(getattr(rel, "notes", None))
        if explicit is not None and key not in detail_keys:
            allocated[key] = explicit
    return invoice_ids, allocated, evidence_pairs


async def _mark_receipt_payable_invoice_received(
    tenant_id: int,
    *,
    payable: Any,
    invoice: Any,
    created_by: int,
) -> None:
    """发票关联成立后回写应付收票标记；已完整时重复调用不再写审计时间。"""
    from apps.common.audit_actor import operator_name_from_user
    from apps.kuaicaiwu.models.payable import Payable
    from infra.models.user import User

    invoice_number = str(getattr(invoice, "invoice_number", "") or "").strip()
    need_invoice_number = not str(getattr(payable, "invoice_number", "") or "").strip() and bool(invoice_number)
    if bool(getattr(payable, "invoice_received", False)) and not need_invoice_number:
        return

    actor_id = int(created_by or 0) if int(created_by or 0) > 0 else 1
    user = await User.get_or_none(id=actor_id, tenant_id=tenant_id)
    update: Dict[str, Any] = {
        "invoice_received": True,
        "updated_by": actor_id,
        "updated_by_name": operator_name_from_user(user) or "系统",
    }
    if need_invoice_number:
        update["invoice_number"] = invoice_number
    await Payable.filter(tenant_id=tenant_id, id=int(payable.id)).update(**update)
    payable.invoice_received = True
    payable.updated_by = actor_id
    payable.updated_by_name = update["updated_by_name"]
    if need_invoice_number:
        payable.invoice_number = invoice_number


async def _link_invoice_to_receipt_payable(
    tenant_id: int,
    *,
    invoice: Any,
    payable: Any,
    created_by: int,
    allocated_amount: Optional[Decimal] = None,
    relation_desc: str,
) -> bool:
    """建立发票→入库应付关联；任一方向已有关联时不重复建行。"""
    from apps.kuaicaiwu.services.finance_integration_hooks import link_finance_document_relation
    from apps.kuaicaiwu.services.invoice_source_allocation import encode_relation_allocated_amount
    from apps.kuaizhizao.models.document_relation import DocumentRelation

    invoice_id = int(invoice.id)
    payable_id = int(payable.id)
    exists = await DocumentRelation.get_or_none(
        tenant_id=tenant_id,
        source_type="purchase_invoice",
        source_id=invoice_id,
        target_type="payable",
        target_id=payable_id,
    )
    if not exists:
        exists = await DocumentRelation.get_or_none(
            tenant_id=tenant_id,
            source_type="payable",
            source_id=payable_id,
            target_type="purchase_invoice",
            target_id=invoice_id,
        )
    created = False
    if not exists:
        await link_finance_document_relation(
            tenant_id=tenant_id,
            source_type="purchase_invoice",
            source_id=invoice_id,
            source_code=str(getattr(invoice, "invoice_code", "") or invoice_id),
            target_type="payable",
            target_id=payable_id,
            target_code=str(getattr(payable, "payable_code", "") or payable_id),
            relation_desc=relation_desc,
            created_by=created_by,
            notes=(
                encode_relation_allocated_amount(allocated_amount)
                if allocated_amount is not None
                else None
            ),
        )
        created = True
    await _mark_receipt_payable_invoice_received(
        tenant_id,
        payable=payable,
        invoice=invoice,
        created_by=created_by,
    )
    return created


async def link_existing_purchase_invoices_to_receipt_payable(
    tenant_id: int,
    *,
    payable: Any,
    receipt_ids: Sequence[int],
    created_by: int,
) -> int:
    """入库应付创建/补立后，回填已存在采购发票关联。

    只补 DocumentRelation 与应付收票标记，不重写入库行收票占用；发票先开后立应付时，
    明细/汇总占用已在发票创建路径落账，重复写会造成二次占用。
    """
    from apps.kuaicaiwu.models.purchase_invoice import PurchaseInvoice
    from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt

    normalized_receipt_ids = sorted({int(x) for x in receipt_ids if int(x or 0) > 0})
    if not normalized_receipt_ids:
        return 0

    invoice_ids, allocated_by_pair, evidence_pairs = await _collect_receipt_invoice_evidence(
        tenant_id, normalized_receipt_ids
    )
    receipts = await PurchaseReceipt.filter(
        tenant_id=tenant_id,
        id__in=normalized_receipt_ids,
        deleted_at__isnull=True,
    ).all()
    order_ids = sorted(
        {
            int(getattr(row, "purchase_order_id", 0) or 0)
            for row in receipts
            if int(getattr(row, "purchase_order_id", 0) or 0) > 0
        }
    )
    for order_id in order_ids:
        invoice_ids.update(await _invoice_ids_for_purchase_order(tenant_id, order_id))
    if not invoice_ids:
        return 0

    # 订单候选发票可能只属于同订单的另一张入库。第二轮按候选发票全量取入库证据，
    # 避免把明确归属入库 A 的发票按比例误挂到入库 B 的应付。
    (
        evidence_invoice_ids,
        allocated_by_pair,
        evidence_pairs,
    ) = await _collect_receipt_invoice_evidence(
        tenant_id,
        normalized_receipt_ids,
        candidate_invoice_ids=sorted(invoice_ids),
    )
    invoice_ids.update(evidence_invoice_ids)

    invoices = await PurchaseInvoice.filter(
        tenant_id=tenant_id,
        id__in=sorted(invoice_ids),
        deleted_at__isnull=True,
    ).exclude(status__in=list(_EXCLUDED_INVOICE_STATUSES)).all()
    linked_invoice_count = 0
    for invoice in sorted(invoices, key=lambda row: int(row.id)):
        invoice_id = int(invoice.id)
        evidenced_receipt_ids = {
            rid for (iid, rid) in evidence_pairs if iid == invoice_id
        }
        if evidenced_receipt_ids and not (
            evidenced_receipt_ids & set(normalized_receipt_ids)
        ):
            continue
        exact_amounts = [
            amount
            for (iid, rid), amount in allocated_by_pair.items()
            if iid == invoice_id and rid in normalized_receipt_ids
        ]
        allocated_amount = (
            sum(exact_amounts, Decimal("0")).quantize(_money_scale())
            if exact_amounts
            else None
        )
        await _link_invoice_to_receipt_payable(
            tenant_id,
            invoice=invoice,
            payable=payable,
            created_by=created_by,
            allocated_amount=allocated_amount,
            relation_desc="入库应付补关联既有采购发票",
        )
        linked_invoice_count += 1
    return linked_invoice_count


async def link_purchase_invoice_to_order_receipt_payables(
    tenant_id: int,
    *,
    purchase_order_id: int,
    invoice_id: int,
    invoice_code: str,
    created_by: int,
) -> None:
    """从采购订单开进项发票后，关联同订单入库应付，全链路 PI→PY→PK 可串联。"""
    from apps.kuaicaiwu.models.payable import Payable
    from apps.kuaicaiwu.models.purchase_invoice import PurchaseInvoice

    receipt_ids = await _receipt_ids_for_purchase_order(tenant_id, int(purchase_order_id))
    if not receipt_ids:
        return

    invoice = await PurchaseInvoice.get_or_none(
        tenant_id=tenant_id,
        id=int(invoice_id),
        deleted_at__isnull=True,
    )
    if not invoice or str(getattr(invoice, "status", "") or "").strip() in _EXCLUDED_INVOICE_STATUSES:
        return
    if not str(getattr(invoice, "invoice_code", "") or "").strip():
        invoice.invoice_code = invoice_code

    payables = await Payable.filter(
        tenant_id=tenant_id,
        source_id__in=list(receipt_ids),
        deleted_at__isnull=True,
    ).all()
    _, allocated_by_pair, evidence_pairs = await _collect_receipt_invoice_evidence(
        tenant_id,
        sorted(receipt_ids),
        candidate_invoice_ids=[int(invoice_id)],
    )
    evidenced_receipt_ids = {
        rid for (iid, rid) in evidence_pairs if iid == int(invoice_id)
    }
    for payable in payables:
        if str(getattr(payable, "source_type", "") or "").strip() not in _RECEIPT_PAYABLE_SOURCE_TYPES:
            continue
        receipt_id = int(getattr(payable, "source_id", 0) or 0)
        if evidenced_receipt_ids and receipt_id not in evidenced_receipt_ids:
            continue
        await _link_invoice_to_receipt_payable(
            tenant_id,
            invoice=invoice,
            payable=payable,
            created_by=created_by,
            allocated_amount=allocated_by_pair.get((int(invoice_id), receipt_id)),
            relation_desc="采购订单进项发票关联入库应付",
        )


async def backfill_purchase_invoice_payable_links_for_order(
    tenant_id: int,
    order_id: int,
    *,
    created_by: int = 0,
) -> int:
    """补写已有进项发票→入库应付关联（幂等，供迁移或运维调用）。"""
    from apps.kuaicaiwu.models.purchase_invoice import PurchaseInvoice

    invoice_ids = await _invoice_ids_for_purchase_order(tenant_id, int(order_id))
    if not invoice_ids:
        return 0
    rows = await PurchaseInvoice.filter(
        tenant_id=tenant_id,
        id__in=list(invoice_ids),
        deleted_at__isnull=True,
    ).values_list("id", "invoice_code")
    linked = 0
    for iid, code in rows:
        await link_purchase_invoice_to_order_receipt_payables(
            tenant_id,
            purchase_order_id=int(order_id),
            invoice_id=int(iid),
            invoice_code=str(code or iid),
            created_by=created_by,
        )
        linked += 1
    return linked

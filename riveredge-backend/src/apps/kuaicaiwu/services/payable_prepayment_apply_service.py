"""
采购订单预付付款单自动核销至应付（对标销售出库后预收冲应收）。
"""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Dict, List, Optional, Sequence, Tuple

from apps.kuaicaiwu.constants.finance_source_types import (
    PAYABLE_SOURCE_ORDER_MILESTONE,
    PAYABLE_SOURCE_PARTNER_STATEMENT,
    PAYABLE_SOURCE_PURCHASE_INVOICE,
    PAYABLE_SOURCE_PURCHASE_RECEIPT,
    is_payable_red_total_source,
)

_PURCHASE_ORDER_PAYABLE_SOURCE_TYPES = frozenset(
    {"purchase_order", "采购订单", "PurchaseOrder"}
)
_PURCHASE_RECEIPT_PAYABLE_SOURCE_TYPES = frozenset(
    {
        "purchase_receipt",
        "PurchaseReceipt",
        PAYABLE_SOURCE_PURCHASE_RECEIPT,
    }
)
from apps.kuaicaiwu.models.payable import Payable
from apps.kuaicaiwu.models.payment import Payment
from apps.kuaizhizao.models.document_relation import DocumentRelation
from infra.domain.tenant_context import get_current_tenant_id, set_current_tenant_id
from infra.exceptions.exceptions import BusinessLogicError

logger = logging.getLogger(__name__)

_MONEY = Decimal("0.01")


def _money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(_MONEY)


class PayablePrepaymentApplyService:
    @staticmethod
    def _push_tenant_context(tenant_id: int) -> Optional[int]:
        """核销链路依赖组织上下文；返回进入前的 tenant_id（可能为 None），供 finally 还原。"""
        prev = get_current_tenant_id()
        set_current_tenant_id(int(tenant_id))
        return prev

    @staticmethod
    def _restore_tenant_context(prev: Optional[int]) -> None:
        set_current_tenant_id(prev)

    async def _payment_ids_for_purchase_order(
        self, tenant_id: int, purchase_order_id: int
    ) -> List[int]:
        relations = await DocumentRelation.filter(
            tenant_id=tenant_id,
            source_type="purchase_order",
            source_id=int(purchase_order_id),
            target_type="payment",
        ).all()
        return [int(r.target_id) for r in relations if r.target_id]

    async def sum_unused_prepayment_for_purchase_order(
        self,
        tenant_id: int,
        purchase_order_id: Optional[int],
    ) -> Decimal:
        """采购订单关联「已确认」预付付款单的未核销余额。"""
        if not purchase_order_id:
            return Decimal("0")
        payment_ids = await self._payment_ids_for_purchase_order(
            tenant_id, int(purchase_order_id)
        )
        if not payment_ids:
            return Decimal("0")
        payments = await Payment.filter(
            tenant_id=tenant_id,
            id__in=payment_ids,
            settlement_type="prepayment",
            status="Confirmed",
            deleted_at__isnull=True,
        ).all()
        total = Decimal("0")
        for row in payments:
            total += _money(row.unsettled_amount)
        return max(Decimal("0"), total)

    async def apply_prepayment_to_payable(
        self,
        tenant_id: int,
        *,
        payable_id: int,
        purchase_order_id: Optional[int],
        amount: Decimal,
        operator_id: int,
    ) -> Decimal:
        """按 FIFO 将采购订单已确认预付付款单核销到应付单，返回实际核销金额。"""
        apply_total = _money(amount)
        if apply_total <= 0 or not purchase_order_id:
            return Decimal("0.00")

        from apps.kuaicaiwu.services.prepayment_service import PrepaymentService

        payment_ids = await self._payment_ids_for_purchase_order(
            tenant_id, int(purchase_order_id)
        )
        if not payment_ids:
            logger.warning(
                "apply_prepayment_to_payable no po→payment relation tenant_id=%s po_id=%s payable_id=%s",
                tenant_id,
                purchase_order_id,
                payable_id,
            )
            return Decimal("0.00")

        payments = await Payment.filter(
            tenant_id=tenant_id,
            id__in=payment_ids,
            settlement_type="prepayment",
            status="Confirmed",
            unsettled_amount__gt=0,
            deleted_at__isnull=True,
        ).order_by("id").select_for_update()
        if not payments:
            logger.warning(
                "apply_prepayment_to_payable no confirmed unsettled prepayment "
                "tenant_id=%s po_id=%s payable_id=%s payment_ids=%s",
                tenant_id,
                purchase_order_id,
                payable_id,
                payment_ids,
            )
            return Decimal("0.00")

        remaining = apply_total
        applied = Decimal("0.00")
        prep_svc = PrepaymentService()
        prev_tenant = self._push_tenant_context(tenant_id)
        try:
            for payment in payments:
                if remaining <= 0:
                    break
                payable = await Payable.get_or_none(
                    tenant_id=tenant_id, id=int(payable_id), deleted_at__isnull=True
                )
                if not payable:
                    break
                pay_remaining = _money(payable.remaining_amount)
                if pay_remaining <= 0:
                    break
                # 每笔前重读付款余额，避免同批 FIFO 使用过期 unsettled
                fresh_payment = await Payment.get_or_none(
                    tenant_id=tenant_id, id=int(payment.id), deleted_at__isnull=True
                )
                if not fresh_payment:
                    continue
                unsettled = _money(fresh_payment.unsettled_amount)
                if unsettled <= 0:
                    continue
                chunk = min(remaining, unsettled, pay_remaining)
                if chunk <= 0:
                    continue
                await prep_svc.apply_payment_to_payable(
                    tenant_id,
                    payment_id=int(payment.id),
                    payable_id=int(payable_id),
                    amount=chunk,
                    operator_id=operator_id,
                )
                applied += chunk
                remaining -= chunk
        finally:
            self._restore_tenant_context(prev_tenant)
        return applied.quantize(_MONEY)

    async def apply_selected_prepayments_to_payable(
        self,
        tenant_id: int,
        *,
        payable_id: int,
        amount: Decimal,
        operator_id: int,
        allocations: Sequence[Tuple[int, Decimal]],
        offset_payment_id: Optional[int] = None,
    ) -> Decimal:
        """按指定预付款单及上限金额核销到应付单，返回实际核销金额。"""
        apply_total = _money(amount)
        if apply_total <= 0:
            return Decimal("0.00")

        from apps.kuaicaiwu.services.prepayment_service import PrepaymentService

        remaining = apply_total
        applied = Decimal("0.00")
        prep_svc = PrepaymentService()
        prev_tenant = self._push_tenant_context(tenant_id)
        try:
            for payment_id, max_chunk in allocations:
                if remaining <= 0:
                    break
                cap = _money(max_chunk)
                if cap <= 0:
                    continue
                payable = await Payable.get_or_none(
                    tenant_id=tenant_id, id=int(payable_id), deleted_at__isnull=True
                )
                if not payable:
                    break
                pay_remaining = _money(payable.remaining_amount)
                if pay_remaining <= 0:
                    break
                fresh_payment = await Payment.get_or_none(
                    tenant_id=tenant_id, id=int(payment_id), deleted_at__isnull=True
                )
                if not fresh_payment:
                    continue
                unsettled = _money(fresh_payment.unsettled_amount)
                if unsettled <= 0:
                    continue
                chunk = min(remaining, cap, unsettled, pay_remaining)
                if chunk <= 0:
                    continue
                await prep_svc.apply_payment_to_payable(
                    tenant_id,
                    payment_id=int(payment_id),
                    payable_id=int(payable_id),
                    amount=chunk,
                    operator_id=operator_id,
                    offset_payment_id=offset_payment_id,
                )
                applied += chunk
                remaining -= chunk
        finally:
            self._restore_tenant_context(prev_tenant)
        return applied.quantize(_MONEY)

    async def resolve_purchase_order_id_for_payable(
        self,
        tenant_id: int,
        payable_id: int,
    ) -> Optional[int]:
        """解析应付单关联的采购订单。有订单时预付抵扣须用同订单预付；没有订单时不限制预付池。"""
        payable = await Payable.get_or_none(
            tenant_id=tenant_id, id=int(payable_id), deleted_at__isnull=True
        )
        if not payable:
            return None
        source_type = str(getattr(payable, "source_type", "") or "").strip()
        source_id = getattr(payable, "source_id", None)
        if source_type == PAYABLE_SOURCE_PARTNER_STATEMENT:
            return None
        if source_type in _PURCHASE_ORDER_PAYABLE_SOURCE_TYPES and source_id:
            return int(source_id)
        if source_type in _PURCHASE_RECEIPT_PAYABLE_SOURCE_TYPES and source_id:
            from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt

            receipt = await PurchaseReceipt.get_or_none(
                tenant_id=tenant_id, id=int(source_id), deleted_at__isnull=True
            )
            if receipt and receipt.purchase_order_id:
                return int(receipt.purchase_order_id)
        if source_type == PAYABLE_SOURCE_ORDER_MILESTONE and source_id:
            from apps.kuaizhizao.models.purchase_order_milestone import (
                PurchaseOrderMilestone,
            )

            milestone = await PurchaseOrderMilestone.get_or_none(
                tenant_id=tenant_id, id=int(source_id), deleted_at__isnull=True
            )
            if milestone and milestone.purchase_order_id:
                return int(milestone.purchase_order_id)
        if source_type in (
            PAYABLE_SOURCE_PURCHASE_INVOICE,
            "purchase_invoice",
            "PurchaseInvoice",
        ) and source_id:
            po_map = await self._resolve_purchase_order_ids_for_invoices(
                tenant_id, [int(source_id)]
            )
            return po_map.get(int(source_id))
        rel = await DocumentRelation.filter(
            tenant_id=tenant_id,
            source_type="purchase_order",
            target_type="payable",
            target_id=int(payable_id),
        ).first()
        if rel and rel.source_id:
            return int(rel.source_id)
        if source_type in _PURCHASE_RECEIPT_PAYABLE_SOURCE_TYPES and source_id:
            po_from_receipt_rel = await DocumentRelation.filter(
                tenant_id=tenant_id,
                source_type="purchase_order",
                target_type="purchase_receipt",
                target_id=int(source_id),
            ).first()
            if po_from_receipt_rel and po_from_receipt_rel.source_id:
                return int(po_from_receipt_rel.source_id)
        return None

    async def _resolve_purchase_order_ids_for_invoices(
        self,
        tenant_id: int,
        invoice_ids: Sequence[int],
    ) -> Dict[int, Optional[int]]:
        """解析采购发票所属采购订单（含头表 purchase_order_id 为空的明细发票：经明细入库行归集唯一采购订单）。"""
        ids = sorted({int(iid) for iid in invoice_ids if int(iid or 0) > 0})
        if not ids:
            return {}
        from apps.kuaicaiwu.models.purchase_invoice import PurchaseInvoice
        from apps.kuaicaiwu.models.purchase_invoice_item import PurchaseInvoiceItem
        from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt
        from apps.kuaizhizao.models.purchase_receipt_item import PurchaseReceiptItem

        invoices = await PurchaseInvoice.filter(
            tenant_id=tenant_id,
            id__in=ids,
            deleted_at__isnull=True,
        ).all()
        po_by_invoice: Dict[int, Optional[int]] = {}
        missing_head_po_ids: List[int] = []
        for row in invoices:
            iid = int(row.id)
            head_po = getattr(row, "purchase_order_id", None)
            if head_po:
                po_by_invoice[iid] = int(head_po)
            else:
                po_by_invoice[iid] = None
                missing_head_po_ids.append(iid)

        if missing_head_po_ids:
            items = await PurchaseInvoiceItem.filter(
                tenant_id=tenant_id,
                purchase_invoice_id__in=missing_head_po_ids,
                source_doc_type="purchase_receipt",
                deleted_at__isnull=True,
            ).all()
            receipt_ids: set[int] = set()
            line_ids: set[int] = set()
            for it in items:
                if getattr(it, "source_doc_id", None):
                    receipt_ids.add(int(it.source_doc_id))
                elif getattr(it, "source_line_id", None):
                    line_ids.add(int(it.source_line_id))
            receipt_by_line: Dict[int, int] = {}
            if line_ids:
                pri_rows = await PurchaseReceiptItem.filter(
                    tenant_id=tenant_id,
                    id__in=sorted(line_ids),
                    deleted_at__isnull=True,
                ).all()
                for pri in pri_rows:
                    if getattr(pri, "receipt_id", None):
                        receipt_by_line[int(pri.id)] = int(pri.receipt_id)
                        receipt_ids.add(int(pri.receipt_id))
            po_by_receipt: Dict[int, int] = {}
            if receipt_ids:
                receipts = await PurchaseReceipt.filter(
                    tenant_id=tenant_id,
                    id__in=sorted(receipt_ids),
                    deleted_at__isnull=True,
                ).all()
                for rec in receipts:
                    if getattr(rec, "purchase_order_id", None):
                        po_by_receipt[int(rec.id)] = int(rec.purchase_order_id)
            po_sets_by_invoice: Dict[int, set[int]] = {}
            for it in items:
                iid = int(it.purchase_invoice_id)
                rid = int(it.source_doc_id or 0) or receipt_by_line.get(int(it.source_line_id or 0), 0)
                po_id = po_by_receipt.get(rid)
                if po_id:
                    po_sets_by_invoice.setdefault(iid, set()).add(po_id)
            for iid, po_set in po_sets_by_invoice.items():
                if len(po_set) == 1:
                    po_by_invoice[iid] = next(iter(po_set))

        return po_by_invoice

    @staticmethod
    def single_purchase_order_id(po_ids: set[int]) -> Optional[int]:
        """应付展示只接受唯一采购订单；没有或多张都不取其中一张。"""
        if len(po_ids) == 1:
            return next(iter(po_ids))
        return None

    async def resolve_purchase_order_ids_for_payables(
        self,
        tenant_id: int,
        payable_ids: Sequence[int],
    ) -> Dict[int, Optional[int]]:
        """批量解析应付所属采购订单，供取单列表/预览避免逐行 N+1。"""
        ids = sorted({int(pid) for pid in payable_ids if int(pid or 0) > 0})
        result: Dict[int, Optional[int]] = {pid: None for pid in ids}
        if not ids:
            return result

        payables = await Payable.filter(
            tenant_id=tenant_id,
            id__in=ids,
            deleted_at__isnull=True,
        ).all()
        receipt_refs: Dict[int, int] = {}
        milestone_refs: Dict[int, int] = {}
        invoice_refs: Dict[int, int] = {}
        invoice_resolution_final: set[int] = set()
        relation_fallback: set[int] = set()

        for payable in payables:
            pid = int(payable.id)
            source_type = str(getattr(payable, "source_type", "") or "").strip()
            source_id = int(getattr(payable, "source_id", 0) or 0)
            if source_type == PAYABLE_SOURCE_PARTNER_STATEMENT:
                continue
            if source_type in _PURCHASE_ORDER_PAYABLE_SOURCE_TYPES and source_id:
                result[pid] = source_id
                continue
            if source_type in _PURCHASE_RECEIPT_PAYABLE_SOURCE_TYPES and source_id:
                receipt_refs[pid] = source_id
                relation_fallback.add(pid)
                continue
            if source_type == PAYABLE_SOURCE_ORDER_MILESTONE and source_id:
                milestone_refs[pid] = source_id
                relation_fallback.add(pid)
                continue
            if source_type in (
                PAYABLE_SOURCE_PURCHASE_INVOICE,
                "purchase_invoice",
                "PurchaseInvoice",
            ) and source_id:
                invoice_refs[pid] = source_id
                # 单张应付解析在发票分支直接收口，不回退单据关联；批量保持同一语义。
                invoice_resolution_final.add(pid)
                continue
            relation_fallback.add(pid)

        if receipt_refs:
            from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt

            receipt_ids = sorted(set(receipt_refs.values()))
            receipts = await PurchaseReceipt.filter(
                tenant_id=tenant_id,
                id__in=receipt_ids,
                deleted_at__isnull=True,
            ).all()
            po_by_receipt = {
                int(row.id): int(row.purchase_order_id)
                for row in receipts
                if getattr(row, "purchase_order_id", None)
            }
            for pid, receipt_id in receipt_refs.items():
                po_id = po_by_receipt.get(int(receipt_id))
                if po_id:
                    result[pid] = int(po_id)
                    relation_fallback.discard(pid)

        if milestone_refs:
            from apps.kuaizhizao.models.purchase_order_milestone import (
                PurchaseOrderMilestone,
            )

            milestone_ids = sorted(set(milestone_refs.values()))
            milestones = await PurchaseOrderMilestone.filter(
                tenant_id=tenant_id,
                id__in=milestone_ids,
                deleted_at__isnull=True,
            ).all()
            po_by_milestone = {
                int(row.id): int(row.purchase_order_id)
                for row in milestones
                if getattr(row, "purchase_order_id", None)
            }
            for pid, milestone_id in milestone_refs.items():
                po_id = po_by_milestone.get(int(milestone_id))
                if po_id:
                    result[pid] = int(po_id)
                    relation_fallback.discard(pid)

        if invoice_refs:
            invoice_ids = sorted(set(invoice_refs.values()))
            po_by_invoice = await self._resolve_purchase_order_ids_for_invoices(
                tenant_id, invoice_ids
            )
            for pid, invoice_id in invoice_refs.items():
                po_id = po_by_invoice.get(int(invoice_id))
                if po_id:
                    result[pid] = int(po_id)

        relation_fallback.difference_update(invoice_resolution_final)
        fallback_ids = sorted(pid for pid in relation_fallback if result.get(pid) is None)
        if fallback_ids:
            relations = await DocumentRelation.filter(
                tenant_id=tenant_id,
                source_type="purchase_order",
                target_type="payable",
                target_id__in=fallback_ids,
            ).order_by("id").all()
            po_ids_by_payable: Dict[int, set[int]] = {}
            for rel in relations:
                pid = int(rel.target_id or 0)
                if pid in result and result.get(pid) is None and rel.source_id:
                    po_ids_by_payable.setdefault(pid, set()).add(int(rel.source_id))
            for pid, po_ids in po_ids_by_payable.items():
                result[pid] = self.single_purchase_order_id(po_ids)

        receipt_fallback = sorted(
            pid for pid in receipt_refs if result.get(pid) is None and pid not in invoice_resolution_final
        )
        if receipt_fallback:
            receipt_ids = sorted({receipt_refs[pid] for pid in receipt_fallback})
            relations = await DocumentRelation.filter(
                tenant_id=tenant_id,
                source_type="purchase_order",
                target_type="purchase_receipt",
                target_id__in=receipt_ids,
            ).order_by("id").all()
            po_ids_by_receipt: Dict[int, set[int]] = {}
            for rel in relations:
                receipt_id = int(rel.target_id or 0)
                if receipt_id and rel.source_id:
                    po_ids_by_receipt.setdefault(receipt_id, set()).add(int(rel.source_id))
            for pid in receipt_fallback:
                po_ids = po_ids_by_receipt.get(int(receipt_refs[pid]), set())
                result[pid] = self.single_purchase_order_id(po_ids)

        return result

    async def list_open_payable_ids_for_purchase_order(
        self,
        tenant_id: int,
        purchase_order_id: int,
    ) -> List[int]:
        """同 PO 下仍有待付余额的应付单（入库立账 + 里程碑），FIFO 按 id。"""
        payable_ids: set[int] = set()

        from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt

        receipt_ids = await PurchaseReceipt.filter(
            tenant_id=tenant_id,
            purchase_order_id=int(purchase_order_id),
            deleted_at__isnull=True,
        ).values_list("id", flat=True)
        if receipt_ids:
            rows = await Payable.filter(
                tenant_id=tenant_id,
                source_id__in=list(receipt_ids),
                remaining_amount__gt=0,
                deleted_at__isnull=True,
            ).order_by("id").all()
            for row in rows:
                if is_payable_red_total_source(getattr(row, "source_type", None)):
                    continue
                payable_ids.add(int(row.id))

        try:
            from apps.kuaizhizao.models.purchase_order_milestone import PurchaseOrderMilestone

            milestones = await PurchaseOrderMilestone.filter(
                tenant_id=tenant_id,
                purchase_order_id=int(purchase_order_id),
                payable_id__isnull=False,
            ).all()
            ms_payable_ids = [int(m.payable_id) for m in milestones if m.payable_id]
            if ms_payable_ids:
                rows = await Payable.filter(
                    tenant_id=tenant_id,
                    id__in=ms_payable_ids,
                    remaining_amount__gt=0,
                    deleted_at__isnull=True,
                ).all()
                for row in rows:
                    if is_payable_red_total_source(getattr(row, "source_type", None)):
                        continue
                    payable_ids.add(int(row.id))
        except Exception:
            logger.debug("list open payables: milestone model unavailable", exc_info=True)

        # 发票立账应付：应付链是 应付 → 采购发票 → 采购订单（含明细发票经入库单关联该订单）；
        # 优惠/价差红字应付不参与预付抵扣。
        from apps.kuaicaiwu.models.purchase_invoice import PurchaseInvoice
        from apps.kuaicaiwu.models.purchase_invoice_item import PurchaseInvoiceItem

        invoices = await PurchaseInvoice.filter(
            tenant_id=tenant_id,
            purchase_order_id=int(purchase_order_id),
            deleted_at__isnull=True,
        ).all()
        invoice_id_set = {int(inv.id) for inv in invoices if getattr(inv, "id", None)}
        linked_payable_id_set = {
            int(inv.payable_id) for inv in invoices if getattr(inv, "payable_id", None)
        }
        if receipt_ids:
            detail_inv_ids = sorted(
                {
                    int(row.purchase_invoice_id)
                    for row in await PurchaseInvoiceItem.filter(
                        tenant_id=tenant_id,
                        source_doc_type="purchase_receipt",
                        source_doc_id__in=receipt_ids,
                        deleted_at__isnull=True,
                    ).all()
                    if getattr(row, "purchase_invoice_id", None)
                }
            )
            if detail_inv_ids:
                po_by_detail_inv = await self._resolve_purchase_order_ids_for_invoices(
                    tenant_id, detail_inv_ids
                )
                matched_detail_ids = [
                    iid
                    for iid, resolved_po in po_by_detail_inv.items()
                    if resolved_po == int(purchase_order_id)
                ]
                if matched_detail_ids:
                    invoice_id_set.update(matched_detail_ids)
                    for inv in await PurchaseInvoice.filter(
                        tenant_id=tenant_id,
                        id__in=matched_detail_ids,
                        deleted_at__isnull=True,
                    ).all():
                        if getattr(inv, "payable_id", None):
                            linked_payable_id_set.add(int(inv.payable_id))
        invoice_ids = sorted(invoice_id_set)
        linked_payable_ids = sorted(linked_payable_id_set)
        invoice_rows: List[Payable] = []
        if invoice_ids:
            invoice_rows.extend(
                await Payable.filter(
                    tenant_id=tenant_id,
                    source_type__in=(
                        PAYABLE_SOURCE_PURCHASE_INVOICE,
                        "purchase_invoice",
                        "PurchaseInvoice",
                    ),
                    source_id__in=invoice_ids,
                    remaining_amount__gt=0,
                    deleted_at__isnull=True,
                ).all()
            )
        if linked_payable_ids:
            invoice_rows.extend(
                await Payable.filter(
                    tenant_id=tenant_id,
                    id__in=linked_payable_ids,
                    remaining_amount__gt=0,
                    deleted_at__isnull=True,
                ).all()
            )
        for row in invoice_rows:
            if is_payable_red_total_source(getattr(row, "source_type", None)):
                continue
            payable_ids.add(int(row.id))

        rel_payables = await DocumentRelation.filter(
            tenant_id=tenant_id,
            source_type="purchase_order",
            source_id=int(purchase_order_id),
            target_type="payable",
        ).all()
        rel_ids = [int(r.target_id) for r in rel_payables if r.target_id]
        if rel_ids:
            rows = await Payable.filter(
                tenant_id=tenant_id,
                id__in=rel_ids,
                remaining_amount__gt=0,
                deleted_at__isnull=True,
            ).all()
            for row in rows:
                if is_payable_red_total_source(getattr(row, "source_type", None)):
                    continue
                payable_ids.add(int(row.id))

        return sorted(payable_ids)

    async def auto_apply_after_payable_created(
        self,
        tenant_id: int,
        *,
        payable_id: int,
        purchase_order_id: Optional[int],
        operator_id: int,
    ) -> Decimal:
        """应付开立后按组织参数自动冲减同 PO 未核销预付。"""
        from apps.common.app_orm import finance_orm_ready

        if not finance_orm_ready():
            logger.warning(
                "auto_apply_after_payable_created skip: finance_orm not ready "
                "tenant_id=%s payable_id=%s",
                tenant_id,
                payable_id,
            )
            return Decimal("0.00")
        if not purchase_order_id:
            logger.warning(
                "auto_apply_after_payable_created skip: no purchase_order_id "
                "tenant_id=%s payable_id=%s",
                tenant_id,
                payable_id,
            )
            return Decimal("0.00")

        from infra.services.business_config_service import BusinessConfigService

        enabled = await BusinessConfigService().get_finance_auto_apply_supplier_prepayment_to_payable(
            tenant_id
        )
        if not enabled:
            logger.info(
                "auto_apply_after_payable_created skip: config disabled "
                "tenant_id=%s payable_id=%s",
                tenant_id,
                payable_id,
            )
            return Decimal("0.00")

        payable = await Payable.get_or_none(
            tenant_id=tenant_id, id=int(payable_id), deleted_at__isnull=True
        )
        if not payable:
            logger.warning(
                "auto_apply_after_payable_created skip: payable missing "
                "tenant_id=%s payable_id=%s",
                tenant_id,
                payable_id,
            )
            return Decimal("0.00")
        if is_payable_red_total_source(getattr(payable, "source_type", None)):
            return Decimal("0.00")
        remaining = _money(payable.remaining_amount)
        if remaining <= 0:
            return Decimal("0.00")

        prepaid_avail = await self.sum_unused_prepayment_for_purchase_order(
            tenant_id, int(purchase_order_id)
        )
        apply_amount = min(remaining, prepaid_avail)
        if apply_amount <= 0:
            logger.info(
                "auto_apply_after_payable_created skip: no prepaid balance "
                "tenant_id=%s payable_id=%s po_id=%s remaining=%s prepaid=%s",
                tenant_id,
                payable_id,
                purchase_order_id,
                remaining,
                prepaid_avail,
            )
            return Decimal("0.00")

        applied = await self.apply_prepayment_to_payable(
            tenant_id,
            payable_id=int(payable_id),
            purchase_order_id=int(purchase_order_id),
            amount=apply_amount,
            operator_id=operator_id,
        )
        if applied <= 0:
            # 有可冲余额却写成 0：不得静默，入库确认侧会记 exception，便于立刻发现
            raise BusinessLogicError(
                f"采购预付自动冲应付未写入核销：应付单 {payable_id} 应对冲 {apply_amount}，"
                f"实际核销 0（采购订单 {purchase_order_id}）"
            )
        if applied < apply_amount:
            logger.warning(
                "auto_apply_prepayment_after_payable partial tenant_id=%s payable_id=%s "
                "po_id=%s expected=%s applied=%s",
                tenant_id,
                payable_id,
                purchase_order_id,
                apply_amount,
                applied,
            )
        else:
            logger.info(
                "auto_apply_prepayment_after_payable tenant_id=%s payable_id=%s po_id=%s applied=%s",
                tenant_id,
                payable_id,
                purchase_order_id,
                applied,
            )
        return applied

    async def auto_apply_after_prepayment_confirmed(
        self,
        tenant_id: int,
        *,
        payment_id: int,
        operator_id: int,
    ) -> Decimal:
        """
        预付付款单确认后：若同 PO 已有未付清应付，按 FIFO 冲减。
        覆盖「先立应付、后确认预付」时序。
        """
        from apps.common.app_orm import finance_orm_ready

        if not finance_orm_ready():
            logger.warning(
                "auto_apply_after_prepayment_confirmed skip: finance_orm not ready "
                "tenant_id=%s payment_id=%s",
                tenant_id,
                payment_id,
            )
            return Decimal("0.00")

        from infra.services.business_config_service import BusinessConfigService

        enabled = await BusinessConfigService().get_finance_auto_apply_supplier_prepayment_to_payable(
            tenant_id
        )
        if not enabled:
            return Decimal("0.00")

        payment = await Payment.get_or_none(
            tenant_id=tenant_id, id=int(payment_id), deleted_at__isnull=True
        )
        if not payment:
            return Decimal("0.00")
        if str(getattr(payment, "settlement_type", "") or "") != "prepayment":
            return Decimal("0.00")
        if str(getattr(payment, "status", "") or "") != "Confirmed":
            return Decimal("0.00")
        if _money(payment.unsettled_amount) <= 0:
            return Decimal("0.00")

        relations = await DocumentRelation.filter(
            tenant_id=tenant_id,
            source_type="purchase_order",
            target_type="payment",
            target_id=int(payment_id),
        ).all()
        po_ids = sorted({int(r.source_id) for r in relations if r.source_id})
        if not po_ids:
            logger.info(
                "auto_apply_after_prepayment_confirmed skip: no po relation "
                "tenant_id=%s payment_id=%s",
                tenant_id,
                payment_id,
            )
            return Decimal("0.00")

        total_applied = Decimal("0.00")
        for po_id in po_ids:
            payable_ids = await self.list_open_payable_ids_for_purchase_order(tenant_id, po_id)
            for payable_id in payable_ids:
                fresh = await Payment.get_or_none(
                    tenant_id=tenant_id, id=int(payment_id), deleted_at__isnull=True
                )
                unsettled = _money(fresh.unsettled_amount if fresh else 0)
                if unsettled <= 0:
                    break
                payable = await Payable.get_or_none(
                    tenant_id=tenant_id, id=int(payable_id), deleted_at__isnull=True
                )
                if not payable:
                    continue
                remaining = _money(payable.remaining_amount)
                if remaining <= 0:
                    continue
                chunk = min(unsettled, remaining)
                applied = await self.apply_prepayment_to_payable(
                    tenant_id,
                    payable_id=int(payable_id),
                    purchase_order_id=int(po_id),
                    amount=chunk,
                    operator_id=operator_id,
                )
                total_applied += applied
        if total_applied > 0:
            logger.info(
                "auto_apply_prepayment_after_confirm tenant_id=%s payment_id=%s applied=%s",
                tenant_id,
                payment_id,
                total_applied,
            )
        else:
            fresh_payment = await Payment.get_or_none(
                tenant_id=tenant_id, id=int(payment_id), deleted_at__isnull=True
            )
            if fresh_payment and _money(fresh_payment.unsettled_amount) > 0:
                for po_id in po_ids:
                    open_ids = await self.list_open_payable_ids_for_purchase_order(
                        tenant_id, po_id
                    )
                    if open_ids:
                        raise BusinessLogicError(
                            f"预付确认后自动冲应付未写入核销：付款单 {payment_id} 仍有待核销余额，"
                            f"采购订单 {po_id} 存在未结清应付"
                        )
        return total_applied.quantize(_MONEY)

    async def enrich_purchase_order_prepayment_snapshot(
        self,
        tenant_id: int,
        *,
        purchase_order_id: int,
        order_total_amount: Decimal,
    ) -> tuple[Decimal, Decimal]:
        """返回 (未核销预付余额, 预计待付扣预付)。"""
        from apps.common.app_orm import finance_orm_ready

        if not finance_orm_ready():
            return Decimal("0.00"), Decimal("0.00")
        unsettled = await self.sum_unused_prepayment_for_purchase_order(
            tenant_id, purchase_order_id
        )
        gross = _money(order_total_amount)
        estimated_net = max(Decimal("0.00"), (gross - unsettled).quantize(_MONEY))
        return unsettled, estimated_net

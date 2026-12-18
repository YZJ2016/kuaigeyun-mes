"""采购发票付款账期与到期日。

账期：来源采购订单天数一致则用该天数；来源都没有则用供应商；不一致则留空。
到期日：按发票立账从发票日期起算；来源为往来对账单时从结账日期起算。
已立账（immediate）不自动起算。供应商未维护天数时不使用 30 天默认。
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Optional, Sequence

from apps.kuaizhizao.models.purchase_order import PurchaseOrder
from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt
from apps.master_data.models.supplier import Supplier


def unify_source_payment_terms_days(
    source_days: Sequence[Optional[int]],
    supplier_days: Optional[int],
) -> Optional[int]:
    if not source_days:
        return supplier_days
    present = [int(day) for day in source_days if day is not None]
    if not present:
        return supplier_days
    if len(present) != len(source_days):
        return None
    unique = set(present)
    if len(unique) != 1:
        return None
    return present[0]


def suggest_payment_due_date(
    *,
    terms_days: Optional[int],
    ledger_posting_mode: Optional[str],
    invoice_date: Optional[date],
    settlement_closing_date: Optional[date],
    from_partner_statement: bool,
) -> Optional[date]:
    if terms_days is None:
        return None
    mode = str(ledger_posting_mode or "").strip()
    if mode == "immediate":
        return None
    if from_partner_statement:
        start = settlement_closing_date
    elif mode == "by_invoice":
        start = invoice_date
    else:
        return None
    if start is None:
        return None
    return start + timedelta(days=int(terms_days))


async def _order_terms(tenant_id: int, order_ids: Sequence[int]) -> list[Optional[int]]:
    ids = [int(item) for item in order_ids if int(item) > 0]
    if not ids:
        return []
    orders = await PurchaseOrder.filter(
        tenant_id=tenant_id,
        id__in=ids,
        deleted_at__isnull=True,
    ).all()
    by_id = {int(order.id): order.payment_terms_days for order in orders}
    return [by_id.get(item) for item in ids]


async def collect_source_payment_terms_days(
    tenant_id: int,
    *,
    source_type: str,
    source_ids: Sequence[int],
) -> list[Optional[int]]:
    kind = str(source_type or "").strip().lower()
    ids = [int(item) for item in source_ids if int(item) > 0]
    if kind == "purchase_order":
        return await _order_terms(tenant_id, ids)
    if kind == "purchase_receipt":
        receipts = await PurchaseReceipt.filter(
            tenant_id=tenant_id,
            id__in=ids,
            deleted_at__isnull=True,
        ).all()
        order_by_receipt = {
            int(receipt.id): getattr(receipt, "purchase_order_id", None) for receipt in receipts
        }
        order_ids = [order_by_receipt.get(item) for item in ids]
        present_orders = [int(item) for item in order_ids if item]
        terms_by_order: dict[int, Optional[int]] = {}
        if present_orders:
            orders = await PurchaseOrder.filter(
                tenant_id=tenant_id,
                id__in=present_orders,
                deleted_at__isnull=True,
            ).all()
            terms_by_order = {int(order.id): order.payment_terms_days for order in orders}
        return [
            terms_by_order.get(int(order_id)) if order_id else None
            for order_id in order_ids
        ]
    if kind == "payable":
        from apps.kuaicaiwu.models.payable import Payable

        payables = await Payable.filter(
            tenant_id=tenant_id,
            id__in=ids,
            deleted_at__isnull=True,
        ).all()
        by_id = {int(row.id): row for row in payables}
        collected: list[Optional[int]] = []
        for payable_id in ids:
            payable = by_id.get(payable_id)
            if payable is None:
                collected.append(None)
                continue
            nested = await collect_source_payment_terms_days(
                tenant_id,
                source_type=str(payable.source_type or ""),
                source_ids=[int(payable.source_id)],
            )
            collected.append(nested[0] if nested else None)
        return collected
    return [None for _ in ids]


async def supplier_payment_terms_days(tenant_id: int, supplier_id: Optional[int]) -> Optional[int]:
    if not supplier_id:
        return None
    supplier = await Supplier.get_or_none(
        tenant_id=tenant_id,
        id=int(supplier_id),
        deleted_at__isnull=True,
    )
    if supplier is None or supplier.payment_terms_days is None:
        return None
    return int(supplier.payment_terms_days)


async def suggest_purchase_invoice_payment(
    tenant_id: int,
    *,
    supplier_id: Optional[int],
    source_type: str,
    source_ids: Sequence[int],
    ledger_posting_mode: Optional[str],
    invoice_date: Optional[date],
    settlement_closing_date: Optional[date],
    from_partner_statement: bool,
) -> tuple[Optional[int], Optional[date]]:
    source_days = await collect_source_payment_terms_days(
        tenant_id,
        source_type=source_type,
        source_ids=source_ids,
    )
    supplier_days = await supplier_payment_terms_days(tenant_id, supplier_id)
    terms = unify_source_payment_terms_days(source_days, supplier_days)
    due = suggest_payment_due_date(
        terms_days=terms,
        ledger_posting_mode=ledger_posting_mode,
        invoice_date=invoice_date,
        settlement_closing_date=settlement_closing_date,
        from_partner_statement=from_partner_statement,
    )
    return terms, due


async def attach_purchase_invoice_payment_suggestion(
    tenant_id: int,
    preview: dict[str, Any],
    *,
    source_type: str,
    source_ids: Sequence[int],
    from_partner_statement: bool,
) -> dict[str, Any]:
    invoice_date = preview.get("invoice_date")
    closing = preview.get("settlement_closing_date")
    if not isinstance(invoice_date, date):
        invoice_date = None
    if not isinstance(closing, date):
        closing = None
    terms, due = await suggest_purchase_invoice_payment(
        tenant_id,
        supplier_id=preview.get("supplier_id"),
        source_type=source_type,
        source_ids=source_ids,
        ledger_posting_mode=preview.get("ledger_posting_mode"),
        invoice_date=invoice_date,
        settlement_closing_date=closing,
        from_partner_statement=from_partner_statement,
    )
    preview["payment_terms_days"] = terms
    preview["payment_due_date"] = due.isoformat() if due else None
    return preview

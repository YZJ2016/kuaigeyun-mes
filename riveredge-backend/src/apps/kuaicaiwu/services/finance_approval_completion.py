"""财务单据审核通过后的立账补齐。各审核入口只调用这里。"""

from __future__ import annotations

from typing import Optional


async def complete_finance_document_approval(
    *,
    tenant_id: int,
    node_key: str,
    doc_id: int,
    user_id: int,
) -> Optional[int]:
    """审核通过后按单据补应付或应收。往来对账单的回滚仍留在审核流程里。"""
    if node_key == "purchase_invoice":
        from apps.kuaicaiwu.services.purchase_invoice_payable_auto import (
            ensure_payable_after_purchase_invoice_approved,
        )

        return await ensure_payable_after_purchase_invoice_approved(
            tenant_id=tenant_id,
            invoice_id=doc_id,
            user_id=user_id,
        )
    if node_key == "sales_invoice":
        from apps.kuaicaiwu.services.sales_invoice_receivable_auto import (
            ensure_receivable_after_sales_invoice_approved,
        )

        return await ensure_receivable_after_sales_invoice_approved(
            tenant_id=tenant_id,
            invoice_id=doc_id,
            user_id=user_id,
        )
    return None

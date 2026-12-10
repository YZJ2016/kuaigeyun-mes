"""审核通过后的立账入口，以及下游占用状态判断。"""

from decimal import Decimal

import pytest

from apps.kuaicaiwu.services.finance_approval_completion import (
    complete_finance_document_approval,
)
from apps.kuaizhizao.services.downstream_draft_occupancy import (
    occupied_inquiry_qty_by_requisition_item_ids,
    occupied_purchase_order_qty_by_requisition_item_ids,
    purchase_receipt_draft_occupies,
    purchase_receipt_not_void,
    sales_delivery_not_void,
)


def test_purchase_receipt_draft_occupies_excludes_confirmed_and_void() -> None:
    assert purchase_receipt_draft_occupies("草稿") is True
    assert purchase_receipt_draft_occupies("已入库") is False
    assert purchase_receipt_draft_occupies("已作废") is False
    assert purchase_receipt_not_void("已入库") is True
    assert purchase_receipt_not_void("已作废") is False
    assert sales_delivery_not_void("已出库") is True
    assert sales_delivery_not_void("已取消") is False


@pytest.mark.asyncio
async def test_requisition_occupancy_empty_ids() -> None:
    assert await occupied_purchase_order_qty_by_requisition_item_ids(1, []) == ({}, {})
    assert await occupied_inquiry_qty_by_requisition_item_ids(1, []) == ({}, {})


@pytest.mark.asyncio
async def test_completion_dispatches_purchase_and_sales(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    async def payable(**kwargs):
        calls.append(f"payable:{kwargs['invoice_id']}")
        return 7

    async def receivable(**kwargs):
        calls.append(f"receivable:{kwargs['invoice_id']}")
        return 8

    monkeypatch.setattr(
        "apps.kuaicaiwu.services.purchase_invoice_payable_auto.ensure_payable_after_purchase_invoice_approved",
        payable,
    )
    monkeypatch.setattr(
        "apps.kuaicaiwu.services.sales_invoice_receivable_auto.ensure_receivable_after_sales_invoice_approved",
        receivable,
    )
    assert await complete_finance_document_approval(
        tenant_id=1, node_key="purchase_invoice", doc_id=11, user_id=2
    ) == 7
    assert await complete_finance_document_approval(
        tenant_id=1, node_key="sales_invoice", doc_id=12, user_id=2
    ) == 8
    assert await complete_finance_document_approval(
        tenant_id=1, node_key="partner_statement", doc_id=13, user_id=2
    ) is None
    assert calls == ["payable:11", "receivable:12"]

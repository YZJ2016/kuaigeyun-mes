"""采购发票统一取单预览分发。"""

from unittest.mock import AsyncMock, patch

import pytest

from apps.kuaicaiwu.services.purchase_invoice_pull_service import PurchaseInvoicePullService
from infra.exceptions.exceptions import BusinessLogicError


def _patch_payment_suggestion():
    """分发测试不触库：付款账期建议单独由 test_purchase_invoice_payment_due 覆盖。"""

    return patch(
        "apps.kuaicaiwu.services.purchase_invoice_payment_due.attach_purchase_invoice_payment_suggestion",
        new=AsyncMock(side_effect=lambda tenant_id, preview, **kwargs: preview),
    )


def _patch_preview_currency():
    """分发测试不触库：币种回填由 test_invoice_currency 覆盖。"""

    return patch(
        "apps.kuaicaiwu.services.invoice_currency.attach_purchase_invoice_preview_currency",
        new=AsyncMock(side_effect=lambda tenant_id, preview, **kwargs: preview),
    )


@pytest.mark.asyncio
async def test_preview_pull_dispatches_purchase_order_single():
    svc = PurchaseInvoicePullService()
    preview = {"items": [{"max_push_quantity": 100}], "source_type": "purchase_order"}
    with patch.object(
        svc,
        "preview_pull_from_purchase_order",
        new=AsyncMock(return_value=preview),
    ) as single, _patch_payment_suggestion(), _patch_preview_currency():
        out = await svc.preview_pull(
            1, source_type="purchase_order", source_ids=[9]
        )
    assert out is preview
    single.assert_awaited_once_with(1, 9)


@pytest.mark.asyncio
async def test_preview_pull_dispatches_purchase_order_multi():
    svc = PurchaseInvoicePullService()
    preview = {"items": [{}]}
    with patch.object(
        svc,
        "preview_pull_from_purchase_orders",
        new=AsyncMock(return_value=preview),
    ) as multi, _patch_payment_suggestion(), _patch_preview_currency():
        out = await svc.preview_pull(
            1, source_type="purchase_order", source_ids=[9, 10]
        )
    assert out is preview
    multi.assert_awaited_once_with(1, [9, 10])


def _order_fragment(code: str, order_id: int, mode: str) -> dict:
    return {
        "supplier_id": 1,
        "supplier_name": "甲",
        "source_code": code,
        "has_blocking_issues": False,
        "items": [{"max_push_quantity": 10}],
        "detail_lines": [],
        "purchase_order_id": order_id,
        "purchase_order_code": code,
        "ledger_posting_mode": mode,
    }


@pytest.mark.asyncio
async def test_preview_pull_from_purchase_orders_keeps_shared_ledger_mode():
    svc = PurchaseInvoicePullService()
    with patch.object(
        svc,
        "preview_pull_from_purchase_order",
        new=AsyncMock(
            side_effect=[
                _order_fragment("PO1", 9, "by_invoice"),
                _order_fragment("PO2", 10, "by_invoice"),
            ]
        ),
    ):
        out = await svc.preview_pull_from_purchase_orders(1, [9, 10])
    assert out["ledger_posting_mode"] == "by_invoice"


@pytest.mark.asyncio
async def test_preview_pull_from_purchase_orders_rejects_mixed_ledger_mode():
    svc = PurchaseInvoicePullService()
    with patch.object(
        svc,
        "preview_pull_from_purchase_order",
        new=AsyncMock(
            side_effect=[
                _order_fragment("PO1", 9, "immediate"),
                _order_fragment("PO2", 10, "by_invoice"),
            ]
        ),
    ):
        with pytest.raises(BusinessLogicError):
            await svc.preview_pull_from_purchase_orders(1, [9, 10])


@pytest.mark.asyncio
async def test_preview_pull_rejects_empty_ids():
    svc = PurchaseInvoicePullService()
    with pytest.raises(Exception):
        await svc.preview_pull(1, source_type="payable", source_ids=[])
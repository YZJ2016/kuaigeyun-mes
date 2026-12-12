"""采购明细发票创建路由的事务写入边界。"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from apps.kuaicaiwu.api.finance import purchase_invoices as route_mod
from apps.kuaicaiwu.schemas.finance import PurchaseInvoiceCreate, PurchaseInvoiceItemCreate


class _FakeTx:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


@pytest.mark.asyncio
async def test_detail_invoice_create_route_writes_occupancy_once():
    data = PurchaseInvoiceCreate(
        settlement_mode="detail",
        supplier_id=5,
        supplier_name="供应商",
        invoice_number="INV-1",
        invoice_date=date(2026, 12, 12),
        invoice_type="增值税发票",
        tax_rate=Decimal("13"),
        invoice_amount=Decimal("100"),
        tax_amount=Decimal("13"),
        total_amount=Decimal("113"),
        detail_items=[
            PurchaseInvoiceItemCreate(
                item_name="物料",
                quantity=Decimal("1"),
                unit_price=Decimal("100"),
                amount=Decimal("100"),
                tax_rate=Decimal("13"),
                tax_amount=Decimal("13"),
                source_doc_type="purchase_receipt",
                source_doc_id=21,
                source_line_id=31,
            )
        ],
    )
    invoice = SimpleNamespace(id=91, invoice_code="PI-91")
    rebuild = AsyncMock()
    record = AsyncMock()

    with (
        patch(
            "apps.kuaicaiwu.services.invoice_settlement_policy.assert_invoice_settlement_mode_allowed",
            new=AsyncMock(return_value="detail"),
        ),
        patch.object(route_mod.invoice_service, "generate_code", new=AsyncMock(return_value="PI-91")),
        patch.object(route_mod.invoice_service, "create_purchase_invoice", new=AsyncMock(return_value=invoice)),
        patch.object(route_mod.invoice_service, "get_purchase_invoice_by_id", new=AsyncMock(return_value=invoice)),
        patch.object(route_mod, "in_transaction", lambda: _FakeTx()),
        patch.object(route_mod, "purchase_invoice_occupancy_amount", lambda _inv: Decimal("113")),
        patch.object(route_mod, "submit_finance_review", new=AsyncMock()),
        patch(
            "apps.kuaicaiwu.services.purchase_invoice_detail_occupancy.rebuild_detail_purchase_invoice_occupancy",
            new=rebuild,
        ),
        patch(
            "apps.kuaicaiwu.services.purchase_invoice_detail_occupancy.record_detail_purchase_invoice_occupancy",
            new=record,
        ),
    ):
        result = await route_mod.create_purchase_invoice(
            data,
            request=SimpleNamespace(),
            auth=SimpleNamespace(),
            current_user=SimpleNamespace(id=9),
            tenant_id=1,
        )

    assert result is invoice
    rebuild.assert_awaited_once()
    assert rebuild.await_args.kwargs["created_by"] == 9
    record.assert_not_awaited()

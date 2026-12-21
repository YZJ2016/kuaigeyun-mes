"""删除明细采购发票后，入库行收票结束标记按剩余占用重算（spec 397）。"""

from contextlib import asynccontextmanager
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from apps.kuaicaiwu.models.purchase_invoice import PurchaseInvoice
from apps.kuaicaiwu.models.purchase_invoice_item import PurchaseInvoiceItem
from apps.kuaicaiwu.services import purchase_invoice_detail_post_approve as post_approve
from apps.kuaicaiwu.services.finance_service import PurchaseInvoiceService
from apps.kuaizhizao.models.purchase_receipt_item import PurchaseReceiptItem


class _Rows:
    def __init__(self, rows, updates=None):
        self.rows = rows
        self.updates = updates if updates is not None else []

    async def all(self):
        return self.rows

    def __await__(self):
        return self.all().__await__()

    def order_by(self, *_args):
        return self

    async def first(self):
        return self.rows[0] if self.rows else None

    async def update(self, **kwargs):
        self.updates.append(kwargs)
        for row in self.rows:
            for key, value in kwargs.items():
                setattr(row, key, value)
        return len(self.rows)


@asynccontextmanager
async def _transaction():
    yield


@pytest.mark.asyncio
async def test_refresh_resets_flag_when_occupancy_removed(monkeypatch):
    """占用被删除后，refresh 把已收完标记回置为 False。"""
    items = [
        SimpleNamespace(id=10, receipt_id=1, invoice_receipt_complete=True),
        SimpleNamespace(id=11, receipt_id=1, invoice_receipt_complete=False),
    ]
    updates = []
    monkeypatch.setattr(
        PurchaseReceiptItem,
        "filter",
        lambda **_kw: _Rows(items, updates),
    )
    monkeypatch.setattr(
        post_approve,
        "_line_settlement_gross_by_item_id",
        AsyncMock(return_value={10: Decimal("113"), 11: Decimal("226")}),
    )
    monkeypatch.setattr(
        post_approve,
        "_sum_invoice_occupied_incl_by_receipt_item",
        AsyncMock(return_value={}),
    )

    await post_approve.refresh_purchase_receipt_items_invoice_receipt_complete(1, 1)

    assert updates == [{"invoice_receipt_complete": False}]
    assert items[0].invoice_receipt_complete is False
    assert items[1].invoice_receipt_complete is False


@pytest.mark.asyncio
async def test_refresh_sets_flag_when_fully_occupied(monkeypatch):
    items = [SimpleNamespace(id=10, receipt_id=1, invoice_receipt_complete=False)]
    updates = []
    monkeypatch.setattr(
        PurchaseReceiptItem, "filter", lambda **_kw: _Rows(items, updates)
    )
    monkeypatch.setattr(
        post_approve,
        "_line_settlement_gross_by_item_id",
        AsyncMock(return_value={10: Decimal("113")}),
    )
    monkeypatch.setattr(
        post_approve,
        "_sum_invoice_occupied_incl_by_receipt_item",
        AsyncMock(return_value={10: Decimal("113")}),
    )

    marked = await post_approve.refresh_purchase_receipt_items_invoice_receipt_complete(
        1, 1
    )

    assert marked == [10]
    assert updates == [{"invoice_receipt_complete": True}]
    assert items[0].invoice_receipt_complete is True


@pytest.mark.asyncio
async def test_delete_purchase_invoice_refreshes_affected_receipts(monkeypatch):
    """删除发票：软删占用后按受影响入库单调 refresh（spec 397）。"""
    import apps.kuaicaiwu.services.finance_service as finance_service
    from apps.kuaicaiwu.services.purchase_receipt_line_finance_occupancy_service import (
        PurchaseReceiptLineFinanceOccupancyService,
    )
    from apps.kuaizhizao.models.document_relation import DocumentRelation
    from apps.kuaizhizao.services import document_relation_new_service as rel_mod

    invoice = SimpleNamespace(id=100, status="草稿", payable_id=None)
    line = SimpleNamespace(
        source_doc_type="purchase_receipt",
        source_doc_id=1,
        source_line_id=10,
    )

    monkeypatch.setattr(
        PurchaseInvoice, "get_or_none", AsyncMock(return_value=invoice)
    )
    invoice_updates = []
    monkeypatch.setattr(
        PurchaseInvoice, "filter", lambda **_kw: _Rows([invoice], invoice_updates)
    )
    item_rows = _Rows([line])
    monkeypatch.setattr(
        PurchaseInvoiceItem, "filter", lambda **_kw: item_rows
    )
    monkeypatch.setattr(
        finance_service.Payable,
        "filter",
        lambda **_kw: _Rows([]),
    )
    monkeypatch.setattr(
        finance_service.Payable,
        "get_or_none",
        AsyncMock(return_value=None),
    )
    monkeypatch.setattr(
        DocumentRelation, "filter", lambda *_a, **_kw: _Rows([])
    )
    monkeypatch.setattr(
        rel_mod,
        "DocumentRelationNewService",
        lambda: SimpleNamespace(delete_relation=AsyncMock()),
    )
    monkeypatch.setattr(finance_service, "in_transaction", _transaction)
    monkeypatch.setattr(
        finance_service,
        "resolve_business_datetime",
        lambda: "2026-01-01T00:00:00",
    )

    calls = {"purge": [], "receipt_refresh": [], "batch_refresh": []}

    async def purge(self, tenant_id, target_type, target_id):
        calls["purge"].append((tenant_id, target_type, target_id))

    monkeypatch.setattr(
        PurchaseReceiptLineFinanceOccupancyService, "soft_delete_by_target", purge
    )
    monkeypatch.setattr(
        post_approve,
        "refresh_purchase_receipt_items_invoice_receipt_complete",
        AsyncMock(
            side_effect=lambda tenant_id, rid: calls["receipt_refresh"].append(
                (tenant_id, rid)
            )
        ),
    )
    monkeypatch.setattr(
        post_approve,
        "refresh_outsource_order_receipt_invoice_receipt_complete",
        AsyncMock(
            side_effect=lambda tenant_id, bid: calls["batch_refresh"].append(
                (tenant_id, bid)
            )
        ),
    )

    await PurchaseInvoiceService().delete_purchase_invoice(1, 100)

    assert calls["purge"] == [(1, "PurchaseInvoice", 100)]
    assert calls["receipt_refresh"] == [(1, 1)]
    assert calls["batch_refresh"] == []

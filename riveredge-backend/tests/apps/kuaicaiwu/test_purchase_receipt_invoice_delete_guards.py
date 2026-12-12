"""收票后禁止删应付/撤回入库；未收票应付删除要释放行占用。"""

from contextlib import asynccontextmanager
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from apps.kuaicaiwu.models.payable import Payable
from apps.kuaicaiwu.models.purchase_invoice import PurchaseInvoice
from apps.kuaicaiwu.models.purchase_invoice_item import PurchaseInvoiceItem
from apps.kuaicaiwu.models.purchase_receipt_line_finance_occupancy import PurchaseReceiptLineFinanceOccupancy
from apps.kuaicaiwu.services.finance_integration_hooks import (
    assert_purchase_receipt_not_invoiced,
    cleanup_payables_for_purchase_receipt,
)
from apps.kuaicaiwu.services.finance_service import PayableService
from apps.kuaizhizao.models.document_relation import DocumentRelation
from infra.exceptions.exceptions import BusinessLogicError


@asynccontextmanager
async def _transaction(*_args, **_kwargs):
    yield


class _Query:
    def __init__(self, rows=(), *, deleted=None, updated=None):
        self.rows = list(rows)
        self.deleted = deleted
        self.updated = updated

    async def all(self):
        return self.rows

    async def count(self):
        return len(self.rows)

    async def exists(self):
        return bool(self.rows)

    async def values_list(self, field, flat=False):
        assert flat
        return [getattr(row, field) for row in self.rows]

    async def delete(self):
        if self.deleted is not None:
            self.deleted.append(True)

    async def update(self, **kwargs):
        if self.updated is not None:
            self.updated.append(kwargs)


@pytest.mark.asyncio
@pytest.mark.parametrize("received,has_invoice", [(True, False), (False, True)])
async def test_delete_payable_rejects_received_or_live_invoice(monkeypatch, received, has_invoice):
    deleted = []
    payable = SimpleNamespace(
        id=3, source_type="手工", source_id=0, invoice_received=received,
        review_status="草稿", paid_amount=Decimal("0"), refunded_amount=Decimal("0"),
    )
    service = PayableService()
    service.get_payable_by_id = AsyncMock(return_value=payable)
    monkeypatch.setattr(Payable, "filter", lambda **_kw: _Query(deleted=deleted))
    monkeypatch.setattr(PurchaseInvoice, "filter", lambda **kw: _Query([SimpleNamespace(id=100)] if has_invoice else []))
    with pytest.raises(BusinessLogicError, match="收票|发票"):
        await service.delete_payable(1, 3)
    assert deleted == []


@pytest.mark.asyncio
async def test_receipt_cleanup_rejects_direct_invoice_without_any_payable(monkeypatch):
    """直取入库开票无 payable_id 时也必须禁止撤回。"""
    monkeypatch.setattr(Payable, "filter", lambda **_kw: _Query())
    monkeypatch.setattr(DocumentRelation, "filter", lambda **_kw: _Query())
    monkeypatch.setattr(PurchaseReceiptLineFinanceOccupancy, "filter", lambda **_kw: _Query())
    monkeypatch.setattr(PurchaseInvoiceItem, "filter", lambda **kw: _Query([
        SimpleNamespace(purchase_invoice_id=100)
    ] if kw.get("source_doc_type") == "purchase_receipt" and kw.get("source_doc_id") == 7 else []))
    monkeypatch.setattr(PurchaseInvoice, "filter", lambda **kw: _Query([
        SimpleNamespace(id=100)
    ] if 100 in kw.get("id__in", []) else []))
    with pytest.raises(BusinessLogicError, match="收票|发票"):
        await cleanup_payables_for_purchase_receipt(tenant_id=1, receipt_id=7)


@pytest.mark.asyncio
async def test_delete_uninvoiced_payable_releases_payable_line_occupancy(monkeypatch):
    deleted, updates = [], []
    payable = SimpleNamespace(
        id=3, source_type="手工", source_id=0, invoice_received=False,
        review_status="草稿", paid_amount=Decimal("0"), refunded_amount=Decimal("0"),
    )
    service = PayableService()
    service.get_payable_by_id = AsyncMock(return_value=payable)
    monkeypatch.setattr(Payable, "filter", lambda **_kw: _Query(deleted=deleted))
    monkeypatch.setattr(PurchaseInvoice, "filter", lambda **_kw: _Query())
    monkeypatch.setattr(DocumentRelation, "filter", lambda **_kw: _Query())
    monkeypatch.setattr(PurchaseReceiptLineFinanceOccupancy, "filter", lambda **kw: _Query(
        updated=updates if kw.get("target_doc_type") == "Payable" and kw.get("target_doc_id") == 3 else None
    ))
    monkeypatch.setattr("apps.kuaicaiwu.services.finance_service.reuse_or_begin_transaction", _transaction)
    await service.delete_payable(1, 3)
    assert deleted == [True]
    assert len(updates) == 1 and updates[0]["deleted_at"] is not None


@pytest.mark.asyncio
async def test_unrelated_outsource_occupancy_id_does_not_block_receipt(monkeypatch):
    """委外批次与入库的数字 ID 可相同，不能只凭占用表 ID 判为该入库已收票。"""
    monkeypatch.setattr(DocumentRelation, "filter", lambda **_kw: _Query())
    monkeypatch.setattr(Payable, "filter", lambda **_kw: _Query())
    monkeypatch.setattr(PurchaseInvoiceItem, "filter", lambda **_kw: _Query())
    monkeypatch.setattr(PurchaseReceiptLineFinanceOccupancy, "filter", lambda **_kw: _Query([
        SimpleNamespace(target_doc_id=100)
    ]))
    monkeypatch.setattr(PurchaseInvoice, "filter", lambda **_kw: _Query([SimpleNamespace(id=100)]))
    await assert_purchase_receipt_not_invoiced(1, 7)


@pytest.mark.asyncio
@pytest.mark.parametrize("evidence", ["received_flag", "payable_id", "payable_relation"])
async def test_summary_invoice_blocks_before_external_warehouse_withdraw(monkeypatch, evidence):
    from apps.kuaizhizao.services.warehouse_service import PurchaseReceiptService

    payable = SimpleNamespace(id=3, invoice_received=evidence == "received_flag")
    external_calls = []

    def payable_query(**kw):
        assert kw["tenant_id"] == 1
        return _Query([payable])

    def relation_query(**kw):
        assert kw["tenant_id"] == 1
        rows = [SimpleNamespace(target_id=100)] if (
            evidence == "payable_relation" and kw.get("source_type") == "payable"
        ) else []
        return _Query(rows)

    def invoice_query(**kw):
        assert kw["tenant_id"] == 1
        found = (evidence == "payable_id" and 3 in kw.get("payable_id__in", [])) or (
            evidence == "payable_relation" and 100 in kw.get("id__in", [])
        )
        return _Query([SimpleNamespace(id=100)] if found else [])

    async def external_withdraw(*_args, **_kwargs):
        external_calls.append(True)
        raise AssertionError("已收票时不应调用外部撤回")

    monkeypatch.setattr(Payable, "filter", payable_query)
    monkeypatch.setattr(PurchaseInvoiceItem, "filter", lambda **_kw: _Query())
    monkeypatch.setattr(DocumentRelation, "filter", relation_query)
    monkeypatch.setattr(PurchaseInvoice, "filter", invoice_query)
    monkeypatch.setattr(
        "apps.kuaizhizao.services.kingdee_warehouse_write_hooks.sync_purchase_receipt_kingdee_after_withdraw_if_configured",
        external_withdraw,
    )
    with pytest.raises(BusinessLogicError, match="收票|发票"):
        await PurchaseReceiptService().withdraw_receipt_confirmation(1, 7, 9)
    assert external_calls == []

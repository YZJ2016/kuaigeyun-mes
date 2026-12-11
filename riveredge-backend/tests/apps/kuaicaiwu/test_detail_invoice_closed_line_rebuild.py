"""已收完行重建占用后，同单未收票行仍可开票。"""

from contextlib import asynccontextmanager
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from apps.kuaicaiwu.models.purchase_invoice import PurchaseInvoice
from apps.kuaicaiwu.models.purchase_invoice_item import PurchaseInvoiceItem
from apps.kuaicaiwu.services import purchase_receipt_finance_pull_lines as pull_lines
from apps.kuaicaiwu.services import purchase_receipt_line_finance_occupancy_service as occupancy
from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt
from apps.kuaizhizao.models.purchase_receipt_item import PurchaseReceiptItem


class _Rows:
    def __init__(self, rows):
        self.rows = rows

    async def all(self):
        return self.rows

    def __await__(self):
        return self.all().__await__()

    def order_by(self, *_args):
        return self

    async def values_list(self, key, flat=False):
        assert flat
        return [getattr(row, key) for row in self.rows]

    def __aiter__(self):
        async def iterate():
            for row in self.rows:
                yield row
        return iterate()


@asynccontextmanager
async def _transaction():
    yield


@pytest.fixture
def receipt_occupancy_storage(monkeypatch):
    receipt = SimpleNamespace(id=1, receipt_code="RK-001", tax_rate=Decimal("13"))
    items = [
        SimpleNamespace(
            id=item_id, receipt_id=1, invoice_receipt_complete=closed,
            purchase_order_item_id=None, material_code=f"M{item_id}",
            material_name=f"物料{item_id}", material_spec=None, material_unit="EA",
            receipt_quantity=Decimal(qty), unit_price=Decimal("100"),
            total_amount=Decimal(qty) * 100, tax_rate=Decimal("13"),
        )
        for item_id, closed, qty in [(10, True, "1"), (11, False, "2")]
    ]
    invoice = SimpleNamespace(id=100, invoice_code="PI-100", created_by=7)
    line = SimpleNamespace(
        purchase_invoice_id=100, source_doc_type="purchase_receipt",
        source_doc_id=1, source_line_id=10, quantity=Decimal("1"),
        amount=Decimal("100"), tax_amount=Decimal("13"),
    )
    stored = []
    writes = []

    async def sum_amounts(_self, _tenant, _receipt, _kind):
        return {item_id: amount for item_id, _qty, amount in stored}

    async def sum_quantities(_self, _tenant, _receipt, _kind):
        return {item_id: qty for item_id, qty, _amount in stored}

    async def persist(_self, _tenant, _receipt, **kwargs):
        stored.extend(kwargs["slices"])
        writes.append(list(kwargs["slices"]))

    async def purge(_self, _tenant, _type, _id):
        stored.clear()

    monkeypatch.setattr(PurchaseReceiptItem, "filter", lambda **kw: _Rows([
        item for item in items if "id__in" not in kw or item.id in kw["id__in"]
    ]))
    monkeypatch.setattr(PurchaseReceiptItem, "get_or_none", AsyncMock(side_effect=lambda **kw: next(
        (item for item in items if item.id == kw["id"]), None
    )))
    monkeypatch.setattr(PurchaseInvoiceItem, "filter", lambda **_kw: _Rows([line]))
    monkeypatch.setattr(PurchaseInvoice, "filter", lambda **_kw: _Rows([invoice]))
    monkeypatch.setattr(PurchaseInvoice, "get_or_none", AsyncMock(return_value=invoice))
    monkeypatch.setattr(PurchaseReceipt, "filter", lambda **_kw: _Rows([receipt]))
    monkeypatch.setattr(PurchaseReceipt, "get_or_none", AsyncMock(return_value=receipt))
    monkeypatch.setattr(pull_lines, "_purchase_receipt_line_gross_by_item_id", AsyncMock(return_value=(
        receipt, items, {10: Decimal("100"), 11: Decimal("200")},
        {10: Decimal("113"), 11: Decimal("226")}, {},
    )))
    monkeypatch.setattr(occupancy, "in_transaction", _transaction)
    monkeypatch.setattr("apps.kuaicaiwu.services.purchase_invoice_detail_occupancy.reuse_or_begin_transaction", _transaction)
    cls = occupancy.PurchaseReceiptLineFinanceOccupancyService
    monkeypatch.setattr(cls, "_sum_occupied_by_item", sum_amounts)
    monkeypatch.setattr(cls, "_sum_occupied_qty_by_item", sum_quantities)
    monkeypatch.setattr(cls, "_persist_slices", persist)
    monkeypatch.setattr(cls, "soft_delete_by_target", purge)

    return SimpleNamespace(stored=stored, writes=writes, line=line)


@pytest.mark.asyncio
async def test_rebuild_closed_line_preserves_other_line_and_is_idempotent(receipt_occupancy_storage):
    stored = receipt_occupancy_storage.stored
    writes = receipt_occupancy_storage.writes

    for _ in range(2):
        remaining = await pull_lines.build_purchase_receipt_finance_detail_lines(1, 1, "invoice")
        assert [(row["purchase_receipt_item_id"], row["max_push_amount"], row["max_push_quantity"])
                for row in remaining] == [(11, 226.0, 2.0)]
        assert stored == [(10, Decimal("1.0000"), Decimal("113.00"))]
    assert len(writes) == 1


@pytest.mark.asyncio
async def test_invalid_rebuild_preserves_previous_occupancy(receipt_occupancy_storage, monkeypatch):
    from apps.kuaicaiwu.services import purchase_invoice_detail_occupancy as detail
    from infra.exceptions.exceptions import ValidationError

    storage = receipt_occupancy_storage
    storage.stored.append((10, Decimal("1.0000"), Decimal("113.00")))
    storage.line.amount = Decimal("200")

    @asynccontextmanager
    async def transaction():
        snapshot = list(storage.stored)
        try:
            yield
        except Exception:
            storage.stored[:] = snapshot
            raise

    monkeypatch.setattr(detail, "reuse_or_begin_transaction", transaction, raising=False)
    with pytest.raises(ValidationError, match="超过可分摊上限"):
        await detail.rebuild_detail_purchase_invoice_occupancy(1, 100, skip_pull_relation=True)
    assert storage.stored == [(10, Decimal("1.0000"), Decimal("113.00"))]


@pytest.mark.asyncio
async def test_new_invoice_selection_still_rejects_closed_line(monkeypatch):
    """重建修复不能让用户对已收完行再次开票。"""
    from infra.exceptions.exceptions import ValidationError

    monkeypatch.setattr(pull_lines, "build_purchase_receipt_finance_detail_lines", AsyncMock(return_value=[]))
    monkeypatch.setattr(PurchaseReceiptItem, "filter", lambda **_kw: _Rows([SimpleNamespace(id=10)]))
    with pytest.raises(ValidationError, match="超过可分摊上限"):
        await pull_lines.build_slices_from_pull_receipt_line_selections(
            1, 1, "invoice", [{"purchase_receipt_item_id": 10, "amount": "113", "quantity": "1"}],
            header_amount=Decimal("113"),
        )

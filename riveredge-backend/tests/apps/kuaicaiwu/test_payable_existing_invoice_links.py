"""后补入库应付关联既有采购发票：反向关系、金额归因与幂等。"""

import json
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from apps.kuaicaiwu.models.payable import Payable
from apps.kuaicaiwu.models.purchase_invoice import PurchaseInvoice
from apps.kuaicaiwu.models.purchase_invoice_item import PurchaseInvoiceItem
from apps.kuaicaiwu.services.finance_service import derive_invoice_amount_status
from apps.kuaicaiwu.services.purchase_invoice_pull_service import PurchaseInvoicePullService
from apps.kuaicaiwu.services.purchase_order_finance_lifecycle import (
    link_existing_purchase_invoices_to_receipt_payable,
)
from apps.kuaizhizao.models.document_relation import DocumentRelation
from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt
from infra.models.user import User


def _match(row, key, expected):
    # 测试行默认都属于同一租户；只关心显式构造了 tenant_id 的隔离断言。
    if key == "tenant_id" and not hasattr(row, "tenant_id"):
        return True
    if key.endswith("__in"):
        return getattr(row, key[:-4], None) in expected
    if key.endswith("__isnull"):
        return (getattr(row, key[:-8], None) is None) == bool(expected)
    return getattr(row, key, None) == expected


def _filter_rows(rows, filters):
    return [
        row
        for row in rows
        if all(_match(row, key, expected) for key, expected in filters.items())
    ]


class _Query:
    def __init__(self, rows=(), *, update_log=None):
        self.rows = list(rows)
        self.update_log = update_log

    def filter(self, **kwargs):
        return _Query(_filter_rows(self.rows, kwargs), update_log=self.update_log)

    def exclude(self, **kwargs):
        return _Query(
            [
                row
                for row in self.rows
                if not all(_match(row, key, expected) for key, expected in kwargs.items())
            ],
            update_log=self.update_log,
        )

    async def all(self):
        return self.rows

    def __await__(self):
        return self.all().__await__()

    async def exists(self):
        return bool(self.rows)

    async def values_list(self, *fields, flat=False):
        if flat:
            return [getattr(row, fields[0], None) for row in self.rows]
        return [tuple(getattr(row, field, None) for field in fields) for row in self.rows]

    async def values(self, *fields):
        return [
            {field: getattr(row, field, None) for field in fields}
            for row in self.rows
        ]

    async def update(self, **kwargs):
        if self.update_log is not None:
            self.update_log.append(dict(kwargs))
        for row in self.rows:
            for key, value in kwargs.items():
                setattr(row, key, value)


def _query(rows, update_log=None):
    return lambda **kwargs: _Query(_filter_rows(rows, kwargs), update_log=update_log)


def _invoice(
    invoice_id,
    total,
    *,
    status="未审核",
    order_id=55,
    payable_id=None,
    number=None,
):
    return SimpleNamespace(
        id=invoice_id,
        invoice_code=f"PI{invoice_id}",
        invoice_number=number or f"INV{invoice_id}",
        purchase_order_id=order_id,
        payable_id=payable_id,
        status=status,
        total_amount=Decimal(str(total)),
        discount_amount=Decimal("0"),
        deleted_at=None,
    )


@pytest.mark.asyncio
async def test_backfill_links_valid_receipt_invoices_once_with_exact_amounts(monkeypatch):
    receipt = SimpleNamespace(id=7, purchase_order_id=55, deleted_at=None)
    payable = SimpleNamespace(
        id=91,
        payable_code="PY91",
        invoice_received=False,
        invoice_number=None,
        deleted_at=None,
    )
    invoices = [
        _invoice(101, "40.00"),
        _invoice(102, "60.00"),
        _invoice(103, "20.00", status="已作废"),
    ]
    detail_rows = [
        SimpleNamespace(
            purchase_invoice_id=102,
            source_doc_type="purchase_receipt",
            source_doc_id=7,
            amount=Decimal("50.00"),
            tax_amount=Decimal("6.50"),
            deleted_at=None,
        )
    ]
    relations = [
        SimpleNamespace(
            source_type="purchase_receipt",
            source_id=7,
            target_type="purchase_invoice",
            target_id=101,
            notes=json.dumps({"allocated_amount": "20.00"}),
        )
    ]
    relation_creates = []
    payable_updates = []

    async def fake_link(**kwargs):
        key = (
            kwargs["source_type"],
            kwargs["source_id"],
            kwargs["target_type"],
            kwargs["target_id"],
        )
        assert not any(
            (r.source_type, r.source_id, r.target_type, r.target_id) == key
            for r in relations
        )
        relation_creates.append(kwargs)
        relations.append(
            SimpleNamespace(
                source_type=kwargs["source_type"],
                source_id=kwargs["source_id"],
                target_type=kwargs["target_type"],
                target_id=kwargs["target_id"],
                notes=kwargs.get("notes"),
            )
        )

    async def fake_relation_get(**kwargs):
        rows = _filter_rows(relations, kwargs)
        return rows[0] if rows else None

    monkeypatch.setattr(PurchaseReceipt, "filter", _query([receipt]))
    monkeypatch.setattr(PurchaseInvoice, "filter", _query(invoices))
    monkeypatch.setattr(PurchaseInvoiceItem, "filter", _query(detail_rows))
    monkeypatch.setattr(DocumentRelation, "filter", _query(relations))
    monkeypatch.setattr(DocumentRelation, "get_or_none", fake_relation_get)
    monkeypatch.setattr(Payable, "filter", _query([payable], payable_updates))
    monkeypatch.setattr(
        User,
        "get_or_none",
        AsyncMock(return_value=SimpleNamespace(full_name="张三", username="zhangsan")),
    )
    monkeypatch.setattr(
        "apps.kuaicaiwu.services.finance_integration_hooks.link_finance_document_relation",
        fake_link,
    )
    occupancy_mock = AsyncMock()
    monkeypatch.setattr(
        "apps.kuaicaiwu.services.purchase_receipt_line_finance_occupancy_service.record_purchase_receipt_invoice_from_payable",
        occupancy_mock,
    )

    count = await link_existing_purchase_invoices_to_receipt_payable(
        1,
        payable=payable,
        receipt_ids=[7],
        created_by=8,
    )

    assert count == 2
    assert {
        (call["source_id"], call["target_id"])
        for call in relation_creates
    } == {(101, 91), (102, 91)}
    notes_by_invoice = {
        call["source_id"]: json.loads(call["notes"])["allocated_amount"]
        for call in relation_creates
    }
    assert notes_by_invoice == {101: "20.00", 102: "56.50"}
    assert payable.invoice_received is True
    assert payable.invoice_number == "INV101"
    assert len(payable_updates) == 1
    assert payable_updates[0]["updated_by"] == 8
    assert payable_updates[0]["updated_by_name"] == "张三"
    occupancy_mock.assert_not_called()

    await link_existing_purchase_invoices_to_receipt_payable(
        1,
        payable=payable,
        receipt_ids=[7],
        created_by=8,
    )
    assert len(relation_creates) == 2
    assert len(payable_updates) == 1


@pytest.mark.asyncio
async def test_order_invoice_detailed_to_other_receipt_is_not_linked(monkeypatch):
    receipt = SimpleNamespace(id=7, purchase_order_id=55, deleted_at=None)
    payable = SimpleNamespace(
        id=91,
        payable_code="PY91",
        invoice_received=False,
        invoice_number=None,
        deleted_at=None,
    )
    invoices = [_invoice(101, "40.00")]
    detail_rows = [
        SimpleNamespace(
            purchase_invoice_id=101,
            source_doc_type="purchase_receipt",
            source_doc_id=8,
            amount=Decimal("40.00"),
            tax_amount=Decimal("0"),
            deleted_at=None,
        )
    ]
    relations = []
    creates = []

    async def fake_link(**kwargs):
        creates.append(kwargs)

    monkeypatch.setattr(PurchaseReceipt, "filter", _query([receipt]))
    monkeypatch.setattr(PurchaseInvoice, "filter", _query(invoices))
    monkeypatch.setattr(PurchaseInvoiceItem, "filter", _query(detail_rows))
    monkeypatch.setattr(DocumentRelation, "filter", _query(relations))
    monkeypatch.setattr(DocumentRelation, "get_or_none", AsyncMock(return_value=None))
    monkeypatch.setattr(Payable, "filter", _query([payable], []))
    monkeypatch.setattr(
        User,
        "get_or_none",
        AsyncMock(return_value=SimpleNamespace(full_name="张三", username="zhangsan")),
    )
    monkeypatch.setattr(
        "apps.kuaicaiwu.services.finance_integration_hooks.link_finance_document_relation",
        fake_link,
    )

    count = await link_existing_purchase_invoices_to_receipt_payable(
        1,
        payable=payable,
        receipt_ids=[7],
        created_by=8,
    )

    assert count == 0
    assert creates == []
    assert payable.invoice_received is False


def _install_invoice_sum_models(monkeypatch, payables, invoices, relations):
    monkeypatch.setattr(Payable, "filter", _query(payables))
    monkeypatch.setattr(PurchaseInvoice, "filter", _query(invoices))
    monkeypatch.setattr(DocumentRelation, "filter", _query(relations))


@pytest.mark.asyncio
async def test_reverse_invoice_relations_allocate_across_multiple_payables(monkeypatch):
    payables = [
        SimpleNamespace(id=1, total_amount=Decimal("100.00")),
        SimpleNamespace(id=2, total_amount=Decimal("300.00")),
    ]
    invoices = [
        _invoice(10, "100.00", order_id=None),
        _invoice(99, "999.00", status="已作废", order_id=None),
    ]
    relations = [
        SimpleNamespace(source_type="purchase_invoice", source_id=10, target_type="payable", target_id=1, notes=None),
        SimpleNamespace(source_type="purchase_invoice", source_id=10, target_type="payable", target_id=2, notes=None),
        SimpleNamespace(source_type="purchase_invoice", source_id=99, target_type="payable", target_id=1, notes=None),
    ]
    _install_invoice_sum_models(monkeypatch, payables, invoices, relations)

    result = await PurchaseInvoicePullService()._sum_pushed_totals_by_payable(
        1, [1, 2], {1: "PY1", 2: "PY2"}
    )

    assert result[1] == Decimal("25.00")
    assert result[2] == Decimal("75.00")
    _, _, status1 = derive_invoice_amount_status(
        result[1], Decimal("100.00"),
        status_none="未收票", status_partial="部分收票", status_full="已收票",
    )
    assert status1 == "部分收票"


@pytest.mark.asyncio
async def test_multiple_reverse_invoices_sum_to_full_and_do_not_double_count(monkeypatch):
    payables = [SimpleNamespace(id=1, total_amount=Decimal("100.00"))]
    invoices = [
        _invoice(10, "40.00", order_id=None, payable_id=1),
        _invoice(11, "60.00", order_id=None),
    ]
    relations = [
        # payable_id 与反向关系同时存在时仍只计一次。
        SimpleNamespace(source_type="purchase_invoice", source_id=10, target_type="payable", target_id=1, notes=None),
        # 正向操作关系与反向关系同义时也只计一次。
        SimpleNamespace(source_type="payable", source_id=1, target_type="purchase_invoice", target_id=10, notes=None),
        SimpleNamespace(source_type="purchase_invoice", source_id=11, target_type="payable", target_id=1, notes=None),
    ]
    _install_invoice_sum_models(monkeypatch, payables, invoices, relations)

    result = await PurchaseInvoicePullService()._sum_pushed_totals_by_payable(
        1, [1], {1: "PY1"}
    )

    assert result[1] == Decimal("100.00")
    _, _, invoice_status = derive_invoice_amount_status(
        result[1], Decimal("100.00"),
        status_none="未收票", status_partial="部分收票", status_full="已收票",
    )
    assert invoice_status == "已收票"


@pytest.mark.asyncio
async def test_reverse_explicit_amount_is_fixed_and_remainder_goes_to_missing_endpoints(monkeypatch):
    import json as _json

    payables = [
        SimpleNamespace(id=1, total_amount=Decimal("100.00")),
        SimpleNamespace(id=2, total_amount=Decimal("300.00")),
    ]
    invoices = [_invoice(10, "100.00", order_id=None)]
    relations = [
        SimpleNamespace(
            source_type="purchase_invoice",
            source_id=10,
            target_type="payable",
            target_id=1,
            notes=_json.dumps({"allocated_amount": "25.00"}),
        ),
        SimpleNamespace(
            source_type="purchase_invoice",
            source_id=10,
            target_type="payable",
            target_id=2,
            notes=None,
        ),
    ]
    _install_invoice_sum_models(monkeypatch, payables, invoices, relations)

    result = await PurchaseInvoicePullService()._sum_pushed_totals_by_payable(
        1, [1, 2], {1: "PY1", 2: "PY2"}
    )

    assert result[1] == Decimal("25.00")
    assert result[2] == Decimal("75.00")


@pytest.mark.asyncio
async def test_payable_id_fallback_does_not_ignore_reverse_links_outside_current_page(monkeypatch):
    payables = [
        SimpleNamespace(id=1, total_amount=Decimal("100.00")),
        SimpleNamespace(id=2, total_amount=Decimal("300.00")),
    ]
    invoices = [_invoice(10, "100.00", order_id=None, payable_id=1)]
    relations = [
        SimpleNamespace(
            source_type="purchase_invoice",
            source_id=10,
            target_type="payable",
            target_id=2,
            notes=None,
        )
    ]
    _install_invoice_sum_models(monkeypatch, payables, invoices, relations)

    result = await PurchaseInvoicePullService()._sum_pushed_totals_by_payable(
        1, [1], {1: "PY1"}
    )

    assert result[1] == Decimal("0")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "receipt_link_source_ids,expected_receipt_ids",
    [
        # 自动入库过账只带 source_type/source_id；服务内推断同一张入库并重试补挂。
        (None, [7]),
        # 手工多入库合并补立时以接口传入的全部入库为准。
        ([8, 7, 8], [7, 8]),
    ],
)
async def test_create_payable_existing_receipt_retries_backfill(
    monkeypatch, receipt_link_source_ids, expected_receipt_ids
):
    from datetime import date

    import apps.kuaicaiwu.services.purchase_order_finance_lifecycle as lifecycle_module
    from apps.kuaicaiwu.schemas.finance import PayableCreate, PayableResponse
    from apps.kuaicaiwu.services.finance_service import PayableService

    existing = SimpleNamespace(id=91, source_type="采购入库", source_id=7)
    service = PayableService()
    service.business_config_service.check_node_enabled = AsyncMock(return_value=True)
    monkeypatch.setattr(Payable, "get_or_none", AsyncMock(return_value=existing))
    link_mock = AsyncMock()
    monkeypatch.setattr(
        lifecycle_module,
        "link_existing_purchase_invoices_to_receipt_payable",
        link_mock,
    )
    monkeypatch.setattr(
        PayableResponse,
        "model_validate",
        classmethod(lambda _cls, obj: obj),
    )

    result = await service.create_payable(
        1,
        PayableCreate(
            source_type="采购入库",
            source_id=7,
            source_code="PK7",
            supplier_id=3,
            supplier_name="供应商",
            total_amount=Decimal("100"),
            paid_amount=Decimal("0"),
            remaining_amount=Decimal("100"),
            business_date=date(2026, 12, 21),
        ),
        8,
        submit_review=False,
        receipt_link_source_ids=receipt_link_source_ids,
    )

    assert result is existing
    link_mock.assert_awaited_once_with(
        1,
        payable=existing,
        receipt_ids=expected_receipt_ids,
        created_by=8,
    )


def test_create_payable_is_the_single_backfill_hook_for_auto_and_manual_paths():
    import inspect

    from apps.kuaicaiwu.api.finance.payables import create_payable
    from apps.kuaicaiwu.services.finance_service import PayableService

    service_source = inspect.getsource(PayableService.create_payable)
    api_source = inspect.getsource(create_payable)
    assert "link_existing_purchase_invoices_to_receipt_payable" in service_source
    assert "receipt_link_source_ids" in api_source

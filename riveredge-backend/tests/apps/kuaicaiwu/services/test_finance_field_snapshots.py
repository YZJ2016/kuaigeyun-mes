"""核销、对账、月结定价字段快照：只复制已保存的列，不另算税额，不在生效时换价类。"""

import ast
import inspect
import textwrap
from decimal import Decimal
from types import SimpleNamespace

import pytest

from apps.kuaicaiwu.services.finance_field_snapshots import (
    EMPTY_LINE_TAX,
    OutboundBelonging,
    ReceiptParty,
    build_partner_statement_detail_lines,
    line_tax_from_stored_columns,
    overlay_statement_line_tax,
    party_snapshot_from_source,
    require_stored_line_price_type,
    resolve_statement_header_snapshot,
    sole_id,
    stored_price_type_for_apply,
)
from infra.exceptions.exceptions import BusinessLogicError


def test_receivable_snapshot_copies_salesman_and_keeps_zero_rate():
    snap = party_snapshot_from_source(
        owner_role="salesman",
        exchange_rate=Decimal("0"),
        department_id=8,
        department_name=" 销售部 ",
        owner_user_id=3,
        owner_user_name="王敏",
    )
    assert snap.source_exchange_rate == Decimal("0")
    assert snap.department_name == "销售部"
    assert snap.owner_user_id == 3
    assert snap.owner_role == "salesman"


def test_payable_snapshot_copies_buyer():
    snap = party_snapshot_from_source(
        owner_role="buyer",
        exchange_rate=Decimal("7.1"),
        department_id=4,
        department_name="采购部",
        owner_user_id=9,
        owner_user_name="李强",
    )
    assert snap.owner_role == "buyer"
    assert snap.owner_user_name == "李强"
    assert snap.source_exchange_rate == Decimal("7.1")


def test_missing_owner_does_not_invent_a_role():
    snap = party_snapshot_from_source(
        owner_role="salesman",
        exchange_rate=Decimal("1"),
        department_id=1,
        department_name="销售部",
    )
    assert snap.owner_user_id is None
    assert snap.owner_role is None


def test_contract_written_only_when_every_outbound_shares_one():
    same = resolve_statement_header_snapshot(
        partner_type="Customer",
        outbounds=[
            OutboundBelonging(11, "HT001", 2, "销售部", 5, "王敏"),
            OutboundBelonging(11, "HT001", 2, "销售部", 5, "王敏"),
        ],
        receipts=[],
    )
    assert same.contract_id == 11
    assert same.contract_code == "HT001"
    assert same.department_id == 2
    assert same.owner_role == "salesman"

    mixed = resolve_statement_header_snapshot(
        partner_type="Customer",
        outbounds=[
            OutboundBelonging(11, "HT001", 2, "销售部", 5, "王敏"),
            OutboundBelonging(12, "HT002", 2, "销售部", 5, "王敏"),
        ],
        receipts=[],
    )
    assert mixed.contract_id is None
    assert mixed.contract_code is None

    missing = resolve_statement_header_snapshot(
        partner_type="Customer",
        outbounds=[
            OutboundBelonging(11, "HT001", 2, "销售部", 5, "王敏"),
            OutboundBelonging(None, None, 2, "销售部", 5, "王敏"),
        ],
        receipts=[],
    )
    assert missing.contract_id is None
    assert sole_id([]) is None


def test_supplier_header_uses_buyer_and_does_not_take_a_contract_without_outbounds():
    header = resolve_statement_header_snapshot(
        partner_type="Supplier",
        outbounds=[],
        receipts=[
            ReceiptParty(6, "采购部", 9, "李强"),
            ReceiptParty(6, "采购部", 9, "李强"),
        ],
    )
    assert header.contract_id is None
    assert header.department_name == "采购部"
    assert header.owner_user_name == "李强"
    assert header.owner_role == "buyer"


def test_line_tax_copies_stored_columns_and_leaves_missing_tax_empty():
    sales_line = line_tax_from_stored_columns(tax_rate=Decimal("13"))
    assert sales_line.tax_rate == Decimal("13")
    assert sales_line.untaxed_amount is None
    assert sales_line.tax_amount is None

    zero_rate = line_tax_from_stored_columns(
        tax_rate=Decimal("0"),
        untaxed_amount=Decimal("100.00"),
        tax_amount=Decimal("0"),
    )
    assert zero_rate.tax_rate == Decimal("0")
    assert zero_rate.tax_amount == Decimal("0")

    no_stored_tax = line_tax_from_stored_columns(
        tax_rate=Decimal("13"),
        untaxed_amount=Decimal("100.00"),
        tax_amount=None,
    )
    assert no_stored_tax.tax_amount is None


def test_overlay_replaces_computed_tax_with_stored_columns():
    lines = [
        {
            "source_doc_type": "sales_delivery",
            "source_doc_id": 4,
            "source_line_id": 8,
            "tax_amount": 13.0,
            "amount_excluding_tax": 100.0,
        }
    ]
    stored = {
        ("sales_delivery", 4, 8): line_tax_from_stored_columns(tax_rate=Decimal("13")),
    }
    overlaid = overlay_statement_line_tax(lines, stored)
    assert overlaid[0]["tax_rate"] == 13.0
    assert overlaid[0]["tax_amount"] is None
    assert overlaid[0]["untaxed_amount"] is None
    assert overlaid[0]["amount_excluding_tax"] is None

    missing = overlay_statement_line_tax(lines, {})
    assert missing[0]["tax_amount"] is None
    assert missing[0]["tax_rate"] is None
    assert EMPTY_LINE_TAX.tax_amount is None


def test_apply_uses_stored_price_type_and_does_not_flip_basis():
    assert stored_price_type_for_apply("tax_exclusive") == "tax_exclusive"
    assert stored_price_type_for_apply("tax_inclusive") == "tax_inclusive"
    assert stored_price_type_for_apply(None) is None
    assert stored_price_type_for_apply("") is None
    assert stored_price_type_for_apply("tax_exclusive") != "tax_inclusive"


def _statement_line(**overrides):
    row = dict(
        id=3,
        sort_index=1,
        line_kind="material",
        source_doc_type="sales_delivery",
        source_doc_id=4,
        source_line_id=8,
        doc_code="CK001",
        doc_date=None,
        doc_type_label="销售出库",
        material_id=None,
        material_code=None,
        material_name=None,
        material_spec=None,
        unit=None,
        quantity=None,
        amount_basis="tax_inclusive",
        tax_rate=Decimal("13"),
        untaxed_amount=None,
        tax_amount=None,
        doc_amount=Decimal("100"),
        prior_stated_amount=Decimal("0"),
        statement_amount=Decimal("100"),
        remaining_amount=Decimal("0"),
        invoice_occupied_amount=Decimal("0"),
        invoiceable_amount=Decimal("100"),
        debit=Decimal("100"),
        credit=Decimal("0"),
        is_read_only=False,
        reconciliation_complete=False,
        line_snapshot={},
    )
    row.update(overrides)
    return SimpleNamespace(**row)


def test_detail_lines_use_stored_columns_and_do_not_join_or_recalculate_tax():
    from apps.kuaicaiwu.api.finance.partner_statements import _to_response
    from apps.kuaicaiwu.services.partner_statement_service import PartnerStatementService

    builder_src = inspect.getsource(build_partner_statement_detail_lines)
    response_src = inspect.getsource(_to_response)
    export_src = inspect.getsource(PartnerStatementService._statement_export_context)
    for forbidden in (
        "SalesDelivery",
        "PurchaseReceipt",
        "DocumentRelation",
        "SettlementRecord",
        "_sales_delivery_amount_parts",
        "ensure_statement_line_hierarchy",
        "calc_sales_line_amounts",
    ):
        assert forbidden not in builder_src
        assert forbidden not in response_src
        assert forbidden not in export_src

    read_path_fns = (
        PartnerStatementService.ensure_statement_line_hierarchy,
        PartnerStatementService.update_statement_lines,
        PartnerStatementService.get_statement_line_detail,
        PartnerStatementService._build_sales_delivery_line_detail,
        PartnerStatementService._build_purchase_receipt_line_detail,
        PartnerStatementService._build_stored_source_line_detail,
    )
    for fn in read_path_fns:
        src = inspect.getsource(fn)
        for forbidden in (
            "PurchaseReceipt",
            "SalesDelivery",
            "_attach_purchase_receipt_amount_parts",
            "_attach_sales_delivery_amount_parts",
            "calc_sales_line_amounts",
            "_sales_delivery_amount_parts",
        ):
            assert forbidden not in src, f"{fn.__name__} still references {forbidden}"

    source_delivery_tax = {
        "tax_amount": 13.0,
        "amount_excluding_tax": 100.0,
        "amount_including_tax": 999.0,
    }
    lines = build_partner_statement_detail_lines(
        [
            _statement_line(
                line_snapshot={
                    "summary": "出库",
                    "tax_rate": 13,
                    "untaxed_amount": 100,
                    "tax_amount": source_delivery_tax["tax_amount"],
                    "amount_excluding_tax": source_delivery_tax["amount_excluding_tax"],
                    "amount_including_tax": 50,
                }
            ),
            _statement_line(
                id=4,
                sort_index=2,
                source_line_id=9,
                line_snapshot={
                    "tree_level": 1,
                    "parent_doc_id": 9,
                    "parent_doc_code": "YF001",
                    "amount_including_tax": 50,
                },
            ),
        ]
    )
    assert lines[0]["tax_rate"] == 13.0
    assert lines[0]["untaxed_amount"] is None
    assert lines[0]["tax_amount"] is None
    assert lines[0]["amount_excluding_tax"] is None
    assert lines[0]["amount_including_tax"] == 50
    assert lines[0]["amount_including_tax"] != source_delivery_tax["amount_including_tax"]
    assert "tree_level" not in lines[0]
    assert "parent_doc_id" not in lines[0]
    assert "department_name" not in lines[0]
    assert lines[1]["tree_level"] == 1
    assert lines[1]["parent_doc_id"] == 9
    assert lines[1]["parent_doc_code"] == "YF001"
    assert lines[1]["tax_amount"] is None


def test_purchase_apply_rejects_null_price_type_and_ignores_live_order_type():
    from apps.kuaicaiwu.services.price_settlement_service import PriceSettlementService
    from apps.kuaicaiwu.services.purchase_settlement import compute_purchase_order_header_rollup
    from apps.kuaizhizao.constants.price_type import normalize_price_type

    assert normalize_price_type(None) == "tax_inclusive"
    assert require_stored_line_price_type(
        "tax_exclusive", line_id=15, source_line_id=88
    ) == "tax_exclusive"
    with pytest.raises(BusinessLogicError) as missing:
        require_stored_line_price_type(None, line_id=15, source_line_id=88)
    assert "15" in str(missing.value)
    assert "88" in str(missing.value)
    with pytest.raises(BusinessLogicError):
        require_stored_line_price_type("", line_id=2, source_line_id=3)

    apply_src = inspect.getsource(PriceSettlementService._apply_order_line)
    rollup_src = inspect.getsource(PriceSettlementService._recalc_purchase_order_total)
    assert "require_stored_line_price_type" in apply_src
    assert "stored_price_type_for_apply(" not in apply_src
    assert "normalize_price_type" not in apply_src
    assert "order.price_type" not in apply_src
    assert "order.price_type" not in rollup_src
    assert "price_type=price_type" in rollup_src

    order = SimpleNamespace(tax_rate=Decimal("0.13"), price_type="tax_inclusive")
    items = [
        SimpleNamespace(
            ordered_quantity=Decimal("1"),
            unit_price=Decimal("100"),
            display_unit_price=Decimal("600"),
            tax_rate=Decimal("13"),
        )
    ]
    live = compute_purchase_order_header_rollup(order, items)
    stored = compute_purchase_order_header_rollup(
        order, items, price_type="tax_exclusive"
    )
    assert live is not None and stored is not None
    assert live[3] == Decimal("600.00")
    assert stored[1] == Decimal("100.00")
    assert stored[3] == Decimal("113.00")
    assert stored[3] != live[3]


_STATEMENT_MODULES = (
    "apps.kuaicaiwu.services.finance_field_snapshots",
    "apps.kuaicaiwu.services.partner_statement_line_service",
    "apps.kuaicaiwu.services.partner_statement_service",
)

_LIVE_DOCUMENT_MODELS = (
    "SalesDelivery",
    "PurchaseReceipt",
    "DocumentRelation",
    "PurchaseInvoice",
    "Invoice",
    "OutsourceMaterialReceipt",
    "OutsourceWorkOrder",
)


def _is_statement_function(target) -> bool:
    return (
        inspect.isfunction(target) or inspect.ismethod(target)
    ) and getattr(target, "__module__", None) in _STATEMENT_MODULES


def _statement_call_target(name: str):
    import apps.kuaicaiwu.services.finance_field_snapshots as snapshots
    import apps.kuaicaiwu.services.partner_statement_line_service as line_service
    import apps.kuaicaiwu.services.partner_statement_service as statement_service

    for module in (snapshots, line_service, statement_service):
        target = getattr(module, name, None)
        if _is_statement_function(target):
            return target
        for value in vars(module).values():
            if not inspect.isclass(value):
                continue
            if getattr(value, "__module__", None) not in _STATEMENT_MODULES:
                continue
            method = vars(value).get(name)
            if _is_statement_function(method):
                return method
    return None


def _read_path_source(fn) -> str:
    """函数正文加上它在对账服务里调用的函数，避免只扫三层外壳漏掉回查。"""
    seen: set[int] = set()
    chunks: list[str] = []
    queue = [fn]
    while queue:
        current = queue.pop()
        marker = id(current)
        if marker in seen or not _is_statement_function(current):
            continue
        seen.add(marker)
        source = textwrap.dedent(inspect.getsource(current))
        chunks.append(source)
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if isinstance(func, ast.Name):
                name = func.id
            elif isinstance(func, ast.Attribute):
                name = func.attr
            else:
                continue
            target = _statement_call_target(name)
            if target is not None:
                queue.append(target)
    return "\n".join(chunks)


def test_null_expanded_amount_stays_null():
    from apps.kuaicaiwu.services.partner_statement_line_service import (
        _material_line_basis_amount,
        _stored_money,
    )

    amount, parts = _material_line_basis_amount(
        {"amount": None, "amount_excluding_tax": None, "amount_including_tax": None},
        "tax_inclusive",
    )
    assert amount is None
    assert parts == {}
    zero, _zero_parts = _material_line_basis_amount(
        {"amount": 0, "amount_excluding_tax": None, "amount_including_tax": None},
        "tax_inclusive",
    )
    assert zero == Decimal("0.00")
    assert _stored_money({"doc_amount": None}, "doc_amount") is None
    assert _stored_money({"doc_amount": 0}, "doc_amount") == Decimal("0.00")
    basis_src = inspect.getsource(_material_line_basis_amount)
    assert " or 0" not in basis_src
    assert ' or ""' not in basis_src


def test_update_refresh_and_detail_do_not_fill_from_live_documents():
    from apps.kuaicaiwu.services.finance_field_snapshots import (
        _fill_purchase_receipt_header_tax,
        _fill_purchase_receipt_line_tax,
        _fill_sales_delivery_header_tax,
        _fill_sales_delivery_line_tax,
        copy_statement_line_tax_from_stored_source,
        load_statement_line_tax_map,
    )
    from apps.kuaicaiwu.services.partner_statement_line_service import (
        PartnerStatementLineService,
    )
    from apps.kuaicaiwu.services.partner_statement_service import PartnerStatementService

    read_fns = (
        PartnerStatementService.update_statement_lines,
        PartnerStatementLineService.replace_statement_lines,
        load_statement_line_tax_map,
        PartnerStatementService.enrich_lines_invoice_dates,
        PartnerStatementService._build_outsource_receipt_line_detail,
    )
    for fn in read_fns:
        source = _read_path_source(fn)
        for name in _LIVE_DOCUMENT_MODELS:
            assert name not in source, f"{fn.__name__} still references {name}"

    outsource_src = inspect.getsource(PartnerStatementService._build_outsource_receipt_line_detail)
    assert " or 0" not in outsource_src
    assert ' or ""' not in outsource_src
    assert " or ''" not in outsource_src

    # 生成对账单时允许复制来源行、来源单据上已经保存的税率列。这里不重算税额。
    save_fns = (
        copy_statement_line_tax_from_stored_source,
        _fill_sales_delivery_line_tax,
        _fill_sales_delivery_header_tax,
        _fill_purchase_receipt_line_tax,
        _fill_purchase_receipt_header_tax,
    )
    for fn in save_fns:
        source = inspect.getsource(fn)
        assert "*" not in source
        assert "quantize" not in source
        assert "calc_" not in source
        if fn is not copy_statement_line_tax_from_stored_source:
            assert "line_tax_from_stored_columns" in source

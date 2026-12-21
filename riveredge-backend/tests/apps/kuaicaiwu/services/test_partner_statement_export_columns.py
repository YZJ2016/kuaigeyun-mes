from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from openpyxl import load_workbook

from apps.kuaicaiwu.services.partner_statement_service import PartnerStatementService


def _statement(**overrides):
    row = dict(
        id=11,
        tenant_id=1,
        statement_code="PS-11",
        company_name="本公司",
        partner_name="客户甲",
        partner_type="Customer",
        statement_period="2026-12",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
        status="Draft",
        opening_balance=Decimal("10"),
        debit_total=Decimal("20"),
        credit_total=Decimal("5"),
        closing_balance=Decimal("25"),
        transaction_details={"summary": {
            "opening_balance": 10,
            "debit_total": 20,
            "credit_total": 5,
            "closing_balance": 25,
        }},
        notes=None,
    )
    row.update(overrides)
    return SimpleNamespace(**row)


def _stored_row(**overrides):
    row = dict(
        id=1,
        sort_index=1,
        line_kind="material",
        source_doc_type="sales_delivery",
        source_doc_id=9,
        source_line_id=91,
        doc_code="SD-9",
        doc_date=date(2026, 12, 8),
        doc_type_label="销售出库",
        material_id=3,
        material_code="M-01",
        material_name="物料甲",
        material_spec=None,
        unit="PCS",
        quantity=Decimal("2"),
        amount_basis="tax_inclusive",
        tax_rate=None,
        untaxed_amount=None,
        tax_amount=None,
        doc_amount=Decimal("30"),
        prior_stated_amount=Decimal("0"),
        statement_amount=Decimal("30"),
        remaining_amount=Decimal("0"),
        invoice_occupied_amount=Decimal("0"),
        invoiceable_amount=Decimal("30"),
        debit=Decimal("30"),
        credit=Decimal("0"),
        is_read_only=False,
        reconciliation_complete=False,
        line_snapshot={
            "customer_order_no": "CO-88",
            "unit_price": 15,
            "quantity": 2,
            "material_code": "M-01",
        },
    )
    row.update(overrides)
    return SimpleNamespace(**row)


@pytest.mark.asyncio
async def test_excel_and_html_export_material_columns_from_stored_snapshot(monkeypatch):
    stored = [_stored_row()]

    async def _stored_rows(self, tenant_id, statement_id):
        return stored

    monkeypatch.setattr(
        "apps.kuaicaiwu.services.partner_statement_line_service.PartnerStatementLineService.stored_tax_rows",
        _stored_rows,
    )
    svc = PartnerStatementService()
    statement = _statement()
    stream = await svc.export_excel(statement)
    wb = load_workbook(stream)
    ws = wb.active
    headers = [ws.cell(10, col).value for col in range(1, 9)]
    assert headers == ["日期", "单据类型", "单号", "客户订单号", "物料号码", "数量", "单价", "总价"]
    assert ws.cell(11, 4).value == "CO-88"
    assert ws.cell(11, 5).value == "M-01"
    assert ws.cell(11, 6).value == 2
    assert ws.cell(11, 7).value == 15
    assert ws.cell(11, 8).value == 30
    values = [ws.cell(10, col).value for col in range(1, 13)]
    assert "摘要" not in values
    assert "借方" not in values
    assert "贷方" not in values
    assert ws["A7"].value == "期初余额"
    assert ws["C7"].value == "本期借方"
    assert ws["E7"].value == "本期贷方"
    assert ws["G7"].value == "期末余额"

    html = await svc.render_html(statement)
    assert "客户订单号" in html
    assert "物料号码" in html
    assert "CO-88" in html
    assert "M-01" in html
    assert "摘要" not in html
    assert ">借方<" not in html
    assert ">贷方<" not in html
    assert "期初余额" in html
    assert "本期借方" in html
    assert "期末余额" in html


@pytest.mark.asyncio
async def test_supplier_export_uses_purchase_order_code(monkeypatch):
    stored = [_stored_row(
        source_doc_type="purchase_receipt",
        doc_type_label="采购入库",
        line_snapshot={
            "purchase_order_code": "PO-77",
            "unit_price": 8,
            "material_code": "M-02",
        },
        material_code="M-02",
    )]

    async def _stored_rows(self, tenant_id, statement_id):
        return stored

    monkeypatch.setattr(
        "apps.kuaicaiwu.services.partner_statement_line_service.PartnerStatementLineService.stored_tax_rows",
        _stored_rows,
    )
    svc = PartnerStatementService()
    statement = _statement(partner_type="Supplier", partner_name="供应商乙")
    stream = await svc.export_excel(statement)
    wb = load_workbook(stream)
    ws = wb.active
    assert ws.cell(10, 4).value == "采购订单号"
    assert ws.cell(11, 4).value == "PO-77"

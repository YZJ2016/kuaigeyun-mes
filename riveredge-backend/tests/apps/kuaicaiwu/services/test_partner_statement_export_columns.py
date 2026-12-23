from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from openpyxl import load_workbook

from apps.kuaicaiwu.services.partner_statement_service import PartnerStatementService
from infra.services.business_config_service import BusinessConfigService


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
        transaction_details={
            "amount_basis": "tax_inclusive",
            "summary": {
                "opening_balance": 10,
                "debit_total": 20,
                "credit_total": 5,
                "closing_balance": 25,
            },
        },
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
        material_spec="规格A",
        unit="PCS",
        quantity=Decimal("2.5"),
        amount_basis="tax_inclusive",
        tax_rate=Decimal("13"),
        untaxed_amount=Decimal("20.125"),
        tax_amount=Decimal("2.625"),
        doc_amount=Decimal("22.75"),
        prior_stated_amount=Decimal("0"),
        statement_amount=Decimal("22.75"),
        remaining_amount=Decimal("0"),
        invoice_occupied_amount=Decimal("0"),
        invoiceable_amount=Decimal("22.75"),
        debit=Decimal("22.75"),
        credit=Decimal("0"),
        is_read_only=False,
        reconciliation_complete=False,
        line_snapshot={
            "customer_order_no": "CO-88",
            "order_code": "SO-999",
            "summary": "销售出库摘要",
            "unit_price": 11.1234,
            "unit_price_incl": 11.1234,
            "unit_price_excl": 10.0123,
            "amount_including_tax": 22.75,
        },
    )
    row.update(overrides)
    return SimpleNamespace(**row)


def _mock_export_dependencies(monkeypatch, stored):
    async def _stored_rows(self, tenant_id, statement_id):
        return stored

    async def _quantity_places(self, tenant_id):
        return 2

    async def _price_places(self, tenant_id):
        return 4

    async def _amount_places(self, tenant_id):
        return 3

    monkeypatch.setattr(
        "apps.kuaicaiwu.services.partner_statement_line_service.PartnerStatementLineService.stored_tax_rows",
        _stored_rows,
    )
    monkeypatch.setattr(BusinessConfigService, "get_quantity_decimal_places", _quantity_places)
    monkeypatch.setattr(BusinessConfigService, "get_price_decimal_places", _price_places)
    monkeypatch.setattr(BusinessConfigService, "get_amount_decimal_places", _amount_places)


@pytest.mark.asyncio
async def test_customer_excel_and_html_use_simplified_dual_price_columns(monkeypatch):
    _mock_export_dependencies(monkeypatch, [_stored_row()])
    svc = PartnerStatementService()
    statement = _statement()

    stream = await svc.export_excel(statement)
    ws = load_workbook(stream).active
    headers = [ws.cell(7, col).value for col in range(1, 12)]
    assert headers == [
        "日期", "单号", "物料名称", "规格", "出库数量",
        "含税单价", "未税单价", "不含税金额", "税额", "价税合计", "客户订单号",
    ]
    values = [ws.cell(8, col).value for col in range(1, 12)]
    assert values == [
        "2026-12-08", "SD-9", "物料甲", "规格A", 2.5,
        11.1234, 10.0123, 20.125, 2.625, 22.75, "CO-88",
    ]
    assert ws.cell(9, 1).value == "合计"
    assert ws.cell(9, 5).value == 2.5
    assert ws.cell(9, 10).value == 22.75
    assert ws.cell(8, 5).number_format == "0.00"
    assert ws.cell(8, 6).number_format == "0.0000"
    assert ws.cell(8, 10).number_format == "0.000"

    all_values = {
        cell.value
        for row in ws.iter_rows()
        for cell in row
        if isinstance(cell.value, str)
    }
    assert "物料号码" not in all_values
    assert "摘要" not in all_values
    assert not any("期初余额" in value or "期末余额" in value or "金额口径" in value for value in all_values)

    html = await svc.render_html(statement)
    assert "客户订单号" in html
    assert "出库数量" in html
    assert "含税单价" in html
    assert "未税单价" in html
    assert "物料号码" not in html
    assert "摘要" not in html
    assert "CO-88" in html
    assert "SO-999" not in html
    assert "规格A" in html
    assert ">2.50</td>" in html
    assert ">11.1234</td>" in html
    assert ">22.750</td>" in html
    assert "合计" in html
    assert "期初余额" not in html
    assert "本期借方" not in html
    assert "本期贷方" not in html
    assert "期末余额" not in html
    assert "金额口径" not in html


@pytest.mark.asyncio
async def test_customer_export_does_not_treat_sales_order_code_as_customer_order_no(monkeypatch):
    row = _stored_row(
        line_snapshot={
            "order_code": "SO-999",
            "unit_price": 11.1234,
            "unit_price_incl": 11.1234,
            "unit_price_excl": 10.0123,
            "amount_including_tax": 22.75,
        }
    )
    _mock_export_dependencies(monkeypatch, [row])
    svc = PartnerStatementService()

    stream = await svc.export_excel(_statement())
    ws = load_workbook(stream).active
    assert ws.cell(8, 11).value in (None, "")

    html = await svc.render_html(_statement())
    assert "SO-999" not in html


@pytest.mark.asyncio
async def test_supplier_and_outsource_export_keep_summary_tail(monkeypatch):
    stored = [_stored_row(
        source_doc_type="purchase_receipt",
        doc_type_label="采购入库",
        material_name="采购物料",
        line_snapshot={
            "summary": "采购入库摘要",
            "unit_price": 10.0123,
            "display_unit_price": 11.1234,
            "amount_including_tax": 22.75,
        },
    )]
    _mock_export_dependencies(monkeypatch, stored)
    svc = PartnerStatementService()

    supplier_ws = load_workbook(
        await svc.export_excel(_statement(partner_type="Supplier", partner_name="供应商乙"))
    ).active
    assert [supplier_ws.cell(7, col).value for col in range(5, 12)] == [
        "采购数量", "采购单价", "未税单价", "不含税金额", "税额", "价税合计", "摘要",
    ]
    assert supplier_ws.cell(8, 11).value == "采购入库摘要"

    outsource_ws = load_workbook(
        await svc.export_excel(_statement(partner_type="Outsource", partner_name="外协商丙"))
    ).active
    assert [outsource_ws.cell(7, col).value for col in range(5, 7)] == ["外协数量", "外协单价"]
    assert outsource_ws.cell(7, 11).value == "摘要"
    assert outsource_ws.cell(8, 11).value == "采购入库摘要"

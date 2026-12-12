"""财务应收/应付/进销项发票/往来对账统一打印：模板映射与预设可渲染性。"""

from jinja2 import Environment

from apps.kuaizhizao.print.preset_templates import KUAIZHIZAO_PRESET_PRINT_TEMPLATES
from apps.kuaizhizao.services.print_service import DocumentPrintService

FINANCE_DOCUMENT_TYPES = {
    "receivable": "RECEIVABLE_PRINT",
    "payable": "PAYABLE_PRINT",
    "purchase_invoice": "PURCHASE_INVOICE_PRINT",
    "sales_invoice": "SALES_INVOICE_PRINT",
    "partner_statement": "PARTNER_STATEMENT_PRINT",
}

_PRESET_CODES = {
    str(item.get("code") or "").strip().upper() for item in KUAIZHIZAO_PRESET_PRINT_TEMPLATES
}


def test_document_template_codes_cover_finance_documents():
    for document_type, code in FINANCE_DOCUMENT_TYPES.items():
        assert DocumentPrintService.DOCUMENT_TEMPLATE_CODES.get(document_type) == code


def test_finance_presets_registered_with_matching_document_type():
    by_code = {str(item.get("code") or "").strip().upper(): item for item in KUAIZHIZAO_PRESET_PRINT_TEMPLATES}
    for document_type, code in FINANCE_DOCUMENT_TYPES.items():
        assert code in _PRESET_CODES, f"缺少预设模板 {code}"
        item = by_code[code]
        assert (item.get("config") or {}).get("document_type") == document_type
        assert item.get("is_active") is True
        assert item.get("is_default") is True


def _render(content: str, data: dict) -> str:
    env = Environment(autoescape=False)
    return env.from_string(content).render(**data)


def test_finance_presets_render_with_loader_shaped_data():
    by_code = {str(item.get("code") or "").strip().upper(): item for item in KUAIZHIZAO_PRESET_PRINT_TEMPLATES}
    common = {
        "code": "TEST-001",
        "site_name": "测试站点",
        "print_time": "2026-01-01 10:00:00",
        "notes": "备注",
    }
    invoice_item = {
        "item_name": "钢板",
        "spec_model": "Q235",
        "unit": "张",
        "quantity": "1.00",
        "unit_price": "100.00",
        "amount": "100.00",
        "tax_rate": "13",
        "tax_amount": "13.00",
    }
    statement_item = {
        "date": "2026-01-01",
        "doc_type": "销售出库",
        "doc_code": "XSCK-1",
        "summary": "摘要",
        "debit": "100.00",
        "credit": "0.00",
        "balance": "100.00",
    }
    cases = {
        "RECEIVABLE_PRINT": {**common, "items": []},
        "PAYABLE_PRINT": {**common, "items": []},
        "PURCHASE_INVOICE_PRINT": {**common, "items": [invoice_item], "total_amount": "113.00"},
        "SALES_INVOICE_PRINT": {**common, "items": [invoice_item], "total_amount": "113.00"},
        "PARTNER_STATEMENT_PRINT": {
            **common,
            "items": [statement_item],
            "closing_balance": "100.00",
        },
    }
    for code, data in cases.items():
        html = _render(by_code[code]["content"], data)
        assert "测试站点" in html
        assert "TEST-001" in html
    invoice_html = _render(by_code["SALES_INVOICE_PRINT"]["content"], cases["SALES_INVOICE_PRINT"])
    assert "钢板" in invoice_html
    statement_html = _render(
        by_code["PARTNER_STATEMENT_PRINT"]["content"], cases["PARTNER_STATEMENT_PRINT"]
    )
    assert "XSCK-1" in statement_html

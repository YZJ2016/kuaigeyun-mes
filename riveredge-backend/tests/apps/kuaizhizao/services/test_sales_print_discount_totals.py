"""销售订单与销售合同打印：价税合计、优惠、已落库净额，以及旧预设合计补丁。"""

import copy
from decimal import Decimal
from types import SimpleNamespace

from apps.kuaizhizao.print.designer_presets import (
    SALES_PRINT_TOTALS_TEXT,
    build_designer_schema,
    build_sales_contract_general_schema,
)
from apps.kuaizhizao.print.designer_presets import DOCUMENT_LAYOUTS
from apps.kuaizhizao.print.red_voucher_presets import recompile_designer_schema
from apps.kuaizhizao.services.print_service import sum_sales_line_tax_inclusive_amount
from apps.kuaizhizao.services.print_template_presets import patch_sales_print_discount_totals
from core.services.print.template_renderer import render_jinja_template
from core.utils.amount_precision import format_business_amount
from core.utils.amount_uppercase_cn import (
    amount_to_cn_uppercase,
    enrich_print_amount_uppercase_fields,
)


def _line(amount, tax_rate) -> SimpleNamespace:
    return SimpleNamespace(total_amount=Decimal(amount), tax_rate=Decimal(tax_rate))


def _print_amounts(lines, *, price_type: str, discount, total_amount):
    """价税合计来自明细；优惠和总额用调用方给出的已落库值，不再用总额减一次优惠。"""
    tax_inclusive = sum_sales_line_tax_inclusive_amount(
        lines,
        price_type=price_type,
        amount_places=2,
    )
    payload = {
        "tax_inclusive_amount": format_business_amount(tax_inclusive, 2),
        "discount_amount": format_business_amount(discount, 2),
        "total_amount": format_business_amount(total_amount, 2),
        "currency_code": "CNY",
    }
    enrich_print_amount_uppercase_fields(payload)
    return tax_inclusive, payload


def test_sales_print_amounts_no_discount_tax_inclusive():
    tax_inclusive, payload = _print_amounts(
        [_line("60", "13"), _line("40", "13")],
        price_type="tax_inclusive",
        discount="0",
        total_amount="100",
    )
    assert tax_inclusive == Decimal("100.00")
    assert payload["discount_amount"] == "0.00"
    assert Decimal(payload["tax_inclusive_amount"]) == Decimal(payload["total_amount"])
    assert payload["total_amount_uppercase"] == amount_to_cn_uppercase(payload["total_amount"])


def test_sales_print_amounts_with_discount_tax_inclusive():
    tax_inclusive, payload = _print_amounts(
        [_line("113", "13")],
        price_type="tax_inclusive",
        discount="13",
        total_amount="100",
    )
    assert tax_inclusive == Decimal("113.00")
    assert tax_inclusive - Decimal(payload["discount_amount"]) == Decimal(payload["total_amount"])
    assert payload["total_amount_uppercase"] == "壹佰元整"
    assert payload["total_amount_uppercase"].count("元") == 1


def test_sales_print_amounts_no_discount_tax_exclusive():
    tax_inclusive, payload = _print_amounts(
        [_line("100", "13")],
        price_type="tax_exclusive",
        discount="0",
        total_amount="113",
    )
    assert tax_inclusive == Decimal("113.00")
    assert tax_inclusive != Decimal("100")
    assert Decimal(payload["tax_inclusive_amount"]) == Decimal(payload["total_amount"])
    assert payload["total_amount_uppercase"] == amount_to_cn_uppercase("113")


def test_sales_print_amounts_with_discount_tax_exclusive():
    tax_inclusive, payload = _print_amounts(
        [_line("100", "13"), _line("50", "13")],
        price_type="tax_exclusive",
        discount="9.50",
        total_amount="160",
    )
    assert tax_inclusive == Decimal("169.50")
    assert tax_inclusive != Decimal("150")
    assert tax_inclusive - Decimal(payload["discount_amount"]) == Decimal(payload["total_amount"])
    assert payload["total_amount_uppercase"] == amount_to_cn_uppercase("160")


def test_sales_print_tax_inclusive_does_not_reverse_from_net_plus_discount():
    tax_inclusive, payload = _print_amounts(
        [_line("200", "13")],
        price_type="tax_inclusive",
        discount="10",
        total_amount="50",
    )
    assert tax_inclusive == Decimal("200.00")
    assert Decimal(payload["total_amount"]) == Decimal("50")
    assert tax_inclusive != Decimal(payload["total_amount"]) + Decimal(payload["discount_amount"])
    assert payload["total_amount_uppercase"] == amount_to_cn_uppercase("50")


def _render(schema: dict, data: dict) -> str:
    compiled = recompile_designer_schema(schema)
    return render_jinja_template(compiled, data)


def _sample_print_data() -> dict:
    data = {
        "total_quantity": "2",
        "tax_inclusive_amount": "113.00",
        "discount_amount": "13.00",
        "total_amount": "100.00",
        "currency_code": "CNY",
    }
    enrich_print_amount_uppercase_fields(data)
    return data


def test_legacy_sales_totals_patched_then_rendered_once():
    data = _sample_print_data()
    schema = {
        "version": "v1",
        "pageSize": "A4",
        "blocks": [
            {
                "type": "text",
                "content": "总数量：{{ total_quantity | number }}    总金额：{{ total_amount | money }}",
            },
            {
                "type": "text",
                "content": "总金额（大写）：{{ total_amount_uppercase }}元",
            },
        ],
    }
    before = _render(schema, data)
    assert "价税合计" not in before
    assert "优惠" not in before
    assert before.count("元") == 2

    assert patch_sales_print_discount_totals(schema) is True
    after = _render(schema, data)
    assert "价税合计" in after
    assert "113.00" in after
    assert "优惠" in after
    assert "13.00" in after
    assert "100.00" in after
    assert after.count("元") == 1
    assert "圆" not in after
    assert schema["blocks"][0]["content"] == SALES_PRINT_TOTALS_TEXT
    assert "元" not in schema["blocks"][1]["content"]
    assert "圆" not in schema["blocks"][1]["content"]


def test_legacy_sales_contract_totals_patched():
    schema = {
        "version": "v1",
        "blocks": [
            {
                "type": "text",
                "content": "总数量：{{ total_quantity | number }}    合同总额：{{ total_amount | money }}",
            },
            {
                "type": "text",
                "content": "合同总额（大写）：{{ total_amount_uppercase }}圆",
            },
        ],
    }
    assert patch_sales_print_discount_totals(schema) is True
    assert schema["blocks"][0]["content"] == SALES_PRINT_TOTALS_TEXT
    assert schema["blocks"][1]["content"] == "合同总额（大写）：{{ total_amount_uppercase }}"


def test_template_that_already_has_discount_fields_is_unchanged():
    schema = {
        "version": "v1",
        "blocks": [
            {
                "type": "text",
                "content": "价税合计：{{ tax_inclusive_amount | money }}    优惠：{{ discount_amount | money }}    总额：{{ total_amount | money }}（手写）",
            },
            {
                "type": "text",
                "content": "大写：{{ total_amount_uppercase }}元",
            },
        ],
    }
    snapshot = copy.deepcopy(schema)
    compiled_before = recompile_designer_schema(schema)
    assert patch_sales_print_discount_totals(schema) is False
    assert schema == snapshot
    assert recompile_designer_schema(schema) == compiled_before


def test_new_sales_presets_already_show_three_amounts_without_extra_currency_unit():
    order_schema = build_designer_schema(DOCUMENT_LAYOUTS["sales_order"])
    contract_schema = build_sales_contract_general_schema()
    for schema in (order_schema, contract_schema):
        snapshot = copy.deepcopy(schema)
        assert patch_sales_print_discount_totals(schema) is False
        assert schema == snapshot
    order_text = "\n".join(
        block["content"]
        for block in order_schema["blocks"]
        if isinstance(block, dict) and block.get("type") == "text"
    )
    contract_text = "\n".join(
        block["content"]
        for block in contract_schema["blocks"]
        if isinstance(block, dict) and block.get("type") == "text"
    )
    assert "价税合计" in order_text and "优惠" in order_text
    assert "价税合计" in contract_text and "优惠" in contract_text
    assert "总额（大写）：{{ total_amount_uppercase }}" in order_text
    assert "合同总额（大写）：{{ total_amount_uppercase }}" in contract_text
    for text in (order_text, contract_text):
        uppercase_lines = [line for line in text.splitlines() if "total_amount_uppercase" in line]
        assert uppercase_lines
        for line in uppercase_lines:
            assert "元" not in line
            assert "圆" not in line

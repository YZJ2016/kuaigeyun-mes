"""采购订单打印：不含税金额列宽、费用区条件，以及付款类页眉打印次数。"""

from apps.kuaizhizao.print.designer_presets import (
    PURCHASE_ORDER_PRINT_TOTALS,
    build_designer_schema_for_document_type,
    compile_designer_schema,
)
from apps.kuaizhizao.services.print_template_presets import (
    patch_print_count_header,
    patch_purchase_order_print_fee_section,
    patch_purchase_order_print_tax_inclusive_amount,
)


def test_purchase_order_print_widens_tax_exclusive_and_wraps_fees():
    schema = build_designer_schema_for_document_type("purchase_order")
    assert patch_purchase_order_print_fee_section(schema) is False
    assert patch_purchase_order_print_tax_inclusive_amount(schema) is True
    assert patch_purchase_order_print_tax_inclusive_amount(schema) is False

    html = compile_designer_schema(schema)
    assert 'width:28mm' in html
    assert PURCHASE_ORDER_PRINT_TOTALS in html
    start = html.index("{% if fee_details %}")
    end = html.index("{% endif %}", start)
    section = html[start:end]
    assert "费用类型" in section
    assert "承担方" in section
    assert "fee_details" in section


def test_print_count_header_only_for_payment_application_and_other_expense():
    payment = compile_designer_schema(build_designer_schema_for_document_type("payment_application"))
    expense = compile_designer_schema(build_designer_schema_for_document_type("other_expense"))
    sales = compile_designer_schema(build_designer_schema_for_document_type("sales_order"))
    assert "打印次数" in payment
    assert "打印次数" in expense
    assert "打印次数" not in sales
    assert patch_print_count_header(
        build_designer_schema_for_document_type("payment_application")
    ) is False

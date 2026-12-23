"""客户订单号：规范化、显式标记与行继承（契约抽检，不连库）。"""

from apps.kuaizhizao.services.sales_order_service import (
    _customer_order_no_effective_value,
    _customer_order_no_storage_values,
    _normalize_customer_order_no,
)
from apps.kuaizhizao.services.warehouse_service import (
    _customer_order_no_from_so_item,
    _normalize_customer_order_no_text,
)


def test_normalize_customer_order_no_strips_and_empty_to_none():
    assert _normalize_customer_order_no("  PO-1001  ") == "PO-1001"
    assert _normalize_customer_order_no("") is None
    assert _normalize_customer_order_no(None) is None
    assert _normalize_customer_order_no_text("  x ") == "x"


def test_customer_order_no_storage_marks_explicit_and_inherited_lines():
    assert _customer_order_no_storage_values(" LINE-PO ", "HDR-PO") == ("LINE-PO", True)
    assert _customer_order_no_storage_values(None, " HDR-PO ") == ("HDR-PO", False)
    assert _customer_order_no_storage_values("   ", "HDR-PO") == ("HDR-PO", False)


def test_customer_order_no_effective_value_uses_marker_not_value_equality():
    assert _customer_order_no_effective_value("HDR-PO", "HDR-PO", True) == "HDR-PO"
    assert _customer_order_no_effective_value("OLD-PO", "HDR-PO", False) == "HDR-PO"
    assert _customer_order_no_effective_value("LINE-PO", "HDR-PO", True) == "LINE-PO"


def test_customer_order_no_from_so_item_uses_explicit_line_only():
    explicit = type(
        "Item",
        (),
        {"customer_order_no": "LINE-PO", "customer_order_no_is_explicit": True},
    )()
    inherited_equal_value = type(
        "Item",
        (),
        {"customer_order_no": "HDR-PO", "customer_order_no_is_explicit": False},
    )()
    inherited_stale_value = type(
        "Item",
        (),
        {"customer_order_no": "OLD-PO", "customer_order_no_is_explicit": False},
    )()

    assert _customer_order_no_from_so_item(explicit, "HDR-PO") == "LINE-PO"
    assert _customer_order_no_from_so_item(inherited_equal_value, "HDR-PO") == "HDR-PO"
    assert _customer_order_no_from_so_item(inherited_stale_value, "HDR-PO") == "HDR-PO"

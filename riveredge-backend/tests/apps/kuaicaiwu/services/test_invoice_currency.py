"""发票币种默认：请求值、唯一源单、否则 CNY。"""

from apps.kuaicaiwu.services.invoice_currency import (
    DEFAULT_INVOICE_CURRENCY,
    normalize_invoice_currency,
    resolve_invoice_currency,
    unique_invoice_currency,
)


def test_normalize_invoice_currency_strips_and_uppercases():
    assert normalize_invoice_currency(" usd ") == "USD"
    assert normalize_invoice_currency("") is None
    assert normalize_invoice_currency(None) is None


def test_unique_invoice_currency_requires_one_value():
    assert unique_invoice_currency(["USD", "usd", None]) == "USD"
    assert unique_invoice_currency(["USD", "CNY"]) is None
    assert unique_invoice_currency([None, ""]) is None


def test_resolve_invoice_currency_prefers_request_then_unique_source_then_cny():
    assert resolve_invoice_currency("eur", ["USD"]) == "EUR"
    assert resolve_invoice_currency(None, ["USD", "usd"]) == "USD"
    assert resolve_invoice_currency("", ["USD", "CNY"]) == DEFAULT_INVOICE_CURRENCY
    assert resolve_invoice_currency(None, []) == DEFAULT_INVOICE_CURRENCY

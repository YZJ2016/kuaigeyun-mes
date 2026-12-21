"""销售预测转销售订单的客户带出规则（spec 396）。"""

from types import SimpleNamespace

from apps.kuaizhizao.services.sales_forecast_push import (
    resolve_forecast_lines_customer,
)


def _line(customer_id=None, customer_name=None):
    return SimpleNamespace(customer_id=customer_id, customer_name=customer_name)


def test_single_forecast_customer_carried():
    lines = [_line(customer_id=7, customer_name="甲客户"), _line(customer_id=7, customer_name="甲客户")]
    assert resolve_forecast_lines_customer(lines) == (7, "甲客户")


def test_same_customer_across_forecasts_carried():
    lines = [
        _line(customer_id=3, customer_name="乙客户"),
        _line(customer_id=3, customer_name=None),
    ]
    assert resolve_forecast_lines_customer(lines) == (3, "乙客户")


def test_different_customers_not_defaulted_to_first():
    lines = [_line(customer_id=1, customer_name="甲"), _line(customer_id=2, customer_name="乙")]
    assert resolve_forecast_lines_customer(lines) is None


def test_missing_customer_leaves_empty():
    assert resolve_forecast_lines_customer([_line(), _line()]) is None
    # 一张有客户一张没客户也视为不一致，不默认取有值的那张
    assert resolve_forecast_lines_customer(
        [_line(customer_id=1, customer_name="甲"), _line()]
    ) is None

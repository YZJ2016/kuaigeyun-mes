"""spec 333/344 回归测试。

- 333：销售订单开口行创建需求计算须引用存在的 SalesOrderItem 明细模型，
  不再因 `from ...sales_order import SalesOrderItem` 抛 ImportError。
- 344：报价单 / 销售订单明细录入价税合计后保存保留录入值；
  未传金额时仍按 数量×单价×税率 正算。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock

import pytest

from apps.kuaizhizao.schemas.demand_computation import (
    CreateComputationFromPullLinesRequest,
    PullLineSelection,
)
from apps.kuaizhizao.schemas.quotation import QuotationItemCreate
from apps.kuaizhizao.schemas.sales_order import SalesOrderItemCreate
from apps.kuaizhizao.services.demand_computation_service import DemandComputationService
from apps.kuaizhizao.services.quotation_service import QuotationService
from apps.kuaizhizao.services.sales_order_service import SalesOrderService
from infra.exceptions.exceptions import BusinessLogicError


# ---------- spec 333 ----------


@pytest.mark.asyncio
async def test_pull_lines_sales_order_reads_sales_order_item_model(monkeypatch):
    """销售订单明细模型须能取到；行不存在时报业务错而非 ImportError。"""
    from apps.kuaizhizao.models.sales_order_item import SalesOrderItem

    monkeypatch.setattr(
        SalesOrderItem, "get_or_none", AsyncMock(return_value=None)
    )
    req = CreateComputationFromPullLinesRequest(
        source_kind="sales_order",
        lines=[PullLineSelection(line_id=123, quantity=1)],
    )
    svc = DemandComputationService()
    with pytest.raises(BusinessLogicError, match="销售订单行不存在"):
        await svc.create_from_pull_lines(tenant_id=1, request=req, created_by=1)


# ---------- spec 344 ----------


def _quotation_item(**overrides) -> QuotationItemCreate:
    data = {
        "material_id": 1,
        "material_code": "MAT-1",
        "material_name": "物料一",
        "material_unit": "个",
        "quote_quantity": Decimal("72"),
        "unit_price": Decimal("305.5556"),
        "tax_rate": Decimal("13"),
    }
    data.update(overrides)
    return QuotationItemCreate(**data)


def _sales_item(**overrides) -> SalesOrderItemCreate:
    data = {
        "material_id": 1,
        "material_code": "MAT-1",
        "material_name": "物料一",
        "material_unit": "个",
        "required_quantity": Decimal("72"),
        "unit_price": Decimal("305.5556"),
        "tax_rate": Decimal("13"),
        "delivery_date": date(2026, 1, 1),
    }
    data.update(overrides)
    return SalesOrderItemCreate(**data)


def test_quotation_preserves_entered_total_amount():
    """录入价税合计 8500.32（与单价×数量有分差）时，保存值与录入一致。"""
    row = QuotationService._process_quotation_item_pricing(
        _quotation_item(total_amount=Decimal("8500.32")),
        {},
        price_type="tax_inclusive",
        line_inclusive_fn=QuotationService._quotation_line_inclusive_amount,
    )
    assert row["total_amount"] == Decimal("8500.32")


def test_quotation_recomputes_when_no_entered_total():
    """未传金额时仍按 数量×单价 正算价税合计。"""
    item = _quotation_item()
    row = QuotationService._process_quotation_item_pricing(
        item,
        {},
        price_type="tax_inclusive",
        line_inclusive_fn=QuotationService._quotation_line_inclusive_amount,
    )
    expected = QuotationService._quotation_line_inclusive_amount(
        item.quote_quantity, item.unit_price, item.tax_rate, "tax_inclusive"
    )
    assert row["total_amount"] == expected


def test_sales_order_preserves_entered_item_amount():
    """销售订单明细录入价税合计后落行值不变（含税价类）。"""
    row = SalesOrderService._process_sales_order_item_pricing(
        _sales_item(item_amount=Decimal("8500.32")),
        {},
        money_fn=SalesOrderService._money,
        price_type="tax_inclusive",
    )
    assert row["_item_amount"] == Decimal("8500.32")


def test_sales_order_recomputes_when_no_entered_amount():
    """未传 item_amount 时仍按单价正算。"""
    item = _sales_item()
    row = SalesOrderService._process_sales_order_item_pricing(
        item,
        {},
        money_fn=SalesOrderService._money,
        price_type="tax_inclusive",
    )
    from apps.kuaizhizao.utils.sales_price_amount import calc_sales_line_amounts

    _, _, incl = calc_sales_line_amounts(
        item.required_quantity, item.unit_price, item.tax_rate, "tax_inclusive"
    )
    assert row["_item_amount"] == SalesOrderService._money(incl)

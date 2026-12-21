"""付款申请行：采购订单预付款按行价税合计权重分摊到各明细行。"""

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from apps.kuaizhizao.services.payment_application_line_materials import (
    lines_from_purchase_order_items,
)

_AMOUNT_PLACES_PATCH = (
    "infra.services.business_config_service.BusinessConfigService.get_amount_decimal_places"
)


@pytest.mark.asyncio
async def test_prepayment_from_po_allocates_to_item_lines():
    order = SimpleNamespace(id=99, order_code="CG202611050005")
    with (
        patch(
            "apps.kuaizhizao.models.purchase_order.PurchaseOrderItem.filter",
        ) as mock_filter,
        patch(_AMOUNT_PLACES_PATCH, new=AsyncMock(return_value=2)),
    ):
        mock_filter.return_value.order_by.return_value.all = AsyncMock(
            return_value=[
                SimpleNamespace(
                    id=1,
                    material_name="物料A",
                    material_spec="S1",
                    ordered_quantity=100,
                    unit="件",
                    total_price=Decimal("5000"),
                ),
                SimpleNamespace(
                    id=2,
                    material_name="物料B",
                    material_spec="S2",
                    ordered_quantity=100,
                    unit="件",
                    total_price=Decimal("5000"),
                ),
            ]
        )
        lines = await lines_from_purchase_order_items(
            tenant_id=1,
            order=order,
            request_amount=Decimal("10000"),
            line_kind="prepayment",
        )

    assert len(lines) == 2
    for line, item_id in zip(lines, (1, 2)):
        assert line.source_id == 99
        assert line.source_code == "CG202611050005"
        assert line.request_amount == Decimal("5000")
        assert line.source_line_id == item_id


@pytest.mark.asyncio
async def test_prepayment_from_po_uses_line_gross_for_mixed_tax_rates():
    """spec 378：同一订单税率不同的行，各行申请金额等于该行自己的价税合计。"""
    order = SimpleNamespace(
        id=99,
        order_code="CG202612200001",
        price_type="tax_exclusive",
        tax_rate=Decimal("0.13"),
    )
    with (
        patch(
            "apps.kuaizhizao.models.purchase_order.PurchaseOrderItem.filter",
        ) as mock_filter,
        patch(_AMOUNT_PLACES_PATCH, new=AsyncMock(return_value=2)),
    ):
        mock_filter.return_value.order_by.return_value.all = AsyncMock(
            return_value=[
                SimpleNamespace(
                    id=1,
                    material_name="物料A",
                    material_spec="S1",
                    ordered_quantity=10,
                    unit="件",
                    unit_price=Decimal("100"),
                    display_unit_price=None,
                    total_price=Decimal("1000"),
                    tax_rate=Decimal("13"),
                ),
                SimpleNamespace(
                    id=2,
                    material_name="物料B",
                    material_spec="S2",
                    ordered_quantity=10,
                    unit="件",
                    unit_price=Decimal("100"),
                    display_unit_price=None,
                    total_price=Decimal("1000"),
                    tax_rate=Decimal("0"),
                ),
            ]
        )
        lines = await lines_from_purchase_order_items(
            tenant_id=1,
            order=order,
            request_amount=Decimal("2130"),
            line_kind="prepayment",
        )

    assert len(lines) == 2
    # 行 A 价税合计 1130（13%），行 B 价税合计 1000（0%）；按未税权重会摊成 1065/1065
    assert lines[0].request_amount == Decimal("1130")
    assert lines[1].request_amount == Decimal("1000")
    assert sum(line.request_amount for line in lines) == Decimal("2130")

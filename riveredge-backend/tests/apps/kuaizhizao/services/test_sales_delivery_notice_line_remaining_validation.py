"""销售出库保存时按发货通知行重算剩余可出库数量。"""

from decimal import Decimal
from types import SimpleNamespace

import pytest

from apps.kuaizhizao.services.warehouse_service import (
    validate_sales_delivery_notice_line_remaining_quantities,
)
from infra.exceptions.exceptions import BusinessLogicError, ValidationError


def _source(line_id: int = 11, qty: str = "10", aux: str | None = None):
    return SimpleNamespace(
        id=line_id,
        material_id=100,
        notice_quantity=Decimal(qty),
        aux_quantity=Decimal(aux) if aux is not None else None,
    )


def _delivery_line(
    qty: str,
    *,
    notice_item_id: int = 11,
    material_id: int = 100,
    aux: str | None = None,
):
    return SimpleNamespace(
        shipment_notice_item_id=notice_item_id,
        material_id=material_id,
        delivery_quantity=Decimal(qty),
        aux_quantity=Decimal(aux) if aux is not None else None,
    )


def test_split_lines_may_use_full_remaining_quantity():
    validate_sales_delivery_notice_line_remaining_quantities(
        source_by_id={11: _source(qty="10")},
        delivery_items=[_delivery_line("4"), _delivery_line("6")],
        occupied_by_line={11: Decimal("0")},
        occupied_aux_by_line={},
    )


def test_quantity_exceeding_source_minus_other_deliveries_is_rejected():
    with pytest.raises(BusinessLogicError, match="剩余可出库数量不足"):
        validate_sales_delivery_notice_line_remaining_quantities(
            source_by_id={11: _source(qty="10")},
            delivery_items=[_delivery_line("7")],
            occupied_by_line={11: Decimal("4")},
            occupied_aux_by_line={},
        )


def test_material_mismatch_is_rejected():
    with pytest.raises(ValidationError, match="物料不一致"):
        validate_sales_delivery_notice_line_remaining_quantities(
            source_by_id={11: _source()},
            delivery_items=[_delivery_line("1", material_id=101)],
            occupied_by_line={},
            occupied_aux_by_line={},
        )


def test_missing_source_line_is_rejected():
    with pytest.raises(ValidationError, match="发货通知明细不存在"):
        validate_sales_delivery_notice_line_remaining_quantities(
            source_by_id={},
            delivery_items=[_delivery_line("1")],
            occupied_by_line={},
            occupied_aux_by_line={},
        )


def test_aux_quantity_exceeding_remaining_is_rejected():
    with pytest.raises(BusinessLogicError, match="剩余可出库副数量不足"):
        validate_sales_delivery_notice_line_remaining_quantities(
            source_by_id={11: _source(qty="10", aux="5")},
            delivery_items=[_delivery_line("4", aux="3")],
            occupied_by_line={11: Decimal("4")},
            occupied_aux_by_line={11: Decimal("3")},
        )


def test_aux_quantity_within_remaining_is_allowed():
    validate_sales_delivery_notice_line_remaining_quantities(
        source_by_id={11: _source(qty="10", aux="5")},
        delivery_items=[_delivery_line("4", aux="2")],
        occupied_by_line={11: Decimal("4")},
        occupied_aux_by_line={11: Decimal("3")},
    )

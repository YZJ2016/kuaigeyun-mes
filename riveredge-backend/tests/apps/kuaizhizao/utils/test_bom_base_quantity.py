"""BOM 基准数量展开公式单元测试。"""

from decimal import Decimal

import pytest
from pydantic import ValidationError as PydanticValidationError

from apps.kuaizhizao.utils.bom_helper import (
    bom_line_unit_quantity,
    bom_line_required_quantity,
    bom_line_required_quantity_decimal,
)
from infra.exceptions.exceptions import ValidationError


def test_unit_quantity_default_base_is_one():
    assert bom_line_unit_quantity(Decimal("5")) == Decimal("5")


def test_unit_quantity_with_base_100():
    assert bom_line_unit_quantity(Decimal("5"), Decimal("100")) == Decimal("0.05")


def test_required_quantity_produce_1000_from_base_100():
    actual = bom_line_required_quantity(
        Decimal("5"),
        Decimal("100"),
        1000,
        Decimal("0"),
    )
    assert actual == Decimal("50")


def test_required_quantity_with_waste_rate():
    actual = bom_line_required_quantity(
        Decimal("5"),
        Decimal("100"),
        1000,
        Decimal("10"),
    )
    assert actual == Decimal("55.000")


def test_required_quantity_decimal_matches_float():
    dec = bom_line_required_quantity_decimal(
        Decimal("5"),
        Decimal("100"),
        Decimal("1000"),
        Decimal("10"),
    )
    assert float(dec) == pytest.approx(55.0)


def test_base_quantity_must_be_positive():
    with pytest.raises(ValidationError):
        bom_line_unit_quantity(Decimal("5"), Decimal("0"))


def test_required_quantity_preserves_six_decimal_places():
    actual = bom_line_required_quantity(
        Decimal("0.001041"),
        Decimal("1"),
        Decimal("3"),
        Decimal("0"),
    )
    assert actual == Decimal("0.003123")


def test_bom_import_schema_accepts_six_and_rejects_seven_decimal_places():
    from apps.master_data.schemas.material_schemas import BOMBatchImportItem

    item = BOMBatchImportItem(parent_code="P-1", component_code="C-1", quantity=Decimal("0.001041"))
    assert item.quantity == Decimal("0.001041")

    with pytest.raises(PydanticValidationError):
        BOMBatchImportItem(parent_code="P-1", component_code="C-1", quantity=Decimal("0.0010411"))


def test_work_order_group_allocation_preserves_six_decimal_places():
    from apps.kuaizhizao.utils.work_order_group_bom_tree import (
        allocate_suggested_quantity,
        quantize_qty,
    )

    allocated = allocate_suggested_quantity(
        Decimal("0.001041"),
        Decimal("0.003123"),
        Decimal("0.001234"),
    )
    assert allocated == Decimal("0.000411")
    assert quantize_qty(Decimal("0.001041")) == Decimal("0.001041")

def test_quantity_precision_model_metadata_and_migration_targets():
    """关键 BOM→生产/库存数量模型与 270 迁移目标保持一致，避免只改模型漏迁移。"""
    from pathlib import Path

    from apps.kuaizhizao.models.demand_computation_item import DemandComputationItem
    from apps.kuaizhizao.models.finished_goods_receipt_item import FinishedGoodsReceiptItem
    from apps.kuaizhizao.models.material_stock_movement import MaterialStockMovement
    from apps.kuaizhizao.models.outsource_order import OutsourceOrder
    from apps.kuaizhizao.models.production_inbound_notice_item import ProductionInboundNoticeItem
    from apps.kuaizhizao.models.production_picking_item import ProductionPickingItem
    from apps.kuaizhizao.models.work_order import WorkOrder
    from apps.kuaizhizao.models.work_order_bom_line import WorkOrderBomLine
    from apps.master_data.models.material import BOM
    from apps.master_data.models.material_batch import MaterialBatch

    cases = [
        (BOM, "quantity"),
        (BOM, "base_quantity"),
        (WorkOrder, "quantity"),
        (WorkOrderBomLine, "required_quantity"),
        (ProductionPickingItem, "required_quantity"),
        (ProductionPickingItem, "picked_quantity"),
        (FinishedGoodsReceiptItem, "receipt_quantity"),
        (FinishedGoodsReceiptItem, "qualified_quantity"),
        (ProductionInboundNoticeItem, "notice_quantity"),
        (OutsourceOrder, "outsource_quantity"),
        (OutsourceOrder, "received_quantity"),
        (DemandComputationItem, "required_quantity"),
        (DemandComputationItem, "net_requirement"),
        (DemandComputationItem, "suggested_work_order_quantity"),
        (DemandComputationItem, "suggested_purchase_order_quantity"),
        (MaterialBatch, "quantity"),
        (MaterialBatch, "base_quantity"),
        (MaterialBatch, "aux_quantity"),
        (MaterialStockMovement, "quantity"),
        (MaterialStockMovement, "base_quantity"),
        (MaterialStockMovement, "aux_quantity"),
    ]
    backend_root = Path(__file__).resolve().parents[4]
    migration_text = (
        backend_root
        / "migrations"
        / "models"
        / "20261212030000_bom_quantity_precision_6.py"
    ).read_text(encoding="utf-8")

    for model, field_name in cases:
        field = model._meta.fields_map[field_name]
        assert (field.max_digits, field.decimal_places) == (20, 6)
        target = f"('{model._meta.db_table}', '{field_name}')"
        assert target in migration_text

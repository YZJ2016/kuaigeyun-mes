"""采购申请→采购订单规划合并契约（无 DB）：勾选序稳定 + 供应商合并规则。"""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from apps.kuaizhizao.services.purchase_requisition_service import (
    PurchaseRequisitionService,
    _RequisitionPushPricingBatch,
)
from apps.master_data.services.partner_material_price_resolver import (
    PartnerMaterialPriceResolver,
    PartnerMaterialPriceResult,
)


def order_items_by_selected_ids(
    selected_ids: list[int],
    item_ids_present: set[int],
) -> list[int]:
    """镜像 plan_purchase_orders_from_requisition_convert 的勾选序。"""
    return [iid for iid in selected_ids if iid in item_ids_present]


def resolve_merged_header_supplier_id(line_supplier_ids: list[int]) -> int:
    """镜像规划层表头供应商：唯一有效供应商保留，否则待定(0)。"""
    unique_positive = {sid for sid in line_supplier_ids if sid > 0}
    if len(unique_positive) == 1:
        return next(iter(unique_positive))
    return 0


def test_selected_ids_order_stable_across_db_shuffle():
    selected = [30, 10, 20]
    # DB id__in 回来的集合无序
    present = {20, 30, 10}
    assert order_items_by_selected_ids(selected, present) == [30, 10, 20]


def test_same_supplier_keeps_header_supplier():
    assert resolve_merged_header_supplier_id([5, 5, 5]) == 5


def test_mixed_or_missing_supplier_becomes_pending():
    assert resolve_merged_header_supplier_id([5, 8]) == 0
    assert resolve_merged_header_supplier_id([0, 0]) == 0
    assert resolve_merged_header_supplier_id([5, 0]) == 5
    assert resolve_merged_header_supplier_id([]) == 0


@pytest.mark.asyncio
async def test_requisition_push_pricing_batch_dedupes_keys_but_keeps_quantity_sensitive():
    svc = PurchaseRequisitionService()
    item1 = SimpleNamespace(
        material_id=10,
        quantity=Decimal("10"),
        suggested_unit_price=Decimal("0"),
    )
    item2 = SimpleNamespace(
        material_id=10,
        quantity=Decimal("10"),
        suggested_unit_price=Decimal("0"),
    )
    load_places = AsyncMock(return_value=(2, 2))
    resolve_many = AsyncMock(
        return_value=[
            PartnerMaterialPriceResult(found=False, unit_price=Decimal("0")),
            PartnerMaterialPriceResult(found=False, unit_price=Decimal("0")),
        ]
    )
    with (
        patch(
            "apps.kuaizhizao.utils.purchase_order_line_amounts.load_price_amount_places",
            new=load_places,
        ),
        patch.object(PartnerMaterialPriceResolver, "resolve_many", new=resolve_many),
    ):
        batch = await svc._load_requisition_push_pricing_batch(
            1,
            [
                (item1, Decimal("4"), 5, None),
                (item2, Decimal("4"), 5, None),
            ],
        )

    assert load_places.await_count == 1
    assert resolve_many.await_count == 1
    resolve_lines = resolve_many.await_args.args[-1]
    assert [(line.partner_id, line.material_id, line.quantity) for line in resolve_lines] == [
        (5, 10, Decimal("4")),
        (5, 10, Decimal("10")),
    ]
    assert set(batch.resolved_by_key) == {
        (5, 10, Decimal("4")),
        (5, 10, Decimal("10")),
    }
    assert (batch.price_places, batch.amount_places) == (2, 2)


@pytest.mark.asyncio
async def test_requisition_push_line_pricing_uses_batch_result_without_per_line_reload():
    svc = PurchaseRequisitionService()
    item = SimpleNamespace(
        material_id=10,
        quantity=Decimal("10"),
        suggested_unit_price=Decimal("0"),
    )
    tax_resolved = PartnerMaterialPriceResult(
        found=True,
        unit_price=Decimal("0"),
        tax_rate=Decimal("13"),
    )
    price_resolved = PartnerMaterialPriceResult(
        found=True,
        unit_price=Decimal("10"),
        tax_rate=Decimal("13"),
    )
    batch = _RequisitionPushPricingBatch(
        price_places=2,
        amount_places=2,
        resolved_by_key={
            (5, 10, Decimal("4")): tax_resolved,
            (5, 10, Decimal("10")): price_resolved,
        },
    )
    material = SimpleNamespace(defaults={})
    with (
        patch.object(
            PartnerMaterialPriceResolver,
            "resolve",
            new=AsyncMock(side_effect=AssertionError("不得逐行取价")),
        ),
        patch(
            "apps.kuaizhizao.utils.purchase_order_line_amounts.load_price_amount_places",
            new=AsyncMock(side_effect=AssertionError("精度配置不得逐行加载")),
        ),
    ):
        pricing = await svc._build_requisition_push_line_pricing(
            1,
            item=item,
            material_by_id={10: material},
            supplier_id=5,
            quantity=Decimal("4"),
            pricing_batch=batch,
        )

    assert pricing.tax_rate_percent == Decimal("13")
    assert pricing.display_unit_price == Decimal("11.30")
    assert pricing.stored_line_excl_total == Decimal("40.00")

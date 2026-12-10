"""确认落行方案：库位主数据、主副数量、多批拆行。不写单据、不过账。"""

from decimal import Decimal

import pytest

from apps.kuaizhizao.services.confirm_line_plan import (
    InMemoryLocationLookup,
    confirm_line_quantities,
    plan_batch_split,
    plan_confirm_location,
)
from infra.exceptions.exceptions import BusinessLogicError, ValidationError


@pytest.mark.asyncio
async def test_positive_location_id_uses_master_code_not_supplied_code() -> None:
    lookup = InMemoryLocationLookup({(7, 123): "A-01"})
    write = await plan_confirm_location(
        tenant_id=1,
        warehouse_id=7,
        location_id=123,
        location_code="库位123",
        material_label="M1",
        direction_label="出库",
        lookup=lookup,
    )
    assert write is not None
    assert write.location_id == 123
    assert write.location_code == "A-01"


@pytest.mark.asyncio
async def test_missing_master_code_fails() -> None:
    lookup = InMemoryLocationLookup({(7, 123): "  "})
    with pytest.raises(ValidationError, match="缺少编码"):
        await plan_confirm_location(
            tenant_id=1,
            warehouse_id=7,
            location_id=123,
            location_code="库位123",
            material_label="M1",
            direction_label="出库",
            lookup=lookup,
        )


@pytest.mark.asyncio
async def test_outbound_zero_location_is_unassigned_without_lookup() -> None:
    class Boom:
        async def resolve_location(self, **kwargs):
            raise AssertionError("未分库位不应查询主数据")

    write = await plan_confirm_location(
        tenant_id=1,
        warehouse_id=7,
        location_id=0,
        location_code="SHOULD-IGNORE",
        material_label="M1",
        direction_label="出库",
        lookup=Boom(),
    )
    assert write is not None
    assert write.location_id == 0
    assert write.location_code == ""


@pytest.mark.asyncio
async def test_inbound_zero_uses_preset_whole_warehouse() -> None:
    lookup = InMemoryLocationLookup({}, whole_warehouse={7: (9, "WHOLE")})
    write = await plan_confirm_location(
        tenant_id=1,
        warehouse_id=7,
        location_id=0,
        location_code=None,
        material_label="M1",
        direction_label="入库",
        lookup=lookup,
    )
    assert write is not None
    assert (write.location_id, write.location_code) == (9, "WHOLE")


def test_primary_quantity_must_be_positive() -> None:
    with pytest.raises(BusinessLogicError, match="确认主数量须大于 0"):
        confirm_line_quantities(primary_quantity=0, secondary_quantity=None)
    primary, secondary = confirm_line_quantities(primary_quantity="2.5", secondary_quantity=1)
    assert primary == Decimal("2.5")
    assert secondary == Decimal("1")


def test_batch_split_plan_keeps_sum_and_location() -> None:
    plan = plan_batch_split(
        allocations=[("B1", Decimal("1")), ("B2", Decimal("2"))],
        target_quantity=Decimal("3"),
        material_label="M1",
        quantity_name="出库量",
        location_id=123,
        location_code="A-01",
    )
    assert plan.first.batch_number == "B1"
    assert plan.first.quantity == Decimal("1")
    assert len(plan.drafts) == 1
    assert plan.drafts[0].batch_number == "B2"
    assert plan.drafts[0].location_code == "A-01"


def test_batch_split_rejects_mismatched_sum() -> None:
    with pytest.raises(ValidationError, match="须等于本行出库量"):
        plan_batch_split(
            allocations=[("B1", Decimal("1")), ("B2", Decimal("2"))],
            target_quantity=Decimal("4"),
            material_label="M1",
            quantity_name="出库量",
        )

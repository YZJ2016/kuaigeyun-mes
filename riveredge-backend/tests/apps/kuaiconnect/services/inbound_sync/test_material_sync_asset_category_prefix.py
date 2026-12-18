import pytest

from apps.kuaiconnect.services.inbound_sync.material_sync_service import (
    _apply_synced_material_inventory_category,
    resolve_synced_material_inventory_category,
)
from apps.master_data.constants.material_inventory_category import (
    INVENTORY_CATEGORY_ASSET,
    INVENTORY_CATEGORY_RAW,
)
from infra.exceptions.exceptions import ValidationError


def test_code_starting_with_99_is_asset_even_when_source_maps_another_category():
    assert resolve_synced_material_inventory_category("99001", {}) == (
        True,
        INVENTORY_CATEGORY_ASSET,
    )
    assert resolve_synced_material_inventory_category(
        "99A",
        {"inventory_category": INVENTORY_CATEGORY_RAW},
    ) == (True, INVENTORY_CATEGORY_ASSET)


def test_non_99_keeps_mapped_category_and_skips_when_unmapped():
    assert resolve_synced_material_inventory_category(
        "1001",
        {"inventory_category": INVENTORY_CATEGORY_RAW},
    ) == (True, INVENTORY_CATEGORY_RAW)
    assert resolve_synced_material_inventory_category("1990", {"name": "bolt"}) == (False, None)
    assert resolve_synced_material_inventory_category("", {}) == (False, None)


def test_invalid_category_on_non_99_is_rejected():
    with pytest.raises(ValidationError):
        resolve_synced_material_inventory_category("1001", {"inventory_category": "资产"})


def test_apply_writes_asset_and_update_field_only_for_99():
    class MaterialRow:
        inventory_category = INVENTORY_CATEGORY_RAW

    row = MaterialRow()
    fields: list[str] = []
    _apply_synced_material_inventory_category(row, "9908", {"inventory_category": INVENTORY_CATEGORY_RAW}, fields)
    assert row.inventory_category == INVENTORY_CATEGORY_ASSET
    assert fields == ["inventory_category"]

    other = MaterialRow()
    _apply_synced_material_inventory_category(other, "1008", {}, fields)
    assert other.inventory_category == INVENTORY_CATEGORY_RAW

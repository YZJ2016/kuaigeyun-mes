from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from apps.kuaizhizao.services.demand_computation_service import (
    BusinessConfigService,
    _mrp_execution_params,
)
from apps.kuaizhizao.utils.material_source_helper import _get_bom_for_material
from apps.kuaizhizao.utils.mrp_bom_snapshot import resolve_mrp_item_bom_fields
from apps.master_data.models.material import BOM


@pytest.mark.asyncio
@pytest.mark.parametrize("multi,expected", [(False, "1.0"), (True, "2.0")])
async def test_mrp_expansion_and_snapshot_use_same_version(monkeypatch, multi, expected):
    config = AsyncMock(return_value=multi)
    monkeypatch.setattr(BusinessConfigService, "get_bom_multi_version_allowed", config)
    saved = {"bom_version": "9.0", "material_bom_versions": {"12": "8.0"}, "warehouse_ids": [3]}
    computation = SimpleNamespace(computation_params=saved)
    params, multi_version = await _mrp_execution_params(
        7, computation, {"material_bom_versions": {"12": "2.0"}}
    )
    config.assert_awaited_once_with(7)
    assert saved["material_bom_versions"] == {"12": "8.0"}
    assert params["warehouse_ids"] == [3]
    if not multi:
        assert "bom_version" not in params and "material_bom_versions" not in params
    computation.computation_params = params

    class Versions:
        def filter(self, **kwargs):
            if kwargs == {"approval_status": "approved"}:
                return self
            assert kwargs == ({"version": "2.0"} if multi else {"is_default": True})
            row = SimpleNamespace(id=2, version="2.0") if "version" in kwargs else SimpleNamespace(id=1, version="1.0")
            return SimpleNamespace(first=AsyncMock(return_value=row))

    def query(**kwargs):
        assert kwargs == {"tenant_id": 7, "material_id": 12, "deleted_at__isnull": True}
        return Versions()

    monkeypatch.setattr(BOM, "filter", query)
    selected = await _get_bom_for_material(
        7, 12, True, params.get("bom_version"), not multi_version, params.get("material_bom_versions")
    )
    assert selected.version == expected
    assert await resolve_mrp_item_bom_fields(7, computation, 12, seed_material_ids={12}) == (
        selected.id, expected
    )

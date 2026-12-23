from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from apps.master_data.models.material import Material
from apps.master_data.schemas.material_schemas import MaterialBulkTrackingRequest, MaterialCreate
from apps.master_data.services.material_service import MaterialService, ValidationError
from core.services.business.batch_rule_service import BatchRuleService
from core.services.business.serial_rule_service import SerialRuleService


@pytest.mark.asyncio
@pytest.mark.parametrize("bulk", [False, True])
@pytest.mark.parametrize(
    "selection,expected",
    [
        ({}, (11, 12)),
        ({"defaultBatchRuleId": None, "defaultSerialRuleId": None}, (21, 22)),
        ({"default_batch_rule_id": 31, "default_serial_rule_id": 32}, (31, 32)),
    ],
)
async def test_tracking_rules(monkeypatch, bulk, selection, expected):
    for index, service in enumerate((BatchRuleService, SerialRuleService), 1):
        for method, offset in (
            ("resolve_fallback_rule", 10),
            ("get_or_create_system_default", 20),
            ("get_rule_by_id", 30),
        ):
            monkeypatch.setattr(
                service, method, AsyncMock(return_value=SimpleNamespace(id=offset + index))
            )
    monkeypatch.setattr(
        "apps.master_data.services.material_service.filter_records_with_locked_changes",
        AsyncMock(return_value=[]),
    )
    flags = {"batch_managed": True, "serial_managed": True}
    if bulk:
        query = MagicMock()
        query.return_value.all = AsyncMock(return_value=[SimpleNamespace(id=1, uuid="m")])
        query.return_value.update = AsyncMock()
        monkeypatch.setattr(Material, "filter", query)
        data = MaterialBulkTrackingRequest(material_uuids=["m"], **flags, **selection)
        await MaterialService.bulk_update_material_tracking(7, data)
        fields = query.return_value.update.await_args.kwargs
    else:
        data = MaterialCreate(name="物料", base_unit="件", source_type="Buy", **flags, **selection)
        fields = await MaterialService._tracking_fields(7, data)
    assert fields == dict(
        **flags, default_batch_rule_id=expected[0], default_serial_rule_id=expected[1]
    )


@pytest.mark.asyncio
async def test_disabled_and_invalid_rules(monkeypatch):
    data = MaterialBulkTrackingRequest(material_uuids=["m"], batch_managed=False)
    assert await MaterialService._tracking_fields(7, data) == {
        "batch_managed": False,
        "default_batch_rule_id": None,
    }
    lookup = AsyncMock(return_value=None)
    monkeypatch.setattr(SerialRuleService, "get_rule_by_id", lookup)
    data = MaterialBulkTrackingRequest(
        material_uuids=["m"], serial_managed=True, default_serial_rule_id=9
    )
    with pytest.raises(ValidationError):
        await MaterialService._tracking_fields(7, data)
    lookup.assert_awaited_once_with(7, 9)


@pytest.mark.asyncio
@pytest.mark.parametrize("has_default", [False, True])
async def test_auto_selection_scoped_to_active_tenant_rules(monkeypatch, has_default):
    from core.models.batch_rule import BatchRule
    from core.models.serial_rule import SerialRule

    data = MaterialCreate(
        name="物料", base_unit="件", source_type="Buy", batch_managed=True, serial_managed=True
    )
    for index, (model, service) in enumerate(
        ((BatchRule, BatchRuleService), (SerialRule, SerialRuleService)), 1
    ):
        query = MagicMock()
        query.return_value.first = AsyncMock(
            return_value=SimpleNamespace(id=index) if has_default else None
        )
        monkeypatch.setattr(model, "filter", query)
        monkeypatch.setattr(
            service,
            "get_or_create_system_default",
            AsyncMock(return_value=SimpleNamespace(id=10 + index)),
        )
    fields = await MaterialService._tracking_fields(7, data)
    for model in (BatchRule, SerialRule):
        model.filter.assert_called_once_with(
            tenant_id=7, is_default=True, is_system=False, is_active=True, deleted_at__isnull=True
        )
    assert fields["default_batch_rule_id"] == (1 if has_default else 11)
    assert fields["default_serial_rule_id"] == (2 if has_default else 12)

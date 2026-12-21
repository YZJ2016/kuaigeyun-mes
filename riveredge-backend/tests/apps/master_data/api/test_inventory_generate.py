"""验证单据发号路由与流水读写边界。"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from apps.master_data.api import material
from apps.master_data.models.material import Material
from core.api.deps.access import AccessControlService, get_auth_context
from core.services.business.batch_rule_service import BatchRuleService
from core.services.business.serial_rule_service import SerialRuleService


@pytest.mark.parametrize("grant", ["material-batch", "material-serial", "material", None])
def test_generate_permissions_and_sequence(monkeypatch, grant):
    app = FastAPI()
    app.include_router(material.router, prefix="/api/v1/apps/master-data")
    app.dependency_overrides[material.get_current_user] = lambda: SimpleNamespace(id=1)
    app.dependency_overrides[material.get_current_tenant] = lambda: 7
    app.dependency_overrides[get_auth_context] = lambda: SimpleNamespace(
        user_id=1,
        request_id="test",
        is_infra_admin=False,
        is_tenant_admin=False,
    )

    async def check_access(required_permissions, **kwargs):
        return SimpleNamespace(
            allowed=f"master-data:{grant}:create" in required_permissions,
            reason="denied",
            required=required_permissions,
        )

    monkeypatch.setattr(AccessControlService, "check_access", check_access)
    rule = SimpleNamespace(id=9, get_rule_components=lambda: [])
    row = SimpleNamespace(
        id=11,
        main_code="M",
        group_id=None,
        inventory_category="CHLB01_SYS",
        texture_ref_id=None,
        source_config=None,
        defaults=None,
        default_batch_rule_id=9,
        default_batch_rule=rule,
        default_serial_rule_id=9,
        default_serial_rule=rule,
    )
    monkeypatch.setattr(
        "apps.master_data.services.material_rule_context_service.MaterialFieldLayoutService.get_layout",
        AsyncMock(return_value={"extNames": {}}),
    )
    query = MagicMock()
    query.return_value.prefetch_related.return_value.first = AsyncMock(return_value=row)
    monkeypatch.setattr(Material, "filter", query)
    peek, batch, serial = (
        AsyncMock(return_value=1),
        AsyncMock(return_value=1),
        AsyncMock(return_value=1),
    )
    monkeypatch.setattr(BatchRuleService, "_peek_next_seq", peek)
    monkeypatch.setattr(BatchRuleService, "_get_next_seq", batch)
    monkeypatch.setattr(SerialRuleService, "_get_next_seq", serial)

    client = TestClient(app)
    base = "/api/v1/apps/master-data/materials"
    for preview in (True, False):
        response = client.post(
            f"{base}/batches/generate", json={"material_uuid": "m", "preview": preview}
        )
        assert response.status_code == (200 if grant == "material-batch" else 403)
        assert peek.await_count == int(grant == "material-batch")
        assert batch.await_count == int(grant == "material-batch" and not preview)
    response = client.post(f"{base}/serials/generate", params={"material_uuid": "m", "count": 2})
    assert response.status_code == (200 if grant == "material-serial" else 403)
    assert serial.await_count == (2 if grant == "material-serial" else 0)

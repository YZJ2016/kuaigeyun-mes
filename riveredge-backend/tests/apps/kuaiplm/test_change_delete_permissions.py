"""工作台单删、混合批删使用同一套按类型分权规则。"""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from apps.kuaiplm.api import changes
from core.api.deps.access import AccessControlService
from core.api.deps.deps import get_current_user as get_tenant_user
from infra.domain.tenant import tenant_access
from infra.exceptions.exceptions import BusinessLogicError

ECN = "kuaiplm:ecn:delete"
CHANGE = "kuaiplm:change:update"


@pytest.fixture
def desk(monkeypatch):
    grants = set()

    async def check_access(**kwargs):
        assert kwargs["tenant_id"] == 7
        assert kwargs["user_id"] == 11
        code, = kwargs["required_permissions"]
        return SimpleNamespace(allowed=code in grants, reason="denied", required=[code])

    app = FastAPI()
    app.include_router(changes.router)
    app.dependency_overrides[changes.get_current_user] = lambda: SimpleNamespace(id=11, tenant_id=7)
    app.dependency_overrides[get_tenant_user] = app.dependency_overrides[changes.get_current_user]
    monkeypatch.setattr(tenant_access, "require_operational_tenant_by_id", AsyncMock())
    monkeypatch.setattr(AccessControlService, "check_access", check_access)
    delete = AsyncMock()
    monkeypatch.setattr(changes.service, "delete_change", delete)
    with TestClient(app) as client:
        yield client, grants, delete


@pytest.mark.parametrize("kind", ["ecn", "bom", "drawing", "process_route"])
@pytest.mark.parametrize("grant", [ECN, CHANGE])
def test_single_delete(desk, kind, grant):
    client, grants, delete = desk
    grants.add(grant)
    response = client.delete("/changes/one", params={"change_type": kind})
    if (kind == "ecn") == (grant == ECN):
        assert response.status_code == 200
        delete.assert_awaited_once_with(7, "one", kind, user_id=11)
    else:
        assert response.status_code == 403
        delete.assert_not_awaited()


@pytest.mark.parametrize("codes,expected", [
    ([], []), ([ECN], ["ecn"]), ([CHANGE], ["bom"]), ([ECN, CHANGE], ["ecn", "bom"]),
])
def test_mixed_delete(desk, codes, expected):
    client, grants, delete = desk
    grants.update(codes)
    items = [dict(change_uuid=k, change_type=k) for k in ("ecn", "bom", "ecn")]
    response = client.post("/changes/batch/delete", json={"items": items})
    assert [c.kwargs["change_type"] for c in delete.await_args_list] == expected
    if not codes:
        assert response.status_code == 403
        return
    assert response.status_code == 200
    result = response.json()
    assert result["success_count"] == len(expected)
    assert result["failed_count"] == 2 - len(expected)
    assert result["failed_items"] == [i for i in items[:2] if i["change_type"] not in expected]


def test_non_draft_does_not_abort_mixed_delete(desk):
    client, grants, delete = desk
    grants.update([ECN, CHANGE])
    delete.side_effect = [BusinessLogicError("仅草稿可删除"), None]
    items = [dict(change_uuid=k, change_type=k) for k in ("ecn", "bom")]
    response = client.post("/changes/batch/delete", json={"items": items})
    assert response.status_code == 200
    assert response.json()["failed_items"] == items[:1]
    assert response.json()["success_count"] == 1


def test_cross_tenant_delete(desk):
    client, grants, delete = desk
    grants.update([ECN, CHANGE])
    headers = {"X-Tenant-ID": "8"}
    assert client.delete("/changes/one?change_type=ecn", headers=headers).status_code == 403
    data = {"items": [{"change_uuid": "one", "change_type": "ecn"}]}
    assert client.post("/changes/batch/delete", headers=headers, json=data).status_code == 403
    delete.assert_not_awaited()

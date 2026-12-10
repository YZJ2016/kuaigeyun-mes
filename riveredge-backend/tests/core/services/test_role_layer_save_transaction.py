"""数据或字段保存与功能授权必须落在同一个事务里。"""

from types import SimpleNamespace

import pytest

from core.services.authorization.permission_policy_service import PermissionPolicyService
from infra.exceptions.exceptions import ValidationError


class _Txn:
    def __init__(self, events: list):
        self.events = events

    async def __aenter__(self):
        self.events.append("enter")
        return self

    async def __aexit__(self, exc_type, exc, tb):
        self.events.append("rollback" if exc_type else "commit")
        return False


@pytest.mark.asyncio
async def test_data_save_with_function_grants_rolls_back_together(monkeypatch):
    events: list = []

    async def replace(**kwargs):
        events.append(("replace", list(kwargs["codes"])))
        return SimpleNamespace(granted_codes=list(kwargs["codes"]))

    async def save_data(**kwargs):
        events.append("save_data")
        raise ValidationError("数据权限资源未在功能权限中勾选: app:order")

    monkeypatch.setattr(
        "core.services.authorization.permission_policy_service.in_transaction",
        lambda: _Txn(events),
    )
    monkeypatch.setattr(
        "core.services.authorization.role_permission_matrix_service.RolePermissionMatrixService.replace_function_grants",
        replace,
    )
    monkeypatch.setattr(PermissionPolicyService, "save_data_policies", save_data)

    with pytest.raises(ValidationError):
        await PermissionPolicyService.save_data_policies_with_function_grants(
            tenant_id=1,
            role_uuid="role-1",
            items=[],
            function_codes=["kuaizhizao:sales-order:read"],
            current_user_id=7,
        )

    assert events == [
        "enter",
        ("replace", ["kuaizhizao:sales-order:read"]),
        "save_data",
        "rollback",
    ]


@pytest.mark.asyncio
async def test_field_save_with_function_grants_rolls_back_together(monkeypatch):
    events: list = []

    async def replace(**kwargs):
        events.append("replace")
        return SimpleNamespace()

    async def save_field(**kwargs):
        events.append("save_field")
        raise ValidationError("字段权限资源未在功能权限中勾选: app:order")

    monkeypatch.setattr(
        "core.services.authorization.permission_policy_service.in_transaction",
        lambda: _Txn(events),
    )
    monkeypatch.setattr(
        "core.services.authorization.role_permission_matrix_service.RolePermissionMatrixService.replace_function_grants",
        replace,
    )
    monkeypatch.setattr(PermissionPolicyService, "save_field_policies", save_field)

    with pytest.raises(ValidationError):
        await PermissionPolicyService.save_field_policies_with_function_grants(
            tenant_id=1,
            role_uuid="role-1",
            items=[],
            function_codes=["kuaizhizao:sales-order:read"],
            current_user_id=7,
        )

    assert events == ["enter", "replace", "save_field", "rollback"]


@pytest.mark.asyncio
async def test_data_save_with_function_grants_commits_after_both_steps(monkeypatch):
    events: list = []

    async def replace(**kwargs):
        events.append("replace")
        return SimpleNamespace(granted_codes=["kuaizhizao:sales-order:read"])

    async def save_data(**kwargs):
        events.append(("save_data", kwargs["tenant_id"]))
        return ["saved-policy"]

    monkeypatch.setattr(
        "core.services.authorization.permission_policy_service.in_transaction",
        lambda: _Txn(events),
    )
    monkeypatch.setattr(
        "core.services.authorization.role_permission_matrix_service.RolePermissionMatrixService.replace_function_grants",
        replace,
    )
    monkeypatch.setattr(PermissionPolicyService, "save_data_policies", save_data)

    grants, policies = await PermissionPolicyService.save_data_policies_with_function_grants(
        tenant_id=3,
        role_uuid="role-1",
        items=[],
        function_codes=["kuaizhizao:sales-order:read"],
        current_user_id=9,
    )

    assert events == ["enter", "replace", ("save_data", 3), "commit"]
    assert policies == ["saved-policy"]
    assert grants.granted_codes == ["kuaizhizao:sales-order:read"]


@pytest.mark.asyncio
async def test_data_save_empty_policies_and_function_grants_share_one_transaction(monkeypatch):
    """空数据策略与未落库功能权限在同一次事务提交，不拆成第二次写入。"""
    events: list = []

    async def replace(**kwargs):
        events.append(("replace", list(kwargs["codes"])))
        return SimpleNamespace(granted_codes=list(kwargs["codes"]))

    async def save_data(**kwargs):
        events.append(("save_data", list(kwargs["items"])))
        return []

    monkeypatch.setattr(
        "core.services.authorization.permission_policy_service.in_transaction",
        lambda: _Txn(events),
    )
    monkeypatch.setattr(
        "core.services.authorization.role_permission_matrix_service.RolePermissionMatrixService.replace_function_grants",
        replace,
    )
    monkeypatch.setattr(PermissionPolicyService, "save_data_policies", save_data)

    grants, policies = await PermissionPolicyService.save_data_policies_with_function_grants(
        tenant_id=3,
        role_uuid="role-1",
        items=[],
        function_codes=["kuaizhizao:sales-order:read"],
        current_user_id=9,
    )

    assert events == [
        "enter",
        ("replace", ["kuaizhizao:sales-order:read"]),
        ("save_data", []),
        "commit",
    ]
    assert policies == []
    assert grants.granted_codes == ["kuaizhizao:sales-order:read"]

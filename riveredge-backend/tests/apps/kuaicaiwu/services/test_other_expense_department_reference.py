"""其他费用支出部门引用保存门禁。"""

import inspect
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from apps.kuaicaiwu.services.other_expense_service import OtherExpenseService
from core.models.department import Department
from core.services.authorization.access_control_service import AccessControlService
from infra.exceptions.exceptions import AuthorizationError, ValidationError


@pytest.mark.asyncio
async def test_department_reference_allows_active_referenceable_department(monkeypatch):
    check = AsyncMock(return_value=SimpleNamespace(allowed=True))
    get_department = AsyncMock(return_value=SimpleNamespace(id=9, is_active=True))
    monkeypatch.setattr(AccessControlService, "check_reference_display", check)
    monkeypatch.setattr(Department, "get_or_none", get_department)

    await OtherExpenseService._validate_expense_department_reference(8, 9, 3)

    check.assert_awaited_once_with(
        user_id=3,
        tenant_id=8,
        resource_key="system:department",
        host_resource="kuaicaiwu:other-expense",
    )
    get_department.assert_awaited_once_with(
        tenant_id=8,
        id=9,
        is_active=True,
        deleted_at__isnull=True,
    )


@pytest.mark.asyncio
async def test_department_reference_rejects_user_without_reference_permission(monkeypatch):
    monkeypatch.setattr(
        AccessControlService,
        "check_reference_display",
        AsyncMock(return_value=SimpleNamespace(allowed=False)),
    )
    get_department = AsyncMock()
    monkeypatch.setattr(Department, "get_or_none", get_department)

    with pytest.raises(AuthorizationError, match="无权引用部门"):
        await OtherExpenseService._validate_expense_department_reference(8, 9, 3)

    get_department.assert_not_awaited()


@pytest.mark.asyncio
async def test_department_reference_rejects_missing_or_inactive_department(monkeypatch):
    monkeypatch.setattr(
        AccessControlService,
        "check_reference_display",
        AsyncMock(return_value=SimpleNamespace(allowed=True)),
    )
    monkeypatch.setattr(Department, "get_or_none", AsyncMock(return_value=None))

    with pytest.raises(ValidationError, match="所选部门不存在或已停用"):
        await OtherExpenseService._validate_expense_department_reference(8, 9, 3)


@pytest.mark.asyncio
async def test_department_reference_skips_empty_department(monkeypatch):
    check = AsyncMock()
    monkeypatch.setattr(AccessControlService, "check_reference_display", check)

    await OtherExpenseService._validate_expense_department_reference(8, None, 3)

    check.assert_not_awaited()


def test_create_and_update_validate_department_reference_before_save():
    create_src = inspect.getsource(OtherExpenseService._create_expense_record)
    update_src = inspect.getsource(OtherExpenseService.update_expense)

    assert "_validate_expense_department_reference" in create_src
    assert "created_by" in create_src
    assert "_validate_expense_department_reference" in update_src
    assert "int(next_department_id or 0) != int(head.department_id or 0)" in update_src
    assert "updated_by" in update_src

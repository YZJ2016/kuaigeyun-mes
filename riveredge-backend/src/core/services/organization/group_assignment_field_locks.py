"""
集团账号/员工下发后的字段锁定校验。

锁定字段清单固定且由服务端维护，子公司普通编辑、批量编辑等入口统一调用本模块。
"""
from __future__ import annotations

from typing import Any, Iterable

from infra.exceptions.exceptions import AuthorizationError
from infra.models.group_assignment import GroupAssignmentRelation, GroupAssignmentStatus

ASSIGNMENT_OBJECT_TYPE_SYSTEM_ACCOUNT = "system_account"
ASSIGNMENT_OBJECT_TYPE_EMPLOYEE = "employee"
ASSIGNMENT_STATUS_ACTIVE = GroupAssignmentStatus.ACTIVE

SYSTEM_ACCOUNT_LOCKED_FIELDS: tuple[str, ...] = (
    "username",
    "full_name",
    "email",
    "phone",
    "employee_number",
)

SYSTEM_ACCOUNT_IDENTITY_FIELDS: tuple[str, ...] = (
    "full_name",
    "phone",
    "email",
    "employee_number",
)

EMPLOYEE_LOCKED_FIELDS: tuple[str, ...] = (
    "employee_code",
    "full_name",
    "phone",
    "workshop_name",
    "production_line_name",
    "employment_type",
    "hire_date",
    "department_name",
    "status",
    "leave_date",
)

EMPLOYEE_IDENTITY_FIELDS: tuple[str, ...] = (
    "full_name",
    "phone",
)


def normalize_locked_value(value: Any) -> Any:
    """None 与空字符串按同一空值处理，避免无意义差异锁定。"""
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return value


async def get_active_assignment(
    *,
    object_type: str,
    target_tenant_id: int,
    target_record_id: int,
) -> GroupAssignmentRelation | None:
    return await GroupAssignmentRelation.filter(
        object_type=object_type,
        target_tenant_id=target_tenant_id,
        target_record_id=target_record_id,
        status=ASSIGNMENT_STATUS_ACTIVE,
    ).first()


async def assert_locked_fields_editable(
    *,
    object_type: str,
    target_tenant_id: int,
    target_record_id: int,
    row: Any,
    changed_fields: dict[str, Any] | Iterable[str],
) -> None:
    """存在有效集团分配关系时，禁止子公司修改被锁定的字段。"""
    relation = await get_active_assignment(
        object_type=object_type,
        target_tenant_id=target_tenant_id,
        target_record_id=target_record_id,
    )
    if relation is None:
        return

    if isinstance(changed_fields, dict):
        candidates = changed_fields.items()
    else:
        candidates = [(name, getattr(row, name, None)) for name in changed_fields]

    fixed_locked_fields = (
        SYSTEM_ACCOUNT_LOCKED_FIELDS
        if object_type == ASSIGNMENT_OBJECT_TYPE_SYSTEM_ACCOUNT
        else EMPLOYEE_LOCKED_FIELDS
    )
    for field_name, new_value in candidates:
        if field_name not in fixed_locked_fields:
            continue
        old_value = normalize_locked_value(getattr(row, field_name, None))
        incoming = normalize_locked_value(new_value)
        if incoming != old_value:
            raise AuthorizationError(f"字段 {field_name} 已由集团统一管控，不能在子公司直接修改")


async def assert_system_account_fields_editable(*, user: Any, changed_fields: dict[str, Any]) -> None:
    await assert_locked_fields_editable(
        object_type=ASSIGNMENT_OBJECT_TYPE_SYSTEM_ACCOUNT,
        target_tenant_id=user.tenant_id,
        target_record_id=user.id,
        row=user,
        changed_fields=changed_fields,
    )


async def assert_employee_fields_editable(*, employee: Any, changed_fields: dict[str, Any]) -> None:
    await assert_locked_fields_editable(
        object_type=ASSIGNMENT_OBJECT_TYPE_EMPLOYEE,
        target_tenant_id=employee.tenant_id,
        target_record_id=employee.id,
        row=employee,
        changed_fields=changed_fields,
    )

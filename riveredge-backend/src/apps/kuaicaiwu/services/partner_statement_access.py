"""三类对账权限：客户、供应商、委外各自独立，旧往来对账码仍覆盖三类。"""

from __future__ import annotations

from typing import Optional

from fastapi import HTTPException, status

from core.services.authorization.user_permission_service import UserPermissionService
from infra.models.user import User

LEGACY_PARTNER_STATEMENT_RESOURCE = "kuaicaiwu:partner-statement"
PARTNER_STATEMENT_TYPE_RESOURCES = {
    "Customer": "kuaicaiwu:customer-statement",
    "Supplier": "kuaicaiwu:supplier-statement",
    "Outsource": "kuaicaiwu:outsource-statement",
}
PARTNER_STATEMENT_TYPES = tuple(PARTNER_STATEMENT_TYPE_RESOURCES.keys())


def statement_action_codes(action: str, partner_type: Optional[str] = None) -> list[str]:
    act = (action or "").strip()
    codes = [f"{LEGACY_PARTNER_STATEMENT_RESOURCE}:{act}"]
    kind = str(partner_type or "").strip()
    if kind:
        resource = PARTNER_STATEMENT_TYPE_RESOURCES.get(kind)
        if resource:
            codes.append(f"{resource}:{act}")
        return codes
    codes.extend(f"{resource}:{act}" for resource in PARTNER_STATEMENT_TYPE_RESOURCES.values())
    return codes


async def user_has_statement_action(
    user: User,
    tenant_id: int,
    action: str,
    partner_type: Optional[str] = None,
) -> bool:
    if await UserPermissionService.is_admin_bypass(user, tenant_id):
        return True
    for code in statement_action_codes(action, partner_type):
        if await UserPermissionService.has_permission(user.id, tenant_id, code):
            return True
    return False


async def assert_statement_permission(
    user: User,
    tenant_id: int,
    action: str,
    partner_type: Optional[str] = None,
) -> None:
    if await user_has_statement_action(user, tenant_id, action, partner_type):
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={"message": "无权访问该类对账单", "code": "PERMISSION_DENIED"},
    )


async def allowed_statement_types(user: User, tenant_id: int, action: str = "read") -> list[str]:
    allowed: list[str] = []
    for kind in PARTNER_STATEMENT_TYPES:
        if await user_has_statement_action(user, tenant_id, action, kind):
            allowed.append(kind)
    return allowed

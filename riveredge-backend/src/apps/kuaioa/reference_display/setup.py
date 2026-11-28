"""轻办公引用展示 Provider 注册（选人/产线等引用回显，免 employee:read）。"""

from __future__ import annotations

from apps.kuaioa.models.employee import KuaioaEmployeeProfile
from core.services.reference.reference_display_provider_registry import (
    register_reference_display_provider,
)
from core.services.reference.tenant_model_display_provider import (
    make_tenant_model_display_provider,
)

_registered = False

_PROVIDERS = [
    make_tenant_model_display_provider(
        resource_key="kuaioa:employee",
        model=KuaioaEmployeeProfile,
        code_field="employee_code",
        name_field="full_name",
        order_by="employee_code",
        scope_resource="kuaioa:employee",
        extra_fields=(
            "workshop_name",
            "production_line_name",
            "department_name",
            "bank_name",
            "bank_account",
            "living_allowance",
            "status",
            "employment_type",
        ),
    ),
]


def register_kuaioa_reference_display_providers() -> None:
    global _registered
    if _registered:
        return
    for provider in _PROVIDERS:
        register_reference_display_provider(provider)
    _registered = True

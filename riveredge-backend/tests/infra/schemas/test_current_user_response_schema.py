"""CurrentUserResponse 权限版本字段回归测试。"""

from infra.schemas.auth import CurrentUserResponse


def _base_payload() -> dict:
    return {
        "id": 1,
        "uuid": "00000000-0000-0000-0000-000000000001",
        "username": "admin",
        "is_active": True,
        "is_infra_admin": False,
        "is_tenant_admin": True,
    }


def test_current_user_response_accepts_composite_permission_version() -> None:
    resp = CurrentUserResponse(**_base_payload(), permission_version="18.12")
    assert resp.permission_version == "18.12"


def test_current_user_response_accepts_integer_permission_version() -> None:
    resp = CurrentUserResponse(**_base_payload(), permission_version=1)
    assert resp.permission_version == 1

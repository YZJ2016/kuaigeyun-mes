"""spec 528：集团系统账号与 OA 员工下发测试。"""

from uuid import uuid4

import pytest
import pytest_asyncio
from tortoise import Tortoise

from apps.kuaioa.models.employee import KuaioaEmployeeProfile
from apps.kuaioa.schemas.employee import EmployeeProfileUpdate
from apps.kuaioa.services.employee_service import EmployeeProfileService
from core.models.role import Role
from core.models.user_role import UserRole
from core.schemas.user import UserUpdate
from core.services.authorization.user_permission_service import UserPermissionService
from core.services.organization import group_account_distribution_service as distribution_module
from core.services.organization.group_account_distribution_service import (
    GroupAccountDistributionService,
)
from core.services.organization.group_assignment_field_locks import (
    EMPLOYEE_LOCKED_FIELDS,
    SYSTEM_ACCOUNT_LOCKED_FIELDS,
    assert_system_account_fields_editable,
)
from core.services.user.user_service import UserService
from infra.domain.tenant_context import with_tenant
from infra.exceptions.exceptions import AuthorizationError
from infra.models.group_assignment import GroupAssignmentRelation, GroupAssignmentStatus
from infra.models.tenant import GroupControlPolicy, Tenant, TenantOrganizationType
from infra.models.user import User
from infra.services import group_assignment_service as assignment_module
from infra.services.tenant_service import TenantService


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def tortoise_db():
    await Tortoise.init(
        db_url="sqlite://:memory:",
        modules={
            "models": [
                "infra.models.tenant",
                "infra.models.tenant_activity_log",
                "infra.models.group_assignment",
                "core.models.department",
                "core.models.position",
                "core.models.role",
                "core.models.user_role",
                "core.models.site_setting",
                "infra.models.user",
                "apps.kuaioa.models.employee",
            ]
        },
    )
    await Tortoise.generate_schemas()
    yield
    await Tortoise.close_connections()


@pytest.fixture
def patched_distribution_dependencies(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    quota_calls: list[int] = []

    async def fake_create(tenant_id: int, current_user_id: int):
        return {
            "created_by": current_user_id,
            "created_by_name": "集团管理员",
            "updated_by": current_user_id,
            "updated_by_name": "集团管理员",
        }

    async def fake_update(tenant_id: int, current_user_id: int):
        return {
            "updated_by": current_user_id,
            "updated_by_name": "集团管理员",
        }

    async def fake_quota(self, tenant_id: int, increment: int = 1, using_db=None):
        if increment > 0:
            quota_calls.append(tenant_id)

    monkeypatch.setattr(
        distribution_module,
        "generate_temporary_password",
        lambda policy, *, user_context=None: "GroupTemp123!",
    )
    monkeypatch.setattr(assignment_module, "load_audit_fields_for_create", fake_create)
    monkeypatch.setattr(assignment_module, "load_audit_fields_for_update", fake_update)
    monkeypatch.setattr(distribution_module, "load_audit_fields_for_create", fake_create)
    monkeypatch.setattr(distribution_module, "load_audit_fields_for_update", fake_update)
    monkeypatch.setattr(
        TenantService,
        "assert_shared_user_quota_capacity",
        fake_quota,
    )
    return quota_calls


async def _seed_group(label: str, *, child_count: int = 1, policy=GroupControlPolicy.CONTROLLING):
    suffix = uuid4().hex[:10]
    group = await Tenant.create(
        tenant_id=None,
        name=f"{label}-group-{suffix}",
        domain=f"{label}-g-{suffix}",
        organization_type=TenantOrganizationType.GROUP,
        group_control_policy=policy,
        max_users=1000,
    )
    children = []
    for index in range(child_count):
        child = await Tenant.create(
            tenant_id=None,
            name=f"{label}-child{index}-{suffix}",
            domain=f"{label}-c{index}-{suffix}",
            parent_tenant_id=group.id,
            is_subtenant=True,
            organization_type=TenantOrganizationType.SUBSIDIARY,
            group_control_policy=GroupControlPolicy.NONE,
            max_users=1000,
        )
        children.append(child)
    return group, children


async def _create_user(tenant_id: int, username: str, **overrides) -> User:
    values = {
        "tenant_id": tenant_id,
        "username": username,
        "password_hash": User.hash_password("SourcePass123!"),
        "full_name": "张三",
        "phone": "13800000001",
        "email": "zhangsan@example.com",
        "employee_number": "E001",
        "is_active": True,
    }
    values.update(overrides)
    return await User.create(**values)


async def _create_employee(tenant_id: int, employee_code: str, **overrides) -> KuaioaEmployeeProfile:
    values = {
        "tenant_id": tenant_id,
        "employee_code": employee_code,
        "full_name": "张三",
        "phone": "13800000001",
        "workshop_name": "一车间",
        "production_line_name": "一线",
        "department_name": "生产部",
        "employment_type": "formal",
        "pay_method": "time",
        "status": "active",
        "notes": "集团备注",
    }
    values.update(overrides)
    return await KuaioaEmployeeProfile.create(**values)


async def _user_by_username(tenant_id: int, username: str) -> User | None:
    async with with_tenant(tenant_id, reason="测试读取目标用户"):
        return await User.filter(tenant_id=tenant_id, username=username).first()


async def _users_count(tenant_id: int) -> int:
    async with with_tenant(tenant_id, reason="测试统计目标用户"):
        return await User.filter(tenant_id=tenant_id).count()


async def _employees_count(tenant_id: int) -> int:
    async with with_tenant(tenant_id, reason="测试统计目标员工"):
        return await KuaioaEmployeeProfile.filter(tenant_id=tenant_id).count()


@pytest.mark.asyncio
async def test_assign_system_account_independent_credentials_no_roles_and_idempotent(
    tortoise_db,
    patched_distribution_dependencies,
):
    group, children = await _seed_group("acct")
    child = children[0]
    source = await _create_user(
        group.id,
        "groupacct",
        is_tenant_admin=True,
        is_infra_admin=True,
    )
    role = await Role.create(
        tenant_id=group.id,
        name="集团系统管理员",
        code="GROUP_ADMIN",
    )
    await UserRole.create(user_id=source.id, role_id=role.id)
    source_employee = await _create_employee(group.id, "EMP-ACCT", user_id=source.id)

    service = GroupAccountDistributionService()
    result = await service.assign_system_accounts(
        source_tenant_id=group.id,
        source_record_uuids=[source.uuid],
        target_tenant_ids=[child.id],
        same_code_strategy="skip",
        current_user_id=9001,
    )

    assert result["success_count"] == 1
    assert result["results"][0]["action_status"] == "assigned"
    target = await _user_by_username(child.id, source.username)
    assert target is not None
    assert target.id != source.id
    assert target.tenant_id == child.id
    assert target.password_hash != source.password_hash
    assert not target.verify_password("SourcePass123!")
    assert target.verify_password("GroupTemp123!")
    assert target.must_change_password is True
    assert target.is_infra_admin is False
    assert target.is_tenant_admin is False
    assert target.is_login_default is False
    assert target.department_id is None
    assert target.position_id is None
    assert await UserRole.filter(user_id=target.id).count() == 0
    assert patched_distribution_dependencies == [child.id]

    async with with_tenant(group.id, reason="测试读取来源员工"):
        await source_employee.refresh_from_db()
    assert source_employee.user_id == source.id
    assert await _employees_count(child.id) == 0

    relation = await GroupAssignmentRelation.get(
        source_tenant_id=group.id,
        source_record_id=source.id,
        target_tenant_id=child.id,
    )
    assert relation.status == GroupAssignmentStatus.ACTIVE
    assert tuple(relation.locked_fields) == SYSTEM_ACCOUNT_LOCKED_FIELDS

    targets = await service.list_available_targets(source_tenant_id=group.id)
    assert [item["tenant_id"] for item in targets] == [child.id]
    assignments = await service.list_system_account_assignments(
        source_tenant_id=group.id,
        source_record_uuid=source.uuid,
    )
    assert len(assignments) == 1
    assert assignments[0]["target_record_id"] == target.id

    repeat = await service.assign_system_accounts(
        source_tenant_id=group.id,
        source_record_uuids=[source.uuid],
        target_tenant_ids=[child.id],
        same_code_strategy="skip",
        current_user_id=9001,
    )
    assert repeat["results"][0]["action_status"] == "already_assigned"
    assert await _users_count(child.id) == 1


@pytest.mark.asyncio
async def test_system_account_same_code_skip_claim_and_identity_conflict(
    tortoise_db,
    patched_distribution_dependencies,
):
    group, children = await _seed_group("claimacct")
    child = children[0]
    source = await _create_user(group.id, "sameacct", full_name="张三", phone="13800000001")
    existing = await _create_user(
        child.id,
        "sameacct",
        full_name="别人",
        phone="13900000000",
        employee_number="OTHER",
    )
    local_role = await Role.create(tenant_id=child.id, name="本地角色", code="LOCAL")
    await UserRole.create(user_id=existing.id, role_id=local_role.id)
    service = GroupAccountDistributionService()

    skipped = await service.assign_system_accounts(
        source_tenant_id=group.id,
        source_record_uuids=[source.uuid],
        target_tenant_ids=[child.id],
        same_code_strategy="skip",
        current_user_id=9001,
    )
    assert skipped["results"][0]["action_status"] == "skipped"
    assert await GroupAssignmentRelation.filter(target_record_id=existing.id).count() == 0

    conflict = await service.assign_system_accounts(
        source_tenant_id=group.id,
        source_record_uuids=[source.uuid],
        target_tenant_ids=[child.id],
        same_code_strategy="claim",
        current_user_id=9001,
    )
    assert conflict["results"][0]["action_status"] == "failed"
    assert "身份字段不一致" in conflict["results"][0]["message"]
    assert await GroupAssignmentRelation.filter(target_record_id=existing.id).count() == 0
    assert existing.full_name == "别人"

    existing.full_name = "张三"
    existing.phone = "13800000001"
    existing.employee_number = "E001"
    await existing.save()
    claimed = await service.assign_system_accounts(
        source_tenant_id=group.id,
        source_record_uuids=[source.uuid],
        target_tenant_ids=[child.id],
        same_code_strategy="claim",
        current_user_id=9001,
    )
    assert claimed["results"][0]["action_status"] == "claimed"
    assert claimed["results"][0]["target_record_id"] == existing.id
    assert await UserRole.filter(user_id=existing.id, role_id=local_role.id).count() == 1


@pytest.mark.asyncio
async def test_partial_target_failure_does_not_block_other_target(
    tortoise_db,
    patched_distribution_dependencies,
):
    group, children = await _seed_group("partial", child_count=2)
    good_child, conflict_child = children
    source = await _create_user(group.id, "partialacct", full_name="张三")
    await _create_user(
        conflict_child.id,
        "partialacct",
        full_name="别人",
        phone="13900000000",
    )

    result = await GroupAccountDistributionService().assign_system_accounts(
        source_tenant_id=group.id,
        source_record_uuids=[source.uuid],
        target_tenant_ids=[good_child.id, conflict_child.id],
        same_code_strategy="claim",
        current_user_id=9001,
    )

    by_target = {item["target_tenant_id"]: item for item in result["results"]}
    assert by_target[good_child.id]["action_status"] == "assigned"
    assert by_target[conflict_child.id]["action_status"] == "failed"
    assert result["success_count"] == 1
    assert result["failure_count"] == 1
    assert await _user_by_username(good_child.id, "partialacct") is not None
    assert await GroupAssignmentRelation.filter(
        source_record_id=source.id,
        target_tenant_id=conflict_child.id,
    ).count() == 0


@pytest.mark.asyncio
async def test_assign_employee_does_not_create_or_bind_accounts(
    tortoise_db,
    patched_distribution_dependencies,
):
    group, children = await _seed_group("emp", child_count=2)
    child = children[0]
    source_user = await _create_user(group.id, "empowner")
    source = await _create_employee(
        group.id,
        "EMP-100",
        user_id=source_user.id,
        hire_recipient_user_id=source_user.id,
        hire_recipient_user_name="张三",
        id_card_file_uuid=str(uuid4()),
    )

    result = await GroupAccountDistributionService().assign_employees(
        source_tenant_id=group.id,
        source_record_ids=[source.id],
        target_tenant_ids=[child.id],
        same_code_strategy="skip",
        current_user_id=9001,
    )

    assert result["success_count"] == 1
    assert result["results"][0]["action_status"] == "assigned"
    async with with_tenant(child.id, reason="测试读取目标员工"):
        target = await KuaioaEmployeeProfile.filter(
            tenant_id=child.id,
            employee_code="EMP-100",
        ).first()
    assert target is not None
    assert target.user_id is None
    assert target.hire_recipient_user_id is None
    assert target.leave_recipient_user_id is None
    assert target.id_card_file_uuid is None
    assert target.full_name == source.full_name
    assert target.workshop_name == source.workshop_name
    assert await _users_count(child.id) == 0
    async with with_tenant(group.id, reason="测试读取来源员工"):
        await source.refresh_from_db()
    assert source.user_id == source_user.id

    relation = await GroupAssignmentRelation.get(
        object_type="employee",
        source_record_id=source.id,
        target_tenant_id=child.id,
    )
    assert tuple(relation.locked_fields) == EMPLOYEE_LOCKED_FIELDS

    local_user = await _create_user(child.id, "employeebindtarget")
    async with with_tenant(child.id, reason="测试集团下发员工显式绑定账号"):
        await EmployeeProfileService().update_profile(
            child.id,
            target.id,
            EmployeeProfileUpdate(user_id=local_user.id),
            user_id=777,
        )
    async with with_tenant(child.id, reason="测试读取显式绑定结果"):
        await target.refresh_from_db()
    assert target.user_id == local_user.id

    bound_child = children[1]
    bound_user = await _create_user(bound_child.id, "boundemployeeowner")
    bound_existing = await _create_employee(
        bound_child.id,
        "EMP-100",
        full_name=source.full_name,
        phone=source.phone,
        user_id=bound_user.id,
    )
    async with with_tenant(bound_child.id, reason="测试确认同码员工"):
        found_bound = await KuaioaEmployeeProfile.filter(
            tenant_id=bound_child.id,
            employee_code="EMP-100",
        ).first()
    assert found_bound is not None
    bound_claim = await GroupAccountDistributionService().assign_employees(
        source_tenant_id=group.id,
        source_record_ids=[source.id],
        target_tenant_ids=[bound_child.id],
        same_code_strategy="claim",
        current_user_id=9001,
    )
    assert bound_claim["results"][0]["action_status"] == "claimed"
    async with with_tenant(bound_child.id, reason="测试读取已认领员工"):
        await bound_existing.refresh_from_db()
    assert bound_existing.user_id == bound_user.id
    assert await GroupAssignmentRelation.filter(
        object_type="employee",
        target_record_id=bound_existing.id,
        status=GroupAssignmentStatus.ACTIVE,
    ).count() == 1


@pytest.mark.asyncio
async def test_employee_same_code_different_person_skip_and_claim_rejected(
    tortoise_db,
    patched_distribution_dependencies,
):
    group, children = await _seed_group("empconflict")
    child = children[0]
    source = await _create_employee(group.id, "EMP-CONFLICT", full_name="张三", phone="13800000001")
    existing = await _create_employee(child.id, "EMP-CONFLICT", full_name="李四", phone="13900000000")
    service = GroupAccountDistributionService()

    skipped = await service.assign_employees(
        source_tenant_id=group.id,
        source_record_ids=[source.id],
        target_tenant_ids=[child.id],
        same_code_strategy="skip",
        current_user_id=9001,
    )
    assert skipped["results"][0]["action_status"] == "skipped"

    conflict = await service.assign_employees(
        source_tenant_id=group.id,
        source_record_ids=[source.id],
        target_tenant_ids=[child.id],
        same_code_strategy="claim",
        current_user_id=9001,
    )
    assert conflict["results"][0]["action_status"] == "failed"
    assert "身份字段不一致" in conflict["results"][0]["message"]
    assert await GroupAssignmentRelation.filter(
        object_type="employee",
        target_record_id=existing.id,
    ).count() == 0


@pytest.mark.asyncio
async def test_sync_preserves_unlocked_fields_and_release_cancel_are_idempotent(
    tortoise_db,
    patched_distribution_dependencies,
):
    group, children = await _seed_group("syncacct")
    child = children[0]
    source = await _create_user(group.id, "syncacct", full_name="张三", phone="13800000001")
    service = GroupAccountDistributionService()
    assigned = await service.assign_system_accounts(
        source_tenant_id=group.id,
        source_record_uuids=[source.uuid],
        target_tenant_ids=[child.id],
        same_code_strategy="skip",
        current_user_id=9001,
    )
    target_id = assigned["results"][0]["target_record_id"]
    async with with_tenant(child.id, reason="测试读取目标用户"):
        target = await User.get(id=target_id)
    target.remark = "子公司本地备注"
    target.is_active = False
    await target.save()

    source.full_name = "张三新"
    source.phone = "13800000002"
    await source.save()
    synced = await service.sync_system_accounts(
        source_tenant_id=group.id,
        source_record_uuids=[source.uuid],
        target_tenant_ids=None,
        current_user_id=9001,
    )
    assert synced["results"][0]["action_status"] == "synced"
    await target.refresh_from_db()
    assert target.full_name == "张三新"
    assert target.phone == "13800000002"
    assert target.remark == "子公司本地备注"
    assert target.is_active is False

    released = await service.finish_system_accounts(
        source_tenant_id=group.id,
        source_record_uuids=[source.uuid],
        target_tenant_ids=None,
        finish_status=GroupAssignmentStatus.RELEASED,
        current_user_id=9001,
    )
    assert released["results"][0]["action_status"] == "released"
    await target.refresh_from_db()
    assert target.deleted_at is None
    await assert_system_account_fields_editable(
        user=target,
        changed_fields={"full_name": "本地可改"},
    )

    repeat_release = await service.finish_system_accounts(
        source_tenant_id=group.id,
        source_record_uuids=[source.uuid],
        target_tenant_ids=None,
        finish_status=GroupAssignmentStatus.RELEASED,
        current_user_id=9001,
    )
    assert repeat_release["results"][0]["action_status"] == "already_released"

    reassigned = await service.assign_system_accounts(
        source_tenant_id=group.id,
        source_record_uuids=[source.uuid],
        target_tenant_ids=[child.id],
        same_code_strategy="skip",
        current_user_id=9001,
    )
    assert reassigned["results"][0]["action_status"] == "reassigned"

    cancelled = await service.finish_system_accounts(
        source_tenant_id=group.id,
        source_record_uuids=[source.uuid],
        target_tenant_ids=None,
        finish_status=GroupAssignmentStatus.CANCELLED,
        current_user_id=9001,
    )
    assert cancelled["results"][0]["action_status"] == "cancelled"
    repeat_cancel = await service.finish_system_accounts(
        source_tenant_id=group.id,
        source_record_uuids=[source.uuid],
        target_tenant_ids=None,
        finish_status=GroupAssignmentStatus.CANCELLED,
        current_user_id=9001,
    )
    assert repeat_cancel["results"][0]["action_status"] == "already_cancelled"
    await target.refresh_from_db()
    assert target.deleted_at is None


@pytest.mark.asyncio
async def test_locked_fields_block_user_batch_and_employee_local_update(
    tortoise_db,
    patched_distribution_dependencies,
    monkeypatch: pytest.MonkeyPatch,
):
    group, children = await _seed_group("locks")
    child = children[0]
    source_user = await _create_user(group.id, "lockedacct")
    source_employee = await _create_employee(group.id, "EMP-LOCK")
    service = GroupAccountDistributionService()
    account_result = await service.assign_system_accounts(
        source_tenant_id=group.id,
        source_record_uuids=[source_user.uuid],
        target_tenant_ids=[child.id],
        same_code_strategy="skip",
        current_user_id=9001,
    )
    employee_result = await service.assign_employees(
        source_tenant_id=group.id,
        source_record_ids=[source_employee.id],
        target_tenant_ids=[child.id],
        same_code_strategy="skip",
        current_user_id=9001,
    )
    target_user_id = account_result["results"][0]["target_record_id"]
    target_employee_id = employee_result["results"][0]["target_record_id"]
    async with with_tenant(child.id, reason="测试读取锁定目标用户"):
        target_user = await User.get(id=target_user_id)

    async def no_roles(user_id: int, tenant_id: int, include_inactive: bool = False):
        return []

    monkeypatch.setattr(UserPermissionService, "get_user_roles", staticmethod(no_roles))
    async with with_tenant(child.id, reason="测试子公司本地编辑"):
        with pytest.raises(AuthorizationError, match="集团统一管控"):
            await UserService.update_user(
                child.id,
                target_user.uuid,
                UserUpdate(full_name="本地改名"),
                current_user_id=777,
            )
        batch = await UserService.batch_update_users(
            child.id,
            [target_user.uuid],
            UserUpdate(full_name="批量改名"),
            current_user_id=777,
        )
    assert batch["success_count"] == 0
    assert batch["failure_count"] == 1
    assert "集团统一管控" in batch["errors"][0]["message"]

    async with with_tenant(child.id, reason="测试子公司员工本地编辑"):
        with pytest.raises(AuthorizationError, match="集团统一管控"):
            await EmployeeProfileService().update_profile(
                child.id,
                target_employee_id,
                EmployeeProfileUpdate(full_name="本地员工名"),
                user_id=777,
            )

    await target_user.refresh_from_db()
    assert target_user.full_name == source_user.full_name


@pytest.mark.asyncio
async def test_operating_group_and_cross_group_targets_are_rejected(
    tortoise_db,
    patched_distribution_dependencies,
):
    operating, operating_children = await _seed_group(
        "operating",
        policy=GroupControlPolicy.OPERATING,
    )
    operating_user = await _create_user(operating.id, "operatingacct")
    with pytest.raises(AuthorizationError, match="仅管控型集团"):
        await GroupAccountDistributionService().assign_system_accounts(
            source_tenant_id=operating.id,
            source_record_uuids=[operating_user.uuid],
            target_tenant_ids=[operating_children[0].id],
            same_code_strategy="skip",
            current_user_id=9001,
        )

    group_a, children_a = await _seed_group("groupa")
    group_b, children_b = await _seed_group("groupb")
    source = await _create_user(group_a.id, "crossacct")
    cross_group = await GroupAccountDistributionService().assign_system_accounts(
        source_tenant_id=group_a.id,
        source_record_uuids=[source.uuid],
        target_tenant_ids=[children_a[0].id, children_b[0].id],
        same_code_strategy="skip",
        current_user_id=9001,
    )
    assert [item["action_status"] for item in cross_group["results"]] == ["assigned", "failed"]
    assert "直属子公司" in cross_group["results"][1]["message"]
    assert await GroupAssignmentRelation.filter(source_record_id=source.id).count() == 1
    assert await _user_by_username(children_a[0].id, "crossacct") is not None
    assert await _user_by_username(children_b[0].id, "crossacct") is None

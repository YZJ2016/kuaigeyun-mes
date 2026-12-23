"""spec 526：集团组织类型、管控策略与通用分配关系底座测试。"""

from uuid import uuid4

import pytest
import pytest_asyncio
from tortoise import Tortoise

from infra.exceptions.exceptions import AuthorizationError, ConflictError, ValidationError
from infra.models.group_assignment import GroupAssignmentRelation, GroupAssignmentStatus
from infra.models.tenant import GroupControlPolicy, Tenant, TenantOrganizationType
from infra.schemas.tenant import TenantCreate, TenantUpdate
from infra.services import group_assignment_service as assignment_module
from infra.services.group_assignment_service import GroupAssignmentService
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
            ]
        },
    )
    await Tortoise.generate_schemas()
    yield
    await Tortoise.close_connections()


def _create_payload(label: str, **overrides) -> TenantCreate:
    suffix = uuid4().hex[:10]
    values = {
        "name": f"{label}-{suffix}",
        "domain": f"d{suffix[:8]}",
        "max_users": 10,
        "max_storage": 128,
    }
    values.update(overrides)
    return TenantCreate(**values)


async def _seed_group_pair(
    *,
    label: str,
    policy: GroupControlPolicy = GroupControlPolicy.CONTROLLING,
) -> tuple[Tenant, Tenant]:
    suffix = uuid4().hex[:10]
    group = await Tenant.create(
        tenant_id=None,
        name=f"{label}-group-{suffix}",
        domain=f"{label}-g-{suffix}",
        organization_type=TenantOrganizationType.GROUP,
        group_control_policy=policy,
    )
    child = await Tenant.create(
        tenant_id=None,
        name=f"{label}-child-{suffix}",
        domain=f"{label}-c-{suffix}",
        parent_tenant_id=group.id,
        is_subtenant=True,
        organization_type=TenantOrganizationType.SUBSIDIARY,
        group_control_policy=GroupControlPolicy.NONE,
    )
    return group, child


def _patch_audit(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, int, int]]:
    calls: list[tuple[str, int, int]] = []

    async def fake_create(tenant_id: int, current_user_id: int):
        calls.append(("create", tenant_id, current_user_id))
        return {
            "created_by": current_user_id,
            "created_by_name": "集团管理员",
            "updated_by": current_user_id,
            "updated_by_name": "集团管理员",
        }

    async def fake_update(tenant_id: int, current_user_id: int):
        calls.append(("update", tenant_id, current_user_id))
        return {
            "updated_by": current_user_id,
            "updated_by_name": "集团管理员",
        }

    monkeypatch.setattr(assignment_module, "load_audit_fields_for_create", fake_create)
    monkeypatch.setattr(assignment_module, "load_audit_fields_for_update", fake_update)
    return calls


@pytest.mark.asyncio
async def test_create_tenant_defaults_and_valid_group_combinations(tortoise_db):
    service = TenantService()

    normal = await service.create_tenant(_create_payload("normaldefault"))
    assert normal.organization_type == TenantOrganizationType.NORMAL
    assert normal.group_control_policy == GroupControlPolicy.NONE

    controlling = await service.create_tenant(
        _create_payload(
            "controlgroup",
            organization_type=TenantOrganizationType.GROUP,
            group_control_policy=GroupControlPolicy.CONTROLLING,
        )
    )
    assert controlling.organization_type == TenantOrganizationType.GROUP
    assert controlling.group_control_policy == GroupControlPolicy.CONTROLLING

    operating = await service.create_tenant(
        _create_payload(
            "operatinggroup",
            organization_type=TenantOrganizationType.GROUP,
            group_control_policy=GroupControlPolicy.OPERATING,
        )
    )
    assert operating.group_control_policy == GroupControlPolicy.OPERATING


@pytest.mark.asyncio
async def test_create_tenant_rejects_inconsistent_type_policy(tortoise_db):
    service = TenantService()

    with pytest.raises(ValidationError, match="必须明确选择经营型或管控型"):
        await service.create_tenant(
            _create_payload("missingpolicy", organization_type=TenantOrganizationType.GROUP)
        )
    with pytest.raises(ValidationError, match="必须选择经营型或管控型"):
        await service.create_tenant(
            _create_payload(
                "groupnone",
                organization_type=TenantOrganizationType.GROUP,
                group_control_policy=GroupControlPolicy.NONE,
            )
        )
    with pytest.raises(ValidationError, match="仅集团公司"):
        await service.create_tenant(
            _create_payload(
                "normalcontrol",
                organization_type=TenantOrganizationType.NORMAL,
                group_control_policy=GroupControlPolicy.CONTROLLING,
            )
        )
    with pytest.raises(ValidationError, match="不能创建子公司"):
        await service.create_tenant(
            _create_payload("orphansub", organization_type=TenantOrganizationType.SUBSIDIARY)
        )


@pytest.mark.asyncio
async def test_subtenant_type_is_derived_and_cannot_parent(tortoise_db):
    service = TenantService()
    parent = await service.create_tenant(_create_payload("parentorg"))
    child = await service.create_tenant(
        _create_payload("childorg", parent_tenant_id=parent.id)
    )

    assert child.is_subtenant is True
    assert child.organization_type == TenantOrganizationType.SUBSIDIARY
    assert child.group_control_policy == GroupControlPolicy.NONE
    await parent.refresh_from_db()
    assert parent.organization_type == TenantOrganizationType.NORMAL
    assert parent.group_control_policy == GroupControlPolicy.NONE

    with pytest.raises(ValidationError, match="只能为子公司"):
        await service.create_tenant(
            _create_payload(
                "badchildtype",
                parent_tenant_id=parent.id,
                organization_type=TenantOrganizationType.NORMAL,
            )
        )
    with pytest.raises(ValidationError, match="子组织不允许再创建下级组织"):
        await service.create_tenant(
            _create_payload("grandchild", parent_tenant_id=child.id)
        )


@pytest.mark.asyncio
async def test_update_tenant_policy_combination_and_subtenant_lock(tortoise_db):
    service = TenantService()
    tenant = await service.create_tenant(_create_payload("upgrademe"))

    with pytest.raises(ValidationError, match="必须选择经营型或管控型"):
        await service.update_tenant(
            tenant.id,
            TenantUpdate(organization_type=TenantOrganizationType.GROUP),
        )
    with pytest.raises(ValidationError, match="组织类型不能为空"):
        await service.update_tenant(tenant.id, TenantUpdate(organization_type=None))
    with pytest.raises(ValidationError, match="集团管控策略不能为空"):
        await service.update_tenant(tenant.id, TenantUpdate(group_control_policy=None))

    updated = await service.update_tenant(
        tenant.id,
        TenantUpdate(
            organization_type=TenantOrganizationType.GROUP,
            group_control_policy=GroupControlPolicy.CONTROLLING,
        ),
    )
    assert updated.organization_type == TenantOrganizationType.GROUP
    assert updated.group_control_policy == GroupControlPolicy.CONTROLLING

    parent = await service.create_tenant(_create_payload("sublockparent"))
    child = await service.create_tenant(
        _create_payload("sublockchild", parent_tenant_id=parent.id)
    )
    with pytest.raises(ValidationError, match="不能改为普通公司或集团公司"):
        await service.update_tenant(
            child.id,
            TenantUpdate(
                organization_type=TenantOrganizationType.GROUP,
                group_control_policy=GroupControlPolicy.CONTROLLING,
            ),
        )


@pytest.mark.asyncio
async def test_assignment_requires_controlling_group_and_direct_subsidiary(tortoise_db):
    service = GroupAssignmentService()
    group, child = await _seed_group_pair(label="scopeok")
    assert (await service.assert_controlling_group_target(group.id, child.id))[0].id == group.id

    operating, operating_child = await _seed_group_pair(
        label="scopeoperating",
        policy=GroupControlPolicy.OPERATING,
    )
    with pytest.raises(AuthorizationError, match="仅管控型集团"):
        await service.assert_controlling_group_target(operating.id, operating_child.id)

    normal = await TenantService().create_tenant(_create_payload("scopenormal"))
    normal_child = await TenantService().create_tenant(
        _create_payload("scopenormalchild", parent_tenant_id=normal.id)
    )
    with pytest.raises(AuthorizationError, match="仅管控型集团"):
        await service.assert_controlling_group_target(normal.id, normal_child.id)

    other_group, other_child = await _seed_group_pair(label="scopeother")
    with pytest.raises(AuthorizationError, match="直属子公司"):
        await service.assert_controlling_group_target(group.id, other_child.id)
    with pytest.raises(AuthorizationError, match="来源组织自身"):
        await service.assert_controlling_group_target(group.id, group.id)


@pytest.mark.asyncio
async def test_assignment_create_retry_release_and_audit(tortoise_db, monkeypatch):
    audit_calls = _patch_audit(monkeypatch)
    service = GroupAssignmentService()
    group, child = await _seed_group_pair(label="assignok")

    relation = await service.create_assignment(
        source_tenant_id=group.id,
        target_tenant_id=child.id,
        object_type="material",
        source_record_id=101,
        source_record_uuid=str(uuid4()),
        source_record_code="MAT-101",
        target_record_id=201,
        target_record_uuid=str(uuid4()),
        locked_fields=["code", "name", "code"],
        current_user_id=77,
    )
    assert relation.tenant_id is None
    assert relation.status == GroupAssignmentStatus.ACTIVE
    assert relation.locked_fields == ["code", "name"]
    assert relation.created_by == 77
    assert relation.created_by_name == "集团管理员"
    assert relation.updated_by == 77
    assert ("create", group.id, 77) in audit_calls

    retried = await service.create_assignment(
        source_tenant_id=group.id,
        target_tenant_id=child.id,
        object_type="material",
        source_record_id=101,
        source_record_uuid=relation.source_record_uuid,
        source_record_code="MAT-101",
        target_record_id=202,
        target_record_uuid=str(uuid4()),
        locked_fields=["code"],
        current_user_id=77,
    )
    assert retried.id == relation.id
    assert retried.target_record_id == 202
    assert await GroupAssignmentRelation.filter(
        object_type="material",
        source_tenant_id=group.id,
        source_record_id=101,
        target_tenant_id=child.id,
    ).count() == 1

    rows = await service.list_assignments(
        source_tenant_id=group.id,
        target_tenant_id=child.id,
        object_type="material",
        status=GroupAssignmentStatus.ACTIVE,
    )
    assert [row.id for row in rows] == [relation.id]

    released = await service.release_assignment(
        assignment_id=relation.id,
        source_tenant_id=group.id,
        target_tenant_id=child.id,
        current_user_id=78,
    )
    assert released.status == GroupAssignmentStatus.RELEASED
    assert released.locked_fields == ["code"]
    assert released.target_record_id == 202
    assert released.updated_by == 78

    repeated = await service.release_assignment(
        assignment_id=relation.id,
        source_tenant_id=group.id,
        target_tenant_id=child.id,
        current_user_id=78,
    )
    assert repeated.status == GroupAssignmentStatus.RELEASED
    with pytest.raises(ConflictError, match="另一类解除动作"):
        await service.cancel_assignment(
            assignment_id=relation.id,
            source_tenant_id=group.id,
            target_tenant_id=child.id,
            current_user_id=78,
        )


@pytest.mark.asyncio
async def test_cancel_assignment_and_active_relation_block_policy_downgrade(
    tortoise_db,
    monkeypatch,
):
    _patch_audit(monkeypatch)
    assignment_service = GroupAssignmentService()
    tenant_service = TenantService()
    group, child = await _seed_group_pair(label="cancelguard")

    relation = await assignment_service.create_assignment(
        source_tenant_id=group.id,
        target_tenant_id=child.id,
        object_type="system_account",
        source_record_id=301,
        source_record_uuid=str(uuid4()),
        source_record_code="acct01",
        target_record_id=401,
        target_record_uuid=str(uuid4()),
        locked_fields=["username", "full_name"],
        current_user_id=77,
    )
    with pytest.raises(ValidationError, match="存在生效中的集团分配关系"):
        await tenant_service.update_tenant(
            group.id,
            TenantUpdate(group_control_policy=GroupControlPolicy.OPERATING),
        )

    cancelled = await assignment_service.cancel_assignment(
        assignment_id=relation.id,
        source_tenant_id=group.id,
        target_tenant_id=child.id,
        current_user_id=78,
    )
    assert cancelled.status == GroupAssignmentStatus.CANCELLED
    assert cancelled.target_record_id == 401

    downgraded = await tenant_service.update_tenant(
        group.id,
        TenantUpdate(group_control_policy=GroupControlPolicy.OPERATING),
    )
    assert downgraded.group_control_policy == GroupControlPolicy.OPERATING

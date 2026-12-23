"""spec 527：物料、客户、供应商集团分配与受控字段服务层测试。"""

from uuid import uuid4

import pytest
import pytest_asyncio
from tortoise import Tortoise

from apps.master_data.models.customer import Customer
from apps.master_data.models.material import Material
from apps.master_data.models.supplier import Supplier
from apps.master_data.schemas.material_schemas import (
    MaterialBatchUpdateSourceTypeRequest,
    MaterialUpdate,
)
from apps.master_data.schemas.supply_chain_schemas import CustomerUpdate, SupplierUpdate
from apps.master_data.services import group_distribution_service as distribution_module
from apps.master_data.services.group_distribution_service import (
    GroupDataDistributionService,
    assert_group_bulk_update_allowed,
)
from apps.master_data.services.material_service import MaterialService
from apps.master_data.services.supply_chain_service import SupplyChainService
from infra.domain.tenant_context import with_tenant
from infra.exceptions.exceptions import AuthorizationError, ValidationError
from infra.models.group_assignment import GroupAssignmentRelation, GroupAssignmentStatus
from infra.models.tenant import GroupControlPolicy, Tenant, TenantOrganizationType
from infra.services import group_assignment_service as assignment_module


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def tortoise_db():
    await Tortoise.init(
        db_url="sqlite://:memory:",
        modules={
            "models": [
                "infra.models.tenant",
                "infra.models.group_assignment",
                "apps.master_data.models.material",
                "apps.master_data.models.customer",
                "apps.master_data.models.supplier",
                "core.models.batch_rule",
                "core.models.serial_rule",
                "apps.master_data.models.material_texture",
                "apps.master_data.models.process",
                "apps.master_data.models.unit",
            ]
        },
    )
    await Tortoise.generate_schemas()
    yield
    await Tortoise.close_connections()


@pytest.fixture(autouse=True)
def patch_group_distribution_audit(monkeypatch):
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

    for module in (distribution_module, assignment_module):
        monkeypatch.setattr(module, "load_audit_fields_for_create", fake_create)
        monkeypatch.setattr(module, "load_audit_fields_for_update", fake_update)


async def _seed_group_pair(label: str):
    suffix = uuid4().hex[:10]
    group = await Tenant.create(
        tenant_id=None,
        name=f"{label}-group-{suffix}",
        domain=f"{label}-g-{suffix}",
        organization_type=TenantOrganizationType.GROUP,
        group_control_policy=GroupControlPolicy.CONTROLLING,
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


async def _seed_second_child(group: Tenant, label: str):
    suffix = uuid4().hex[:10]
    return await Tenant.create(
        tenant_id=None,
        name=f"{label}-child2-{suffix}",
        domain=f"{label}-c2-{suffix}",
        parent_tenant_id=group.id,
        is_subtenant=True,
        organization_type=TenantOrganizationType.SUBSIDIARY,
        group_control_policy=GroupControlPolicy.NONE,
    )


async def _create_customer(tenant_id: int, code: str, name: str, **overrides):
    values = {
        "tenant_id": tenant_id,
        "code": code,
        "name": name,
        "short_name": overrides.pop("short_name", None),
        "phone": overrides.pop("phone", None),
        "category": overrides.pop("category", None),
        "tax_registration_no": overrides.pop("tax_registration_no", None),
        "is_active": overrides.pop("is_active", True),
    }
    values.update(overrides)
    return await Customer.create(**values)


async def _create_supplier(tenant_id: int, code: str, name: str, **overrides):
    values = {
        "tenant_id": tenant_id,
        "code": code,
        "name": name,
        "short_name": overrides.pop("short_name", None),
        "category": overrides.pop("category", None),
        "tax_registration_no": overrides.pop("tax_registration_no", None),
        "is_active": overrides.pop("is_active", True),
    }
    values.update(overrides)
    return await Supplier.create(**values)


async def _create_material(tenant_id: int, code: str, name: str, **overrides):
    values = {
        "tenant_id": tenant_id,
        "main_code": overrides.pop("main_code", code),
        "code": code,
        "name": name,
        "specification": overrides.pop("specification", None),
        "base_unit": overrides.pop("base_unit", "个"),
        "inventory_unit": overrides.pop("inventory_unit", "个"),
        "source_type": overrides.pop("source_type", "Buy"),
        "variant_managed": overrides.pop("variant_managed", False),
        "variant_attributes": overrides.pop("variant_attributes", None),
        "is_active": overrides.pop("is_active", True),
    }
    values.update(overrides)
    return await Material.create(**values)


@pytest.mark.asyncio
async def test_customer_distribution_sync_lock_and_release(tortoise_db):
    group, child = await _seed_group_pair("cusbasic")
    async with with_tenant(group.id):
        source = await _create_customer(
            group.id,
            "C527001",
            "集团客户甲",
            short_name="客户甲",
            phone="13800000000",
            category="A",
            revenue_recognition_override="manual",
        )

    service = GroupDataDistributionService()
    without_relation = await service.sync_assignments(
        source_tenant_id=group.id,
        object_type="customer",
        source_record_uuids=[source.uuid],
        current_user_id=7,
    )
    assert len(without_relation) == 1
    assert without_relation[0]["status"] == "failed"
    assert without_relation[0]["message"] == "没有可同步的有效分配关系"

    rows = await service.distribute(
        source_tenant_id=group.id,
        object_type="customer",
        source_record_uuids=[source.uuid],
        target_tenant_ids=[child.id],
        same_code_strategy="claim",
        current_user_id=7,
    )
    assert rows[0]["status"] == "created"

    async with with_tenant(child.id):
        target = await Customer.filter(tenant_id=child.id, code="C527001").first()
    assert target is not None
    assert target.name == "集团客户甲"
    assert target.phone == "13800000000"
    assert target.pool_status == "pool"
    assert target.salesman_id is None
    assert target.revenue_recognition_override is None
    assert target.created_by == 7

    repeat = await service.distribute(
        source_tenant_id=group.id,
        object_type="customer",
        source_record_uuids=[source.uuid],
        target_tenant_ids=[child.id],
        same_code_strategy="skip",
        current_user_id=7,
    )
    assert repeat[0]["status"] == "already_assigned"
    async with with_tenant(child.id):
        assert await Customer.filter(tenant_id=child.id, code="C527001").count() == 1

    with pytest.raises(ValidationError, match="锁定字段"):
        async with with_tenant(child.id):
            await SupplyChainService.update_customer(
                child.id,
                target.uuid,
                CustomerUpdate(name="子公司私改名称"),
                None,
            )

    async with with_tenant(child.id):
        editable = await SupplyChainService.update_customer(
            child.id,
            target.uuid,
            CustomerUpdate(phone="13900000000"),
            None,
        )
    assert editable.phone == "13900000000"

    with pytest.raises(ValidationError, match="通过外部同步停用"):
        async with with_tenant(child.id):
            await assert_group_bulk_update_allowed(
                tenant_id=child.id,
                object_type="customer",
                queryset=Customer.filter(tenant_id=child.id, uuid=target.uuid),
                proposed_factory=lambda _row: {"is_active": False},
                action_label="通过外部同步停用",
            )

    async with with_tenant(group.id):
        source.name = "集团客户甲-集团改"
        source.short_name = "集团改"
        await source.save(update_fields=["name", "short_name", "updated_at"])
    synced = await service.sync_assignments(
        source_tenant_id=group.id,
        object_type="customer",
        source_record_uuids=[source.uuid],
        current_user_id=7,
    )
    assert synced[0]["status"] == "updated"
    async with with_tenant(child.id):
        await target.refresh_from_db()
    assert target.name == "集团客户甲-集团改"
    assert target.short_name == "集团改"
    assert target.phone == "13900000000"

    finished = await service.finish_assignments(
        source_tenant_id=group.id,
        object_type="customer",
        source_record_uuids=[source.uuid],
        action="release",
        current_user_id=7,
    )
    assert finished[0]["status"] == "released"
    async with with_tenant(child.id):
        await target.refresh_from_db()
    assert target is not None
    relation = await GroupAssignmentRelation.filter(id=rows[0]["assignment_id"]).first()
    assert relation.status == GroupAssignmentStatus.RELEASED

    repeated = await service.finish_assignments(
        source_tenant_id=group.id,
        object_type="customer",
        source_record_uuids=[source.uuid],
        action="release",
        current_user_id=7,
    )
    assert repeated[0]["status"] == "already_released"
    cancelled = await service.finish_assignments(
        source_tenant_id=group.id,
        object_type="customer",
        source_record_uuids=[source.uuid],
        action="cancel",
        current_user_id=7,
    )
    assert cancelled[0]["status"] == "failed"

    async with with_tenant(child.id):
        target.name = "释放后子公司改名"
        await target.save(update_fields=["name", "updated_at"])
    redistributed = await service.distribute(
        source_tenant_id=group.id,
        object_type="customer",
        source_record_uuids=[source.uuid],
        target_tenant_ids=[child.id],
        same_code_strategy="skip",
        current_user_id=7,
    )
    assert redistributed[0]["status"] == "reassigned"
    async with with_tenant(child.id):
        await target.refresh_from_db()
    assert target.name == "集团客户甲-集团改"


@pytest.mark.asyncio
async def test_customer_same_code_claim_skip_and_conflict(tortoise_db):
    group, child = await _seed_group_pair("cussame")
    child2 = await _seed_second_child(group, "cussame")
    async with with_tenant(group.id):
        source = await _create_customer(
            group.id,
            "C527SAME",
            "同码客户",
            short_name="集团简称",
            tax_registration_no="TAX-C",
        )
    async with with_tenant(child.id):
        existing = await _create_customer(
            child.id,
            "C527SAME",
            "同码客户",
            short_name="本地简称",
            tax_registration_no="TAX-C",
        )
    async with with_tenant(child2.id):
        await _create_customer(child2.id, "C527SAME", "不同客户")

    service = GroupDataDistributionService()
    claimed = await service.distribute(
        source_tenant_id=group.id,
        object_type="customer",
        source_record_uuids=[source.uuid],
        target_tenant_ids=[child.id],
        same_code_strategy="claim",
        current_user_id=7,
    )
    assert claimed[0]["status"] == "claimed"
    assert claimed[0]["target_record_uuid"] == existing.uuid
    async with with_tenant(child.id):
        await existing.refresh_from_db()
    assert existing.short_name == "集团简称"

    skipped = await service.distribute(
        source_tenant_id=group.id,
        object_type="customer",
        source_record_uuids=[source.uuid],
        target_tenant_ids=[child2.id],
        same_code_strategy="skip",
        current_user_id=7,
    )
    assert skipped[0]["status"] == "skipped"

    conflicted = await service.distribute(
        source_tenant_id=group.id,
        object_type="customer",
        source_record_uuids=[source.uuid],
        target_tenant_ids=[child2.id],
        same_code_strategy="claim",
        current_user_id=7,
    )
    assert conflicted[0]["status"] == "failed"
    assert "不能认领" in conflicted[0]["message"]


@pytest.mark.asyncio
async def test_supplier_first_distribution_and_same_code_claim_skip_conflict(tortoise_db):
    group, child = await _seed_group_pair("supsame")
    child2 = await _seed_second_child(group, "supsame")
    async with with_tenant(group.id):
        source = await _create_supplier(
            group.id,
            "S527001",
            "集团供应商",
            short_name="集团供",
            category="核心",
            tax_registration_no="TAX-1",
        )
        new_source = await _create_supplier(group.id, "S527NEW", "新供应商")
    async with with_tenant(child.id):
        existing = await _create_supplier(
            child.id,
            "S527001",
            "集团供应商",
            short_name="本地简称",
            tax_registration_no="TAX-1",
        )
    async with with_tenant(child2.id):
        await _create_supplier(child2.id, "S527001", "完全不同供应商")

    service = GroupDataDistributionService()
    created = await service.distribute(
        source_tenant_id=group.id,
        object_type="supplier",
        source_record_uuids=[new_source.uuid],
        target_tenant_ids=[child.id],
        same_code_strategy="claim",
        current_user_id=7,
    )
    assert created[0]["status"] == "created"

    claimed = await service.distribute(
        source_tenant_id=group.id,
        object_type="supplier",
        source_record_uuids=[source.uuid],
        target_tenant_ids=[child.id],
        same_code_strategy="claim",
        current_user_id=7,
    )
    assert claimed[0]["status"] == "claimed"
    assert claimed[0]["target_record_uuid"] == existing.uuid
    async with with_tenant(child.id):
        await existing.refresh_from_db()
    assert existing.short_name == "集团供"
    assert existing.category == "核心"

    skipped = await service.distribute(
        source_tenant_id=group.id,
        object_type="supplier",
        source_record_uuids=[source.uuid],
        target_tenant_ids=[child2.id],
        same_code_strategy="skip",
        current_user_id=7,
    )
    assert skipped[0]["status"] == "skipped"
    assert skipped[0]["assignment_id"] is None

    conflicted = await service.distribute(
        source_tenant_id=group.id,
        object_type="supplier",
        source_record_uuids=[source.uuid],
        target_tenant_ids=[child2.id],
        same_code_strategy="claim",
        current_user_id=7,
    )
    assert conflicted[0]["status"] == "failed"
    assert "不能认领" in conflicted[0]["message"]

    with pytest.raises(ValidationError, match="锁定字段"):
        async with with_tenant(child.id):
            await SupplyChainService.update_supplier(
                child.id,
                existing.uuid,
                SupplierUpdate(name="子公司私改供应商"),
                None,
            )


@pytest.mark.asyncio
async def test_material_family_distribution_sync_lock_and_same_code_branches(tortoise_db, monkeypatch):
    group, child = await _seed_group_pair("matbasic")
    child2 = await _seed_second_child(group, "matbasic")
    async with with_tenant(group.id):
        master = await _create_material(
            group.id,
            "M527001",
            "属性物料",
            specification="系列",
            variant_managed=True,
            variant_attributes=None,
            description="集团描述",
        )
        sku = await _create_material(
            group.id,
            "M527001-SKU001",
            "属性物料-红",
            main_code="M527001",
            specification="红",
            variant_managed=True,
            variant_attributes={"颜色": "红"},
        )

    service = GroupDataDistributionService()
    rows = await service.distribute(
        source_tenant_id=group.id,
        object_type="material",
        source_record_uuids=[sku.uuid, master.uuid],
        target_tenant_ids=[child.id],
        same_code_strategy="claim",
        current_user_id=7,
    )
    assert [row["status"] for row in rows] == ["created", "created"]
    async with with_tenant(child.id):
        target_master = await Material.filter(tenant_id=child.id, code="M527001").first()
        target_sku = await Material.filter(tenant_id=child.id, code="M527001-SKU001").first()
    assert target_master.group_id is None
    assert target_master.process_route_id is None
    assert target_master.defaults is None
    assert target_sku.main_code == "M527001"
    assert target_sku.variant_attributes == {"颜色": "红"}

    with pytest.raises(ValidationError, match="锁定字段"):
        async with with_tenant(child.id):
            await MaterialService.update_material(
                child.id,
                target_master.uuid,
                MaterialUpdate(name="子公司私改物料"),
                current_user=None,
            )
    with pytest.raises(ValidationError, match="批量修改来源类型"):
        async with with_tenant(child.id):
            await MaterialService.bulk_update_material_source_type(
                child.id,
                MaterialBatchUpdateSourceTypeRequest(
                    material_uuids=[target_master.uuid],
                    sourceType="Make",
                ),
            )

    from apps.master_data.services.unit_service import MaterialUnitService

    with pytest.raises(ValidationError, match="单位编码重命名"):
        async with with_tenant(child.id):
            await MaterialUnitService._cascade_unit_code_rename(child.id, "个", "件")

    from apps.master_data.services.material_source_service import MaterialSourceChangeService

    async def fake_check_change_impact(*args, **kwargs):
        return {"can_change": True, "impact": {"warnings": []}}

    monkeypatch.setattr(
        MaterialSourceChangeService,
        "check_change_impact",
        staticmethod(fake_check_change_impact),
    )
    with pytest.raises(ValidationError, match="锁定字段"):
        async with with_tenant(child.id):
            await MaterialSourceChangeService.apply_source_change(
                tenant_id=child.id,
                material_uuid=target_master.uuid,
                new_source_type="Outsource",
                current_user=None,
                updated_by=0,
            )

    async with with_tenant(child.id):
        target_master.description = "子公司本地描述"
        await target_master.save(update_fields=["description", "updated_at"])
    async with with_tenant(group.id):
        master.specification = "系列-集团改"
        master.is_active = False
        await master.save(update_fields=["specification", "is_active", "updated_at"])
    synced = await service.sync_assignments(
        source_tenant_id=group.id,
        object_type="material",
        source_record_uuids=[master.uuid],
        current_user_id=7,
    )
    assert synced[0]["status"] == "updated"
    async with with_tenant(child.id):
        await target_master.refresh_from_db()
    assert target_master.specification == "系列-集团改"
    assert target_master.is_active is False
    assert target_master.description == "子公司本地描述"

    async with with_tenant(child2.id):
        same = await _create_material(
            child2.id,
            "M527001",
            "属性物料",
            specification="系列-集团改",
            variant_managed=True,
            variant_attributes=None,
        )
        different = await _create_material(
            child2.id,
            "M527001-SKU001",
            "完全不同物料",
            main_code="M527001",
            variant_managed=True,
            variant_attributes={"颜色": "蓝"},
        )
    skipped = await service.distribute(
        source_tenant_id=group.id,
        object_type="material",
        source_record_uuids=[master.uuid, sku.uuid],
        target_tenant_ids=[child2.id],
        same_code_strategy="skip",
        current_user_id=7,
    )
    assert [row["status"] for row in skipped] == ["skipped", "skipped"]

    claimed = await service.distribute(
        source_tenant_id=group.id,
        object_type="material",
        source_record_uuids=[master.uuid],
        target_tenant_ids=[child2.id],
        same_code_strategy="claim",
        current_user_id=7,
    )
    assert claimed[0]["status"] == "claimed"
    assert claimed[0]["target_record_uuid"] == same.uuid

    conflicted = await service.distribute(
        source_tenant_id=group.id,
        object_type="material",
        source_record_uuids=[sku.uuid],
        target_tenant_ids=[child2.id],
        same_code_strategy="claim",
        current_user_id=7,
    )
    assert conflicted[0]["status"] == "failed"
    assert "不能认领" in conflicted[0]["message"]
    assert different.name == "完全不同物料"

    # 主编号是物料族键：同步主物料主编号时，目标租户同族 SKU 一并级联，SKU 独立编码保留。
    async with with_tenant(group.id):
        master.main_code = "M527002"
        master.code = "M527002"
        sku.main_code = "M527002"
        await master.save(update_fields=["main_code", "code", "updated_at"])
        await sku.save(update_fields=["main_code", "updated_at"])
    family_synced = await service.sync_assignments(
        source_tenant_id=group.id,
        object_type="material",
        source_record_uuids=[master.uuid],
        target_tenant_ids=[child.id],
        current_user_id=7,
    )
    assert family_synced[0]["status"] in {"updated", "no_change"}
    async with with_tenant(child.id):
        await target_master.refresh_from_db()
        await target_sku.refresh_from_db()
    assert target_master.main_code == "M527002"
    assert target_master.code == "M527002"
    assert target_sku.main_code == "M527002"
    assert target_sku.code == "M527001-SKU001"


@pytest.mark.asyncio
async def test_distribution_rejects_non_controlling_group_and_cross_group_target(tortoise_db):
    group, child = await _seed_group_pair("scope527")
    other_group, other_child = await _seed_group_pair("scope527other")
    async with with_tenant(group.id):
        customer = await _create_customer(group.id, "C527SCOPE", "范围客户")

    service = GroupDataDistributionService()
    rows = await service.distribute(
        source_tenant_id=group.id,
        object_type="customer",
        source_record_uuids=[customer.uuid],
        target_tenant_ids=[other_child.id],
        same_code_strategy="claim",
        current_user_id=7,
    )
    assert rows[0]["status"] == "failed"
    assert "直属子公司" in rows[0]["message"]

    normal_suffix = uuid4().hex[:8]
    normal = await Tenant.create(
        tenant_id=None,
        name=f"normal-{normal_suffix}",
        domain=f"normal-{normal_suffix}",
        organization_type=TenantOrganizationType.NORMAL,
        group_control_policy=GroupControlPolicy.NONE,
    )
    with pytest.raises(AuthorizationError, match="仅管控型集团"):
        await service.distribute(
            source_tenant_id=normal.id,
            object_type="customer",
            source_record_uuids=[customer.uuid],
            target_tenant_ids=[child.id],
            same_code_strategy="claim",
            current_user_id=7,
        )

    assert child.parent_tenant_id == group.id
    assert other_child.parent_tenant_id == other_group.id

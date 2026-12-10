"""多角色数据权限：先并集有效访问再鉴权；默认「全部」按角色并集，不得被另一角色收敛覆盖。"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from core.services.authorization.data_scope_service import DataScopeService
from core.services.authorization.effective_access_service import EffectiveUserAccess


def _access(*, roles, role_resource_keys=None, is_admin_bypass=False):
    keys = role_resource_keys
    if keys is None:
        keys = {
            (getattr(r, "uuid", None) or ""): frozenset({"kuaizhizao:work-order"})
            for r in roles
            if (getattr(r, "uuid", None) or "")
        }
    return EffectiveUserAccess(
        user_id=1,
        tenant_id=1,
        roles=tuple(roles),
        permission_codes=frozenset(),
        role_resource_keys=keys,
        is_admin_bypass=is_admin_bypass,
    )


@pytest.mark.asyncio
async def test_apply_no_explicit_policies_is_all_for_internal():
    """未落库策略时厂内角色默认全部，与矩阵「默认：全部」一致，不得静默收敛为本人。"""
    qs = MagicMock()
    qs.filter.return_value = qs

    role = SimpleNamespace(uuid="role-a", role_type="internal", external_partner_type=None)
    access = _access(roles=[role], role_resource_keys={"role-a": frozenset({"kuaizhizao:work-order"})})

    with patch(
        "core.services.authorization.effective_access_service.EffectiveAccessService.get",
        new=AsyncMock(return_value=access),
    ), patch.object(
        DataScopeService,
        "_load_policies",
        new=AsyncMock(return_value=[]),
    ), patch.object(
        DataScopeService,
        "_default_external_partner_q",
        new=AsyncMock(return_value=None),
    ):
        result = await DataScopeService.apply(
            qs,
            tenant_id=1,
            user=SimpleNamespace(id=1),
            resource="kuaizhizao:work-order",
        )

    assert result is qs
    qs.filter.assert_not_called()


@pytest.mark.asyncio
async def test_effective_access_is_unique_merge_source_for_apply():
    """DataScope.apply 须走 EffectiveAccessService，禁止再按角色循环 filter_roles。"""
    import inspect

    src = inspect.getsource(DataScopeService.apply)
    assert "EffectiveAccessService" in src
    assert "filter_roles_granting_resource" not in src
    assert "_filter_roles_with_function_resource" not in src


@pytest.mark.asyncio
async def test_apply_unconfigured_internal_role_uses_all_default_in_union():
    """本人策略加上未落库、资源默认全部的厂内角色，可见范围是全部。"""
    qs = MagicMock()
    qs.filter.return_value = qs

    role_open = SimpleNamespace(uuid="role-a", role_type="internal", external_partner_type=None)
    role_self = SimpleNamespace(uuid="role-b", role_type="internal", external_partner_type=None)
    self_policy = SimpleNamespace(
        role_uuid="role-b",
        scope_type="scope_self",
        scope_payload=None,
    )
    resource = "kuaizhizao:work-order"
    access = _access(
        roles=[role_open, role_self],
        role_resource_keys={
            "role-a": frozenset({resource}),
            "role-b": frozenset({resource}),
        },
    )
    profile = SimpleNamespace(
        partner_code_field="",
        no_policy_default_resolver=None,
        self_scope_resolver=None,
    )
    load_policies = AsyncMock(return_value=[self_policy])

    with patch(
        "core.services.authorization.effective_access_service.EffectiveAccessService.get",
        new=AsyncMock(return_value=access),
    ), patch.object(
        DataScopeService,
        "_load_policies",
        new=load_policies,
    ), patch.object(
        DataScopeService,
        "_department_context",
        new=AsyncMock(return_value=(None, [1])),
    ), patch(
        "core.services.authorization.data_scope_service.get_resource_profile",
        return_value=profile,
    ):
        result = await DataScopeService.apply(
            qs,
            tenant_id=42,
            user=SimpleNamespace(id=1),
            resource=resource,
        )

    assert result is qs
    qs.filter.assert_not_called()
    assert load_policies.await_args.args[0] == 42


@pytest.mark.asyncio
async def test_apply_restrictive_roles_or_filters():
    qs = MagicMock()
    filtered = MagicMock()
    qs.filter.return_value = filtered

    role_a = SimpleNamespace(uuid="role-a", role_type="internal", external_partner_type=None)
    role_b = SimpleNamespace(uuid="role-b", role_type="internal", external_partner_type=None)
    policies = [
        SimpleNamespace(role_uuid="role-a", scope_type="scope_self", scope_payload=None),
        SimpleNamespace(role_uuid="role-b", scope_type="scope_self", scope_payload=None),
    ]
    resource = "haoligo:finance-equipment-contracts"
    access = _access(
        roles=[role_a, role_b],
        role_resource_keys={
            "role-a": frozenset({resource}),
            "role-b": frozenset({resource}),
        },
    )

    with patch(
        "core.services.authorization.effective_access_service.EffectiveAccessService.get",
        new=AsyncMock(return_value=access),
    ), patch.object(
        DataScopeService,
        "_load_policies",
        new=AsyncMock(return_value=policies),
    ), patch.object(
        DataScopeService,
        "_department_context",
        new=AsyncMock(return_value=(None, [1])),
    ), patch.object(
        DataScopeService,
        "_policy_to_q",
        new=AsyncMock(side_effect=[MagicMock(), MagicMock()]),
    ):
        result = await DataScopeService.apply(
            qs,
            tenant_id=1,
            user=SimpleNamespace(id=1),
            resource=resource,
        )

    assert result is filtered
    qs.filter.assert_called_once()


@pytest.mark.asyncio
async def test_apply_external_partner_ignores_self_uses_manufacturer_code():
    """设备制造商等外协：有 partner_code_field 时按绑定厂商编码，不被 scope_self（登记人）挡住。"""
    from tortoise.expressions import Q

    qs = MagicMock()
    filtered = MagicMock()
    qs.filter.return_value = filtered

    role = SimpleNamespace(
        uuid="role-mfr",
        role_type="external",
        external_partner_type="manufacturer",
    )
    self_policy = SimpleNamespace(
        role_uuid="role-mfr",
        scope_type="scope_self",
        scope_payload=None,
    )
    profile = SimpleNamespace(
        partner_code_field="manufacturer_code",
        applicant_user_id_field="reporter_user_id",
        created_by_user_id_field=None,
        partner_dimension="manufacturer",
        no_policy_default_resolver=None,
    )
    partner_q = Q(manufacturer_code__in=["ZW"])
    resource = "haoligo:finance-equipment-contracts"
    access = _access(
        roles=[role],
        role_resource_keys={"role-mfr": frozenset({resource})},
    )

    with patch(
        "core.services.authorization.effective_access_service.EffectiveAccessService.get",
        new=AsyncMock(return_value=access),
    ), patch(
        "core.services.authorization.data_scope_service.get_resource_profile",
        return_value=profile,
    ), patch.object(
        DataScopeService,
        "_load_policies",
        new=AsyncMock(return_value=[self_policy]),
    ), patch.object(
        DataScopeService,
        "_department_context",
        new=AsyncMock(return_value=(None, [1])),
    ), patch.object(
        DataScopeService,
        "_external_partner_q_for_role",
        new=AsyncMock(return_value=partner_q),
    ):
        result = await DataScopeService.apply(
            qs,
            tenant_id=1,
            user=SimpleNamespace(id=1),
            resource=resource,
        )

    assert result is filtered
    qs.filter.assert_called_once()


@pytest.mark.asyncio
async def test_roles_for_data_scope_prefers_granting_roles_only():
    role_sales = SimpleNamespace(uuid="r-sales", role_type="internal", external_partner_type=None)
    role_other = SimpleNamespace(uuid="r-other", role_type="internal", external_partner_type=None)
    access = EffectiveUserAccess(
        user_id=1,
        tenant_id=1,
        roles=(role_sales, role_other),
        permission_codes=frozenset({"kuaizhizao:sales-order:read"}),
        role_resource_keys={
            "r-sales": frozenset({"kuaizhizao:sales-order"}),
            "r-other": frozenset({"kuaizhizao:work-order"}),
        },
        is_admin_bypass=False,
    )
    scoped = access.roles_for_data_scope("kuaizhizao:sales-order")
    assert scoped == [role_sales]


@pytest.mark.asyncio
async def test_roles_for_data_scope_internal_customer_key_inherits_host_module():
    role_sales = SimpleNamespace(uuid="r-sales", role_type="internal", external_partner_type=None)
    access = EffectiveUserAccess(
        user_id=1,
        tenant_id=1,
        roles=(role_sales,),
        permission_codes=frozenset({"kuaizhizao:customer-follow-up:create"}),
        role_resource_keys={
            "r-sales": frozenset({"kuaizhizao:customer-follow-up"}),
        },
        is_admin_bypass=False,
    )
    from core.services.authorization.data_scope_resource_registry import (
        register_data_scope_function_grant_source,
    )

    register_data_scope_function_grant_source(
        "kuaizhizao:customer-follow-up-customer",
        "kuaizhizao:customer-follow-up",
    )
    scoped = access.roles_for_data_scope("kuaizhizao:customer-follow-up-customer")
    assert scoped == [role_sales]


@pytest.mark.asyncio
async def test_policy_self_uses_profile_self_scope_resolver_followable():
    """跟进父客户「本人」须含本人/协作/公海，不得只匹配 salesman_id。"""
    from core.models.data_permission_policy import DataScopeType
    from core.services.authorization.data_scope_constants import RESOLVER_CUSTOMER_SALESMAN_POOL
    from core.services.authorization.data_scope_resource_registry import DataScopeResourceProfile
    from core.services.authorization.data_scope_resolvers import register_builtin_scope_resolvers

    register_builtin_scope_resolvers()
    profile = DataScopeResourceProfile(
        applicant_user_id_field="salesman_id",
        department_uuid_field=None,
        no_policy_default_resolver=RESOLVER_CUSTOMER_SALESMAN_POOL,
        self_scope_resolver=RESOLVER_CUSTOMER_SALESMAN_POOL,
    )
    policy = SimpleNamespace(scope_type=DataScopeType.SELF, scope_payload=None)
    mine_q = MagicMock(name="mine_q")
    public_q = MagicMock(name="public_q")
    combined = MagicMock(name="combined_q")
    mine_q.__or__ = MagicMock(return_value=combined)

    with patch(
        "apps.kuaizhizao.services.customer_pool_service.list_collaborator_customer_ids",
        new=AsyncMock(return_value=[9, 10]),
    ), patch(
        "apps.kuaizhizao.services.customer_pool_list_core.customer_pool_mine_scope_q",
        return_value=mine_q,
    ) as mine_scope, patch(
        "apps.kuaizhizao.services.customer_pool_list_core.customer_pool_effective_public_q",
        return_value=public_q,
    ):
        part = await DataScopeService._policy_to_q(
            policy,
            tenant_id=1,
            user=SimpleNamespace(id=7),
            resource="kuaizhizao:customer-follow-up-customer",
            profile=profile,
            dept_uuids=[],
            dept_user_ids=[7],
        )

    assert part is combined
    mine_scope.assert_called_once_with(
        current_user_id=7,
        collaborator_customer_ids=[9, 10],
    )
    mine_q.__or__.assert_called_once_with(public_q)


def test_host_reference_data_scope_maps_follow_up_customer_dropdown():
    from core.services.authorization.data_scope_resource_registry import (
        register_host_reference_data_scope,
        resolve_host_reference_data_scope,
    )

    register_host_reference_data_scope(
        "master-data:supply-chain:customer",
        "kuaizhizao:customer-follow-up",
        "kuaizhizao:customer-follow-up-customer",
    )
    assert (
        resolve_host_reference_data_scope(
            "master-data:supply-chain:customer",
            "kuaizhizao:customer-follow-up",
        )
        == "kuaizhizao:customer-follow-up-customer"
    )
    assert (
        resolve_host_reference_data_scope(
            "master-data:supply-chain:customer",
            "kuaizhizao:sales-order",
        )
        is None
    )


@pytest.mark.asyncio
async def test_apply_single_role_department_filters_sales_order_by_salesman_pool():
    """单角色 scope_department + 销售订单：必须对 queryset 施加 salesman_id 部门成员过滤。"""
    from tortoise.expressions import Q

    from apps.kuaizhizao.authorization.data_scope_setup import register_kuaizhizao_data_scope_profiles

    register_kuaizhizao_data_scope_profiles()

    qs = MagicMock()
    filtered = MagicMock()
    qs.filter.return_value = filtered

    role = SimpleNamespace(uuid="role-sales", role_type="internal", external_partner_type=None)
    dept_policy = SimpleNamespace(
        role_uuid="role-sales",
        scope_type="scope_department",
        scope_payload=None,
    )
    resource = "kuaizhizao:sales-order"
    dept_user_ids = [10, 11, 12]
    access = _access(
        roles=[role],
        role_resource_keys={"role-sales": frozenset({resource})},
    )

    with patch(
        "core.services.authorization.effective_access_service.EffectiveAccessService.get",
        new=AsyncMock(return_value=access),
    ), patch.object(
        DataScopeService,
        "_load_policies",
        new=AsyncMock(return_value=[dept_policy]),
    ), patch.object(
        DataScopeService,
        "_department_context",
        new=AsyncMock(return_value=(["dept-uuid-a"], dept_user_ids)),
    ), patch(
        "core.services.authorization.data_scope_service.model_has_field",
        return_value=False,
    ):
        result = await DataScopeService.apply(
            qs,
            tenant_id=1,
            user=SimpleNamespace(id=10),
            resource=resource,
        )

    assert result is filtered
    qs.filter.assert_called_once()
    filter_q = qs.filter.call_args[0][0]
    assert isinstance(filter_q, Q)
    assert filter_q.filters.get("salesman_id__in") == dept_user_ids


@pytest.mark.asyncio
async def test_apply_department_widens_when_second_internal_role_defaults_to_all():
    """销售订单默认全部：本部门角色与未落库厂内角色并集后不限制。"""
    from apps.kuaizhizao.authorization.data_scope_setup import register_kuaizhizao_data_scope_profiles

    register_kuaizhizao_data_scope_profiles()

    qs = MagicMock()
    qs.filter.return_value = qs

    role_dept = SimpleNamespace(uuid="role-dept", role_type="internal", external_partner_type=None)
    role_open = SimpleNamespace(uuid="role-open", role_type="internal", external_partner_type=None)
    dept_policy = SimpleNamespace(
        role_uuid="role-dept",
        scope_type="scope_department",
        scope_payload=None,
    )
    resource = "kuaizhizao:sales-order"
    dept_user_ids = [10, 11]
    access = _access(
        roles=[role_dept, role_open],
        role_resource_keys={
            "role-dept": frozenset({resource}),
            "role-open": frozenset({resource}),
        },
    )

    with patch(
        "core.services.authorization.effective_access_service.EffectiveAccessService.get",
        new=AsyncMock(return_value=access),
    ), patch.object(
        DataScopeService,
        "_load_policies",
        new=AsyncMock(return_value=[dept_policy]),
    ), patch.object(
        DataScopeService,
        "_department_context",
        new=AsyncMock(return_value=(["dept-uuid"], dept_user_ids)),
    ), patch(
        "core.services.authorization.data_scope_service.model_has_field",
        return_value=False,
    ):
        result = await DataScopeService.apply(
            qs,
            tenant_id=1,
            user=SimpleNamespace(id=10),
            resource=resource,
        )

    assert result is qs
    qs.filter.assert_not_called()


@pytest.mark.asyncio
async def test_apply_unconfigured_internal_unions_profile_default_with_department():
    """客户资源画像默认不是全部时，未配置角色使用该默认，再与已配置角色并集。"""
    from tortoise.expressions import Q

    qs = MagicMock()
    filtered = MagicMock()
    qs.filter.return_value = filtered

    role_dept = SimpleNamespace(uuid="role-dept", role_type="internal", external_partner_type=None)
    role_open = SimpleNamespace(uuid="role-open", role_type="internal", external_partner_type=None)
    dept_policy = SimpleNamespace(
        role_uuid="role-dept",
        scope_type="scope_department",
        scope_payload=None,
    )
    resource = "kuaizhizao:customer-follow-up-customer"
    dept_q = Q(salesman_id__in=[10, 11])
    default_q = Q(customer_id__in=[3, 4])
    profile = SimpleNamespace(
        partner_code_field="",
        no_policy_default_resolver="customer_salesman_pool",
        self_scope_resolver="customer_salesman_pool",
        applicant_user_id_field="salesman_id",
        department_uuid_field=None,
    )
    access = _access(
        roles=[role_dept, role_open],
        role_resource_keys={
            "role-dept": frozenset({resource}),
            "role-open": frozenset({resource}),
        },
    )

    async def resolver(ctx):
        assert ctx.user_id == 10
        assert ctx.department_user_ids == [10]
        return default_q

    with patch(
        "core.services.authorization.effective_access_service.EffectiveAccessService.get",
        new=AsyncMock(return_value=access),
    ), patch.object(
        DataScopeService,
        "_load_policies",
        new=AsyncMock(return_value=[dept_policy]),
    ), patch.object(
        DataScopeService,
        "_department_context",
        new=AsyncMock(return_value=(["dept-uuid"], [10, 11])),
    ), patch.object(
        DataScopeService,
        "_policy_to_q",
        new=AsyncMock(return_value=dept_q),
    ), patch(
        "core.services.authorization.data_scope_service.get_resource_profile",
        return_value=profile,
    ), patch(
        "core.services.authorization.data_scope_service.get_scope_resolver",
        return_value=resolver,
    ), patch(
        "core.services.authorization.data_scope_service.model_has_field",
        return_value=False,
    ):
        result = await DataScopeService.apply(
            qs,
            tenant_id=1,
            user=SimpleNamespace(id=10),
            resource=resource,
        )

    assert result is filtered
    qs.filter.assert_called_once()
    filter_q = qs.filter.call_args[0][0]
    assert filter_q.join_type == Q.OR
    assert dept_q in filter_q.children
    assert default_q in filter_q.children


@pytest.mark.asyncio
async def test_apply_resource_granted_to_no_role_returns_no_rows():
    qs = MagicMock()
    filtered = MagicMock()
    qs.filter.return_value = filtered
    role = SimpleNamespace(uuid="role-a", role_type="internal", external_partner_type=None)
    access = _access(roles=[role], role_resource_keys={"role-a": frozenset()})

    with patch(
        "core.services.authorization.effective_access_service.EffectiveAccessService.get",
        new=AsyncMock(return_value=access),
    ):
        result = await DataScopeService.apply(
            qs,
            tenant_id=1,
            user=SimpleNamespace(id=1),
            resource="kuaizhizao:work-order",
        )

    assert result is filtered
    qs.filter.assert_called_once_with(id=-1)


@pytest.mark.asyncio
async def test_apply_external_without_policy_stays_on_partner_code_dimension():
    """外协没有策略行时仍按绑定编码，不因厂内本人策略被改成全部。"""
    from tortoise.expressions import Q

    qs = MagicMock()
    filtered = MagicMock()
    qs.filter.return_value = filtered

    role_self = SimpleNamespace(uuid="role-in", role_type="internal", external_partner_type=None)
    role_ext = SimpleNamespace(
        uuid="role-ex",
        role_type="external",
        external_partner_type="manufacturer",
    )
    self_policy = SimpleNamespace(
        role_uuid="role-in",
        scope_type="scope_self",
        scope_payload=None,
    )
    resource = "haoligo:finance-equipment-contracts"
    self_q = Q(reporter_user_id=7)
    partner_q = Q(manufacturer_code__in=["ZW"])
    profile = SimpleNamespace(
        partner_code_field="manufacturer_code",
        no_policy_default_resolver=None,
        self_scope_resolver=None,
    )
    access = _access(
        roles=[role_self, role_ext],
        role_resource_keys={
            "role-in": frozenset({resource}),
            "role-ex": frozenset({resource}),
        },
    )

    with patch(
        "core.services.authorization.effective_access_service.EffectiveAccessService.get",
        new=AsyncMock(return_value=access),
    ), patch.object(
        DataScopeService,
        "_load_policies",
        new=AsyncMock(return_value=[self_policy]),
    ), patch.object(
        DataScopeService,
        "_department_context",
        new=AsyncMock(return_value=(None, [7])),
    ), patch.object(
        DataScopeService,
        "_policy_to_q",
        new=AsyncMock(return_value=self_q),
    ), patch.object(
        DataScopeService,
        "_external_partner_q_for_role",
        new=AsyncMock(return_value=partner_q),
    ), patch(
        "core.services.authorization.data_scope_service.get_resource_profile",
        return_value=profile,
    ), patch(
        "core.services.authorization.data_scope_service.model_has_field",
        return_value=False,
    ):
        result = await DataScopeService.apply(
            qs,
            tenant_id=1,
            user=SimpleNamespace(id=7),
            resource=resource,
        )

    assert result is filtered
    qs.filter.assert_called_once()
    filter_q = qs.filter.call_args[0][0]
    assert filter_q.join_type == Q.OR
    assert self_q in filter_q.children
    assert partner_q in filter_q.children


@pytest.mark.asyncio
async def test_apply_department_purchase_requisition_filters_by_created_by():
    """采购申请本部门：按创建人落在任职部门成员池，不按申请人。"""
    from tortoise.expressions import Q

    from apps.kuaizhizao.authorization.data_scope_setup import register_kuaizhizao_data_scope_profiles

    register_kuaizhizao_data_scope_profiles()

    qs = MagicMock()
    filtered = MagicMock()
    qs.filter.return_value = filtered

    role = SimpleNamespace(uuid="role-pr", role_type="internal", external_partner_type=None)
    dept_policy = SimpleNamespace(
        role_uuid="role-pr",
        scope_type="scope_department",
        scope_payload=None,
    )
    resource = "kuaizhizao:purchase-requisition"
    dept_user_ids = [10, 11, 12]
    access = _access(
        roles=[role],
        role_resource_keys={"role-pr": frozenset({resource})},
    )

    with patch(
        "core.services.authorization.effective_access_service.EffectiveAccessService.get",
        new=AsyncMock(return_value=access),
    ), patch.object(
        DataScopeService,
        "_load_policies",
        new=AsyncMock(return_value=[dept_policy]),
    ), patch.object(
        DataScopeService,
        "_department_context",
        new=AsyncMock(return_value=(["dept-uuid-a"], dept_user_ids)),
    ), patch(
        "core.services.authorization.data_scope_service.model_has_field",
        return_value=False,
    ):
        result = await DataScopeService.apply(
            qs,
            tenant_id=1,
            user=SimpleNamespace(id=10),
            resource=resource,
        )

    assert result is filtered
    qs.filter.assert_called_once()
    filter_q = qs.filter.call_args[0][0]
    assert isinstance(filter_q, Q)
    assert filter_q.filters.get("created_by__in") == dept_user_ids
    assert "applicant_id__in" not in filter_q.filters


# spec 221：resolve_scope_user_ids（数据集执行器的归属人集合投影）

@pytest.mark.asyncio
async def test_resolve_scope_user_ids_admin_bypass_is_unrestricted():
    access = _access(roles=[], is_admin_bypass=True)
    with patch(
        "core.services.authorization.effective_access_service.EffectiveAccessService.get",
        new=AsyncMock(return_value=access),
    ):
        out = await DataScopeService.resolve_scope_user_ids(
            tenant_id=1, user=SimpleNamespace(id=1), resource="kuaizhizao:work-order"
        )
    assert out is None


@pytest.mark.asyncio
async def test_resolve_scope_user_ids_no_role_denies_all():
    role = SimpleNamespace(uuid="role-a", role_type="internal", external_partner_type=None)
    access = _access(roles=[role], role_resource_keys={"role-a": frozenset()})
    with patch(
        "core.services.authorization.effective_access_service.EffectiveAccessService.get",
        new=AsyncMock(return_value=access),
    ):
        out = await DataScopeService.resolve_scope_user_ids(
            tenant_id=1, user=SimpleNamespace(id=1), resource="kuaizhizao:work-order"
        )
    assert out == []


@pytest.mark.asyncio
async def test_resolve_scope_user_ids_no_policies_internal_is_all():
    role = SimpleNamespace(uuid="role-a", role_type="internal", external_partner_type=None)
    access = _access(roles=[role])
    with patch(
        "core.services.authorization.effective_access_service.EffectiveAccessService.get",
        new=AsyncMock(return_value=access),
    ), patch.object(
        DataScopeService, "_load_policies", new=AsyncMock(return_value=[])
    ):
        out = await DataScopeService.resolve_scope_user_ids(
            tenant_id=1, user=SimpleNamespace(id=1), resource="kuaizhizao:work-order"
        )
    assert out is None


@pytest.mark.asyncio
async def test_resolve_scope_user_ids_external_only_denies():
    role = SimpleNamespace(
        uuid="role-x", role_type="external", external_partner_type="supplier"
    )
    access = _access(roles=[role])
    with patch(
        "core.services.authorization.effective_access_service.EffectiveAccessService.get",
        new=AsyncMock(return_value=access),
    ), patch.object(
        DataScopeService, "_load_policies", new=AsyncMock(return_value=[])
    ), patch.object(
        DataScopeService,
        "_role_is_external_partner",
        new=classmethod(lambda cls, r: True),
    ):
        out = await DataScopeService.resolve_scope_user_ids(
            tenant_id=1, user=SimpleNamespace(id=1), resource="kuaizhizao:work-order"
        )
    assert out == []


@pytest.mark.asyncio
async def test_resolve_scope_user_ids_all_policy_unrestricted():
    role = SimpleNamespace(uuid="role-a", role_type="internal", external_partner_type=None)
    access = _access(roles=[role])
    policy = SimpleNamespace(scope_type="scope_all", role_uuid="role-a", scope_payload=None)
    with patch(
        "core.services.authorization.effective_access_service.EffectiveAccessService.get",
        new=AsyncMock(return_value=access),
    ), patch.object(
        DataScopeService, "_load_policies", new=AsyncMock(return_value=[policy])
    ), patch.object(
        DataScopeService,
        "_department_context",
        new=AsyncMock(return_value=([], [1])),
    ):
        out = await DataScopeService.resolve_scope_user_ids(
            tenant_id=1, user=SimpleNamespace(id=1), resource="kuaizhizao:work-order"
        )
    assert out is None


@pytest.mark.asyncio
async def test_resolve_scope_user_ids_self_plus_unconfigured_all_default_is_unrestricted():
    """本人策略加上未落库、资源默认全部的厂内角色：归属人投影不限制，与 apply 一致。"""
    role_open = SimpleNamespace(uuid="role-a", role_type="internal", external_partner_type=None)
    role_self = SimpleNamespace(uuid="role-b", role_type="internal", external_partner_type=None)
    self_policy = SimpleNamespace(
        role_uuid="role-b",
        scope_type="scope_self",
        scope_payload=None,
    )
    resource = "kuaizhizao:work-order"
    access = _access(
        roles=[role_open, role_self],
        role_resource_keys={
            "role-a": frozenset({resource}),
            "role-b": frozenset({resource}),
        },
    )
    profile = SimpleNamespace(
        partner_code_field="",
        no_policy_default_resolver=None,
        self_scope_resolver=None,
    )
    with patch(
        "core.services.authorization.effective_access_service.EffectiveAccessService.get",
        new=AsyncMock(return_value=access),
    ), patch.object(
        DataScopeService,
        "_load_policies",
        new=AsyncMock(return_value=[self_policy]),
    ), patch.object(
        DataScopeService,
        "_department_context",
        new=AsyncMock(return_value=(None, [8])),
    ), patch(
        "core.services.authorization.data_scope_service.get_resource_profile",
        return_value=profile,
    ):
        out = await DataScopeService.resolve_scope_user_ids(
            tenant_id=42,
            user=SimpleNamespace(id=8),
            resource=resource,
        )
    assert out is None


@pytest.mark.asyncio
async def test_resolve_scope_user_ids_self_plus_unconfigured_resolver_stays_restricted():
    """画像默认不是全部时，未配置角色不得把归属人投影放宽成不限制。"""
    from tortoise.expressions import Q

    role_open = SimpleNamespace(uuid="role-a", role_type="internal", external_partner_type=None)
    role_self = SimpleNamespace(uuid="role-b", role_type="internal", external_partner_type=None)
    self_policy = SimpleNamespace(
        role_uuid="role-b",
        scope_type="scope_self",
        scope_payload=None,
    )
    resource = "kuaizhizao:customer-follow-up"
    access = _access(
        roles=[role_self, role_open],
        role_resource_keys={
            "role-a": frozenset({resource}),
            "role-b": frozenset({resource}),
        },
    )
    profile = SimpleNamespace(
        partner_code_field="",
        no_policy_default_resolver="customer_owned_via_customer_id",
        self_scope_resolver=None,
        applicant_user_id_field="created_by",
        department_uuid_field=None,
    )

    async def resolver(_ctx):
        return Q(customer_id__in=[3, 4])

    with patch(
        "core.services.authorization.effective_access_service.EffectiveAccessService.get",
        new=AsyncMock(return_value=access),
    ), patch.object(
        DataScopeService,
        "_load_policies",
        new=AsyncMock(return_value=[self_policy]),
    ), patch.object(
        DataScopeService,
        "_department_context",
        new=AsyncMock(return_value=(None, [8])),
    ), patch(
        "core.services.authorization.data_scope_service.get_resource_profile",
        return_value=profile,
    ), patch(
        "core.services.authorization.data_scope_service.get_scope_resolver",
        return_value=resolver,
    ):
        out = await DataScopeService.resolve_scope_user_ids(
            tenant_id=42,
            user=SimpleNamespace(id=8),
            resource=resource,
        )
    assert out == [8]


@pytest.mark.asyncio
async def test_resolve_scope_user_ids_self_and_department_merge():
    role_a = SimpleNamespace(uuid="role-a", role_type="internal", external_partner_type=None)
    role_b = SimpleNamespace(uuid="role-b", role_type="internal", external_partner_type=None)
    access = _access(roles=[role_a, role_b])
    p_self = SimpleNamespace(scope_type="scope_self", role_uuid="role-a", scope_payload=None)
    p_dept = SimpleNamespace(scope_type="scope_department", role_uuid="role-b", scope_payload=None)
    with patch(
        "core.services.authorization.effective_access_service.EffectiveAccessService.get",
        new=AsyncMock(return_value=access),
    ), patch.object(
        DataScopeService, "_load_policies", new=AsyncMock(return_value=[p_self, p_dept])
    ), patch.object(
        DataScopeService,
        "_department_context",
        new=AsyncMock(return_value=(["dept-1"], [5, 6])),
    ):
        out = await DataScopeService.resolve_scope_user_ids(
            tenant_id=1, user=SimpleNamespace(id=5), resource="kuaizhizao:work-order"
        )
    assert out == [5, 6]


@pytest.mark.asyncio
async def test_resolve_scope_user_ids_custom_only_denies():
    """scope_custom 无法投影到用户 id 维 → 不贡献集合（失败关闭）。"""
    role = SimpleNamespace(uuid="role-a", role_type="internal", external_partner_type=None)
    access = _access(roles=[role])
    policy = SimpleNamespace(
        scope_type="scope_custom",
        role_uuid="role-a",
        scope_payload={"resolver": "partner"},
    )
    with patch(
        "core.services.authorization.effective_access_service.EffectiveAccessService.get",
        new=AsyncMock(return_value=access),
    ), patch.object(
        DataScopeService, "_load_policies", new=AsyncMock(return_value=[policy])
    ), patch.object(
        DataScopeService,
        "_department_context",
        new=AsyncMock(return_value=([], [1])),
    ):
        out = await DataScopeService.resolve_scope_user_ids(
            tenant_id=1, user=SimpleNamespace(id=1), resource="kuaizhizao:work-order"
        )
    assert out == []


@pytest.mark.asyncio
async def test_resolve_scope_user_ids_no_policy_default_resolver_denies():
    """画像挂 no_policy_default_resolver（客户池类资源）：apply 走自定义解析，
    无法用归属人 id 集合投影 → 失败关闭。"""
    role = SimpleNamespace(uuid="role-a", role_type="internal", external_partner_type=None)
    access = _access(roles=[role])
    profile = SimpleNamespace(
        partner_code_field=None,
        no_policy_default_resolver="customer_owned_only",
        self_scope_resolver=None,
    )
    with patch(
        "core.services.authorization.effective_access_service.EffectiveAccessService.get",
        new=AsyncMock(return_value=access),
    ), patch.object(
        DataScopeService, "_load_policies", new=AsyncMock(return_value=[])
    ), patch(
        "core.services.authorization.data_scope_service.get_resource_profile",
        return_value=profile,
    ):
        out = await DataScopeService.resolve_scope_user_ids(
            tenant_id=1, user=SimpleNamespace(id=1), resource="kuaizhizao:work-order"
        )
    assert out == []


@pytest.mark.asyncio
async def test_resolve_scope_user_ids_mixed_external_partner_field_denies():
    """无策略 + 合作方编码画像 + 任一外部角色：apply 按绑定编码过滤，
    无法投影 → 失败关闭。"""
    role_in = SimpleNamespace(uuid="role-a", role_type="internal", external_partner_type=None)
    role_ex = SimpleNamespace(
        uuid="role-x", role_type="external", external_partner_type="supplier"
    )
    access = _access(roles=[role_in, role_ex])
    profile = SimpleNamespace(
        partner_code_field="partner_code",
        no_policy_default_resolver=None,
        self_scope_resolver=None,
    )
    with patch(
        "core.services.authorization.effective_access_service.EffectiveAccessService.get",
        new=AsyncMock(return_value=access),
    ), patch.object(
        DataScopeService, "_load_policies", new=AsyncMock(return_value=[])
    ), patch(
        "core.services.authorization.data_scope_service.get_resource_profile",
        return_value=profile,
    ):
        out = await DataScopeService.resolve_scope_user_ids(
            tenant_id=1, user=SimpleNamespace(id=1), resource="kuaizhizao:work-order"
        )
    assert out == []


@pytest.mark.asyncio
async def test_resolve_scope_user_ids_self_scope_resolver_denies():
    """画像挂 self_scope_resolver（父客户类资源）：SELF 由自定义解析，
    无法投影 → 失败关闭。"""
    role = SimpleNamespace(uuid="role-a", role_type="internal", external_partner_type=None)
    access = _access(roles=[role])
    policy = SimpleNamespace(scope_type="scope_self", role_uuid="role-a", scope_payload=None)
    profile = SimpleNamespace(
        partner_code_field=None,
        no_policy_default_resolver=None,
        self_scope_resolver="customer_salesman_pool",
    )
    with patch(
        "core.services.authorization.effective_access_service.EffectiveAccessService.get",
        new=AsyncMock(return_value=access),
    ), patch.object(
        DataScopeService, "_load_policies", new=AsyncMock(return_value=[policy])
    ), patch(
        "core.services.authorization.data_scope_service.get_resource_profile",
        return_value=profile,
    ), patch.object(
        DataScopeService,
        "_department_context",
        new=AsyncMock(return_value=([], [1])),
    ):
        out = await DataScopeService.resolve_scope_user_ids(
            tenant_id=1, user=SimpleNamespace(id=1), resource="kuaizhizao:work-order"
        )
    assert out == []


@pytest.mark.asyncio
async def test_resolve_scope_user_ids_external_partner_policies_skipped():
    """有策略 + 合作方编码画像：外部角色的 SELF 策略不投影到归属人 id
    （apply 走绑定编码维），仅厂内角色 SELF 贡献集合。"""
    role_in = SimpleNamespace(uuid="role-a", role_type="internal", external_partner_type=None)
    role_ex = SimpleNamespace(
        uuid="role-x", role_type="external", external_partner_type="supplier"
    )
    access = _access(roles=[role_in, role_ex])
    p_self_in = SimpleNamespace(scope_type="scope_self", role_uuid="role-a", scope_payload=None)
    p_self_ex = SimpleNamespace(scope_type="scope_self", role_uuid="role-x", scope_payload=None)
    profile = SimpleNamespace(
        partner_code_field="partner_code",
        no_policy_default_resolver=None,
        self_scope_resolver=None,
    )
    with patch(
        "core.services.authorization.effective_access_service.EffectiveAccessService.get",
        new=AsyncMock(return_value=access),
    ), patch.object(
        DataScopeService,
        "_load_policies",
        new=AsyncMock(return_value=[p_self_in, p_self_ex]),
    ), patch(
        "core.services.authorization.data_scope_service.get_resource_profile",
        return_value=profile,
    ), patch.object(
        DataScopeService,
        "_department_context",
        new=AsyncMock(return_value=([], [1])),
    ):
        out = await DataScopeService.resolve_scope_user_ids(
            tenant_id=1, user=SimpleNamespace(id=7), resource="kuaizhizao:work-order"
        )
    assert out == [7]

"""Exercise real order writes and rollback without connecting to a deployed tenant."""
import asyncio
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from tortoise import Tortoise
from infra.domain.tenant_context import with_tenant

from apps.kuaizhizao.services import sales_order_change_service as changes
from apps.kuaizhizao.services.sales_order_service import SalesOrderService
from apps.kuaizhizao.services.document_relation_new_service import DocumentRelationNewService
from apps.kuaizhizao.services.document_relation_service import DocumentRelationService
from apps.kuaizhizao.services.demand_change_event_service import DemandChangeEventService


@pytest.fixture
def tenant():
    with with_tenant(1):
        yield


@pytest_asyncio.fixture
async def change(monkeypatch, tenant):
    await Tortoise.init(db_url="sqlite://:memory:", modules={"models": [
        "apps.kuaizhizao.models.sales_order",
        "apps.kuaizhizao.models.sales_order_item",
        "apps.kuaizhizao.models.sales_order_change_order",
    ]})
    try:
        # SQLite's schema encoder requires plain strings for the two str-enum defaults.
        for key in ("status", "review_status"):
            field = changes.SalesOrder._meta.fields_map[key]
            monkeypatch.setattr(field, "default", field.default.value)
        await Tortoise.generate_schemas()
        today = date(2026, 12, 13)
        customer = dict(tenant_id=1, customer_id=7, customer_name="测试客户")
        order = await changes.SalesOrder.create(
            **customer, order_code="SO1", order_date=today, delivery_date=today, price_type="tax_inclusive",
        )
        doc = await changes.SalesOrderChangeOrder.create(
            **customer, source_order_id=order.id, source_order_code="SO1", change_code="SC1",
            change_reason="新增", status="SUBMITTED",
        )
        await changes.SalesOrderChangeItem.create(
            tenant_id=1, change_order_id=doc.id, change_type="LINE_ADD", material_id=2,
            material_code="M2", material_name="物料", material_unit="件", after_quantity=3,
            after_unit_price=10, tax_rate=13,
        )
        svc = changes.SalesOrderChangeService()
        monkeypatch.setattr(svc, "get_user_info", AsyncMock(return_value={"name": "审核员"}))
        monkeypatch.setattr(svc, "get_user_name", AsyncMock(return_value="审核员"))
        monkeypatch.setattr(SalesOrderService, "_sync_demand_if_exists", AsyncMock())
        monkeypatch.setattr(DocumentRelationService, "apply_upstream_change_impact", AsyncMock())
        monkeypatch.setattr(DocumentRelationNewService, "create_relation", AsyncMock())
        monkeypatch.setattr(DemandChangeEventService, "create_event", AsyncMock())
        monkeypatch.setattr(
            "apps.kuaizhizao.services.document_material_sync_consistency.validate_saved_document_material_sync",
            AsyncMock(),
        )
        yield svc, doc, order
    finally:
        await Tortoise.close_connections()


@pytest.mark.asyncio
@pytest.mark.parametrize("manual", [False, True])
async def test_review_and_duplicate_apply(change, monkeypatch, manual):
    svc, doc, order = change
    monkeypatch.setattr(svc.business_config_service, "check_audit_required", AsyncMock(return_value=manual))
    if manual:
        doc.status, doc.review_status = "PENDING_REVIEW", "PENDING"
        await doc.save()
        monkeypatch.setattr("core.services.approval.audit_flow_guard.assert_pending_approval_instance", AsyncMock())
        result = await svc.approve(1, doc.id, changes.ApproveChangeRequest(approved=True), 8)
    else:
        result = await svc.submit_for_review(1, doc.id, 8)
    assert result.status == "APPLIED"
    assert result.capabilities.preview_impact.allowed and not result.capabilities.apply.allowed
    assert (await svc.apply(1, doc.id, 8)).applied_at == result.applied_at
    await order.refresh_from_db()
    assert (order.total_quantity, order.total_amount) == (3, 30)
    assert order.tax_amount > 0 and order.untaxed_amount + order.tax_amount == 30
    assert await changes.SalesOrderItem.all().count() == 1
    SalesOrderService._sync_demand_if_exists.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("manual", [False, True])
async def test_rollback_then_concurrent_retry(change, monkeypatch, manual):
    svc, doc, order = change
    monkeypatch.setattr(svc.business_config_service, "check_audit_required", AsyncMock(return_value=manual))
    if manual:
        doc.status, doc.review_status = "PENDING_REVIEW", "PENDING"
        await doc.save()
        monkeypatch.setattr("core.services.approval.audit_flow_guard.assert_pending_approval_instance", AsyncMock())
    sync = SalesOrderService._sync_sales_order_header_from_items

    async def fail_after_totals(*args):
        await sync(*args)
        raise RuntimeError("abort")

    with monkeypatch.context() as patch:
        patch.setattr(SalesOrderService, "_sync_sales_order_header_from_items", fail_after_totals)
        with pytest.raises(RuntimeError, match="abort"):
            if manual:
                await svc.approve(1, doc.id, changes.ApproveChangeRequest(approved=True), 8)
            else:
                await svc.submit_for_review(1, doc.id, 8)
    await doc.refresh_from_db()
    await order.refresh_from_db()
    assert doc.status == "AUDITED" and doc.applied_at is None
    assert (order.total_quantity, order.total_amount) == (0, 0)
    assert await changes.SalesOrderItem.all().count() == 0
    pending = await svc._to_detail(doc)
    assert pending.capabilities.apply.allowed and not pending.capabilities.approve.allowed
    results = await asyncio.gather(svc.apply(1, doc.id, 8), svc.apply(1, doc.id, 9))
    assert [result.status for result in results] == ["APPLIED"] * 2
    await order.refresh_from_db()
    assert (order.total_quantity, order.total_amount) == (3, 30)
    assert await changes.SalesOrderItem.all().count() == 1
    DemandChangeEventService.create_event.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["DRAFT", "SUBMITTED", "PENDING_REVIEW", "REJECTED"])
async def test_unapproved_cannot_apply(change, status):
    svc, doc, _ = change
    doc.status = status
    await doc.save()
    with pytest.raises(changes.BusinessLogicError):
        await svc.apply(1, doc.id, 8)
    assert not await changes.SalesOrderItem.all().exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("allowed", [set(), {"demand", "work-order"}, {"plan-management-demand-computation"}])
async def test_impact_only_returns_readable_rows_and_actions(monkeypatch, allowed):
    from apps.kuaizhizao.models.work_order import WorkOrder
    from apps.kuaizhizao.models.demand import Demand
    from apps.kuaizhizao.models.demand_computation import DemandComputation
    from apps.kuaizhizao.services import kuaizhizao_data_scope
    from core.services.authorization.user_permission_service import UserPermissionService

    user = SimpleNamespace(id=8)
    svc = changes.SalesOrderChangeService()
    get_detail = AsyncMock(return_value=SimpleNamespace(source_order_id=7))
    monkeypatch.setattr(svc, "get_by_id", get_detail)
    order = SimpleNamespace(id=7, order_code="SO7", updated_at=None)
    monkeypatch.setattr(changes.SalesOrder, "get_or_none", AsyncMock(return_value=order))
    nodes = [
        SimpleNamespace(document_type=kind, document_id=pk, document_code=str(pk),
                        document_name=str(pk), children=[])
        for kind in ("demand", "demand_computation", "work_order") for pk in (1, 2)
    ]
    monkeypatch.setattr(DocumentRelationNewService, "trace_document_chain",
                        AsyncMock(return_value=SimpleNamespace(downstream_chain=nodes)))
    codes = {f"kuaizhizao:{resource}:read" for resource in allowed}
    monkeypatch.setattr(UserPermissionService, "has_permission",
                        AsyncMock(side_effect=lambda uid, tenant, code: (uid, tenant) == (8, 1) and code in codes))

    def select(**filters):
        assert filters == dict(tenant_id=1, id__in=[1, 2], deleted_at__isnull=True)
        return filters

    for model in (Demand, DemandComputation, WorkOrder):
        monkeypatch.setattr(model, "filter", select)

    async def scoped(query, *, tenant_id, current_user, resource):
        assert tenant_id == 1 and current_user is user and f"{resource}:read" in codes
        return SimpleNamespace(values_list=AsyncMock(return_value=[(1, "DRAFT")]))

    monkeypatch.setattr(kuaizhizao_data_scope, "apply_kuaizhizao_list_scope", scoped)
    impact = await svc.preview_impact(1, 5, user)
    get_detail.assert_awaited_once_with(1, 5, current_user=user)
    for resource, rows in (
        ("demand", impact.affected_demands),
        ("plan-management-demand-computation", impact.affected_computations),
        ("work-order", impact.affected_work_orders),
    ):
        assert [row["id"] for row in rows] == ([1] if resource in allowed else [])
    assert ("重新排程" in impact.recommended_actions) == ("work-order" in allowed)
    assert ("重算需求计算" in impact.recommended_actions) == ("plan-management-demand-computation" in allowed)


@pytest.mark.asyncio
@pytest.mark.parametrize("endpoint, action", [("apply_change_order", "audit"), ("preview_impact", "read")])
async def test_route_requires_explicit_change_permission(monkeypatch, endpoint, action):
    from apps.kuaizhizao.api.sales_order_changes.sales_order_changes import router
    from core.api.deps import access

    route = next(route for route in router.routes if route.name == endpoint)
    gate = next(dep.call for dep in route.dependant.dependencies if dep.name == "_")
    check = AsyncMock()
    monkeypatch.setattr(access, "ensure_permission_codes", check)
    auth, request = SimpleNamespace(), object()
    await gate(request=request, auth=auth, tenant_id=1)
    check.assert_awaited_once_with(
        auth, 1, request, [f"kuaizhizao:sales-order-change:{action}"], require_all=False, check_abac=False,
    )

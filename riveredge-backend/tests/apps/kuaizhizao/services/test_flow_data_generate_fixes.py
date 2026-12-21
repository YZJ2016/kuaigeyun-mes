"""流程造数 P0/P1 修复与 P2 扩展（外购直推 / 工序委外 / 轻财务结算）回归单测。"""

from __future__ import annotations

import ast
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from apps.kuaizhizao.schemas.warehouse import OtherInboundItemCreate
from apps.kuaizhizao.services.demand_computation_service import DemandComputationService
from apps.kuaizhizao.services.flow_data_generate_service import (
    FlowDataGenerateService,
    FlowGenerateRequest,
    IntervalConfig,
    STEP_KEYS,
    TimelineEntry,
    TimelinePlanner,
)
from apps.kuaizhizao.services.flow_sim.engine import map_steps_for_scenarios
from apps.kuaizhizao.services.flow_sim.scenarios import (
    DIRECT_PURCHASE_SCENARIOS,
    FULL_CHAIN_SCENARIOS,
    SCENARIO_DEFS,
    resolve_scenario_ids,
)
from core.services.document_time_rewrite_service import REWRITE_SPECS
from core.services.integration.document_push_silent import (
    is_silent_push_suppressed,
    maybe_silent_push_after_audit,
    silent_push_would_run_on_confirm,
    suppress_silent_push,
)
from infra.exceptions.exceptions import BusinessLogicError


FLOW_SVC_PATH = (
    Path(__file__).resolve().parents[4]
    / "src"
    / "apps"
    / "kuaizhizao"
    / "services"
    / "flow_data_generate_service.py"
)


def test_other_inbound_item_create_always_passes_warehouse_id():
    tree = ast.parse(FLOW_SVC_PATH.read_text(encoding="utf-8"))
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "OtherInboundItemCreate"
    ]
    # 工序委外发料已改为产品级（不补库不扣库存），剩 2 处其他入库调用点
    assert len(calls) >= 2
    for node in calls:
        kw_names = {kw.arg for kw in node.keywords if kw.arg}
        assert "warehouse_id" in kw_names, f"L{node.lineno} OtherInboundItemCreate 缺少 warehouse_id"

    # 验证与真实 Pydantic Schema 兼容
    item = OtherInboundItemCreate(
        material_id=1,
        material_code="M001",
        material_name="原料A",
        material_unit="个",
        inbound_quantity=5.0,
        warehouse_id=10,
        warehouse_name="主仓",
    )
    assert item.warehouse_id == 10


def test_sales_forecast_item_filter_has_no_deleted_at():
    tree = ast.parse(FLOW_SVC_PATH.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "SalesForecastItem"
            and node.func.attr == "filter"
        ):
            kw_names = {kw.arg for kw in node.keywords if kw.arg}
            assert "deleted_at__isnull" not in kw_names, (
                f"L{node.lineno} SalesForecastItem.filter 不应传 deleted_at__isnull"
            )


def test_approve_purchase_order_uses_auto_approve_flag():
    tree = ast.parse(FLOW_SVC_PATH.read_text(encoding="utf-8"))
    found = 0
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "approve_purchase_order"
        ):
            found += 1
            kw_map = {kw.arg: kw.value for kw in node.keywords if kw.arg}
            assert "is_auto_approve" in kw_map
            assert isinstance(kw_map["is_auto_approve"], ast.Constant)
            assert kw_map["is_auto_approve"].value is True
    assert found >= 1


@pytest.mark.asyncio
async def test_suppress_silent_push_blocks_confirm_precheck_and_audit_push():
    assert is_silent_push_suppressed() is False
    with suppress_silent_push():
        assert is_silent_push_suppressed() is True
        assert await silent_push_would_run_on_confirm(1, "production_picking") is False
        res = await maybe_silent_push_after_audit(
            tenant_id=1,
            user_id=1,
            entity_type="sales_delivery",
            entity_id=99,
            action="confirm",
        )
        assert res is None
    assert is_silent_push_suppressed() is False


@pytest.mark.asyncio
async def test_resolve_purchase_order_department_from_users():
    buyer = SimpleNamespace(id=11, department_id=None)
    creator = SimpleNamespace(id=12, department_id=101)
    dept = SimpleNamespace(id=101, name="采购部")

    async def fake_user_get(id=None, **_kwargs):
        return {11: buyer, 12: creator}.get(id)

    async def fake_dept_get(tenant_id=None, id=None, **_kwargs):
        return dept if id == 101 else None

    with (
        patch("apps.kuaizhizao.services.demand_computation_service.User.get_or_none", side_effect=fake_user_get),
        patch("core.models.department.Department.get_or_none", side_effect=fake_dept_get),
    ):
        did, dname = await DemandComputationService._resolve_purchase_order_department_from_users(
            1, 11, 12
        )
        assert (did, dname) == (101, "采购部")

        did_none, dname_none = await DemandComputationService._resolve_purchase_order_department_from_users(
            1, 11
        )
        assert (did_none, dname_none) == (None, None)


def test_p2_scenarios_step_keys_and_time_rewrite_specs():
    assert "direct_purchase" in SCENARIO_DEFS
    assert "finance_settlement" in SCENARIO_DEFS
    assert "finance_settlement" in FULL_CHAIN_SCENARIOS
    assert "direct_purchase" not in FULL_CHAIN_SCENARIOS
    assert DIRECT_PURCHASE_SCENARIOS == (
        "direct_purchase",
        "purchase_inbound",
        "ship",
        "finance_settlement",
    )
    assert "direct_purchase" in STEP_KEYS
    assert "process_outsource" in STEP_KEYS
    assert "finance_settlement" in STEP_KEYS

    dp_steps = map_steps_for_scenarios(resolve_scenario_ids(["direct_purchase", "purchase_inbound"]))
    assert dp_steps["direct_purchase"] is True
    assert dp_steps["demand_computation"] is False
    assert dp_steps["purchase"] is True

    wo_steps = map_steps_for_scenarios(resolve_scenario_ids(["wo_complete"]))
    assert wo_steps["process_outsource"] is True

    rewrite_types = {spec.doc_type for spec in REWRITE_SPECS}
    for required_type in (
        "outsource_order",
        "purchase_requisition",
        "payable",
        "receivable",
        "payment",
        "receipt",
    ):
        assert required_type in rewrite_types


@pytest.mark.asyncio
async def test_execute_rejects_conflicting_or_invalid_direct_purchase_scenarios():
    svc = FlowDataGenerateService()
    with pytest.raises(BusinessLogicError, match="互斥"):
        await svc.execute(
            tenant_id=1,
            operator_id=1,
            req=FlowGenerateRequest(
                source_type="sales_order",
                sales_order_id=10,
                scenarios=["mrp_push", "direct_purchase"],
            ),
        )

    with pytest.raises(BusinessLogicError, match="仅支持销售订单"):
        await svc.execute(
            tenant_id=1,
            operator_id=1,
            req=FlowGenerateRequest(
                source_type="sales_forecast",
                sales_forecast_id=20,
                scenarios=["direct_purchase", "purchase_inbound"],
            ),
        )


@pytest.mark.asyncio
async def test_fulfill_operation_outsource_orders_runs_full_lifecycle():
    svc = FlowDataGenerateService()
    wo = SimpleNamespace(id=50, code="WO-50")
    wo_op = SimpleNamespace(
        id=501,
        operation_name="电镀委外",
        outsource_kind="planned",
        default_outsource_supplier_id=88,
    )
    oo_row = SimpleNamespace(
        id=900,
        code="OO-900",
        status="draft",
        outsource_quantity=Decimal("10"),
        received_quantity=Decimal("0"),
    )

    async def fake_refresh():
        return None

    oo_row.refresh_from_db = fake_refresh

    async def fake_release(tenant_id, outsource_order_id, updated_by):
        oo_row.status = "released"

    async def fake_register_receipt(tenant_id, outsource_order_id, receipt_data, updated_by):
        oo_row.received_quantity = Decimal(str(receipt_data.received_quantity))
        oo_row.status = "in_progress"

    async def fake_complete(tenant_id, outsource_order_id, updated_by):
        oo_row.status = "completed"

    mock_query = MagicMock()
    mock_query.exclude.return_value.order_by.return_value.all = AsyncMock(return_value=[])

    mock_oo_svc = MagicMock()
    mock_oo_svc.create_outsource_order_from_work_order = AsyncMock(
        return_value=SimpleNamespace(id=900, code="OO-900")
    )
    mock_oo_svc.release_outsource_order = AsyncMock(side_effect=fake_release)
    mock_oo_svc.register_outsource_order_receipt = AsyncMock(side_effect=fake_register_receipt)
    mock_oo_svc.complete_outsource_order = AsyncMock(side_effect=fake_complete)

    mock_bridge = MagicMock()
    mock_bridge.get_issue_preview = AsyncMock(return_value=SimpleNamespace(lines=[]))

    planner = TimelinePlanner(
        anchor=datetime(2026, 11, 27, 2, 0, 0, tzinfo=timezone.utc),
        default_interval=IntervalConfig(),
        intervals={},
    )
    timeline: list[TimelineEntry] = []
    step_results: list[dict] = []

    with (
        patch("apps.kuaizhizao.models.outsource_order.OutsourceOrder.filter", return_value=mock_query),
        patch("apps.kuaizhizao.models.outsource_order.OutsourceOrder.get_or_none", AsyncMock(return_value=oo_row)),
        patch("apps.kuaizhizao.services.outsource_service.OutsourceService", return_value=mock_oo_svc),
        patch("apps.kuaizhizao.services.outsource_order_issue_bridge.OutsourceOrderIssueBridge", return_value=mock_bridge),
        patch.object(svc, "_record_step", AsyncMock()) as mock_record,
    ):
        handled = await svc._fulfill_operation_outsource_orders(
            tenant_id=1,
            operator_id=7,
            work_order=wo,
            wo_op=wo_op,
            quantity=Decimal("10"),
            warehouse={"id": 3, "name": "主仓"},
            planner=planner,
            timeline=timeline,
            step_results=step_results,
            run_id="run-oo-1",
        )

    assert handled is True
    assert oo_row.status == "completed"
    mock_oo_svc.create_outsource_order_from_work_order.assert_awaited_once()
    call_kwargs = mock_oo_svc.create_outsource_order_from_work_order.call_args.kwargs
    from apps.kuaizhizao.schemas.outsource_order import OutsourceOrderCreateFromWorkOrder

    assert isinstance(call_kwargs.get("outsource_data"), OutsourceOrderCreateFromWorkOrder)
    assert call_kwargs["outsource_data"].work_order_operation_id == 501
    assert call_kwargs["outsource_data"].supplier_id == 88
    assert call_kwargs["outsource_data"].outsource_quantity == Decimal("10")
    mock_oo_svc.release_outsource_order.assert_awaited_once()
    mock_oo_svc.register_outsource_order_receipt.assert_awaited_once()
    mock_oo_svc.complete_outsource_order.assert_awaited_once()
    mock_record.assert_awaited_once()
    assert mock_record.call_args.kwargs["doc_type"] == "outsource_order"


def test_rewrite_specs_and_reset_tables_align_with_orm():
    import importlib

    from apps.kuaizhizao.services.reset_data_service import ResetDataService
    from infra.infrastructure.database.database import TORTOISE_ORM
    from tortoise.models import Model as TortoiseModel

    models_by_table: dict[str, set[str]] = {}
    for mod_name in TORTOISE_ORM["apps"]["models"]["models"]:
        if mod_name == "aerich.models":
            continue
        mod = importlib.import_module(mod_name)
        for attr in dir(mod):
            obj = getattr(mod, attr)
            if isinstance(obj, type) and issubclass(obj, TortoiseModel) and obj is not TortoiseModel:
                tbl = getattr(obj._meta, "db_table", None)
                if tbl:
                    models_by_table[tbl] = (
                        set(obj._meta.fields_db_projection.values())
                        | set(obj._meta.fields_map.keys())
                    )

    # 1) REWRITE_SPECS 所有模型路径和字段必须真实存在
    rewrite_doc_types = set()
    for spec in REWRITE_SPECS:
        rewrite_doc_types.add(spec.doc_type)
        mod_p, cls_name = spec.model_path.split(":")
        cls = getattr(importlib.import_module(mod_p), cls_name)
        cols = set(cls._meta.fields_db_projection.values()) | set(cls._meta.fields_map.keys())
        for field_name in (
            list(spec.date_fields)
            + list(spec.datetime_fields)
            + list(spec.optional_datetime_fields)
            + [spec.code_field, spec.person_id_field, spec.person_name_field]
            + list(spec.extra_code_fields)
        ):
            if field_name:
                assert field_name in cols, f"REWRITE_SPECS[{spec.doc_type}] 字段不存在: {field_name}"
    assert "oqc_inspection" in rewrite_doc_types
    # 生产工单 / 委外工单的 actual_start_date / actual_end_date 不得被 optional_datetime_fields 覆盖为建单时间
    spec_by_type = {spec.doc_type: spec for spec in REWRITE_SPECS}
    for wo_doc_type in ("work_order", "outsource_work_order"):
        opt_fields = set(spec_by_type[wo_doc_type].optional_datetime_fields)
        assert "actual_start_date" not in opt_fields
        assert "actual_end_date" not in opt_fields

    # 2) ResetDataService 表名单全部存在且包含点检/库存流水/轻财务模块
    assert ResetDataService.MOD_FINANCE in ResetDataService.allowed_module_codes()
    all_reset_tables = {
        tbl for tbls in ResetDataService.MODULE_TABLES.values() for tbl in tbls
    }
    unknown = sorted(t for t in all_reset_tables if t not in models_by_table)
    assert unknown == [], f"ResetDataService 含不存在的表: {unknown}"
    for must_have in (
        "apps_kuaizhizao_equipment_spot_checks",
        "apps_kuaizhizao_material_stock_movements",
        "apps_kuaizhizao_work_order_bom_lines",
        "apps_kuaizhizao_document_node_timings",
        "apps_kuaicaiwu_payables",
        "apps_kuaicaiwu_receivables",
        "apps_kuaicaiwu_payments",
        "apps_kuaicaiwu_receipts",
    ):
        assert must_have in all_reset_tables

    # 3) ResetDataService._token_secret 使用 infra_settings（非失效导入兜底）
    from infra.config.infra_config import infra_settings

    assert ResetDataService._token_secret() == str(
        getattr(infra_settings, "JWT_SECRET_KEY", None)
        or getattr(infra_settings, "SECRET_KEY", None)
        or "kuaizhizao-reset-data"
    )


def test_execute_does_not_slice_off_upstream_timeline_entries():
    source = FLOW_SVC_PATH.read_text(encoding="utf-8")
    assert "timeline_rewrite_from = len(timeline)" not in source


@pytest.mark.asyncio
async def test_ensure_work_order_ready_for_execution_submits_approves_and_releases():
    svc = FlowDataGenerateService()
    wo = SimpleNamespace(id=10, status="draft", review_status="草稿")

    async def fake_refresh():
        return None

    wo.refresh_from_db = fake_refresh

    async def fake_submit(**_kwargs):
        wo.review_status = "待审核"

    async def fake_approve(**_kwargs):
        wo.review_status = "已通过"

    async def fake_release(**_kwargs):
        wo.status = "released"

    mock_wo_svc = MagicMock()
    mock_wo_svc.submit_work_order = AsyncMock(side_effect=fake_submit)
    mock_wo_svc.approve_work_order = AsyncMock(side_effect=fake_approve)
    mock_wo_svc.release_work_order = AsyncMock(side_effect=fake_release)

    mock_biz = MagicMock()
    mock_biz.check_audit_required = AsyncMock(return_value=True)

    with (
        patch("apps.kuaizhizao.models.work_order.WorkOrder.get_or_none", AsyncMock(return_value=wo)),
        patch("apps.kuaizhizao.services.work_order_service.WorkOrderService", return_value=mock_wo_svc),
        patch("infra.services.business_config_service.BusinessConfigService", return_value=mock_biz),
    ):
        await svc._ensure_work_order_ready_for_execution(
            tenant_id=1, work_order_id=10, operator_id=5
        )

    mock_wo_svc.submit_work_order.assert_awaited_once()
    mock_wo_svc.approve_work_order.assert_awaited_once_with(
        tenant_id=1, work_order_id=10, approver_id=5, is_auto_approve=True
    )
    mock_wo_svc.release_work_order.assert_awaited_once_with(
        tenant_id=1, work_order_id=10, released_by=5, check_shortage=False
    )


@pytest.mark.asyncio
async def test_ensure_sales_delivery_ready_handles_pending_delivery_with_draft_review():
    svc = FlowDataGenerateService()
    delivery = SimpleNamespace(id=20, status="待出库", review_status="草稿")

    async def fake_refresh():
        return None

    delivery.refresh_from_db = fake_refresh

    mock_sd_svc = MagicMock()
    mock_sd_svc.submit_sales_delivery = AsyncMock(
        return_value=SimpleNamespace(status="待审核", review_status="待审核")
    )
    mock_sd_svc.approve_sales_delivery = AsyncMock(
        return_value=SimpleNamespace(status="待出库", review_status="已通过")
    )
    mock_biz = MagicMock()
    mock_biz.check_audit_required = AsyncMock(return_value=True)

    with (
        patch("apps.kuaizhizao.models.sales_delivery.SalesDelivery.get_or_none", AsyncMock(return_value=delivery)),
        patch("infra.services.business_config_service.BusinessConfigService", return_value=mock_biz),
    ):
        await svc._ensure_sales_delivery_ready_to_confirm(
            svc=mock_sd_svc, tenant_id=1, delivery_id=20, operator_id=6
        )

    mock_sd_svc.submit_sales_delivery.assert_awaited_once_with(
        tenant_id=1, delivery_id=20, submitted_by=6
    )
    mock_sd_svc.approve_sales_delivery.assert_awaited_once_with(
        tenant_id=1, delivery_id=20, approver_id=6, is_auto_approve=True
    )


@pytest.mark.asyncio
async def test_ensure_shipment_notice_ready_to_notify_submits_and_approves():
    svc = FlowDataGenerateService()
    notice = SimpleNamespace(id=30, status="待发货", review_status="草稿")

    async def fake_refresh():
        return None

    notice.refresh_from_db = fake_refresh

    async def fake_submit(**_kwargs):
        notice.review_status = "待审核"

    mock_sn_svc = MagicMock()
    mock_sn_svc.submit_shipment_notice = AsyncMock(side_effect=fake_submit)
    mock_sn_svc.approve_shipment_notice = AsyncMock()
    mock_biz = MagicMock()
    mock_biz.check_audit_required = AsyncMock(return_value=True)

    with (
        patch("apps.kuaizhizao.models.shipment_notice.ShipmentNotice.get_or_none", AsyncMock(return_value=notice)),
        patch("apps.kuaizhizao.services.shipment_notice_service.ShipmentNoticeService", return_value=mock_sn_svc),
        patch("infra.services.business_config_service.BusinessConfigService", return_value=mock_biz),
    ):
        await svc._ensure_shipment_notice_ready_to_notify(
            tenant_id=1, notice_id=30, operator_id=8
        )

    mock_sn_svc.submit_shipment_notice.assert_awaited_once_with(
        tenant_id=1, notice_id=30, submitted_by=8
    )
    mock_sn_svc.approve_shipment_notice.assert_awaited_once_with(
        tenant_id=1, notice_id=30, approver_id=8, is_auto_approve=True
    )


@pytest.mark.asyncio
async def test_step_shipment_delivery_collects_all_related_deliveries():
    svc = FlowDataGenerateService()
    mock_biz = MagicMock()
    mock_biz.require_shipment_notice_before_delivery = AsyncMock(return_value=False)
    mock_so_svc = MagicMock()
    mock_so_svc.push_sales_order_to_delivery = AsyncMock(
        return_value={
            "delivery_id": 101,
            "delivery_code": "SD-101",
            "related_deliveries": [
                {"id": 101, "code": "SD-101"},
                {"id": 102, "code": "SD-102"},
            ],
        }
    )
    planner = TimelinePlanner(
        anchor=datetime(2026, 12, 1, 2, 0, 0, tzinfo=timezone.utc),
        default_interval=IntervalConfig(),
        intervals={},
    )
    with (
        patch("infra.services.business_config_service.BusinessConfigService", return_value=mock_biz),
        patch("apps.kuaizhizao.services.sales_order_service.SalesOrderService", return_value=mock_so_svc),
        patch.object(svc, "_confirm_sales_deliveries", AsyncMock()) as mock_confirm,
    ):
        await svc._step_shipment_delivery(
            tenant_id=1,
            operator_id=9,
            sales_order_id=77,
            warehouse={"id": 1, "name": "主仓"},
            planner=planner,
            timeline=[],
            step_results=[],
            run_id="run-sd-1",
        )

    mock_confirm.assert_awaited_once()
    deliveries = mock_confirm.call_args.kwargs["deliveries"]
    ids = {d[0] for d in deliveries}
    assert ids == {101, 102}


@pytest.mark.asyncio
async def test_step_outsource_fulfillment_runs_iqc_and_completes_draft_receipt():
    svc = FlowDataGenerateService()
    owo = SimpleNamespace(
        id=60,
        code="OWO-60",
        status="released",
        product_id=1001,
        product_unit="套",
        quantity=Decimal("5"),
        received_quantity=Decimal("0"),
    )

    async def fake_refresh():
        return None

    owo.refresh_from_db = fake_refresh

    mock_owo_svc = MagicMock()
    mock_issue_svc = MagicMock()
    mock_issue_svc.get_issue_preview = AsyncMock(return_value=SimpleNamespace(lines=[]))
    mock_receipt_svc = MagicMock()
    mock_receipt_svc.create_material_receipt = AsyncMock(
        return_value=SimpleNamespace(id=701, code="OMR-701", status="draft")
    )
    mock_receipt_svc.complete_material_receipt = AsyncMock(
        return_value=SimpleNamespace(id=701, code="OMR-701", status="completed")
    )
    mock_iqc_svc = MagicMock()
    mock_iqc_svc.create_inspection_from_outsource_material_receipt = AsyncMock(
        return_value=[SimpleNamespace(id=801, inspection_code="IQC-801", inspection_quantity=Decimal("5"))]
    )

    planner = TimelinePlanner(
        anchor=datetime(2026, 12, 1, 2, 0, 0, tzinfo=timezone.utc),
        default_interval=IntervalConfig(),
        intervals={},
    )
    with (
        patch("apps.kuaizhizao.models.outsource_work_order.OutsourceWorkOrder.get_or_none", AsyncMock(return_value=owo)),
        patch("apps.kuaizhizao.services.outsource_work_order_service.OutsourceWorkOrderService", return_value=mock_owo_svc),
        patch("apps.kuaizhizao.services.outsource_material_issue_service.OutsourceMaterialIssueService", return_value=mock_issue_svc),
        patch("apps.kuaizhizao.services.outsource_material_receipt_service.OutsourceMaterialReceiptService", return_value=mock_receipt_svc),
        patch("apps.kuaizhizao.services.quality_service.IncomingInspectionService", return_value=mock_iqc_svc),
        patch.object(svc, "_pass_quality_inspection", AsyncMock()) as mock_pass,
        patch.object(svc, "_record_step", AsyncMock()) as mock_record,
    ):
        await svc._step_outsource_fulfillment(
            tenant_id=1,
            operator_id=9,
            outsource_work_orders=[{"id": 60}],
            warehouse={"id": 1, "name": "主仓"},
            planner=planner,
            timeline=[],
            step_results=[],
            run_id="run-owo-1",
        )

    mock_receipt_svc.create_material_receipt.assert_awaited_once()
    created_payload = mock_receipt_svc.create_material_receipt.call_args.args[1]
    assert created_payload.unit == "套"
    mock_iqc_svc.create_inspection_from_outsource_material_receipt.assert_awaited_once_with(
        tenant_id=1, receipt_id=701, created_by=9
    )
    mock_pass.assert_awaited_once()
    mock_receipt_svc.complete_material_receipt.assert_awaited_once_with(
        tenant_id=1, receipt_id=701, completed_by=9
    )
    assert mock_record.await_count == 2


@pytest.mark.asyncio
async def test_flow_generate_job_service_loads_across_workers_via_cache():
    from apps.kuaizhizao.services.flow_data_generate_service import FlowGenerateJobService

    store: dict[str, dict] = {}

    async def fake_set(_ns, key, value, ttl=None):
        store[key] = value
        return True

    async def fake_get(_ns, key, default=None):
        return store.get(key, default)

    with (
        patch("infra.infrastructure.cache.cache_manager.cache_manager.set", side_effect=fake_set),
        patch("infra.infrastructure.cache.cache_manager.cache_manager.get", side_effect=fake_get),
    ):
        job = await FlowGenerateJobService.create_async(tenant_id=42, operator_id=7)
        await FlowGenerateJobService.update_async(job.job_id, status="running", progress=55, message="进行中")
        # 模拟 Worker B：无本地记录时从缓存读到 55%，且不应把异进程任务缓存进本进程字典导致后续轮询卡死
        worker_a_record = FlowGenerateJobService._jobs.pop(job.job_id, None)
        recovered_1 = await FlowGenerateJobService.get_async(tenant_id=42, job_id=job.job_id)
        assert recovered_1 is not None
        assert recovered_1.status == "running"
        assert recovered_1.progress == 55
        assert job.job_id not in FlowGenerateJobService._jobs

        # 模拟 Worker A 继续把任务推进到 100% succeeded 并写回缓存
        FlowGenerateJobService._jobs[job.job_id] = worker_a_record
        await FlowGenerateJobService.update_async(
            job.job_id, status="succeeded", progress=100, message="完成"
        )
        FlowGenerateJobService._jobs.pop(job.job_id, None)

        # Worker B 再次轮询必须读到最新 100% succeeded
        recovered_2 = await FlowGenerateJobService.get_async(tenant_id=42, job_id=job.job_id)
        assert recovered_2 is not None
        assert recovered_2.status == "succeeded"
        assert recovered_2.progress == 100
        assert recovered_2.message == "完成"


@pytest.mark.asyncio
async def test_step_push_orders_splits_wo_draft_and_po_confirm_when_wo_audit_required():
    svc = FlowDataGenerateService()
    mock_biz = MagicMock()
    mock_biz.check_audit_required = AsyncMock(return_value=True)

    push_calls: list[dict] = []

    async def fake_push_all(**kwargs):
        push_calls.append(kwargs)
        if kwargs.get("production") == "work_order":
            return {
                "results": {
                    "work_orders": [{"id": 101, "code": "WO-101"}],
                    "outsource_work_orders": [{"id": 201, "code": "OWO-201", "status": "draft"}],
                },
                "warnings": [],
            }
        return {
            "results": {
                "purchase_orders": [{"id": 301, "order_code": "PO-301"}],
            },
            "warnings": [],
        }

    mock_comp = MagicMock()
    mock_comp.push_all = AsyncMock(side_effect=fake_push_all)
    mock_owo_svc = MagicMock()
    mock_owo_svc.release_outsource_work_order = AsyncMock()

    planner = TimelinePlanner(
        anchor=datetime(2026, 12, 1, 2, 0, 0, tzinfo=timezone.utc),
        default_interval=IntervalConfig(),
        intervals={},
    )
    with (
        patch("infra.services.business_config_service.BusinessConfigService", return_value=mock_biz),
        patch("apps.kuaizhizao.services.demand_computation_service.DemandComputationService", return_value=mock_comp),
        patch("apps.kuaizhizao.services.outsource_work_order_service.OutsourceWorkOrderService", return_value=mock_owo_svc),
        patch.object(svc, "_ensure_work_order_ready_for_execution", AsyncMock()) as mock_ensure_wo,
        patch.object(svc, "_record_step", AsyncMock()),
    ):
        res = await svc._step_push_orders(
            tenant_id=1,
            operator_id=9,
            computation_id=55,
            planner=planner,
            timeline=[],
            step_results=[],
            run_id="run-push-1",
            enable_purchase=True,
        )

    assert len(push_calls) == 2
    assert push_calls[0]["production"] == "work_order"
    assert push_calls[0]["purchase"] is None
    assert push_calls[0]["push_mode"] == "draft"
    assert push_calls[1]["production"] is None
    assert push_calls[1]["purchase"] == "purchase_order"
    assert push_calls[1]["push_mode"] == "confirm"
    assert push_calls[1]["fill_missing_supplier"] == "random"
    mock_ensure_wo.assert_awaited_once_with(tenant_id=1, work_order_id=101, operator_id=9)
    mock_owo_svc.release_outsource_work_order.assert_awaited_once_with(
        tenant_id=1, work_order_id=201, released_by=9
    )
    assert [p["id"] for p in res["purchase_orders"]] == [301]


@pytest.mark.asyncio
async def test_polish_purchase_prices_preserves_excl_tax_and_gross_fields():
    from core.services.document_data_polish_service import DocumentDataPolishService

    po = SimpleNamespace(
        id=10,
        order_code="PO-10",
        price_type="tax_inclusive",
        tax_rate=Decimal("0.13"),
        total_amount=Decimal("0"),
        tax_amount=Decimal("0"),
        net_amount=Decimal("0"),
    )
    po_item = SimpleNamespace(
        id=100,
        order_id=10,
        material_name="标准件螺丝",
        unit="个",
        ordered_quantity=Decimal("10"),
        tax_rate=Decimal("13"),
        unit_price=Decimal("0"),
        display_unit_price=Decimal("0"),
        total_price=Decimal("0"),
    )
    receipt = SimpleNamespace(
        id=20,
        receipt_code="PR-20",
        purchase_order_id=10,
        total_amount=Decimal("0"),
        net_amount=Decimal("0"),
    )
    receipt_item = SimpleNamespace(
        id=200,
        receipt_id=20,
        purchase_order_item_id=100,
        receipt_quantity=Decimal("10"),
        tax_rate=Decimal("13"),
    )
    po_payable = SimpleNamespace(
        id=30,
        source_type="purchase_order",
        source_id=10,
        source_code="PO-10",
        total_amount=Decimal("100.00"),
        paid_amount=Decimal("100.00"),
        remaining_amount=Decimal("0.00"),
    )

    po_updates: list[dict] = []
    po_item_updates: list[dict] = []
    ri_updates: list[dict] = []
    payable_updates: list[dict] = []

    def _make_qs(rows, update_sink=None, target_obj=None):
        q = MagicMock()
        q.all = AsyncMock(return_value=rows)

        async def _upd(**kwargs):
            if update_sink is not None:
                update_sink.append(kwargs)
            if target_obj is not None:
                for k, v in kwargs.items():
                    setattr(target_obj, k, v)
            return 1

        q.update = AsyncMock(side_effect=_upd)
        return q

    def _po_filter(**kwargs):
        if "id" in kwargs:
            return _make_qs([po], po_updates, target_obj=po)
        return _make_qs([po])

    def _poi_filter(**kwargs):
        if "id" in kwargs:
            return _make_qs([po_item], po_item_updates, target_obj=po_item)
        return _make_qs([po_item])

    def _ri_filter(**kwargs):
        if "id" in kwargs:
            return _make_qs([receipt_item], ri_updates)
        return _make_qs([receipt_item])

    def _pay_filter(**kwargs):
        if "id" in kwargs:
            return _make_qs([po_payable], payable_updates)
        return _make_qs([po_payable])

    async def _get_po(**kwargs):
        if po_updates:
            po.total_amount = po_updates[-1]["total_amount"]
            po.tax_amount = po_updates[-1]["tax_amount"]
            po.net_amount = po_updates[-1]["net_amount"]
        return po

    mock_sync_receipt = AsyncMock(
        return_value=(Decimal("100.00"), Decimal("13.00"), Decimal("113.00"), True)
    )

    with (
        patch("apps.common.app_orm.require_finance_orm"),
        patch("apps.kuaizhizao.models.purchase_order.PurchaseOrder.filter", side_effect=_po_filter),
        patch("apps.kuaizhizao.models.purchase_order.PurchaseOrder.get_or_none", side_effect=_get_po),
        patch("apps.kuaizhizao.models.purchase_order.PurchaseOrderItem.filter", side_effect=_poi_filter),
        patch("apps.kuaizhizao.models.purchase_receipt.PurchaseReceipt.filter", return_value=_make_qs([receipt])),
        patch("apps.kuaizhizao.models.purchase_receipt_item.PurchaseReceiptItem.filter", side_effect=_ri_filter),
        patch("apps.kuaicaiwu.models.payable.Payable.filter", side_effect=_pay_filter),
        patch(
            "apps.kuaicaiwu.services.purchase_settlement.sync_purchase_receipt_header_amounts",
            mock_sync_receipt,
        ),
    ):
        res = await DocumentDataPolishService.polish_purchase_prices(
            tenant_id=1, purchase_order_ids=[10], seed=42
        )

    assert res["purchase_orders"] == 1
    assert res["receipts"] == 1
    assert res["payables"] == 1
    assert len(po_item_updates) == 1
    assert len(po_updates) == 1
    # 含税单价下：未税行额 total_price < 价税合计 net_amount，且 PO.total_amount=未税, PO.net_amount=价税合计
    assert po_updates[0]["total_amount"] == po_item_updates[0]["total_price"]
    assert po_updates[0]["total_amount"] + po_updates[0]["tax_amount"] == po_updates[0]["net_amount"]
    assert po_updates[0]["tax_amount"] > Decimal("0")
    assert po_updates[0]["net_amount"] > po_updates[0]["total_amount"]
    # 入库单行 total_amount=未税, net_amount=价税合计，且调用 sync_purchase_receipt_header_amounts
    assert ri_updates[0]["total_amount"] + ri_updates[0]["tax_amount"] == ri_updates[0]["net_amount"]
    mock_sync_receipt.assert_awaited_once_with(1, 20, persist=True)
    # 应付单按 PO 价税合计（net_amount）更新，而不是未税 total_amount
    assert len(payable_updates) == 1
    assert payable_updates[0]["total_amount"] == po_updates[0]["net_amount"]


def test_all_lazy_imports_in_data_generate_modules_resolve():
    import importlib

    backend_root = Path(__file__).resolve().parents[4]
    targets = [
        backend_root / "src/apps/kuaizhizao/services/flow_data_generate_service.py",
        backend_root / "src/apps/kuaizhizao/services/shipment_notice_service.py",
        backend_root / "src/apps/kuaizhizao/services/equipment_ops_data_generate_service.py",
        backend_root / "src/apps/kuaizhizao/services/reset_data_service.py",
        backend_root / "src/apps/kuaizhizao/api/management.py",
        backend_root / "src/core/services/document_time_rewrite_service.py",
        backend_root / "src/core/services/document_data_polish_service.py",
        backend_root / "src/apps/kuaicaiwu/services/sales_delivery_line_finance_occupancy_service.py",
    ]
    broken: list[str] = []
    for path in targets:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                try:
                    mod = importlib.import_module(node.module)
                except Exception as exc:
                    broken.append(f"{path.name}:{node.lineno} from {node.module} -> {exc!r}")
                    continue
                for alias in node.names:
                    if alias.name != "*" and not hasattr(mod, alias.name):
                        broken.append(f"{path.name}:{node.lineno} {node.module}.{alias.name} missing")
    assert broken == [], f"造数相关模块存在失效导入: {broken}"

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from loguru import logger
from pydantic import BaseModel, Field, field_validator

from core.api.deps.access import AuthContext, get_auth_context, require_permission_codes
from core.api.deps.deps import get_current_tenant
from infra.exceptions.exceptions import BusinessLogicError, NotFoundError, ValidationError
from core.services.logging.operation_log_service import OperationLogService
from infra.models.user import User
from infra.api.deps.deps import get_current_user
from apps.kuaizhizao.services.reset_data_service import ResetDataService
from apps.kuaizhizao.services.flow_data_generate_service import (
    DEFAULT_INTERVAL_MAX,
    DEFAULT_INTERVAL_MIN,
    DEFAULT_REPORTING_BATCHES_MAX,
    DEFAULT_REPORTING_BATCHES_MIN,
    STEP_DEFAULT_ROLE_CODES,
    STEP_KEYS,
    FlowDataGenerateService,
    FlowGenerateFailedError,
    FlowGenerateJobService,
    FlowGenerateRequest,
    IntervalConfig,
    parse_intervals,
    parse_reporting_batches,
    parse_step_operators,
    parse_work_schedule,
)
from apps.kuaizhizao.services.equipment_ops_data_generate_service import (
    EquipmentOpsDataGenerateService,
    parse_equipment_ops_generate_request,
)
from apps.common.audit_actor import operator_name_from_user

router = APIRouter(prefix="/management", tags=["App - Kuaige Zhizao - App Management"])

RESET_PERMISSION = "kuaizhizao:app-management:reset-data"
FLOW_GENERATE_PERMISSION = "kuaizhizao:app-management:flow-generate"
_TOKEN_TTL_SECONDS = 300

_ALLOWED_INPUT = ResetDataService.allowed_module_codes() | {
    ResetDataService.LEGACY_BUSINESS,
    ResetDataService.LEGACY_MASTER,
}


class ResetDataPrepareRequest(BaseModel):
    scopes: List[str] = Field(
        ...,
        min_length=1,
        description="重置模块 code 列表（见 /reset-data/modules）；也可传 business/master 展开整组",
    )

    @field_validator("scopes")
    @classmethod
    def _scopes_valid(cls, value: List[str]) -> List[str]:
        if not value:
            raise ValueError("请至少选择一个要重置的模块")
        seen: set[str] = set()
        out: List[str] = []
        for item in value:
            code = str(item or "").strip().lower()
            if not code:
                continue
            if code not in _ALLOWED_INPUT:
                raise ValueError(f"未知重置模块: {code}")
            if code not in seen:
                seen.add(code)
                out.append(code)
        if not out:
            raise ValueError("请至少选择一个要重置的模块")
        return out


class ResetDataRequest(BaseModel):
    confirmation_token: str = Field(..., min_length=16, description="二次确认 token（先调用 prepare）")
    scopes: List[str] = Field(
        ...,
        min_length=1,
        description="须与 prepare 时 scopes 一致（可为用户勾选的原始列表）",
    )

    @field_validator("scopes")
    @classmethod
    def _scopes_valid(cls, value: List[str]) -> List[str]:
        return ResetDataPrepareRequest._scopes_valid(value)


class ResetDataPrepareResponse(BaseModel):
    confirmation_token: str
    expires_in: int = _TOKEN_TTL_SECONDS
    scopes: List[str]
    message: str = "请在有效期内携带 confirmation_token 与相同 scopes 再次确认重置"


class ResetDataModuleItem(BaseModel):
    code: str
    group: str


class IntervalBody(BaseModel):
    min_seconds: int = Field(DEFAULT_INTERVAL_MIN, ge=1, le=86400 * 30)
    max_seconds: int = Field(DEFAULT_INTERVAL_MAX, ge=1, le=86400 * 30)


class WorkScheduleBody(BaseModel):
    weekdays: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4])
    start_time: str = "09:00"
    end_time: str = "18:00"
    lookback_days: int = 14


class StepOperatorBody(BaseModel):
    mode: str = Field(
        "random_role",
        description=(
            "fixed | random_role | random_department | random_team | "
            "operation_assigned | equipment_assigned | scheme_assigned | current"
        ),
    )
    user_id: Optional[int] = Field(None, gt=0)
    role_code: Optional[str] = Field(None, description="角色编码，空则用步骤默认角色")
    department_id: Optional[int] = Field(None, gt=0, description="部门 ID（按部门随机）")
    work_group_id: Optional[int] = Field(None, gt=0, description="工作小组 ID（小组随机）")


class ReportingBatchBody(BaseModel):
    min_batches: int = Field(DEFAULT_REPORTING_BATCHES_MIN, ge=1, le=20)
    max_batches: int = Field(DEFAULT_REPORTING_BATCHES_MAX, ge=1, le=20)


class FlowGenerateBody(BaseModel):
    source_type: str = Field("sales_order", description="来源：sales_order | sales_forecast")
    sales_order_id: Optional[int] = Field(None, gt=0)
    sales_forecast_id: Optional[int] = Field(None, gt=0)
    warehouse_id: Optional[int] = Field(None, gt=0)
    anchor_at: Optional[datetime] = None
    default_interval: IntervalBody = Field(default_factory=IntervalBody)
    intervals: dict[str, IntervalBody] = Field(default_factory=dict)
    steps: dict[str, bool] = Field(default_factory=dict)
    step_operators: dict[str, StepOperatorBody] = Field(default_factory=dict)
    reporting_batches: ReportingBatchBody = Field(default_factory=ReportingBatchBody)
    work_schedule: Optional[WorkScheduleBody] = None
    use_work_schedule: bool = False
    selected_material_ids: Optional[list[int]] = Field(
        None, description="自选完工物料；空/不传=全部下推工单走生产链"
    )
    parallel_work_orders: bool = Field(
        True, description="多工单生产链并行推进业务时刻"
    )
    parallel_group_size_min: Optional[int] = Field(
        None, ge=1, le=9999, description="数量并行组每组最小件数（如 1）"
    )
    parallel_group_size_max: Optional[int] = Field(
        None, ge=1, le=9999, description="数量并行组每组最大件数（如 3）"
    )
    flow_end_at: Optional[datetime] = Field(
        None,
        description="流程结束锚点；仅填数模式与 anchor_at 组成时间窗均摊间隔",
    )
    allow_skip_iqc: bool = Field(
        False,
        description="来料检建单失败时允许直推入库（仅填数模式生效；真实模式强制关）",
    )
    resume_run_id: Optional[str] = Field(
        None, description="续跑：失败轮次的 run_id，按检查点跳过已完成阶段"
    )
    sim_mode: str = Field(
        "real",
        description="仿真模式：real=验收级真实仿真（默认）；fill=快速填数",
    )
    scenarios: Optional[list[str]] = Field(
        None,
        description=(
            "场景段：mrp_push/purchase_inbound/wo_complete/owo_fulfill/ship；"
            "空或不传=全链路串联"
        ),
    )


def _assert_admin_gate(auth: AuthContext, *, action: str) -> None:
    """租户管理员或平台管理员方可执行（与权限码叠加）。"""
    if auth.is_tenant_admin or auth.is_infra_admin:
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={
            "code": "FORBIDDEN",
            "message": f"仅组织管理员或平台管理员可{action}",
            "details": {"reason": "require_tenant_admin"},
        },
    )


def _assert_reset_gate(auth: AuthContext) -> None:
    _assert_admin_gate(auth, action="重置快制造数据")


@router.get(
    "/reset-data/modules",
    response_model=List[ResetDataModuleItem],
    summary="List reset-data modules",
    dependencies=[Depends(require_permission_codes(RESET_PERMISSION))],
)
async def list_reset_data_modules(
    auth: AuthContext = Depends(get_auth_context),
):
    """返回可勾选的重置模块目录（与侧栏业务域对齐）。"""
    _assert_reset_gate(auth)
    return [ResetDataModuleItem(**m) for m in ResetDataService.list_module_catalog()]


def _to_flow_request(body: FlowGenerateBody) -> FlowGenerateRequest:
    source = (body.source_type or "sales_order").strip().lower()
    if source in ("sales_forecast", "forecast"):
        source = "sales_forecast"
    else:
        source = "sales_order"
    if source == "sales_forecast" and not body.sales_forecast_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="请选择销售预测",
        )
    if source == "sales_order" and not body.sales_order_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="请选择销售订单",
        )
    intervals_raw = {
        k: {"min_seconds": v.min_seconds, "max_seconds": v.max_seconds}
        for k, v in (body.intervals or {}).items()
    }
    schedule_raw = body.work_schedule.model_dump() if body.work_schedule else None
    return FlowGenerateRequest(
        source_type=source,
        sales_order_id=body.sales_order_id,
        sales_forecast_id=body.sales_forecast_id,
        warehouse_id=body.warehouse_id,
        anchor_at=body.anchor_at,
        intervals=parse_intervals(intervals_raw),
        default_interval=IntervalConfig(
            min_seconds=body.default_interval.min_seconds,
            max_seconds=body.default_interval.max_seconds,
        ).clamp(),
        steps=dict(body.steps or {}),
        step_operators=parse_step_operators(
            {
                k: v.model_dump()
                for k, v in (body.step_operators or {}).items()
            }
        ),
        reporting_batches=parse_reporting_batches(body.reporting_batches.model_dump()),
        work_schedule=parse_work_schedule(schedule_raw),
        use_work_schedule=bool(body.use_work_schedule),
        selected_material_ids=(
            [int(x) for x in body.selected_material_ids if int(x or 0) > 0]
            if body.selected_material_ids is not None
            else None
        ),
        parallel_work_orders=bool(body.parallel_work_orders),
        parallel_group_size_min=body.parallel_group_size_min,
        parallel_group_size_max=body.parallel_group_size_max,
        flow_end_at=body.flow_end_at,
        allow_skip_iqc=bool(body.allow_skip_iqc),
        resume_run_id=(str(body.resume_run_id).strip() or None)
        if body.resume_run_id
        else None,
        sim_mode=(body.sim_mode or "real").strip().lower() or "real",
        scenarios=(
            [str(x).strip() for x in body.scenarios if str(x).strip()]
            if body.scenarios
            else None
        ),
    )


@router.post(
    "/reset-data/prepare",
    response_model=ResetDataPrepareResponse,
    summary="Prepare reset-data confirmation token",
    dependencies=[Depends(require_permission_codes(RESET_PERMISSION))],
)
async def prepare_reset_app_data(
    body: ResetDataPrepareRequest,
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
    auth: AuthContext = Depends(get_auth_context),
):
    """签发短时二次确认 token（绑定规范化后的模块 scopes）；真正删除须再调 /reset-data。"""
    _assert_reset_gate(auth)
    try:
        normalized = ResetDataService.normalize_scopes(body.scopes)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    token = ResetDataService.issue_confirmation_token(
        tenant_id=tenant_id,
        operator_id=current_user.id,
        scopes=normalized,
        ttl_seconds=_TOKEN_TTL_SECONDS,
    )
    return ResetDataPrepareResponse(
        confirmation_token=token,
        expires_in=_TOKEN_TTL_SECONDS,
        scopes=normalized,
    )


@router.post(
    "/reset-data",
    summary="Reset app data (Kuaige Zhizao)",
    dependencies=[Depends(require_permission_codes(RESET_PERMISSION))],
)
async def reset_app_data(
    body: ResetDataRequest,
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
    auth: AuthContext = Depends(get_auth_context),
):
    """
    按所选模块重置快制造数据。

    安全机制：
    1. 必须登录且属于对应租户。
    2. 权限码 kuaizhizao:app-management:reset-data + 组织/平台管理员门禁。
    3. 二次确认 token（先调 /reset-data/prepare，scopes 规范化结果须一致）。
    4. 自动触发一重全量备份。
    5. 物理删除所选模块表，并写入操作日志。
    """
    _assert_reset_gate(auth)
    try:
        normalized = ResetDataService.verify_confirmation_token(
            tenant_id=tenant_id,
            operator_id=current_user.id,
            token=body.confirmation_token,
            scopes=body.scopes,
            ttl_seconds=_TOKEN_TTL_SECONDS,
        )
        result = await ResetDataService.reset_kuaizhizao_data(
            tenant_id, current_user.id, normalized
        )
        try:
            await OperationLogService.create_operation_log(
                tenant_id=tenant_id,
                user_id=current_user.id,
                operation_type="reset_data",
                operation_module="kuaizhizao.app-management",
                operation_object_type="tenant_app_data",
                operation_object_id=tenant_id,
                operation_content=(
                    f"物理删除快制造数据 scopes={'+'.join(normalized)} "
                    f"success={result.get('success')} message={result.get('message')}"
                ),
                request_method="POST",
                request_path="/management/reset-data",
            )
        except Exception as log_exc:
            logger.error(f"重置数据操作日志写入失败（删除已执行）: {log_exc}")
        return result
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.exception(f"重置快制造数据失败: {e}")
        return {"success": False, "message": str(e)}


@router.get(
    "/flow-generate/eligible-orders",
    summary="List eligible sales orders for flow generate",
    dependencies=[Depends(require_permission_codes(FLOW_GENERATE_PERMISSION))],
)
async def list_flow_generate_eligible_orders(
    keyword: str = Query(""),
    limit: int = Query(50, ge=1, le=200),
    tenant_id: int = Depends(get_current_tenant),
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    _assert_admin_gate(auth, action="使用流程造数")
    return await FlowDataGenerateService().list_eligible_orders(
        tenant_id, keyword=keyword, limit=limit
    )


@router.get(
    "/flow-generate/eligible-forecasts",
    summary="List eligible sales forecasts for flow generate",
    dependencies=[Depends(require_permission_codes(FLOW_GENERATE_PERMISSION))],
)
async def list_flow_generate_eligible_forecasts(
    keyword: str = Query(""),
    limit: int = Query(50, ge=1, le=200),
    tenant_id: int = Depends(get_current_tenant),
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    _assert_admin_gate(auth, action="使用流程造数")
    return await FlowDataGenerateService().list_eligible_forecasts(
        tenant_id, keyword=keyword, limit=limit
    )


@router.get(
    "/flow-generate/operator-defaults",
    summary="Default role codes for each flow-generate step",
    dependencies=[Depends(require_permission_codes(FLOW_GENERATE_PERMISSION))],
)
async def list_flow_generate_operator_defaults(
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    _assert_admin_gate(auth, action="使用流程造数")
    return {
        "steps": [
            {
                "step_key": key,
                "default_role_codes": list(STEP_DEFAULT_ROLE_CODES.get(key, ())),
            }
            for key in STEP_KEYS
        ]
    }


@router.post(
    "/flow-generate/preview",
    summary="Preview flow generate timeline",
    dependencies=[Depends(require_permission_codes(FLOW_GENERATE_PERMISSION))],
)
async def preview_flow_generate(
    body: FlowGenerateBody,
    tenant_id: int = Depends(get_current_tenant),
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    _assert_admin_gate(auth, action="使用流程造数")
    try:
        return await FlowDataGenerateService().preview(tenant_id, _to_flow_request(body))
    except (NotFoundError, BusinessLogicError, ValidationError, ValueError) as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@router.post(
    "/flow-generate/precheck",
    summary="Precheck flow generate readiness and work-order candidates",
    dependencies=[Depends(require_permission_codes(FLOW_GENERATE_PERMISSION))],
)
async def precheck_flow_generate(
    body: FlowGenerateBody,
    tenant_id: int = Depends(get_current_tenant),
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    _assert_admin_gate(auth, action="使用流程造数")
    try:
        return await FlowDataGenerateService().precheck(
            tenant_id,
            _to_flow_request(body),
            operator_id=getattr(auth, "user_id", None),
        )
    except (NotFoundError, BusinessLogicError, ValidationError, ValueError) as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@router.post(
    "/flow-generate/repair-material-ids",
    summary="Repair stale material_id on source lines by code+name match",
    dependencies=[Depends(require_permission_codes(FLOW_GENERATE_PERMISSION))],
)
async def repair_flow_generate_material_ids(
    body: FlowGenerateBody,
    tenant_id: int = Depends(get_current_tenant),
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    _assert_admin_gate(auth, action="使用流程造数")
    try:
        return await FlowDataGenerateService().repair_material_ids(
            tenant_id, _to_flow_request(body)
        )
    except (NotFoundError, BusinessLogicError, ValidationError, ValueError) as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


async def _run_flow_generate_job(
    *,
    job_id: str,
    tenant_id: int,
    operator_id: int,
    req: FlowGenerateRequest,
) -> None:
    await FlowGenerateJobService.update_async(
        job_id, status="running", progress=1, message="开始执行"
    )

    def _progress(pct: int, message: str) -> None:
        FlowGenerateJobService.update(job_id, progress=pct, message=message)

    try:
        result = await FlowDataGenerateService().execute(
            tenant_id=tenant_id,
            operator_id=operator_id,
            req=req,
            progress_cb=_progress,
        )
        await FlowGenerateJobService.update_async(
            job_id,
            status="succeeded",
            progress=100,
            message="完成",
            result=result,
        )
    except FlowGenerateFailedError as e:
        await FlowGenerateJobService.update_async(
            job_id,
            status="failed",
            message="造数未通过（可续跑）" if e.resumable else "造数未通过",
            error=str(e),
            result={
                "success": False,
                "run_id": e.run_id,
                "resumable": bool(e.resumable),
                "error": str(e),
            },
        )
    except (NotFoundError, BusinessLogicError, ValidationError, ValueError) as e:
        await FlowGenerateJobService.update_async(
            job_id,
            status="failed",
            message="造数未通过",
            error=str(e),
        )
    except Exception as e:
        logger.exception("flow-generate job {} failed: {}", job_id, e)
        await FlowGenerateJobService.update_async(
            job_id,
            status="failed",
            message="造数失败",
            error=f"流程造数失败: {e}",
        )


@router.post(
    "/flow-generate",
    summary="Start manufacturing flow data generate (async job; poll GET .../jobs/{id})",
    dependencies=[Depends(require_permission_codes(FLOW_GENERATE_PERMISSION))],
)
async def execute_flow_generate(
    body: FlowGenerateBody,
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    """立即返回 job_id，后台执行，避免网关 504。前端轮询 GET /flow-generate/jobs/{job_id}。"""
    _assert_admin_gate(auth, action="使用流程造数")
    try:
        req = _to_flow_request(body)
    except (NotFoundError, BusinessLogicError, ValidationError, ValueError) as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e

    job = await FlowGenerateJobService.create_async(
        tenant_id=tenant_id, operator_id=int(current_user.id)
    )
    asyncio.create_task(
        _run_flow_generate_job(
            job_id=job.job_id,
            tenant_id=tenant_id,
            operator_id=int(current_user.id),
            req=req,
        )
    )
    return FlowGenerateJobService.to_dict(job)


@router.get(
    "/flow-generate/jobs/{job_id}",
    summary="Get flow generate job progress / result",
    dependencies=[Depends(require_permission_codes(FLOW_GENERATE_PERMISSION))],
)
async def get_flow_generate_job(
    job_id: str,
    tenant_id: int = Depends(get_current_tenant),
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    _assert_admin_gate(auth, action="使用流程造数")
    rec = await FlowGenerateJobService.get_async(tenant_id=tenant_id, job_id=job_id)
    if not rec:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"造数任务不存在: {job_id}",
        )
    return FlowGenerateJobService.to_dict(rec)


class FlowRevertBody(BaseModel):
    run_id: str = Field(..., min_length=8, description="要撤回的造数 run_id")


@router.post(
    "/flow-generate/revert",
    summary="Revert documents written by a flow-generate run_id",
    dependencies=[Depends(require_permission_codes(FLOW_GENERATE_PERMISSION))],
)
async def revert_flow_generate(
    body: FlowRevertBody,
    tenant_id: int = Depends(get_current_tenant),
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    _assert_admin_gate(auth, action="撤回流程造数")
    try:
        return await FlowDataGenerateService().revert_run(
            tenant_id, str(body.run_id).strip()
        )
    except (NotFoundError, BusinessLogicError, ValidationError, ValueError) as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


class EquipmentOpsGenerateBody(BaseModel):
    spot_check_ids: list[int] = Field(
        default_factory=list, description="点检单 ID 列表（作模板）"
    )
    maintenance_plan_ids: list[int] = Field(
        default_factory=list, description="保养计划 ID 列表"
    )
    equipment_ids: list[int] = Field(
        default_factory=list, description="所选点检单/保养计划内设备 ID（全选或多选）"
    )
    anchor_start: Optional[datetime] = None
    anchor_end: Optional[datetime] = None
    work_schedule: Optional[WorkScheduleBody] = None
    use_work_schedule: bool = False
    auto_approve_spot_check: bool = False
    inspector_operator: StepOperatorBody = Field(
        default_factory=lambda: StepOperatorBody(mode="equipment_assigned"),
        description="点检执行人：默认设备点检人/模板单执行人",
    )
    approver_operator: StepOperatorBody = Field(
        default_factory=lambda: StepOperatorBody(mode="scheme_assigned"),
        description="点检审批人：默认方案指定审核人员",
    )


def _to_equipment_ops_request(body: EquipmentOpsGenerateBody):
    return parse_equipment_ops_generate_request(body.model_dump())


@router.post(
    "/equipment-ops-generate/bound-equipment",
    summary="List equipment bound to selected spot-check / maintenance templates",
    dependencies=[Depends(require_permission_codes(FLOW_GENERATE_PERMISSION))],
)
async def list_equipment_ops_bound_equipment(
    body: EquipmentOpsGenerateBody,
    tenant_id: int = Depends(get_current_tenant),
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    _assert_admin_gate(auth, action="使用设备点检保养造数")
    try:
        return await EquipmentOpsDataGenerateService().list_bound_equipment(
            tenant_id, _to_equipment_ops_request(body)
        )
    except (NotFoundError, BusinessLogicError, ValidationError, ValueError) as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@router.post(
    "/equipment-ops-generate/preview",
    summary="Preview equipment spot-check / maintenance generate",
    dependencies=[Depends(require_permission_codes(FLOW_GENERATE_PERMISSION))],
)
async def preview_equipment_ops_generate(
    body: EquipmentOpsGenerateBody,
    tenant_id: int = Depends(get_current_tenant),
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    _assert_admin_gate(auth, action="使用设备点检保养造数")
    try:
        return await EquipmentOpsDataGenerateService().preview(
            tenant_id, _to_equipment_ops_request(body)
        )
    except (NotFoundError, BusinessLogicError, ValidationError, ValueError) as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@router.post(
    "/equipment-ops-generate",
    summary="Execute equipment spot-check / maintenance generate",
    dependencies=[Depends(require_permission_codes(FLOW_GENERATE_PERMISSION))],
)
async def execute_equipment_ops_generate(
    body: EquipmentOpsGenerateBody,
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    _assert_admin_gate(auth, action="使用设备点检保养造数")
    try:
        return await EquipmentOpsDataGenerateService().execute(
            tenant_id=tenant_id,
            operator_id=int(current_user.id),
            operator_name=operator_name_from_user(current_user),
            current_user=current_user,
            req=_to_equipment_ops_request(body),
        )
    except (NotFoundError, BusinessLogicError, ValidationError, ValueError) as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    except Exception as e:
        logger.exception("equipment-ops-generate execute failed: {}", e)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"设备点检保养造数失败: {e}",
        ) from e

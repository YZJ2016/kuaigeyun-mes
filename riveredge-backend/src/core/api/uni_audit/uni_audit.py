"""统一审核执行入口 API。

`POST /core/uni-audit/{entity_type}/{entity_id}/{action}`：所有可审核单据的
submit/approve/reject/revoke/withdraw 统一从此执行。

- 实体集合：manifest.audit（audit_registry）声明的实体。
- 权限：按 `entry.resource` + 动作标准权限码命令式校验（不绕过权限契约）。
- 审核类动作（approve/reject/transfer 等）：与前端 hasReviewPermission 一致，
  audit/approve/reject 任一即可（部分模块如销售订单仅声明 :audit）。
"""

from typing import Optional

from fastapi import APIRouter, Body, Depends, Query, Request

from core.api.deps.access import AuthContext, ensure_permission_codes, get_auth_context
from core.api.deps.deps import get_current_tenant
from core.config.audit_registry import entry_by_entity_type
from core.services.approval.approval_audit_scope import resolve_audit_entry_for_entity
from core.config.permission_contract import REVIEW_ACTIONS
from core.services.approval.uni_audit_dispatch import (
    action_permission_for,
    execute_uni_audit,
    execute_uni_audit_edit,
)
from infra.exceptions.exceptions import ValidationError

router = APIRouter(prefix="/uni-audit", tags=["Core - Uni Audit"])


def _uni_audit_required_permission_codes(resource: str, permission_action: str) -> list[str]:
    """拼鉴权码；审核门控与前端 hasReviewPermission 对齐（REVIEW_ACTIONS 任一）。"""
    prefix = (resource or "").strip().rstrip(":")
    act = (permission_action or "").strip().lower()
    if act in REVIEW_ACTIONS:
        return [f"{prefix}:{a}" for a in sorted(REVIEW_ACTIONS)]
    return [f"{prefix}:{act}"]


@router.get("/{entity_type}/submit-initiator-nodes")
async def get_submit_initiator_nodes(
    entity_type: str,
    entity_id: Optional[int] = Query(default=None),
    auth: AuthContext = Depends(get_auth_context),
    tenant_id: int = Depends(get_current_tenant),
):
    """提交前查询流程中需发起人自选的审批节点（含是否必选）与审批部门候选。"""
    entry = entry_by_entity_type(entity_type)
    if entry is None:
        raise ValidationError(f"实体 {entity_type} 未在任何 manifest.audit 中声明为可审核")

    from core.services.approval.audit_submit_requirements import (
        list_initiator_branch_conditions_for_entity,
        list_initiator_select_nodes_for_entity,
    )

    nodes = await list_initiator_select_nodes_for_entity(
        tenant_id,
        entity_type,
        node_key=entry.node_key,
    )
    branch_conditions = await list_initiator_branch_conditions_for_entity(
        tenant_id,
        entity_type,
        node_key=entry.node_key,
    )
    hierarchy = {
        "hierarchy_department_required": False,
        "hierarchy_department_options": [],
        "default_hierarchy_department_uuid": None,
    }
    if entity_id and int(entity_id) > 0:
        from core.services.approval.approval_hierarchy_department import (
            build_hierarchy_department_submit_hints,
            graph_requires_hierarchy_department,
            resolve_hierarchy_anchor_user_id,
        )
        from core.services.approval.audit_binding_service import AuditBindingService

        resolved_key = (entry.node_key or entity_type or "").strip()
        process = await AuditBindingService.resolve_process_for_node(
            tenant_id, resolved_key
        )
        if process and process.nodes and graph_requires_hierarchy_department(process.nodes):
            anchor_user_id = await resolve_hierarchy_anchor_user_id(
                tenant_id, entity_type, int(entity_id), auth.user_id
            )
            hierarchy = await build_hierarchy_department_submit_hints(
                tenant_id,
                entity_type,
                int(entity_id),
                owner_user_id=anchor_user_id,
                process_nodes=process.nodes,
            )
    return {
        "entity_type": entity_type,
        "nodes": nodes,
        "branch_conditions": branch_conditions,
        **hierarchy,
    }


@router.post("/{entity_type}/{entity_id}/{action}")
async def execute_audit_action(
    entity_type: str,
    entity_id: int,
    action: str,
    request: Request,
    # 单一 Body：勿再并列 embed reason，否则 FastAPI 期望 {body, reason}，
    # 前端扁平的 instance_data_patch / selected_approver_by_node 会被整段丢弃。
    body: Optional[dict] = Body(default=None),
    auth: AuthContext = Depends(get_auth_context),
    tenant_id: int = Depends(get_current_tenant),
):
    """统一执行审核动作（按实体资源 + 动作权限码鉴权）。"""
    entry = await resolve_audit_entry_for_entity(
        tenant_id, entity_type, entity_id
    )
    if entry is None:
        raise ValidationError(f"实体 {entity_type} 未在任何 manifest.audit 中声明为可审核")

    permission_action = action_permission_for(action)
    required_codes = _uni_audit_required_permission_codes(entry.resource, permission_action)
    if entity_type == "partner_statement":
        from apps.kuaicaiwu.models.partner_statement import PartnerStatement
        from apps.kuaicaiwu.services.partner_statement_access import statement_action_codes

        stmt = await PartnerStatement.get_or_none(
            tenant_id=tenant_id, id=entity_id, deleted_at__isnull=True
        )
        partner_type = str(getattr(stmt, "partner_type", "") or "").strip() or None
        typed_codes: list[str] = []
        for code in required_codes:
            action_name = code.rsplit(":", 1)[-1]
            typed_codes.extend(statement_action_codes(action_name, partner_type))
        required_codes = list(dict.fromkeys(typed_codes))
    await ensure_permission_codes(
        auth,
        tenant_id,
        request,
        required_codes,
        require_all=False,
    )

    payload = dict(body or {})
    merged_reason = payload.pop("reason", None) or payload.pop("comment", None)

    return await execute_uni_audit(
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        tenant_id=tenant_id,
        user_id=auth.user_id,
        reason=merged_reason,
        payload=payload,
    )


@router.patch("/{entity_type}/{entity_id}/edit")
async def execute_audit_edit(
    entity_type: str,
    entity_id: int,
    request: Request,
    payload: dict = Body(...),
    auth: AuthContext = Depends(get_auth_context),
    tenant_id: int = Depends(get_current_tenant),
):
    """审核中改单：当前审批节点允许时修改单据并留痕。"""
    entry = await resolve_audit_entry_for_entity(
        tenant_id, entity_type, entity_id
    )
    if entry is None:
        raise ValidationError(f"实体 {entity_type} 未在任何 manifest.audit 中声明为可审核")

    comment = payload.pop("comment", None) if isinstance(payload, dict) else None
    required_codes = [f"{entry.resource}:update"]
    if entity_type == "partner_statement":
        from apps.kuaicaiwu.models.partner_statement import PartnerStatement
        from apps.kuaicaiwu.services.partner_statement_access import statement_action_codes

        stmt = await PartnerStatement.get_or_none(
            tenant_id=tenant_id, id=entity_id, deleted_at__isnull=True
        )
        partner_type = str(getattr(stmt, "partner_type", "") or "").strip() or None
        required_codes = statement_action_codes("update", partner_type)
    await ensure_permission_codes(
        auth,
        tenant_id,
        request,
        required_codes,
        require_all=False,
    )
    return await execute_uni_audit_edit(
        entity_type=entity_type,
        entity_id=entity_id,
        tenant_id=tenant_id,
        user_id=auth.user_id,
        payload=payload if isinstance(payload, dict) else {},
        comment=comment,
    )

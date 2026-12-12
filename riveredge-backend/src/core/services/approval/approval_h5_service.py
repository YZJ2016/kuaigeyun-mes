"""响应式 H5 审批中心只读服务。"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from core.models.approval_history import ApprovalHistory
from core.models.approval_instance import ApprovalInstance
from core.models.approval_task import ApprovalTask
from core.schemas.approval_instance import ApprovalInstanceResponse
from core.services.approval.approval_document_view import attach_document_to_instance_response
from core.services.approval.approval_instance_service import ApprovalInstanceService
from core.services.approval.approval_viewer_actions import build_flow_viewer_actions
from core.services.authorization.user_permission_service import UserPermissionService
from infra.exceptions.exceptions import NotFoundError
from infra.models.user import User


async def _has_instance_read_permission(user_id: int, tenant_id: int) -> bool:
    return await UserPermissionService.has_permission(
        user_id,
        tenant_id,
        "system:approval-instance:read",
    )


async def _user_is_document_applicant(
    *,
    tenant_id: int,
    user_id: int,
    instance: ApprovalInstance,
) -> bool:
    """代提单据时，付款申请等单据上的真实申请人同样拥有查看权。"""
    data = instance.data if isinstance(instance.data, dict) else {}
    entity_type = str(data.get("entity_type") or "").strip()
    entity_id = data.get("entity_id")
    if entity_type != "payment_application" or not entity_id:
        return False
    from apps.kuaizhizao.models.payment_application import PaymentApplication

    return await PaymentApplication.filter(
        tenant_id=tenant_id,
        id=int(entity_id),
        applicant_id=int(user_id),
        deleted_at__isnull=True,
    ).exists()


async def _user_is_involved_in_instance(
    *,
    tenant_id: int,
    user_id: int,
    instance: ApprovalInstance,
) -> bool:
    uid = int(user_id)
    if int(instance.submitter_id or 0) == uid:
        return True
    if int(instance.current_approver_id or 0) == uid:
        return True
    if await _user_is_document_applicant(
        tenant_id=tenant_id,
        user_id=uid,
        instance=instance,
    ):
        return True
    task_exists = await ApprovalTask.filter(
        tenant_id=tenant_id,
        approval_instance_id=instance.id,
        approver_id=uid,
    ).exists()
    if task_exists:
        return True
    return await ApprovalHistory.filter(
        tenant_id=tenant_id,
        approval_instance_id=instance.id,
        action_by=uid,
        deleted_at__isnull=True,
    ).exists()


async def assert_h5_approval_instance_visible(
    *,
    tenant_id: int,
    user: User,
    instance: ApprovalInstance,
) -> None:
    """H5 详情只允许申请人/审批参与者/有审批实例管理权限者查看。"""
    if await _user_is_involved_in_instance(
        tenant_id=tenant_id,
        user_id=int(user.id),
        instance=instance,
    ):
        return
    if await _has_instance_read_permission(int(user.id), tenant_id):
        return
    # 不暴露实例是否存在，避免无权限用户用 UUID 探测单据。
    raise NotFoundError("审批实例不存在")


async def list_my_h5_applications(
    *,
    tenant_id: int,
    user: User,
    skip: int = 0,
    limit: int = 50,
    status: Optional[str] = None,
    keyword: Optional[str] = None,
) -> List[ApprovalInstanceResponse]:
    """我的申请列表：强制归属当前用户（提交人或付款申请上的真实申请人），不接受调用方覆盖。"""
    uid = int(user.id)
    submitted_rows = await ApprovalInstanceService.list_approval_instances(
        tenant_id=tenant_id,
        skip=0,
        limit=max(skip + limit, 50),
        status=status,
        submitter_id=uid,
        keyword=keyword,
    )
    by_id: Dict[int, ApprovalInstance] = {int(row.id): row for row in submitted_rows}

    from apps.kuaizhizao.models.payment_application import PaymentApplication

    applicant_pa_rows = await PaymentApplication.filter(
        tenant_id=tenant_id,
        applicant_id=uid,
        deleted_at__isnull=True,
    ).only("id", "approval_instance_id").all()
    extra_instance_ids = [
        int(pa.approval_instance_id)
        for pa in applicant_pa_rows
        if getattr(pa, "approval_instance_id", None) and int(pa.approval_instance_id) not in by_id
    ]
    if extra_instance_ids:
        q = ApprovalInstance.filter(
            tenant_id=tenant_id,
            id__in=extra_instance_ids,
            deleted_at__isnull=True,
        ).prefetch_related("process")
        if status:
            q = q.filter(status=status)
        if keyword and keyword.strip():
            q = q.filter(title__icontains=keyword.strip())
        for row in await q.all():
            by_id[int(row.id)] = row

    rows = sorted(
        by_id.values(),
        key=lambda r: (getattr(r, "submitted_at", None) or getattr(r, "created_at", None) or 0, int(r.id)),
        reverse=True,
    )[skip : skip + limit]
    out: List[ApprovalInstanceResponse] = []
    for row in rows:
        item = ApprovalInstanceResponse.model_validate(row)
        process = getattr(row, "process", None)
        if row.current_node and process:
            graph = ApprovalInstanceService._normalize_process_graph(process.nodes or {})
            node = next(
                (
                    n
                    for n in (graph.get("nodes") or [])
                    if isinstance(n, dict) and str(n.get("id") or "") == str(row.current_node)
                ),
                None,
            )
            if node:
                label = str((node.get("data") or {}).get("label") or row.current_node)
                item = item.model_copy(update={"current_node_label": label})
        out.append(item)
    return out


async def get_h5_approval_detail(
    *,
    tenant_id: int,
    user: User,
    uuid: str,
) -> Dict[str, Any]:
    """单个实例的精确流程详情：不复用 entity 当前活跃实例，避免重提后串轮次。"""
    instance = await ApprovalInstanceService.get_approval_instance_by_uuid(
        tenant_id=tenant_id,
        uuid=uuid,
    )
    await assert_h5_approval_instance_visible(
        tenant_id=tenant_id,
        user=user,
        instance=instance,
    )

    instance_response = await attach_document_to_instance_response(tenant_id, instance)
    await instance.fetch_related("process")
    process = instance.process
    tasks = await ApprovalTask.filter(
        tenant_id=tenant_id,
        approval_instance_id=instance.id,
    ).order_by("created_at").all()
    history = await ApprovalHistory.filter(
        tenant_id=tenant_id,
        approval_instance_id=instance.id,
        deleted_at__isnull=True,
    ).order_by("action_at").all()

    nodes_overview: List[Dict[str, Any]] = []
    viewer_actions = build_flow_viewer_actions(
        viewer_id=int(user.id),
        instance=instance,
        tasks=tasks,
        nodes_overview=[],
    )
    if process:
        nodes_overview = await ApprovalInstanceService._build_nodes_overview(
            tenant_id,
            process,
            instance,
            tasks,
            history,
        )
        viewer_actions = build_flow_viewer_actions(
            viewer_id=int(user.id),
            instance=instance,
            tasks=tasks,
            nodes_overview=nodes_overview,
        )

    return {
        "instance": instance_response.model_dump(mode="json"),
        "process": (
            {
                "uuid": str(process.uuid),
                "code": process.code,
                "name": process.name,
                "version": getattr(instance, "process_version", None),
            }
            if process
            else None
        ),
        "nodes_overview": nodes_overview,
        "viewer_actions": viewer_actions,
    }

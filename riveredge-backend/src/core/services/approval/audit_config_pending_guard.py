"""配置中心审核开关/流程变更：进行中审批拦截（唯一文案）。"""

from __future__ import annotations

from typing import Dict, Iterable, Optional, Set

from tortoise.functions import Count
from tortoise.transactions import in_transaction

from core.models.approval_history import ApprovalHistory
from core.models.approval_instance import ApprovalInstance
from core.models.approval_task import ApprovalTask
from core.models.audit_document_binding import AuditDocumentBinding
from core.utils.timezone_utils import resolve_business_datetime

AUDIT_CONFIG_PENDING_BLOCK_MESSAGE = (
    "存在进行中的审批，请先将相关单据撤回提交或完成进行中的审批后，"
    "再修改审核开关或流程。"
)


def collect_process_ids_for_node(
    node_key: str,
    binding: Optional[AuditDocumentBinding],
    *,
    process_id_by_code: Optional[Dict[str, int]] = None,
) -> Set[int]:
    ids: Set[int] = set()
    if binding and binding.process_id:
        ids.add(int(binding.process_id))
    if process_id_by_code:
        pid = process_id_by_code.get(node_key)
        if pid:
            ids.add(int(pid))
    return ids


async def pending_count_by_process_ids(
    tenant_id: int, process_ids: Iterable[int]
) -> Dict[int, int]:
    ids = sorted({int(x) for x in process_ids if int(x) > 0})
    if not ids:
        return {}
    rows = (
        await ApprovalInstance.filter(
            tenant_id=tenant_id,
            process_id__in=ids,
            status="pending",
            deleted_at__isnull=True,
        )
        .annotate(c=Count("id"))
        .group_by("process_id")
        .values("process_id", "c")
    )
    return {int(r["process_id"]): int(r["c"]) for r in rows}


async def count_pending_for_node(
    tenant_id: int,
    node_key: str,
    binding: Optional[AuditDocumentBinding],
    *,
    process_id_by_code: Optional[Dict[str, int]] = None,
    pending_by_process: Optional[Dict[int, int]] = None,
) -> int:
    pids = collect_process_ids_for_node(
        node_key, binding, process_id_by_code=process_id_by_code
    )
    if not pids:
        return 0
    if pending_by_process is None:
        pending_by_process = await pending_count_by_process_ids(tenant_id, pids)
    return sum(int(pending_by_process.get(pid, 0)) for pid in pids)


async def count_pending_for_process_id(tenant_id: int, process_id: int) -> int:
    if process_id <= 0:
        return 0
    counts = await pending_count_by_process_ids(tenant_id, [process_id])
    return int(counts.get(int(process_id), 0))


async def close_taskless_pending_instances(
    tenant_id: int, process_ids: Iterable[int]
) -> int:
    """关闭本租户、本流程下没有 pending 任务的残留待审。有待办的实例不动。

    结束状态是 cancelled，历史动作为 taskless_closed，不记成审批通过。
    """
    ids = sorted({int(x) for x in process_ids if int(x) > 0})
    if not ids:
        return 0
    instances = await ApprovalInstance.filter(
        tenant_id=tenant_id,
        process_id__in=ids,
        status="pending",
        deleted_at__isnull=True,
    )
    if not instances:
        return 0
    instance_ids = [int(row.id) for row in instances]
    busy_ids = set(
        await ApprovalTask.filter(
            tenant_id=tenant_id,
            status="pending",
            approval_instance_id__in=instance_ids,
        ).values_list("approval_instance_id", flat=True)
    )
    closed = 0
    for instance in instances:
        if int(instance.id) in busy_ids:
            continue
        from_node = instance.current_node
        instance.status = "cancelled"
        instance.completed_at = resolve_business_datetime()
        instance.current_node = None
        instance.current_approver_id = None
        await instance.save()
        await ApprovalHistory.create(
            tenant_id=tenant_id,
            approval_instance_id=int(instance.id),
            action="taskless_closed",
            action_by=int(instance.submitter_id),
            action_at=resolve_business_datetime(),
            comment="无待办的残留待审已关闭",
            from_node=str(from_node) if from_node else None,
            to_node=None,
        )
        closed += 1
    return closed


async def close_taskless_pending_and_count(
    tenant_id: int, process_ids: Iterable[int]
) -> Dict[int, int]:
    """关闭无待办残留后，在同一事务里统计仍为 pending 的实例。"""
    ids = [int(x) for x in process_ids]
    async with in_transaction():
        await close_taskless_pending_instances(tenant_id, ids)
        return await pending_count_by_process_ids(tenant_id, ids)
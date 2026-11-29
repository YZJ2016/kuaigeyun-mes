"""轻办公审批流辅助。"""

from __future__ import annotations

from typing import Any, Optional

from loguru import logger


AUDIT_NODE_FORM_REQUEST = "kuaioa_form_request"
AUDIT_NODE_ASSET_PURCHASE = "kuaioa_asset_purchase"
AUDIT_NODE_LEAVE = "kuaioa_leave"
AUDIT_NODE_SEAL = "kuaioa_seal"
AUDIT_NODE_SPECIAL_PRICE = "kuaioa_special_price"
AUDIT_NODE_CONCESSION = "kuaioa_concession"
AUDIT_NODE_PROCESS_DEVIATION = "kuaioa_process_deviation"


async def is_audit_required(tenant_id: int, node_key: str) -> bool:
    from infra.services.business_config_service import BusinessConfigService

    return await BusinessConfigService().check_audit_required(tenant_id, node_key)


async def start_approval(
    tenant_id: int,
    *,
    node_key: str,
    entity_type: str,
    entity_id: int,
    entity_uuid: str,
    title: str,
    content: str,
    submitter_id: int,
    business_type: Optional[str] = None,
) -> Any:
    from core.services.approval.approval_instance_service import ApprovalInstanceService
    from infra.exceptions.exceptions import ValidationError

    instance = await ApprovalInstanceService.start_approval_for_node(
        tenant_id=tenant_id,
        user_id=submitter_id,
        node_key=node_key,
        entity_type=entity_type,
        entity_id=entity_id,
        entity_uuid=entity_uuid,
        title=title,
        content=content,
        business_type=business_type,
    )
    if not instance:
        raise ValidationError(
            f"审批流程未激活：请在配置中心检查 {node_key} 审批流程"
        )
    return instance


async def assert_kuaioa_manual_approval_action(
    tenant_id: int,
    *,
    audit_node_key: str,
    entity_type: str,
    entity_id: int,
    doc_label: str,
    verb: str = "审核",
    is_auto_approve: bool = False,
) -> None:
    if is_auto_approve:
        return
    if not await is_audit_required(tenant_id, audit_node_key):
        return
    from core.services.approval.audit_flow_guard import (
        assert_manual_approval_action_allowed,
        get_approval_gate_status,
    )

    gate = await get_approval_gate_status(
        tenant_id=tenant_id,
        entity_type=entity_type,
        entity_id=entity_id,
    )
    assert_manual_approval_action_allowed(
        gate,
        doc_label=doc_label,
        verb=verb,
        is_auto_approve=is_auto_approve,
    )


async def cancel_approval(
    tenant_id: int,
    *,
    entity_type: str,
    entity_id: int,
    operator_id: int,
) -> None:
    from core.services.approval.approval_instance_service import ApprovalInstanceService
    from infra.exceptions.exceptions import BusinessLogicError

    try:
        await ApprovalInstanceService.cancel_approval(
            tenant_id=tenant_id,
            entity_type=entity_type,
            entity_id=entity_id,
            operator_id=operator_id,
        )
    except Exception as exc:
        logger.error(
            "cancel kuaioa approval failed entity_type={} entity_id={}: {}",
            entity_type,
            entity_id,
            exc,
        )
        raise BusinessLogicError("审批取消失败，单据保持待审") from exc


async def get_approval_status(
    tenant_id: int,
    entity_type: str,
    entity_id: int,
    *,
    node_key: Optional[str] = None,
    business_type: Optional[str] = None,
) -> dict[str, Any]:
    from core.services.approval.approval_instance_service import ApprovalInstanceService

    return await ApprovalInstanceService.get_approval_status(
        tenant_id=tenant_id,
        entity_type=entity_type,
        entity_id=entity_id,
        node_key=node_key,
        business_type=business_type,
    )


async def _user_display_map(user_ids: set[int]) -> dict[int, str]:
    if not user_ids:
        return {}
    from infra.models.user import User

    users = await User.filter(id__in=sorted(user_ids))
    return {
        int(u.id): (getattr(u, "name", None) or getattr(u, "username", None) or str(u.id))
        for u in users
    }


def _join_approver_names(names: list[str]) -> Optional[str]:
    seen: list[str] = []
    for name in names:
        if name and name not in seen:
            seen.append(name)
    return "、".join(seen) if seen else None


async def enrich_with_approval(
    row_dict: dict[str, Any],
    tenant_id: int,
    entity_type: str,
    *,
    node_key: Optional[str] = None,
    business_type: Optional[str] = None,
) -> dict[str, Any]:
    entity_id = row_dict.get("id")
    if not entity_id:
        return row_dict
    status = await get_approval_status(
        tenant_id,
        entity_type,
        int(entity_id),
        node_key=node_key,
        business_type=business_type,
    )
    row_dict["approval_status"] = status.get("status")
    row_dict["has_approval_instance"] = status.get("has_instance", False)
    pending_approver_ids = {
        int(t["approver_id"])
        for t in status.get("tasks") or []
        if t.get("status") == "pending" and t.get("approver_id")
    }
    if pending_approver_ids:
        name_map = await _user_display_map(pending_approver_ids)
        row_dict["pending_approver_names"] = _join_approver_names(
            [name_map.get(uid, "") for uid in sorted(pending_approver_ids)]
        )
    else:
        row_dict["pending_approver_names"] = None
    return row_dict


async def enrich_rows_with_approval(
    rows: list[dict[str, Any]],
    tenant_id: int,
    entity_type: str,
) -> list[dict[str, Any]]:
    """列表批量富化：一次扫描实例 + 一次查 pending 任务，替代逐行 get_approval_status。"""
    from core.models.approval_instance import ApprovalInstance
    from core.models.approval_task import ApprovalTask

    entity_ids = {int(r["id"]) for r in rows if r.get("id")}
    if not entity_ids:
        return rows
    instances = await ApprovalInstance.filter(
        tenant_id=tenant_id,
        deleted_at__isnull=True,
        data__contains={"entity_type": entity_type},
    ).order_by("-created_at").limit(500)
    by_entity: dict[int, list[ApprovalInstance]] = {}
    for inst in instances:
        data = inst.data or {}
        try:
            eid = int(data.get("entity_id"))
        except (TypeError, ValueError):
            continue
        if eid in entity_ids:
            by_entity.setdefault(eid, []).append(inst)

    active_map: dict[int, ApprovalInstance] = {}
    pending_instance_ids: list[int] = []
    for eid, insts in by_entity.items():
        active = next((i for i in insts if i.status == "pending"), insts[0])
        active_map[eid] = active
        if active.status == "pending":
            pending_instance_ids.append(int(active.id))

    approver_names_by_instance: dict[int, str] = {}
    if pending_instance_ids:
        tasks = await ApprovalTask.filter(
            tenant_id=tenant_id,
            approval_instance_id__in=pending_instance_ids,
            status="pending",
        )
        ids_by_instance: dict[int, list[int]] = {}
        all_ids: set[int] = set()
        for task in tasks:
            if not task.approver_id:
                continue
            ids_by_instance.setdefault(int(task.approval_instance_id), []).append(
                int(task.approver_id)
            )
            all_ids.add(int(task.approver_id))
        name_map = await _user_display_map(all_ids)
        for inst_id, ids in ids_by_instance.items():
            approver_names_by_instance[inst_id] = _join_approver_names(
                [name_map.get(uid, "") for uid in ids]
            ) or ""

    for row in rows:
        rid = row.get("id")
        if not rid:
            continue
        inst = active_map.get(int(rid))
        row["approval_status"] = inst.status if inst else None
        row["has_approval_instance"] = bool(inst)
        if inst and inst.status == "pending":
            row["pending_approver_names"] = (
                approver_names_by_instance.get(int(inst.id)) or None
            )
        else:
            row["pending_approver_names"] = None
    return rows

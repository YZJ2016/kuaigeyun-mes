"""无审批流程/直审路径的审批完成通知入口。"""

from __future__ import annotations

from datetime import datetime

from core.utils.timezone_utils import to_api_isoformat


async def schedule_manual_approval_completion_notification(
    *,
    tenant_id: int,
    recipient_user_id: int | None,
    title: str,
    approved: bool,
    approver_user_id: int,
    applicant_name: str | None,
    review_time: datetime | None,
    review_remarks: str | None,
    entity_type: str,
    entity_id: int,
    entity_uuid: str | None = None,
) -> None:
    """直审终态通知申请人；完成键包含审核时间，撤审重审后可再次通知。"""
    if not recipient_user_id or int(recipient_user_id) < 1:
        return
    from core.services.approval.approval_instance_service import ApprovalInstanceService

    status = "approved" if approved else "rejected"
    review_key = to_api_isoformat(review_time) or "unknown-time"
    await ApprovalInstanceService._send_document_approval_completion_notification(
        tenant_id=tenant_id,
        recipient_user_id=int(recipient_user_id),
        title=title,
        status=status,
        submitter_name=applicant_name,
        approver_user_id=int(approver_user_id),
        process_name="直接审核",
        comment=review_remarks,
        completion_key=f"{entity_type}:{int(entity_id)}:{review_key}:{status}",
        entity_type=entity_type,
        entity_id=int(entity_id),
        entity_uuid=entity_uuid,
    )

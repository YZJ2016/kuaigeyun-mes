"""审批完成通知：H5 深链、幂等和撤审再审语义。"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from core.services.approval.approval_instance_service import ApprovalInstanceService


def _instance() -> SimpleNamespace:
    return SimpleNamespace(
        id=123,
        uuid="11111111-2222-3333-4444-555555555555",
        title="付款申请审批: FK-001",
    )


@pytest.mark.asyncio
async def test_internal_approval_message_uses_mobile_detail_deep_link():
    instance = _instance()
    send_message = AsyncMock()

    with patch(
        "core.services.approval.approval_instance_service.MessageService.send_message",
        new=send_message,
    ), patch(
        "core.services.messaging.approval_wecom_push_service.send_approval_wecom_push",
        new=AsyncMock(),
    ):
        await ApprovalInstanceService._send_internal_to_user(
            tenant_id=2,
            user_id=9,
            subject="审批通过",
            content="已通过",
            trigger_action="approved",
            instance=instance,
        )

    request = send_message.await_args.kwargs["request"]
    assert request.variables["mobile_path"] == (
        f"/mobile/approval/detail?uuid={instance.uuid}"
    )
    assert request.variables["approval_instance_uuid"] == instance.uuid
    assert "/h5/approval/detail" not in request.variables["mobile_path"]


@pytest.mark.asyncio
async def test_completion_notification_same_key_is_idempotent():
    recipient = SimpleNamespace(id=9, full_name="申请人甲", username="applicant")
    approver = SimpleNamespace(id=5, full_name="审批人乙", username="approver")

    def user_filter(**kwargs):
        uid = int(kwargs.get("id") or 0)
        row = recipient if uid == 9 else approver
        return SimpleNamespace(first=AsyncMock(return_value=row))

    prior = SimpleNamespace(
        uuid="existing-1",
        status="success",
        variables={"_completion_dedupe_key": "payment_application:7:2026-01-01T10:00:00+08:00:approved"},
    )
    send_internal = AsyncMock()

    with patch(
        "core.services.approval.approval_instance_service.User.filter",
        side_effect=user_filter,
    ), patch(
        "core.models.message_log.MessageLog.filter",
        return_value=SimpleNamespace(first=AsyncMock(return_value=prior)),
    ), patch.object(
        ApprovalInstanceService,
        "_send_internal_to_user",
        new=send_internal,
    ):
        sent = await ApprovalInstanceService._send_document_approval_completion_notification(
            tenant_id=2,
            recipient_user_id=9,
            title="付款申请审批: FK-001",
            status="approved",
            approver_user_id=5,
            completion_key="payment_application:7:2026-01-01T10:00:00+08:00:approved",
            entity_type="payment_application",
            entity_id=7,
        )

    assert sent is False
    send_internal.assert_not_awaited()


@pytest.mark.asyncio
async def test_completion_notification_new_review_time_key_sends_after_revoke_and_reapprove():
    recipient = SimpleNamespace(id=9, full_name="申请人甲", username="applicant")
    approver = SimpleNamespace(id=5, full_name="审批人乙", username="approver")

    def user_filter(**kwargs):
        uid = int(kwargs.get("id") or 0)
        row = recipient if uid == 9 else approver
        return SimpleNamespace(first=AsyncMock(return_value=row))

    send_internal = AsyncMock()
    instance = _instance()

    with patch(
        "core.services.approval.approval_instance_service.User.filter",
        side_effect=user_filter,
    ), patch(
        "core.models.message_log.MessageLog.filter",
        return_value=SimpleNamespace(first=AsyncMock(return_value=None)),
    ), patch.object(
        ApprovalInstanceService,
        "_send_internal_to_user",
        new=send_internal,
    ):
        sent = await ApprovalInstanceService._send_document_approval_completion_notification(
            tenant_id=2,
            recipient_user_id=9,
            title="付款申请审批: FK-001",
            status="approved",
            approver_user_id=5,
            completion_key="payment_application:7:2026-01-02T10:00:00+08:00:approved",
            entity_type="payment_application",
            entity_id=7,
            approval_instance=instance,
        )

    assert sent is True
    send_internal.assert_awaited_once()
    kwargs = send_internal.await_args.kwargs
    assert kwargs["instance"] is instance
    assert kwargs["extra_variables"]["_completion_dedupe_key"].endswith(
        "2026-01-02T10:00:00+08:00:approved"
    )


@pytest.mark.asyncio
async def test_intermediate_reject_to_previous_does_not_send_final_rejection_notice():
    instance = SimpleNamespace(
        id=1,
        status="pending",
        current_approver_id=88,
        title="测试单",
        submitter_id=10,
        uuid="u-1",
        fetch_related=AsyncMock(),
        process=SimpleNamespace(name="流程A"),
    )
    action = SimpleNamespace(action="reject", comment="退回修改", created_at=None)
    send_internal = AsyncMock()

    with patch(
        "core.services.approval.approval_instance_service.User.filter",
        return_value=SimpleNamespace(first=AsyncMock(return_value=None)),
    ), patch.object(
        ApprovalInstanceService,
        "_send_internal_to_user",
        new=send_internal,
    ), patch.object(
        ApprovalInstanceService,
        "_sync_approval_wecom_cards_after_action",
        new=AsyncMock(),
    ), patch.object(
        ApprovalInstanceService,
        "_notify_pending_approvers",
        new=AsyncMock(),
    ):
        await ApprovalInstanceService._send_approval_action_notification(
            tenant_id=2,
            approval_instance=instance,
            action=action,
            user_id=5,
            old_status="pending",
            old_current_approver_id=21,
        )

    send_internal.assert_not_awaited()


def test_manual_direct_approval_notifications_join_business_decision_transaction():
    root = Path(__file__).resolve().parents[4] / "src"
    payment = (root / "apps/kuaizhizao/services/payment_application_service.py").read_text(
        encoding="utf-8"
    )
    expense = (root / "apps/kuaicaiwu/services/other_expense_application_service.py").read_text(
        encoding="utf-8"
    )

    for text in (payment, expense):
        assert "async def _do_decide_with_notification" in text
        assert "reuse_or_begin_transaction" in text
        assert "await schedule_manual_approval_completion_notification" in text
        assert "flow_approve=_do_decide_with_notification" in text
        assert "flow_reject=lambda _reason: _do_decide_with_notification()" in text

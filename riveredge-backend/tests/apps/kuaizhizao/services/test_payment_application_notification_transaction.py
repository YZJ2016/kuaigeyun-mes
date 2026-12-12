"""付款申请直审：业务终态与完成通知 outbox 同事务。"""

from __future__ import annotations

from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from apps.kuaizhizao.services.payment_application_service import PaymentApplicationService


@pytest.mark.asyncio
async def test_direct_manual_approval_writes_notification_inside_decision_transaction():
    events: list[str] = []

    row = SimpleNamespace(
        id=7,
        uuid="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        application_code="FK-001",
        applicant_id=9,
        applicant_name="申请人",
        created_by=9,
        review_time=None,
        review_remarks=None,
    )

    async def _save():
        events.append("save")

    row.save = _save

    @asynccontextmanager
    async def _tx():
        events.append("tx-enter")
        yield
        events.append("tx-exit")

    async def _notify(**kwargs):
        events.append("notify")
        assert kwargs["entity_type"] == "payment_application"
        assert kwargs["entity_id"] == 7

    async def _flow_fallback(**kwargs):
        return await kwargs["flow_approve"]()

    service = PaymentApplicationService()
    service.business_config_service.check_audit_required = AsyncMock(return_value=False)
    service.get_user_info = AsyncMock(return_value={"name": "审批人"})
    service.get_by_id = AsyncMock(return_value=SimpleNamespace(id=7))

    with patch(
        "apps.kuaizhizao.services.payment_application_service.PaymentApplication.get_or_none",
        new=AsyncMock(return_value=row),
    ), patch(
        "apps.kuaizhizao.services.payment_application_service.assert_payment_application_capability",
        new=lambda *_args, **_kwargs: None,
    ), patch(
        "core.services.approval.audit_flow_guard.assert_pending_approval_instance",
        new=AsyncMock(),
    ), patch(
        "core.services.approval.uni_audit_service.UniAuditService.approve_with_flow_fallback",
        new=_flow_fallback,
    ), patch(
        "core.utils.db_transaction.reuse_or_begin_transaction",
        new=_tx,
    ), patch(
        "core.services.approval.manual_completion_notification.schedule_manual_approval_completion_notification",
        new=_notify,
    ):
        result = await service.approve_application(
            2,
            7,
            approved=True,
            approved_by=5,
            review_remarks="同意",
        )

    assert result.id == 7
    assert events == ["tx-enter", "save", "notify", "tx-exit"]

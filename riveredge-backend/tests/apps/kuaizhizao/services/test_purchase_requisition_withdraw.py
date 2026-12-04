from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from apps.kuaizhizao.constants import DocumentStatus, ReviewStatus
from apps.kuaizhizao.services import purchase_requisition_service as requisition_module
from apps.kuaizhizao.services.purchase_requisition_service import PurchaseRequisitionService
from core.services.approval.approval_instance_service import ApprovalInstanceService


@pytest.mark.asyncio
async def test_withdraw_submitted_requisition_returns_to_draft_without_canceling_approval(monkeypatch):
    req = SimpleNamespace(
        id=11,
        status=DocumentStatus.SUBMITTED.value,
        review_status=ReviewStatus.DRAFT.value,
        reviewer_id=None,
        reviewer_name=None,
        review_time=None,
        review_remarks=None,
        save=AsyncMock(),
    )
    monkeypatch.setattr(
        requisition_module.PurchaseRequisition,
        "get_or_none",
        AsyncMock(return_value=req),
    )
    cancel_approval = AsyncMock()
    monkeypatch.setattr(ApprovalInstanceService, "cancel_approval", cancel_approval)

    service = PurchaseRequisitionService()
    monkeypatch.setattr(service, "get_user_info", AsyncMock(return_value={"name": "操作人"}))
    monkeypatch.setattr(service, "get_requisition_by_id", AsyncMock(return_value={"id": 11}))

    result = await service.withdraw_requisition(1, 11, 7)

    assert result == {"id": 11}
    assert req.status == DocumentStatus.DRAFT.value
    assert req.review_status == ReviewStatus.DRAFT.value
    req.save.assert_awaited_once()
    cancel_approval.assert_not_awaited()

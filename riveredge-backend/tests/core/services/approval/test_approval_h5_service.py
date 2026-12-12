"""响应式 H5 审批权限边界与申请人抄送解析。"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from core.services.approval.approval_h5_service import (
    assert_h5_approval_instance_visible,
    list_my_h5_applications,
)
from core.services.approval.approval_instance_service import ApprovalInstanceService
from infra.exceptions.exceptions import NotFoundError


@pytest.mark.asyncio
async def test_initiator_cc_resolves_document_owner():
    node = {"id": "cc1", "type": "cc", "data": {"approverType": "initiator"}}
    instance = SimpleNamespace(tenant_id=2, data={"entity_type": "payment_application"})

    with patch.object(
        ApprovalInstanceService,
        "_ensure_document_owner_user_id",
        new=AsyncMock(return_value=33),
    ), patch.object(
        ApprovalInstanceService,
        "_resolve_hierarchy_start_department_id",
        new=AsyncMock(return_value=None),
    ), patch.object(
        ApprovalInstanceService,
        "_filter_active_user_ids",
        new=AsyncMock(return_value=[33]),
    ) as filter_active:
        result = await ApprovalInstanceService._resolve_node_approvers(node, instance)

    assert result == [33]
    filter_active.assert_awaited_once_with(2, [33])


@pytest.mark.asyncio
async def test_my_h5_applications_forces_current_user_as_submitter():
    user = SimpleNamespace(id=77)
    list_mock = AsyncMock(return_value=[])

    empty_pa_qs = SimpleNamespace(
        only=lambda *a, **k: SimpleNamespace(all=AsyncMock(return_value=[]))
    )
    with patch(
        "core.services.approval.approval_h5_service.ApprovalInstanceService.list_approval_instances",
        new=list_mock,
    ), patch(
        "apps.kuaizhizao.models.payment_application.PaymentApplication.filter",
        return_value=empty_pa_qs,
    ):
        result = await list_my_h5_applications(
            tenant_id=2,
            user=user,
            skip=0,
            limit=20,
            status="pending",
            keyword="付款",
        )

    assert result == []
    kwargs = list_mock.await_args.kwargs
    assert kwargs["submitter_id"] == 77
    assert kwargs["status"] == "pending"
    assert kwargs["keyword"] == "付款"


@pytest.mark.asyncio
async def test_h5_detail_rejects_uninvolved_user_without_read_permission():
    instance = SimpleNamespace(id=5, submitter_id=10, current_approver_id=20)
    user = SimpleNamespace(id=99)

    with patch(
        "core.services.approval.approval_h5_service._user_is_involved_in_instance",
        new=AsyncMock(return_value=False),
    ), patch(
        "core.services.approval.approval_h5_service._has_instance_read_permission",
        new=AsyncMock(return_value=False),
    ):
        with pytest.raises(NotFoundError):
            await assert_h5_approval_instance_visible(
                tenant_id=2,
                user=user,
                instance=instance,
            )


@pytest.mark.asyncio
async def test_h5_detail_allows_uninvolved_user_with_instance_read_permission():
    instance = SimpleNamespace(id=5, submitter_id=10, current_approver_id=20)
    user = SimpleNamespace(id=99)

    with patch(
        "core.services.approval.approval_h5_service._user_is_involved_in_instance",
        new=AsyncMock(return_value=False),
    ), patch(
        "core.services.approval.approval_h5_service._has_instance_read_permission",
        new=AsyncMock(return_value=True),
    ):
        await assert_h5_approval_instance_visible(
            tenant_id=2,
            user=user,
            instance=instance,
        )

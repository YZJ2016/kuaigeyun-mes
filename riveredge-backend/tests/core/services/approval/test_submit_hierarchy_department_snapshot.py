"""手机送审审批部门：其他费用支出申请、到货延期的送审链路把所选部门写进实例快照（spec 551）。

走真实链路：execute_uni_audit → 实体 handler → 业务服务 _enter_review →
start_document_approval_or_raise → start_approval → apply_hierarchy_department_on_start。
只替换数据库读写与流程配置读取。
"""

from contextlib import asynccontextmanager, ExitStack
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from apps.kuaicaiwu.services.other_expense_application_service import (
    OtherExpenseApplicationService,
)
from apps.kuaizhizao.constants import DocumentStatus
from apps.kuaizhizao.services.purchase_arrival_delay_service import PurchaseArrivalDelayService
from core.services.approval.approval_instance_service import ApprovalInstanceService
from core.services.approval.uni_audit_dispatch import execute_uni_audit
from infra.exceptions.exceptions import ValidationError

OWNER_ID = 7
DEPT_MAIN = SimpleNamespace(id=11, uuid="dept-main", name="生产部")
DEPT_PART = SimpleNamespace(id=12, uuid="dept-part", name="采购部")
MANAGER_NODES = {
    "nodes": [
        {"id": "start", "type": "start", "data": {}},
        {"id": "n1", "type": "approval", "data": {"approverType": "manager"}},
    ]
}


def _approval_chain_patches(stack: ExitStack, entity_type: str, created: list) -> None:
    process = SimpleNamespace(uuid="5b1f0c2e-1d2a-4c55-9a3e-0f1e2d3c4b5a", code=f"{entity_type}_flow", nodes=MANAGER_NODES)
    process_query = MagicMock()
    process_query.first = AsyncMock(return_value=process)

    async def capture_instance(*, tenant_id, user_id, data, send_notification):
        created.append(dict(data.data))
        return SimpleNamespace(id=99, status="pending")

    stack.enter_context(
        patch(
            "core.services.approval.approval_audit_scope.resolve_audit_entry_for_entity",
            new=AsyncMock(return_value=SimpleNamespace(entity_type=entity_type, resource="x")),
        )
    )
    stack.enter_context(
        patch(
            "core.services.integration.document_push_silent.maybe_silent_push_after_audit",
            new=AsyncMock(),
        )
    )
    stack.enter_context(
        patch(
            "core.services.approval.audit_binding_service.AuditBindingService.resolve_process_for_node",
            new=AsyncMock(return_value=process),
        )
    )
    stack.enter_context(
        patch(
            "core.services.approval.approval_instance_service.ApprovalProcess.filter",
            return_value=process_query,
        )
    )
    stack.enter_context(
        patch(
            "core.services.approval.audit_context_builder.build_audit_context",
            new=AsyncMock(return_value={}),
        )
    )
    stack.enter_context(
        patch.object(
            ApprovalInstanceService,
            "_lookup_document_created_by",
            new=AsyncMock(return_value=OWNER_ID),
        )
    )
    stack.enter_context(
        patch(
            "core.services.approval.approval_hierarchy_department.resolve_hierarchy_anchor_user_id",
            new=AsyncMock(return_value=OWNER_ID),
        )
    )
    stack.enter_context(
        patch(
            "core.services.approval.approval_hierarchy_department."
            "UserDepartmentAssignmentService.list_membership_departments",
            new=AsyncMock(return_value=[DEPT_MAIN, DEPT_PART]),
        )
    )
    stack.enter_context(
        patch.object(
            ApprovalInstanceService,
            "create_approval_instance",
            new=AsyncMock(side_effect=capture_instance),
        )
    )
    stack.enter_context(
        patch(
            "core.services.approval.audit_flow_guard.approval_instance_finished_on_submit",
            return_value=False,
        )
    )
    stack.enter_context(
        patch(
            "infra.services.business_config_service.BusinessConfigService.check_audit_required",
            new=AsyncMock(return_value=True),
        )
    )


def _application_patches(stack: ExitStack) -> SimpleNamespace:
    head = SimpleNamespace(
        id=31,
        uuid="app-uuid",
        application_code="OEA-1",
        total_amount=100,
        review_status="SUBMITTED",
        status="Draft",
        save=AsyncMock(),
    )
    stack.enter_context(
        patch(
            "apps.kuaicaiwu.services.other_expense_application_service."
            "OtherExpenseApplication.get_or_none",
            new=AsyncMock(return_value=head),
        )
    )
    stack.enter_context(
        patch.object(
            OtherExpenseApplicationService,
            "get_user_info",
            new=AsyncMock(return_value={"name": "张工"}),
        )
    )
    stack.enter_context(
        patch.object(
            OtherExpenseApplicationService,
            "get_by_id",
            new=AsyncMock(return_value={"id": 31}),
        )
    )
    return head


def _arrival_delay_patches(stack: ExitStack) -> SimpleNamespace:
    doc = SimpleNamespace(
        id=41,
        uuid="pad-uuid",
        report_code="PAD-1",
        status=DocumentStatus.DRAFT.value,
        review_status=None,
        save=AsyncMock(),
    )

    @asynccontextmanager
    async def no_transaction():
        yield

    module = "apps.kuaizhizao.services.purchase_arrival_delay_service"
    stack.enter_context(
        patch.object(PurchaseArrivalDelayService, "_get_or_raise", new=AsyncMock(return_value=doc))
    )
    stack.enter_context(
        patch.object(
            PurchaseArrivalDelayService,
            "get_user_info",
            new=AsyncMock(return_value={"name": "张工"}),
        )
    )
    stack.enter_context(
        patch.object(
            PurchaseArrivalDelayService,
            "_approval_summary",
            new=AsyncMock(return_value="摘要"),
        )
    )
    stack.enter_context(patch(f"{module}.in_transaction", new=no_transaction))
    stack.enter_context(
        patch(
            f"{module}.PurchaseArrivalDelayReportResponse",
            new=SimpleNamespace(model_validate=lambda obj: obj),
        )
    )
    return doc


CASES = [
    ("other_expense_application", 31, "submit_review", _application_patches),
    ("purchase_arrival_delay", 41, "submit", _arrival_delay_patches),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("entity_type,entity_id,action,doc_patches", CASES)
@pytest.mark.parametrize("chosen", [DEPT_MAIN, DEPT_PART])
async def test_chosen_department_lands_in_instance_snapshot(
    entity_type, entity_id, action, doc_patches, chosen
):
    created: list = []
    with ExitStack() as stack:
        _approval_chain_patches(stack, entity_type, created)
        doc_patches(stack)
        await execute_uni_audit(
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            tenant_id=1,
            user_id=OWNER_ID,
            payload={"hierarchy_department_uuid": chosen.uuid},
        )

    assert len(created) == 1
    snapshot = created[0]
    assert snapshot["entity_type"] == entity_type
    assert snapshot["hierarchy_department_id"] == chosen.id
    assert snapshot["hierarchy_department_uuid"] == chosen.uuid
    assert snapshot["hierarchy_department_name"] == chosen.name


@pytest.mark.asyncio
@pytest.mark.parametrize("entity_type,entity_id,action,doc_patches", CASES)
@pytest.mark.parametrize(
    "payload,message",
    [
        ({"hierarchy_department_uuid": "dept-expired"}, "所选审批部门不在任职部门范围内"),
        ({}, "提交审批须选择审批部门"),
    ],
)
async def test_out_of_scope_or_missing_department_does_not_start_approval(
    entity_type, entity_id, action, doc_patches, payload, message
):
    created: list = []
    with ExitStack() as stack:
        _approval_chain_patches(stack, entity_type, created)
        doc = doc_patches(stack)
        with pytest.raises(ValidationError, match=message):
            await execute_uni_audit(
                entity_type=entity_type,
                entity_id=entity_id,
                action=action,
                tenant_id=1,
                user_id=OWNER_ID,
                payload=payload,
            )

    assert created == []
    if entity_type == "other_expense_application":
        assert doc.review_status == "SUBMITTED"

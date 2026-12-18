"""审批人解析失败回滚待审实例；打开配置时只关闭无待办残留。"""

from __future__ import annotations

from types import SimpleNamespace
from uuid import UUID

import pytest
from tortoise.exceptions import IntegrityError

from core.services.approval import audit_config_pending_guard as guard
from core.services.approval.approval_instance_service import ApprovalInstanceService
from core.schemas.approval_instance import ApprovalInstanceCreate
from infra.exceptions.exceptions import ValidationError


class _Tx:
    def __init__(self, events: list) -> None:
        self.events = events

    async def __aenter__(self):
        self.events.append("tx-enter")
        return self

    async def __aexit__(self, exc_type, exc, tb):
        self.events.append(("tx-exit", None if exc_type is None else exc_type.__name__))
        return False


class _FakeInstance:
    def __init__(self, **kwargs) -> None:
        self.__dict__.update(kwargs)
        self.id = 11
        self.uuid = "abc"
        self.current_node = None

    async def save(self) -> None:
        self.saved = True


def _payload() -> ApprovalInstanceCreate:
    return ApprovalInstanceCreate(
        process_uuid=UUID("11111111-2222-3333-4444-555555555555"),
        title="提交审核",
        data={},
    )


def _patch_create(monkeypatch: pytest.MonkeyPatch, events: list, *, save_error: Exception | None = None):
    process = SimpleNamespace(code="demo", published_version=1)

    class _ProcessQuery:
        async def first(self):
            return process

    class _RaisingInstance(_FakeInstance):
        async def save(self) -> None:
            events.append("save")
            if save_error:
                raise save_error

    monkeypatch.setattr(
        "core.services.approval.approval_instance_service.ApprovalProcess.filter",
        lambda **kwargs: _ProcessQuery(),
    )
    monkeypatch.setattr(
        "core.services.approval.approval_instance_service.ApprovalInstance",
        _RaisingInstance,
    )
    monkeypatch.setattr(
        "core.services.approval.approval_instance_service.in_transaction",
        lambda: _Tx(events),
    )
    monkeypatch.setattr(
        "core.services.approval.approval_audit_scope.enrich_instance_data_audit_app",
        lambda data, process_code=None: data,
    )

    async def _history(**kwargs):
        events.append("history")

    async def _bootstrap(tenant_id, instance):
        events.append("bootstrap")
        raise ValidationError("审批节点 n1 无可用审批人，无法提交审核")

    def _notify(**kwargs):
        events.append("notify")

    monkeypatch.setattr(ApprovalInstanceService, "_create_approval_history", staticmethod(_history))
    monkeypatch.setattr(ApprovalInstanceService, "bootstrap_instance_workflow", staticmethod(_bootstrap))
    monkeypatch.setattr(ApprovalInstanceService, "notify_approval_submitted", staticmethod(_notify))


@pytest.mark.asyncio
async def test_approver_resolution_failure_rolls_back_inside_transaction(monkeypatch):
    events: list = []
    _patch_create(monkeypatch, events)
    with pytest.raises(ValidationError, match="无可用审批人"):
        await ApprovalInstanceService.create_approval_instance(1, 7, _payload())
    assert events == ["tx-enter", "save", "bootstrap", ("tx-exit", "ValidationError")]


@pytest.mark.asyncio
async def test_integrity_error_still_becomes_create_failure(monkeypatch):
    events: list = []
    _patch_create(monkeypatch, events, save_error=IntegrityError())
    with pytest.raises(ValidationError, match="创建审批实例失败"):
        await ApprovalInstanceService.create_approval_instance(1, 7, _payload())
    assert ("tx-exit", "IntegrityError") in events
    assert "history" not in events
    assert "notify" not in events


def test_taskless_closed_is_not_approval_pass():
    assert ApprovalInstanceService._normalize_execution_action("taskless_closed") == "taskless_closed"
    assert ApprovalInstanceService._execution_action_label("taskless_closed") == "残留待审关闭"
    assert len("taskless_closed") <= 20


class _Instance:
    def __init__(self, instance_id: int) -> None:
        self.id = instance_id
        self.status = "pending"
        self.current_node = "n1"
        self.current_approver_id = 4
        self.submitter_id = 7
        self.completed_at = None

    async def save(self) -> None:
        self.saved = True


class _InstanceQuery:
    def __init__(self, rows: list[_Instance], seen: dict) -> None:
        self.rows = rows
        self.seen = seen

    def filter(self, **kwargs):
        self.seen["instance_filter"] = kwargs
        return self

    def __await__(self):
        async def _inner():
            return self.rows

        return _inner().__await__()


class _TaskQuery:
    def __init__(self, busy_ids: list[int], seen: dict) -> None:
        self.busy_ids = busy_ids
        self.seen = seen

    def filter(self, **kwargs):
        self.seen["task_filter"] = kwargs
        return self

    def values_list(self, *args, **kwargs):
        return self

    def __await__(self):
        async def _inner():
            return self.busy_ids

        return _inner().__await__()


@pytest.mark.asyncio
async def test_close_only_taskless_pending_and_records_distinct_reason(monkeypatch):
    taskless = _Instance(1)
    busy = _Instance(2)
    seen: dict = {}
    history: list[dict] = []

    monkeypatch.setattr(guard, "ApprovalInstance", SimpleNamespace(filter=lambda **kwargs: None))
    instance_query = _InstanceQuery([taskless, busy], seen)
    task_query = _TaskQuery([2], seen)
    monkeypatch.setattr(guard.ApprovalInstance, "filter", instance_query.filter)
    monkeypatch.setattr(guard.ApprovalTask, "filter", task_query.filter)

    async def _create(**kwargs):
        history.append(kwargs)

    monkeypatch.setattr(guard.ApprovalHistory, "create", _create)

    closed = await guard.close_taskless_pending_instances(8, [0, 15])
    assert closed == 1
    assert taskless.status == "cancelled"
    assert taskless.current_node is None
    assert busy.status == "pending"
    assert busy.current_approver_id == 4
    assert seen["instance_filter"]["tenant_id"] == 8
    assert seen["instance_filter"]["process_id__in"] == [15]
    assert seen["task_filter"]["tenant_id"] == 8
    assert seen["task_filter"]["status"] == "pending"
    assert history[0]["action"] == "taskless_closed"
    assert history[0]["action"] != "approve"
    assert history[0]["comment"] == "无待办的残留待审已关闭"
    assert history[0]["tenant_id"] == 8


@pytest.mark.asyncio
async def test_open_config_count_uses_same_transaction_as_close(monkeypatch):
    order: list[str] = []

    class Tx:
        async def __aenter__(self):
            order.append("tx")
            return self

        async def __aexit__(self, exc_type, exc, tb):
            order.append("tx-end")
            return False

    async def _close(tenant_id, process_ids):
        order.append("close")
        assert tenant_id == 8
        return 1

    async def _count(tenant_id, process_ids):
        order.append("count")
        return {15: 2}

    monkeypatch.setattr(guard, "in_transaction", lambda: Tx())
    monkeypatch.setattr(guard, "close_taskless_pending_instances", _close)
    monkeypatch.setattr(guard, "pending_count_by_process_ids", _count)
    counts = await guard.close_taskless_pending_and_count(8, [15])
    assert counts == {15: 2}
    assert order == ["tx", "close", "count", "tx-end"]

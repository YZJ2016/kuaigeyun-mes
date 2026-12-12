"""站内信事务性 outbox：持久化、幂等键、认领与提交后补投。"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from tortoise.exceptions import IntegrityError

from core.schemas.message_template import SendMessageRequest
from core.services.messaging.message_service import MessageService


def _request(key: str = "approval_instance:1:approved") -> SendMessageRequest:
    return SendMessageRequest(
        type="internal",
        recipient="9",
        subject="审批通过",
        content="您的申请已通过",
        variables={"_completion_dedupe_key": key},
        business_document="approval",
        business_action="approved",
    )


def _config() -> SimpleNamespace:
    return SimpleNamespace(uuid="config-1")


@pytest.mark.asyncio
async def test_internal_message_persists_dedupe_key_before_completion():
    row = SimpleNamespace(uuid="11111111-1111-1111-1111-111111111111")
    create = AsyncMock(return_value=row)
    complete = AsyncMock(return_value=True)

    with patch(
        "core.services.messaging.message_service.MessageConfigService.ensure_default_internal_config",
        new=AsyncMock(return_value=_config()),
    ), patch(
        "core.services.messaging.message_service.MessageLog.create",
        new=create,
    ), patch.object(
        MessageService,
        "complete_internal_message_log",
        new=complete,
    ):
        response = await MessageService.send_message(2, _request())

    assert response.success is True
    assert create.await_args.kwargs["dedupe_key"] == "approval_instance:1:approved"
    assert create.await_args.kwargs["status"] == "pending"
    complete.assert_awaited_once_with(2, "11111111-1111-1111-1111-111111111111")


@pytest.mark.asyncio
async def test_internal_message_inside_transaction_still_writes_outbox_and_defers_completion():
    row = SimpleNamespace(uuid="22222222-2222-2222-2222-222222222222")
    create = AsyncMock(return_value=row)
    complete = AsyncMock(return_value=True)
    deferred = []

    def _schedule(factory):
        deferred.append(factory)
        return True

    with patch(
        "core.utils.db_transaction.schedule_after_commit",
        side_effect=_schedule,
    ), patch(
        "core.services.messaging.message_service.MessageConfigService.ensure_default_internal_config",
        new=AsyncMock(return_value=_config()),
    ), patch(
        "core.services.messaging.message_service.MessageLog.create",
        new=create,
    ), patch.object(
        MessageService,
        "complete_internal_message_log",
        new=complete,
    ):
        response = await MessageService.send_message(2, _request())

        assert response.success is True
        create.assert_awaited_once()
        complete.assert_not_awaited()
        assert len(deferred) == 1

        await deferred[0]()
        complete.assert_awaited_once_with(2, "22222222-2222-2222-2222-222222222222")


@pytest.mark.asyncio
async def test_internal_message_duplicate_dedupe_key_returns_existing_outbox():
    existing = SimpleNamespace(uuid="33333333-3333-3333-3333-333333333333", type="internal", status="success")
    create = AsyncMock(side_effect=IntegrityError("duplicate key"))
    complete = AsyncMock(return_value=True)

    with patch(
        "core.services.messaging.message_service.MessageConfigService.ensure_default_internal_config",
        new=AsyncMock(return_value=_config()),
    ), patch(
        "core.services.messaging.message_service.MessageLog.create",
        new=create,
    ), patch(
        "core.services.messaging.message_service.MessageLog.filter",
        return_value=SimpleNamespace(first=AsyncMock(return_value=existing)),
    ), patch.object(
        MessageService,
        "complete_internal_message_log",
        new=complete,
    ):
        response = await MessageService.send_message(2, _request())

    assert response.success is True
    assert str(response.message_log_uuid) == "33333333-3333-3333-3333-333333333333"
    complete.assert_not_awaited()


@pytest.mark.asyncio
async def test_complete_internal_message_claims_pending_row_once_and_marks_success():
    row = SimpleNamespace(
        id=11,
        tenant_id=2,
        uuid="44444444-4444-4444-4444-444444444444",
        type="internal",
        status="pending",
        retry_count=0,
        recipient="not-a-user-id",
        variables={},
        subject="审批通过",
        content="已通过",
        sent_at=None,
        error_message="old",
        refresh_from_db=AsyncMock(),
        save=AsyncMock(),
    )
    select_q = SimpleNamespace(first=AsyncMock(return_value=row))
    update_q = SimpleNamespace(update=AsyncMock(return_value=1))

    def _filter(**kwargs):
        return select_q if "uuid" in kwargs else update_q

    with patch(
        "core.services.messaging.message_service.MessageLog.filter",
        side_effect=_filter,
    ):
        done = await MessageService.complete_internal_message_log(2, "44444444-4444-4444-4444-444444444444")

    assert done is True
    update_q.update.assert_awaited_once_with(status="sending", retry_count=1)
    row.refresh_from_db.assert_awaited_once()
    assert row.status == "success"
    assert row.error_message is None
    row.save.assert_awaited_once_with(
        update_fields=["status", "sent_at", "error_message", "updated_at"]
    )


@pytest.mark.asyncio
async def test_retry_pending_internal_messages_scans_and_counts_completion_results():
    rows = [
        SimpleNamespace(tenant_id=2, uuid="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"),
        SimpleNamespace(tenant_id=2, uuid="bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"),
    ]
    query = SimpleNamespace(
        order_by=lambda *_args, **_kwargs: query,
        limit=lambda *_args, **_kwargs: query,
        all=AsyncMock(return_value=rows),
    )
    complete = AsyncMock(side_effect=[True, False])

    with patch(
        "core.services.messaging.message_service.MessageLog.filter",
        return_value=query,
    ), patch.object(
        MessageService,
        "complete_internal_message_log",
        new=complete,
    ):
        result = await MessageService.retry_pending_internal_messages()

    assert result == {"scanned": 2, "completed": 1, "skipped": 1}
    assert complete.await_count == 2

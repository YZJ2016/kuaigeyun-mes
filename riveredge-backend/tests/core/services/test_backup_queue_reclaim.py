from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from core.tasks import data_backup_handlers as worker


@pytest.mark.asyncio
async def test_backup_lock_busy_stays_pending(monkeypatch):
    backup = SimpleNamespace(
        uuid="u1",
        name="n",
        tenant_id=1,
        include_files=True,
        status="pending",
        created_at=None,
        updated_at=None,
        error_message="old",
        progress_message=None,
        completed_at=None,
        started_at=None,
        inngest_run_id=None,
        save=AsyncMock(),
    )
    monkeypatch.setattr(worker, "_LOCK_WAIT_MAX", timedelta(0))
    monkeypatch.setattr(worker, "is_backup_advisory_lock_held", AsyncMock(return_value=False))
    monkeypatch.setattr(worker.DataBackup, "get", AsyncMock(return_value=backup))
    update_query = SimpleNamespace(update=AsyncMock(return_value=1))
    filter_mock = Mock(return_value=update_query)
    monkeypatch.setattr(worker.DataBackup, "filter", filter_mock)
    monkeypatch.setattr(worker, "_try_acquire_backup_lock", AsyncMock(return_value=None))
    ctx = SimpleNamespace(
        event=SimpleNamespace(data={"backup_uuid": "u1", "tenant_id": 1}),
        run_id="r1",
    )
    await worker.handle_database_backup_requested(ctx, SimpleNamespace())
    assert backup.status == "pending"
    assert backup.progress_message == "排队中：等待其它备份完成"
    assert backup.save.await_count == 0
    filter_mock.assert_called_once_with(uuid="u1", status="pending")
    assert update_query.update.await_args.kwargs["progress_message"] == "排队中：等待其它备份完成"
    assert "updated_at" in update_query.update.await_args.kwargs


@pytest.mark.asyncio
async def test_queue_lookup_failure_skips_redispatch(monkeypatch):
    import asyncpg

    from core.services.system.data_backup_service import DataBackupService

    monkeypatch.setattr(asyncpg, "connect", AsyncMock(side_effect=RuntimeError("down")))
    assert await DataBackupService._queue_has_backup_message("u1") is True


@pytest.mark.asyncio
async def test_queue_lookup_uses_environment_table(monkeypatch):
    import asyncpg

    from core.services.system.data_backup_service import DataBackupService
    from core.tasks import taskiq_app

    conn = SimpleNamespace(
        fetchval=AsyncMock(return_value=0),
        close=AsyncMock(),
    )
    monkeypatch.setattr(asyncpg, "connect", AsyncMock(return_value=conn))
    monkeypatch.setattr(taskiq_app, "TASKIQ_MESSAGES_TABLE", "isolated_taskiq_messages")

    assert await DataBackupService._queue_has_backup_message("u1") is False
    sql = conn.fetchval.await_args.args[0]
    assert "FROM isolated_taskiq_messages" in sql
    conn.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_late_backup_message_does_not_enter_running_after_terminal(monkeypatch):
    backup = SimpleNamespace(
        uuid="u1",
        name="n",
        tenant_id=1,
        include_files=True,
        status="pending",
        created_at=None,
        updated_at=None,
        error_message=None,
        progress_message=None,
        completed_at=None,
        started_at=None,
        inngest_run_id=None,
        save=AsyncMock(),
    )
    monkeypatch.setattr(worker.DataBackup, "get", AsyncMock(return_value=backup))
    update_query = SimpleNamespace(update=AsyncMock(return_value=0))
    filter_mock = Mock(return_value=update_query)
    monkeypatch.setattr(worker.DataBackup, "filter", filter_mock)
    lock_conn = object()
    monkeypatch.setattr(worker, "_try_acquire_backup_lock", AsyncMock(return_value=lock_conn))
    release_lock = AsyncMock()
    monkeypatch.setattr(worker, "_release_backup_lock", release_lock)
    dump_mock = AsyncMock()
    monkeypatch.setattr(worker, "run_backup_dump_and_zip", dump_mock)
    ctx = SimpleNamespace(
        event=SimpleNamespace(data={"backup_uuid": "u1", "tenant_id": 1}),
        run_id="late-run",
    )

    await worker.handle_database_backup_requested(ctx, SimpleNamespace())

    filter_mock.assert_called_once_with(
        uuid="u1",
        status__in=("pending", "running"),
    )
    update_query.update.assert_awaited_once()
    release_lock.assert_awaited_once_with(lock_conn)
    dump_mock.assert_not_called()


class _RowsQuery:
    def __init__(self, rows):
        self.rows = rows

    def filter(self, *args, **kwargs):
        return self

    async def all(self):
        return self.rows

    def order_by(self, *args):
        return self

    def limit(self, _count):
        return self

    def __await__(self):
        async def _rows():
            return self.rows

        return _rows().__await__()


def _install_reclaim_query_mocks(monkeypatch, service_module, pending_rows):
    running_query = _RowsQuery([])
    pending_query = _RowsQuery(pending_rows)

    def fake_filter(*args, **kwargs):
        if kwargs.get("status") == "running":
            return running_query
        if kwargs.get("status") == "pending":
            return pending_query
        raise AssertionError(f"unexpected DataBackup.filter: {kwargs}")

    monkeypatch.setattr(service_module.DataBackup, "filter", Mock(side_effect=fake_filter))
    return running_query, pending_query


@pytest.mark.asyncio
async def test_worker_reclaim_takes_over_even_when_queue_message_exists(monkeypatch):
    from core.services.system import data_backup_jobs as jobs
    from core.services.system import data_backup_service as service_module

    backup = SimpleNamespace(uuid="u1")
    _install_reclaim_query_mocks(monkeypatch, service_module, [backup])
    monkeypatch.setattr(service_module, "get_current_tenant_id", lambda: 1)
    monkeypatch.setattr(jobs, "is_backup_advisory_lock_held", AsyncMock(return_value=False))
    take_over = AsyncMock(return_value="taken_over")
    queue_lookup = AsyncMock(return_value=True)
    redispatch = AsyncMock(return_value=True)
    monkeypatch.setattr(service_module.DataBackupService, "_take_over_stalled_backup", take_over)
    monkeypatch.setattr(service_module.DataBackupService, "_queue_has_backup_message", queue_lookup)
    monkeypatch.setattr(service_module.DataBackupService, "_dispatch_backup_record", redispatch)

    result = await service_module.DataBackupService.reclaim_stalled_backups(
        tenant_id=1,
        execute_timed_out=True,
    )

    assert result["taken_over"] == 1
    assert result["redispatched"] == 0
    take_over.assert_awaited_once()
    queue_lookup.assert_not_called()
    redispatch.assert_not_called()


@pytest.mark.asyncio
async def test_request_reclaim_keeps_redispatch_semantics(monkeypatch):
    from core.services.system import data_backup_jobs as jobs
    from core.services.system import data_backup_service as service_module

    backup = SimpleNamespace(uuid="u1")
    _install_reclaim_query_mocks(monkeypatch, service_module, [backup])
    monkeypatch.setattr(service_module, "get_current_tenant_id", lambda: 1)
    monkeypatch.setattr(jobs, "is_backup_advisory_lock_held", AsyncMock(return_value=False))
    take_over = AsyncMock(return_value="taken_over")
    queue_lookup = AsyncMock(return_value=True)
    redispatch = AsyncMock(return_value=True)
    monkeypatch.setattr(service_module.DataBackupService, "_take_over_stalled_backup", take_over)
    monkeypatch.setattr(service_module.DataBackupService, "_queue_has_backup_message", queue_lookup)
    monkeypatch.setattr(service_module.DataBackupService, "_dispatch_backup_record", redispatch)

    result = await service_module.DataBackupService.reclaim_stalled_backups(
        tenant_id=1,
        execute_timed_out=False,
    )

    assert result["taken_over"] == 0
    assert result["already_queued"] == 1
    assert result["redispatched"] == 0
    take_over.assert_not_called()
    queue_lookup.assert_awaited_once_with("u1")
    redispatch.assert_not_called()


@pytest.mark.asyncio
async def test_global_reclaim_enters_unscoped_scope_once(monkeypatch):
    import infra.domain.tenant_context as tenant_context
    from core.services.system import data_backup_jobs as jobs
    from core.services.system import data_backup_service as service_module

    _install_reclaim_query_mocks(monkeypatch, service_module, [])
    monkeypatch.setattr(service_module, "get_current_tenant_id", lambda: None)
    monkeypatch.setattr(tenant_context, "_emit_scope_audit", lambda *args: True)
    monkeypatch.setattr(jobs, "is_backup_advisory_lock_held", AsyncMock(return_value=None))

    result = await service_module.DataBackupService.reclaim_stalled_backups(tenant_id=None)

    assert result["failed_running"] == 0
    assert result["taken_over"] == 0


def _stale_backup(updated_at):
    return SimpleNamespace(
        uuid="u-timeout",
        tenant_id=1,
        backup_type="full",
        backup_scope="tenant",
        include_files=True,
        backup_tables=None,
        status="pending",
        updated_at=updated_at,
    )


def _install_takeover_mocks(monkeypatch, service_module, backup, *, patch_queue=True):
    async def fake_get_or_none(**kwargs):
        if (
            backup.status == kwargs["status"]
            and backup.updated_at < kwargs["updated_at__lt"]
        ):
            return backup
        return None

    monkeypatch.setattr(
        service_module.DataBackup,
        "get_or_none",
        AsyncMock(side_effect=fake_get_or_none),
    )
    if patch_queue:
        monkeypatch.setattr(
            service_module.DataBackupService,
            "_backup_message_queue_state",
            AsyncMock(return_value=True),
        )
    execute = AsyncMock()
    monkeypatch.setattr(service_module, "execute_event_handlers", execute)
    return execute


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "age_seconds,expected",
    [(119, "state_changed"), (120, "state_changed"), (121, "taken_over")],
)
async def test_takeover_waits_until_pending_age_exceeds_two_minutes(monkeypatch, age_seconds, expected):
    from core.services.system import data_backup_jobs as jobs
    from core.services.system import data_backup_service as service_module

    now = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    stale_before = now - timedelta(minutes=2)
    backup = _stale_backup(now - timedelta(seconds=age_seconds))
    execute = _install_takeover_mocks(monkeypatch, service_module, backup)
    monkeypatch.setattr(jobs, "is_backup_advisory_lock_held", AsyncMock(return_value=False))

    outcome = await service_module.DataBackupService._take_over_stalled_backup(
        backup,
        pending_stale_before=stale_before,
    )

    assert outcome == expected
    if expected == "taken_over":
        execute.assert_awaited_once()
        assert execute.await_args.kwargs["event_name"] == "database/backup.requested"
        assert execute.await_args.kwargs["data"]["backup_uuid"] == "u-timeout"
    else:
        execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_takeover_skips_when_backup_lock_is_held(monkeypatch):
    from core.services.system import data_backup_jobs as jobs
    from core.services.system import data_backup_service as service_module

    now = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    backup = _stale_backup(now - timedelta(seconds=121))
    execute = _install_takeover_mocks(monkeypatch, service_module, backup)
    monkeypatch.setattr(jobs, "is_backup_advisory_lock_held", AsyncMock(return_value=True))

    outcome = await service_module.DataBackupService._take_over_stalled_backup(
        backup,
        pending_stale_before=now - timedelta(minutes=2),
    )

    assert outcome == "lock_held"
    execute.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("queue_state", [False, None])
async def test_takeover_skips_without_confirmed_current_env_queue_message(monkeypatch, queue_state):
    from core.services.system import data_backup_jobs as jobs
    from core.services.system import data_backup_service as service_module

    now = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    backup = _stale_backup(now - timedelta(seconds=121))
    execute = _install_takeover_mocks(monkeypatch, service_module, backup)
    queue_lookup = AsyncMock(return_value=queue_state)
    monkeypatch.setattr(
        service_module.DataBackupService,
        "_backup_message_queue_state",
        queue_lookup,
    )
    lock_lookup = AsyncMock(return_value=False)
    monkeypatch.setattr(jobs, "is_backup_advisory_lock_held", lock_lookup)

    outcome = await service_module.DataBackupService._take_over_stalled_backup(
        backup,
        pending_stale_before=now - timedelta(minutes=2),
    )

    assert outcome == "queue_message_missing"
    queue_lookup.assert_awaited_once_with("u-timeout")
    lock_lookup.assert_not_awaited()
    execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_takeover_ownership_follows_current_environment_table_on_shared_db(monkeypatch):
    import asyncpg

    from core.services.system import data_backup_jobs as jobs
    from core.services.system import data_backup_service as service_module
    from core.tasks import taskiq_app

    now = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    backup = _stale_backup(now - timedelta(seconds=121))
    execute = _install_takeover_mocks(monkeypatch, service_module, backup, patch_queue=False)
    queue_counts = {
        "riveredge_taskiq_messages": 1,
        "riveredge_taskiq_messages_development": 0,
    }

    async def fake_fetchval(sql, *_args):
        for table, count in queue_counts.items():
            if f"FROM {table}\n" in sql:
                return count
        raise AssertionError(f"unexpected queue SQL: {sql}")

    conn = SimpleNamespace(
        fetchval=AsyncMock(side_effect=fake_fetchval),
        close=AsyncMock(),
    )
    monkeypatch.setattr(asyncpg, "connect", AsyncMock(return_value=conn))
    monkeypatch.setattr(jobs, "is_backup_advisory_lock_held", AsyncMock(return_value=False))
    stale_before = now - timedelta(minutes=2)

    monkeypatch.setattr(taskiq_app, "TASKIQ_MESSAGES_TABLE", "riveredge_taskiq_messages_development")
    dev_outcome = await service_module.DataBackupService._take_over_stalled_backup(
        backup,
        pending_stale_before=stale_before,
    )

    assert dev_outcome == "queue_message_missing"
    execute.assert_not_awaited()

    monkeypatch.setattr(taskiq_app, "TASKIQ_MESSAGES_TABLE", "riveredge_taskiq_messages")
    production_outcome = await service_module.DataBackupService._take_over_stalled_backup(
        backup,
        pending_stale_before=stale_before,
    )

    assert production_outcome == "taken_over"
    execute.assert_awaited_once()

    queue_counts["riveredge_taskiq_messages"] = 0
    queue_counts["riveredge_taskiq_messages_development"] = 1
    production_outcome_for_dev_message = await service_module.DataBackupService._take_over_stalled_backup(
        backup,
        pending_stale_before=stale_before,
    )
    assert production_outcome_for_dev_message == "queue_message_missing"
    assert execute.await_count == 1

    monkeypatch.setattr(taskiq_app, "TASKIQ_MESSAGES_TABLE", "riveredge_taskiq_messages_development")
    dev_outcome_for_dev_message = await service_module.DataBackupService._take_over_stalled_backup(
        backup,
        pending_stale_before=stale_before,
    )
    assert dev_outcome_for_dev_message == "taken_over"
    assert execute.await_count == 2
    assert conn.close.await_count == 4


@pytest.mark.asyncio
async def test_repeated_reclaim_takes_over_pending_backup_only_once(monkeypatch):
    from core.services.system import data_backup_jobs as jobs
    from core.services.system import data_backup_service as service_module

    now = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)
    backup = _stale_backup(now - timedelta(seconds=121))
    execute = _install_takeover_mocks(monkeypatch, service_module, backup)

    async def complete_backup(**kwargs):
        backup.status = "success"

    execute.side_effect = complete_backup
    monkeypatch.setattr(jobs, "is_backup_advisory_lock_held", AsyncMock(return_value=False))
    stale_before = now - timedelta(minutes=2)

    first = await service_module.DataBackupService._take_over_stalled_backup(
        backup,
        pending_stale_before=stale_before,
    )
    second = await service_module.DataBackupService._take_over_stalled_backup(
        backup,
        pending_stale_before=stale_before,
    )

    assert first == "taken_over"
    assert second == "state_changed"
    assert execute.await_count == 1

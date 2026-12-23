"""Taskiq 生产 / 非生产队列边界。"""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from core.tasks import taskiq_app


def test_production_queue_names_keep_existing_tables_and_channel():
    assert taskiq_app.resolve_taskiq_queue_names("production", "false") == (
        "riveredge_taskiq_messages",
        "riveredge_taskiq",
        "riveredge_taskiq_schedules",
    )
    assert taskiq_app.resolve_taskiq_queue_names("development", "true") == (
        "riveredge_taskiq_messages",
        "riveredge_taskiq",
        "riveredge_taskiq_schedules",
    )


def test_environment_resolver_uses_environment_and_legacy_positive_flag(monkeypatch):
    monkeypatch.setattr(taskiq_app.infra_settings, "ENVIRONMENT", "development")
    monkeypatch.setenv("TASKIQ_IS_PRODUCTION", "true")
    assert taskiq_app.taskiq_is_production_environment() is True

    monkeypatch.setattr(taskiq_app.infra_settings, "ENVIRONMENT", "production")
    monkeypatch.setenv("TASKIQ_IS_PRODUCTION", "false")
    assert taskiq_app.taskiq_is_production_environment() is True

    monkeypatch.setattr(taskiq_app.infra_settings, "ENVIRONMENT", "development")
    assert taskiq_app.taskiq_is_production_environment() is False


def test_nonproduction_queue_names_are_isolated_and_sanitized():
    assert taskiq_app.resolve_taskiq_queue_names("development", "false") == (
        "riveredge_taskiq_messages_development",
        "riveredge_taskiq_development",
        "riveredge_taskiq_schedules_development",
    )
    assert taskiq_app.resolve_taskiq_queue_names("Local-Test", "false") == (
        "riveredge_taskiq_messages_local_test",
        "riveredge_taskiq_local_test",
        "riveredge_taskiq_schedules_local_test",
    )


def test_broker_and_schedule_source_use_same_resolved_boundary():
    assert taskiq_app.broker.table_name == taskiq_app.TASKIQ_MESSAGES_TABLE
    assert taskiq_app.broker.channel_name == taskiq_app.TASKIQ_CHANNEL
    assert taskiq_app.schedule_source._table_name == taskiq_app.TASKIQ_SCHEDULES_TABLE


def _fake_pg_connection(fetch_rows=None, fetchval_values=None):
    return SimpleNamespace(
        fetchval=AsyncMock(side_effect=fetchval_values or [0, 0]),
        fetch=AsyncMock(return_value=fetch_rows or []),
        execute=AsyncMock(),
        close=AsyncMock(),
    )


@pytest.mark.asyncio
async def test_startup_recovery_uses_environment_table_and_channel(monkeypatch):
    import asyncpg

    conn = _fake_pg_connection(fetch_rows=[{"id": 7}], fetchval_values=[0, 1])
    monkeypatch.setattr(asyncpg, "connect", AsyncMock(return_value=conn))
    monkeypatch.setattr(taskiq_app, "TASKIQ_MESSAGES_TABLE", "iso_taskiq_messages")
    monkeypatch.setattr(taskiq_app, "TASKIQ_CHANNEL", "iso_taskiq")

    await taskiq_app._recover_stale_taskiq_messages()

    update_sql = conn.fetchval.await_args_list[0].args[0]
    purge_sql = conn.fetchval.await_args_list[1].args[0]
    pending_sql = conn.fetch.await_args.args[0]
    assert "UPDATE iso_taskiq_messages" in update_sql
    assert "DELETE FROM iso_taskiq_messages" in purge_sql
    assert "INTERVAL '30 minutes'" in purge_sql
    assert "task_name LIKE '%_tick'" in purge_sql
    assert "backup.requested" not in purge_sql
    assert "FROM iso_taskiq_messages" in pending_sql
    conn.execute.assert_awaited_once_with("NOTIFY iso_taskiq, '7'")
    conn.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_backup_notify_uses_environment_table_and_channel(monkeypatch):
    conn = _fake_pg_connection(fetch_rows=[{"id": 9}])
    monkeypatch.setattr(taskiq_app, "TASKIQ_MESSAGES_TABLE", "iso_taskiq_messages")
    monkeypatch.setattr(taskiq_app, "TASKIQ_CHANNEL", "iso_taskiq")

    notified = await taskiq_app._notify_pending_backup_messages(conn=conn)

    assert notified == 1
    sql = conn.fetch.await_args.args[0]
    assert "FROM iso_taskiq_messages" in sql
    conn.execute.assert_awaited_once_with("NOTIFY iso_taskiq, '9'")
    conn.close.assert_not_called()


@pytest.mark.asyncio
async def test_reclaim_tick_runs_timeout_takeover_in_worker(monkeypatch):
    from core.services.system.data_backup_service import DataBackupService

    reclaim = AsyncMock(return_value={"taken_over": 1})
    notify = AsyncMock(return_value=0)
    monkeypatch.setattr(DataBackupService, "reclaim_stalled_backups", reclaim)
    monkeypatch.setattr(taskiq_app, "_notify_pending_backup_messages", notify)

    result = await taskiq_app.data_backup_reclaim_tick.original_func()

    assert result == {"taken_over": 1}
    reclaim.assert_awaited_once_with(execute_timed_out=True)
    notify.assert_awaited_once()

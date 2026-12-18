"""Taskiq worker 停滞退出：心跳与领任务是两个条件。"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from core.tasks.worker_liveness import (
    CLAIM_EXIT_LOG,
    CLAIM_STALL_SECONDS,
    LOOP_EXIT_LOG,
    LOOP_STALL_SECONDS,
    WorkerLiveness,
    exit_for_stall,
    patch_queue_get,
    watch_once,
)


class _Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def _state() -> tuple[_Clock, WorkerLiveness]:
    clock = _Clock()
    return clock, WorkerLiveness(now=clock)


def test_fresh_loop_and_idle_listen_do_not_exit():
    clock, state = _state()
    state.enter_notify_wait()
    clock.t = LOOP_STALL_SECONDS
    state.beat()
    assert state.stall_reason() is None


def test_loop_stall_exits_even_while_waiting_for_notify():
    clock, state = _state()
    state.enter_notify_wait()
    state.beat()
    clock.t = LOOP_STALL_SECONDS + 1
    assert state.stall_reason() == "loop"


def test_short_claim_does_not_exit():
    clock, state = _state()
    state.leave_notify_wait()
    clock.t = CLAIM_STALL_SECONDS
    state.beat()
    assert state.stall_reason() is None


def test_hung_claim_exits_without_treating_it_as_loop_loss():
    clock, state = _state()
    state.leave_notify_wait()
    clock.t = CLAIM_STALL_SECONDS + 1
    state.beat()
    assert state.stall_reason() == "claim"


def test_long_wait_on_open_connection_is_not_claim_stall():
    clock, state = _state()
    state.enter_notify_wait()
    clock.t = CLAIM_STALL_SECONDS + 60
    state.beat()
    state.listen_conn_closed = False
    assert state.stall_reason() is None


def test_listen_never_started_is_claim_stall():
    clock, state = _state()
    clock.t = CLAIM_STALL_SECONDS + 1
    state.beat()
    assert state.listen_entered is False
    assert state.stall_reason() == "claim"


def test_closed_listen_connection_is_claim_stall():
    clock, state = _state()
    state.enter_notify_wait()
    state.listen_conn_closed = True
    clock.t = CLAIM_STALL_SECONDS + 1
    state.beat()
    assert state.stall_reason() == "claim"


def test_back_to_notify_wait_clears_claim_timer():
    """任务执行期间预取回到等待通知，不把长任务算成领任务失活。"""
    clock, state = _state()
    state.leave_notify_wait()
    state.enter_notify_wait()
    clock.t = CLAIM_STALL_SECONDS + 60
    state.beat()
    assert state.stall_reason() is None


@pytest.mark.asyncio
async def test_queue_get_marks_notify_then_claim():
    clock, state = _state()
    queue: asyncio.Queue[int] = asyncio.Queue()
    patch_queue_get(queue, state)
    waiter = asyncio.create_task(queue.get())
    await asyncio.sleep(0)
    assert state.awaiting_notify is True
    assert state.stall_reason() is None
    queue.put_nowait(7)
    assert await waiter == 7
    assert state.awaiting_notify is False
    assert state.claim_started_at == 0


def test_exit_log_names_the_stall_and_has_no_credentials(monkeypatch: pytest.MonkeyPatch):
    messages: list[str] = []

    def _log(message: str) -> None:
        messages.append(message)

    def _exit(code: int) -> None:
        raise SystemExit(code)

    monkeypatch.setattr("core.tasks.worker_liveness.logger.error", _log)
    monkeypatch.setattr("core.tasks.worker_liveness.os._exit", _exit)
    with pytest.raises(SystemExit):
        exit_for_stall("loop")
    with pytest.raises(SystemExit):
        exit_for_stall("claim")
    assert messages == [LOOP_EXIT_LOG, CLAIM_EXIT_LOG]
    for message in messages:
        lowered = message.lower()
        assert "postgresql://" not in lowered
        assert "password" not in lowered
        assert "secret" not in lowered


def test_watch_once_invokes_exit():
    clock, state = _state()
    state.beat()
    clock.t = LOOP_STALL_SECONDS + 1
    seen: list[str] = []
    assert watch_once(state, exit_fn=lambda reason: seen.append(reason)) == "loop"
    assert seen == ["loop"]


def test_worker_unit_still_restarts():
    root = Path(__file__).resolve().parents[4]
    text = (root / "fast-deploy/templates/riveredge-taskiq-worker.service.template").read_text(
        encoding="utf-8"
    )
    assert "Restart=always" in text

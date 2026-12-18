"""Taskiq worker 领任务失活与事件循环心跳。

心跳只在事件循环仍能调度时刷新。正在执行的异步任务不会被当成心跳丢失。
领任务失活是另一条件：领取查询卡住，或监听连接已断开后仍停在等待通知。
检测失败时进程退出，由现有服务单元 Restart=always 拉起。开发态前台进程没有该单元，退出后不会自行再起。
"""

from __future__ import annotations

import asyncio
import os
import threading
import time
from typing import Any, Callable

from loguru import logger

LOOP_STALL_SECONDS = 180
CLAIM_STALL_SECONDS = 180
WATCH_INTERVAL_SECONDS = 5

LOOP_EXIT_LOG = "Taskiq worker 事件循环超过 3 分钟没有心跳，进程退出"
CLAIM_EXIT_LOG = "Taskiq worker 领任务失活，进程退出"


class WorkerLiveness:
    def __init__(self, now: Callable[[], float] | None = None) -> None:
        self._now = now or time.monotonic
        self.created_at = self._now()
        self.loop_beat_at = self.created_at
        self.listen_entered = False
        self.awaiting_notify = False
        self.notify_wait_started_at: float | None = None
        self.claim_started_at: float | None = None
        self.listen_conn_closed = False

    def beat(self) -> None:
        self.loop_beat_at = self._now()

    def enter_notify_wait(self) -> None:
        self.listen_entered = True
        self.awaiting_notify = True
        self.claim_started_at = None
        self.notify_wait_started_at = self._now()

    def leave_notify_wait(self) -> None:
        self.awaiting_notify = False
        self.notify_wait_started_at = None
        self.claim_started_at = self._now()

    def stall_reason(self) -> str | None:
        now = self._now()
        if now - self.loop_beat_at > LOOP_STALL_SECONDS:
            return "loop"
        if not self.listen_entered and now - self.created_at > CLAIM_STALL_SECONDS:
            return "claim"
        if (
            self.awaiting_notify
            and self.listen_conn_closed
            and self.notify_wait_started_at is not None
            and now - self.notify_wait_started_at > CLAIM_STALL_SECONDS
        ):
            return "claim"
        if (
            not self.awaiting_notify
            and self.claim_started_at is not None
            and now - self.claim_started_at > CLAIM_STALL_SECONDS
        ):
            return "claim"
        return None


def exit_for_stall(reason: str) -> None:
    logger.error(LOOP_EXIT_LOG if reason == "loop" else CLAIM_EXIT_LOG)
    os._exit(1)


def watch_once(state: WorkerLiveness, exit_fn: Callable[[str], None] = exit_for_stall) -> str | None:
    reason = state.stall_reason()
    if reason:
        exit_fn(reason)
    return reason


def patch_queue_get(queue: Any, state: WorkerLiveness) -> None:
    original_get = queue.get

    async def get(*args: Any, **kwargs: Any) -> Any:
        state.enter_notify_wait()
        try:
            return await original_get(*args, **kwargs)
        finally:
            state.leave_notify_wait()

    queue.get = get


async def _heartbeat(state: WorkerLiveness) -> None:
    while True:
        state.beat()
        await asyncio.sleep(WATCH_INTERVAL_SECONDS)


async def _watch_connection(broker: Any, state: WorkerLiveness) -> None:
    while True:
        conn = getattr(broker, "_read_conn", None)
        if conn is not None:
            state.listen_conn_closed = bool(conn.is_closed())
        await asyncio.sleep(WATCH_INTERVAL_SECONDS)


def _watch_loop(state: WorkerLiveness, stop: threading.Event) -> None:
    while not stop.is_set():
        if watch_once(state):
            return
        stop.wait(WATCH_INTERVAL_SECONDS)


def install_worker_liveness(broker: Any) -> WorkerLiveness:
    """在 listen 开始前包住领取循环。队列在 broker.startup 后半段才创建，所以补丁放进 listen 入口。"""
    if getattr(broker, "_riveredge_worker_liveness", None) is not None:
        return broker._riveredge_worker_liveness
    state = WorkerLiveness()
    broker._riveredge_worker_liveness = state
    original_listen = broker.listen

    async def listen():
        queue = getattr(broker, "_queue", None)
        if queue is None:
            exit_for_stall("claim")
            return
        if not getattr(queue, "_riveredge_liveness_patched", False):
            patch_queue_get(queue, state)
            queue._riveredge_liveness_patched = True
        async for message in original_listen():
            state.claim_started_at = None
            yield message

    broker.listen = listen
    loop = asyncio.get_running_loop()
    loop.create_task(_heartbeat(state))
    loop.create_task(_watch_connection(broker, state))
    stop = threading.Event()
    broker._riveredge_worker_liveness_stop = stop
    threading.Thread(
        target=_watch_loop,
        args=(state, stop),
        name="taskiq-worker-liveness",
        daemon=True,
    ).start()
    return state

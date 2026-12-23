"""
API 请求硬截止（纯 ASGI）。

单 worker 下若 await 无上界，网关先 504 而后端仍占满事件循环。
对本进程内 /api 请求施加墙钟超时，超时返回 504 JSON 并取消下游任务。

普通 /api 墙钟：取站点设置 network.timeout 与 RIVEREDGE_API_REQUEST_TIMEOUT_SECONDS
（默认 30）的较大值。默认 10 秒不得把 30 秒内能返回的页面提前掐断。
长请求仍用环境变量，须低于网关 read/response_header（当前 Caddy 多为 300s）：
- RIVEREDGE_API_LONG_REQUEST_TIMEOUT_SECONDS（默认 280，sync-from-source / 上传）
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from typing import Any, Callable, Iterable

from loguru import logger


def _float_env(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = float(raw)
    except (TypeError, ValueError):
        logger.warning("环境变量 {}={!r} 非法浮点，回退默认 {}", name, raw, default)
        return default
    if value <= 0:
        logger.warning("环境变量 {}={!r} 须为正数，回退默认 {}", name, raw, default)
        return default
    return value


_EXCLUDED_PREFIXES: tuple[str, ...] = (
    "/health",
    "/metrics",
    "/openapi.json",
    "/docs",
    "/redoc",
)

# 主数据 / 业务「从源同步」整批拉取，前端客户端超时约 600s；进程内须放宽，
# 否则计量单位等前置同步会被站点请求超时掐成 504（物料同步弹「处理超过时限」）。
# storage-migrate：NAS WebDAV 单批上传+探针慢，网关/前端已放宽到约 180–300s，
# 若不进长请求仍会被站点请求超时掐断。
# 应用扫描与菜单全量同步：500+ 菜单写入与权限同步，前端超时 90–360s，不能按 30s 掐断。
_LONG_REQUEST_PATH_SUFFIXES: tuple[str, ...] = (
    "/sync-from-source",
    "/storage-migrate",
    "/files/upload",
    "/files/upload/multiple",
    "/client-releases/upload-package",
    "/client-releases/inspect-package",
    "/applications/scan",
    "/applications/sync-all-manifests-and-menus",
    "/menus/sync-all",
)


def _tenant_id_from_scope(scope: dict[str, Any]) -> int | None:
    """普通超时按 X-Tenant-ID 读该组织的站点设置。无头或非法时用缺省 10 秒。"""
    for key, value in scope.get("headers") or ():
        if key.lower() != b"x-tenant-id":
            continue
        text = value.decode("ascii", errors="ignore").strip()
        if not text:
            return None
        try:
            tenant_id = int(text)
        except ValueError:
            return None
        if tenant_id <= 0:
            return None
        return tenant_id
    return None


def _path_excluded(path: str) -> bool:
    for prefix in _EXCLUDED_PREFIXES:
        if path == prefix or path.startswith(prefix + "/"):
            return True
    return False


def _is_connector_test_path(path: str) -> bool:
    """应用/数据连接器测试：NAS WebDAV 读写探针可达 180s，须高于站点请求超时。"""
    if path.endswith("/application-connections/test-config"):
        return True
    if path.endswith("/application-connections/nas-webdav/trial-upload"):
        return True
    if path.endswith("/application-connections/nas-webdav/trial-upload-auto"):
        return True
    if path.endswith("/integration-configs/test-config"):
        return True
    if "/application-connections/" in path and path.endswith("/test"):
        return True
    if "/integration-configs/" in path and path.endswith("/test"):
        return True
    return False


def _is_application_menu_sync_path(path: str) -> bool:
    """单应用清单与菜单同步：前端超时 360s，须走长请求超时。"""
    return "/applications/sync-manifest/" in path


# 文件下载动态路径：/api/v1/core/files/{uuid}/download。
# 大文件流式下载墙钟含整个响应体，慢速网络会超 30s 被掐断；
# 精确限定 core/files 单段 uuid，禁止放宽其他模块的 download/export 路径。
_FILE_DOWNLOAD_PATH_RE = re.compile(
    r"^/api/v\d+/core/files/[^/]+/download$"
)


def _is_file_download_path(path: str) -> bool:
    return bool(_FILE_DOWNLOAD_PATH_RE.match(path))


def _is_long_request_path(path: str) -> bool:
    for suffix in _LONG_REQUEST_PATH_SUFFIXES:
        if path == suffix or path.endswith(suffix):
            return True
    if _is_connector_test_path(path):
        return True
    if _is_application_menu_sync_path(path):
        return True
    if _is_file_download_path(path):
        return True
    return False


class RequestTimeoutMiddleware:
    """纯 ASGI：对 /api/ 施加 asyncio.wait_for 墙钟超时。"""

    def __init__(
        self,
        app: Callable[..., Any],
        timeout_seconds: float | None = None,
        long_timeout_seconds: float | None = None,
    ) -> None:
        self.app = app
        # 显式传入时固定普通超时（测试）。默认取环境变量，作为站点设置不得低于的下限。
        self.timeout_seconds = (
            float(timeout_seconds)
            if timeout_seconds is not None
            else _float_env("RIVEREDGE_API_REQUEST_TIMEOUT_SECONDS", 30.0)
        )
        self.long_timeout_seconds = (
            float(long_timeout_seconds)
            if long_timeout_seconds is not None
            else _float_env("RIVEREDGE_API_LONG_REQUEST_TIMEOUT_SECONDS", 280.0)
        )

    def _timeout_for_path(self, path: str) -> float:
        if _is_long_request_path(path):
            return self.long_timeout_seconds
        return self.timeout_seconds

    async def _resolve_timeout_seconds(self, scope: dict[str, Any], path: str) -> float:
        if _is_long_request_path(path):
            return self._timeout_for_path(path)
        from core.utils.request_timeout_setting import (
            effective_normal_timeout_seconds,
            resolve_normal_request_timeout_seconds,
        )

        configured = await resolve_normal_request_timeout_seconds(
            _tenant_id_from_scope(scope),
            ceiling_seconds=self.long_timeout_seconds,
        )
        return effective_normal_timeout_seconds(configured, self.timeout_seconds)

    async def __call__(self, scope: dict[str, Any], receive: Callable, send: Callable) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path") or ""
        if not path.startswith("/api/") or _path_excluded(path):
            await self.app(scope, receive, send)
            return

        timeout_seconds = await self._resolve_timeout_seconds(scope, path)
        response_started = False

        async def send_wrapper(message: dict[str, Any]) -> None:
            nonlocal response_started
            if message.get("type") == "http.response.start":
                response_started = True
            await send(message)

        try:
            await asyncio.wait_for(
                self.app(scope, receive, send_wrapper),
                timeout=timeout_seconds,
            )
        except asyncio.TimeoutError:
            method = scope.get("method", "?")
            logger.error(
                "API 请求超时已取消: {} {} timeout={}s",
                method,
                path,
                timeout_seconds,
            )
            if response_started:
                # 已向客户端写过响应头，无法再发 504；任务已取消，连接由 ASGI 收尾
                return
            body = json.dumps(
                {
                    "detail": f"请求处理超时（{timeout_seconds:g}s），请稍后重试",
                    "code": "REQUEST_TIMEOUT",
                },
                ensure_ascii=False,
            ).encode("utf-8")
            headers: Iterable[tuple[bytes, bytes]] = (
                (b"content-type", b"application/json; charset=utf-8"),
                (b"content-length", str(len(body)).encode("ascii")),
            )
            await send(
                {
                    "type": "http.response.start",
                    "status": 504,
                    "headers": list(headers),
                }
            )
            await send({"type": "http.response.body", "body": body})

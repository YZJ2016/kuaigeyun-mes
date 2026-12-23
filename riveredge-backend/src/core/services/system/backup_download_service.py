"""
备份下载鉴权服务

与文件预览一致：先通过带 Authorization 的 API 换取短效 download_token，
再由浏览器 / 下载管理器直接流式拉取 zip，避免 JWT 出现在 URL 或 JS blob 缓冲。
"""

from datetime import timedelta
import json
import os
import re
import time
from typing import Any, Dict, Optional
from uuid import uuid4

from jose import JWTError, jwt
from loguru import logger

from core.services.system.backup_storage import (
    _is_under_dir,
    resolve_backup_file_path,
    resolve_data_backup_dir,
)
from infra.config.infra_config import infra_settings as settings
from core.utils.timezone_utils import now_utc


_TRANSFER_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_TRANSFER_STATUS_DIR = ".transfer-status"
_TRANSFER_STATUS_TTL_SECONDS = 24 * 60 * 60


def _transfer_status_dir() -> str:
    path = os.path.join(resolve_data_backup_dir(), _TRANSFER_STATUS_DIR)
    os.makedirs(path, exist_ok=True)
    return path


def _transfer_status_path(transfer_id: str) -> str:
    if not _TRANSFER_ID_RE.fullmatch(transfer_id or ""):
        raise ValueError("传输标识无效")
    return os.path.join(_transfer_status_dir(), f"{transfer_id}.json")


def _write_transfer_status(transfer_id: str, payload: Dict[str, Any]) -> None:
    path = _transfer_status_path(transfer_id)
    tmp_path = f"{path}.{uuid4().hex}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp_path, path)


def _cleanup_transfer_status_files() -> None:
    cutoff = time.time() - _TRANSFER_STATUS_TTL_SECONDS
    try:
        for name in os.listdir(_transfer_status_dir()):
            if not name.endswith(".json"):
                continue
            path = os.path.join(_transfer_status_dir(), name)
            try:
                if os.path.getmtime(path) < cutoff:
                    os.remove(path)
            except OSError:
                continue
    except OSError:
        return


def begin_backup_download_transfer() -> str:
    """登记一次浏览器下载传输；终态由流式响应结束时写回。"""
    _cleanup_transfer_status_files()
    transfer_id = uuid4().hex
    now = time.time()
    _write_transfer_status(
        transfer_id,
        {
            "status": "active",
            "kind": "backup-download",
            "created_at": now,
            "updated_at": now,
        },
    )
    return transfer_id


def finish_backup_download_transfer(transfer_id: str, *, succeeded: bool) -> None:
    path = _transfer_status_path(transfer_id)
    try:
        with open(path, "r", encoding="utf-8") as f:
            payload = json.load(f)
    except FileNotFoundError:
        payload = {"kind": "backup-download", "created_at": time.time()}
    payload["status"] = "completed" if succeeded else "failed"
    payload["updated_at"] = time.time()
    _write_transfer_status(transfer_id, payload)


def get_backup_download_transfer_status(transfer_id: str) -> Dict[str, Any]:
    path = _transfer_status_path(transfer_id)
    try:
        with open(path, "r", encoding="utf-8") as f:
            payload = json.load(f)
    except FileNotFoundError as exc:
        raise ValueError("传输不存在或已清理") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("传输状态不可读") from exc
    return {
        "transfer_id": transfer_id,
        "status": payload.get("status") or "active",
        "kind": payload.get("kind") or "backup-download",
    }


class BackupDownloadService:
    TOKEN_SECRET = getattr(settings, "JWT_SECRET_KEY", getattr(settings, "SECRET_KEY", "your-secret-key"))
    TOKEN_EXPIRES_IN = 3600

    @staticmethod
    def generate_download_token(
        backup_uuid: str,
        tenant_id: Optional[int],
        *,
        is_infra_admin: bool = False,
        backup_admin: bool = False,
        transfer_id: Optional[str] = None,
    ) -> str:
        now = now_utc()
        payload = {
            "backup_uuid": backup_uuid,
            "tenant_id": tenant_id,
            "is_infra_admin": bool(is_infra_admin),
            "backup_admin": bool(backup_admin),
            "exp": now + timedelta(seconds=BackupDownloadService.TOKEN_EXPIRES_IN),
            "iat": now,
        }
        if transfer_id:
            payload["transfer_id"] = transfer_id
        return jwt.encode(payload, BackupDownloadService.TOKEN_SECRET, algorithm="HS256")

    @staticmethod
    def verify_download_token(token: str) -> Dict[str, Any]:
        try:
            payload = jwt.decode(
                token,
                BackupDownloadService.TOKEN_SECRET,
                algorithms=["HS256"],
            )
            return payload
        except JWTError as exc:
            message = str(exc).lower()
            if "expired" in message or "exp" in message:
                raise ValueError("下载链接已过期，请重新点击下载") from exc
            raise ValueError("下载链接无效") from exc

    @staticmethod
    def build_download_url(
        backup_uuid: str,
        tenant_id: Optional[int],
        *,
        is_infra_admin: bool = False,
        backup_admin: bool = False,
    ) -> str:
        transfer_id = begin_backup_download_transfer()
        download_token = BackupDownloadService.generate_download_token(
            backup_uuid,
            tenant_id,
            is_infra_admin=is_infra_admin,
            backup_admin=backup_admin,
            transfer_id=transfer_id,
        )
        # 相对路径走当前页面 origin（与文件预览一致）。拼 BASE_URL 会在局域网 IP /
        # Vite 开发端口与 .env 不一致时变成 ERR_CONNECTION_REFUSED。
        return (
            f"/api/v1/core/data-backups/{backup_uuid}/download"
            f"?download_token={download_token}&transfer_id={transfer_id}"
        )

    @staticmethod
    def resolve_backup_file(backup_uuid: str, tenant_id: Optional[int], file_path: str | None) -> tuple[str, str]:
        if not file_path:
            raise ValueError("备份文件不存在")

        abs_path = resolve_backup_file_path(file_path)
        if not abs_path:
            logger.error(
                "备份文件已丢失: backup_uuid={}, stored_path={}",
                backup_uuid,
                file_path,
            )
            raise ValueError("备份文件已丢失")

        backups_dir = resolve_data_backup_dir()
        if not _is_under_dir(abs_path, backups_dir):
            logger.error("备份路径越界: file_path={}, backups_dir={}", abs_path, backups_dir)
            raise ValueError("无效的备份路径")

        filename = os.path.basename(abs_path)
        return abs_path, filename

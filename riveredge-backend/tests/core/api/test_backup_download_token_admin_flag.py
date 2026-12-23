from urllib.parse import parse_qs, urlparse

import pytest

from core.api.data_backups.data_backups import TrackedBackupDownloadResponse
from core.services.system import backup_download_service as download_service
from core.services.system.backup_download_service import BackupDownloadService


def test_download_token_carries_backup_admin_flag():
    token = BackupDownloadService.generate_download_token(
        "backup-uuid",
        1,
        is_infra_admin=False,
        backup_admin=True,
    )
    payload = BackupDownloadService.verify_download_token(token)
    assert payload["backup_admin"] is True
    assert payload["backup_uuid"] == "backup-uuid"


def test_legacy_download_token_without_backup_admin_is_not_admin():
    token = BackupDownloadService.generate_download_token("backup-uuid", 1)
    payload = BackupDownloadService.verify_download_token(token)
    assert payload.get("backup_admin") is False


def test_download_url_tracks_transfer_lifecycle(monkeypatch, tmp_path):
    monkeypatch.setattr(download_service, "resolve_data_backup_dir", lambda: str(tmp_path))

    url = BackupDownloadService.build_download_url("backup-uuid", 1, backup_admin=True)
    query = parse_qs(urlparse(url).query)
    transfer_id = query["transfer_id"][0]
    token = query["download_token"][0]

    payload = BackupDownloadService.verify_download_token(token)
    assert payload["transfer_id"] == transfer_id
    assert download_service.get_backup_download_transfer_status(transfer_id)["status"] == "active"

    download_service.finish_backup_download_transfer(transfer_id, succeeded=True)
    status_payload = download_service.get_backup_download_transfer_status(transfer_id)
    assert status_payload["status"] == "completed"


def _download_scope():
    return {"type": "http", "method": "GET", "path": "/download", "headers": []}


async def _receive():
    return {"type": "http.request", "body": b"", "more_body": False}


@pytest.mark.asyncio
async def test_tracked_download_response_marks_completed(monkeypatch, tmp_path):
    monkeypatch.setattr(download_service, "resolve_data_backup_dir", lambda: str(tmp_path))
    transfer_id = download_service.begin_backup_download_transfer()
    payload = tmp_path / "backup.zip"
    payload.write_bytes(b"zip-bytes")
    response = TrackedBackupDownloadResponse(
        path=str(payload),
        filename="backup.zip",
        media_type="application/zip",
        transfer_id=transfer_id,
    )

    async def send(message):
        return None

    await response(_download_scope(), _receive, send)

    status_payload = download_service.get_backup_download_transfer_status(transfer_id)
    assert status_payload["status"] == "completed"


@pytest.mark.asyncio
async def test_tracked_download_marks_failed_on_client_disconnect(monkeypatch, tmp_path):
    monkeypatch.setattr(download_service, "resolve_data_backup_dir", lambda: str(tmp_path))
    transfer_id = download_service.begin_backup_download_transfer()
    payload = tmp_path / "backup.zip"
    payload.write_bytes(b"zip-bytes")
    response = TrackedBackupDownloadResponse(
        path=str(payload),
        filename="backup.zip",
        media_type="application/zip",
        transfer_id=transfer_id,
    )

    async def failing_send(message):
        if message["type"] == "http.response.body":
            raise ConnectionError("client disconnected")

    with pytest.raises(ConnectionError):
        await response(_download_scope(), _receive, failing_send)

    status_payload = download_service.get_backup_download_transfer_status(transfer_id)
    assert status_payload["status"] == "failed"

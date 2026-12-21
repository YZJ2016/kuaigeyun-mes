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

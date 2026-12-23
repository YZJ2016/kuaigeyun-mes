import io
import json
import zipfile
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import UploadFile
from core.services.system import data_backup_service as service


def upload(marker):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("backup_metadata.json", json.dumps({"backup_scope": "tenant"}))
        z.writestr("database.dump", marker)
    buf.seek(0)
    return UploadFile(file=buf)


class ProbeReadBytesIO(io.BytesIO):
    def __init__(self, value: bytes):
        super().__init__(value)
        self.max_read_size = 0
        self.read_sizes = []

    def read(self, size: int = -1) -> bytes:
        self.max_read_size = max(self.max_read_size, size)
        self.read_sizes.append(size)
        return super().read(size)


@pytest.mark.asyncio
async def test_upload_backup_file_reads_in_bounded_chunks(monkeypatch, tmp_path):
    payload = bytes((index * 37 + 11) % 256 for index in range(1024 * 1024 + 257))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as z:
        z.writestr("backup_metadata.json", json.dumps({"backup_scope": "tenant"}))
        z.writestr("database.dump", payload)
    probe = ProbeReadBytesIO(buf.getvalue())
    monkeypatch.setattr(service, "resolve_data_backup_dir", lambda: str(tmp_path))
    monkeypatch.setattr(service, "store_backup_file_path", lambda p: p)

    async def create(**kw):
        return SimpleNamespace(uuid="chunked", **kw)

    monkeypatch.setattr(service.DataBackup, "create", create)

    record = await service.DataBackupService.upload_backup_file(
        1,
        UploadFile(file=probe, filename="chunked.zip"),
        "chunked",
    )

    assert probe.max_read_size == 1024 * 1024
    assert probe.read_sizes.count(1024 * 1024) >= 2
    with zipfile.ZipFile(record.file_path) as z:
        assert z.read("database.dump") == payload


@pytest.mark.asyncio
async def test_interrupted_upload_stream_removes_partial_file(monkeypatch, tmp_path):
    class FailingReadBytesIO(io.BytesIO):
        def __init__(self, value: bytes):
            super().__init__(value)
            self.reads = 0

        def read(self, size: int = -1) -> bytes:
            self.reads += 1
            if self.reads == 2:
                raise ConnectionError("client disconnected")
            return super().read(size)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as z:
        z.writestr("backup_metadata.json", json.dumps({"backup_scope": "tenant"}))
        z.writestr("database.dump", b"x" * (1024 * 1024 + 1))
    monkeypatch.setattr(service, "resolve_data_backup_dir", lambda: str(tmp_path))

    with pytest.raises(ConnectionError):
        await service.DataBackupService.upload_backup_file(
            1,
            UploadFile(file=FailingReadBytesIO(buf.getvalue()), filename="broken.zip"),
            "broken",
        )

    assert list(tmp_path.iterdir()) == []


@pytest.mark.asyncio
async def test_same_name_and_second_uploads_do_not_share_files(monkeypatch, tmp_path):
    monkeypatch.setattr(service, "resolve_data_backup_dir", lambda: str(tmp_path))
    monkeypatch.setattr(service, "resolve_business_datetime", lambda: datetime(2026, 9, 6))
    monkeypatch.setattr(service, "store_backup_file_path", lambda p: p)
    async def create(**kw):
        return SimpleNamespace(uuid="fixture", **kw)
    monkeypatch.setattr(service.DataBackup, "create", create)
    first = await service.DataBackupService.upload_backup_file(1, upload("first"), "same")
    second = await service.DataBackupService.upload_backup_file(2, upload("second"), "same")
    assert first.file_path != second.file_path
    for record, expected in [(first, b"first"), (second, b"second")]:
        with zipfile.ZipFile(record.file_path) as z:
            assert z.read("database.dump") == expected


@pytest.mark.asyncio
async def test_failed_record_creation_removes_only_new_upload(monkeypatch, tmp_path):
    existing = tmp_path / "existing.zip"
    existing.write_bytes(b"keep")
    monkeypatch.setattr(service, "resolve_data_backup_dir", lambda: str(tmp_path))
    monkeypatch.setattr(service, "store_backup_file_path", lambda p: p)
    monkeypatch.setattr(service.DataBackup, "create", AsyncMock(side_effect=RuntimeError("fixture failure")))
    with pytest.raises(RuntimeError):
        await service.DataBackupService.upload_backup_file(1, upload("new"), "same")
    assert list(tmp_path.iterdir()) == [existing]
    assert existing.read_bytes() == b"keep"


@pytest.mark.asyncio
async def test_exclusive_create_never_deletes_an_existing_collision(monkeypatch, tmp_path):
    monkeypatch.setattr(service, "resolve_data_backup_dir", lambda: str(tmp_path))
    monkeypatch.setattr(service, "resolve_business_datetime", lambda: datetime(2026, 9, 6))
    monkeypatch.setattr(service, "uuid4", lambda: SimpleNamespace(hex="fixed"))
    existing = tmp_path / "same_20260906000000_fixed.zip"
    existing.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        await service.DataBackupService.upload_backup_file(1, upload("new"), "same")
    assert existing.read_bytes() == b"keep"


def test_ensure_newline_does_not_raise_on_write_only_file(tmp_path):
    from core.services.system.data_backup_jobs import _ensure_binary_file_ends_with_newline

    dump = tmp_path / "db_dump.sql"
    with open(dump, "wb") as f:
        f.write(b"row1")
        _ensure_binary_file_ends_with_newline(f)
        f.write(b"row2")
        _ensure_binary_file_ends_with_newline(f)
    assert dump.read_bytes().endswith(b"\n")


def test_infer_source_tenant_skips_referenced_core_users():
    from core.services.system.data_backup_jobs import infer_source_tenant_id_from_csv_map

    assert (
        infer_source_tenant_id_from_csv_map(
            {
                "core_users": "id,tenant_id\n1,2\n2,24\n",
                "md_materials": "id,tenant_id\n10,24\n",
            }
        )
        == 24
    )

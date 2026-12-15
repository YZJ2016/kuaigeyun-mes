from datetime import date

import pytest

from apps.kuaizhizao.schemas.defect_record import (
    DefectRecordCreateFromInspection,
    DefectRecordCreateFromInspectionBatch,
)
from apps.kuaizhizao.services.defect_record_service import DefectRecordService
from infra.exceptions.exceptions import ValidationError


class _User:
    def __init__(self, full_name: str, username: str):
        self.full_name = full_name
        self.username = username


def _line() -> DefectRecordCreateFromInspection:
    return DefectRecordCreateFromInspection(
        defect_quantity=1,
        defect_type="appearance",
        defect_reason="外观不良",
        disposition="return",
    )


def test_batch_schema_keeps_document_header_off_lines():
    batch = DefectRecordCreateFromInspectionBatch(
        document_by=9,
        document_date=date(2026, 12, 1),
        lines=[_line()],
    )
    assert batch.document_by == 9
    assert batch.document_date == date(2026, 12, 1)
    assert "document_by" not in DefectRecordCreateFromInspection.model_fields


@pytest.mark.asyncio
async def test_inspection_document_snapshot_defaults_to_current_user_and_site_today(monkeypatch):
    async def fake_get_or_none(**kwargs):
        assert kwargs["id"] == 7
        assert kwargs["tenant_id"] == 3
        assert kwargs["is_active"] is True
        return _User("张三", "zhang")

    monkeypatch.setattr("infra.models.user.User.get_or_none", fake_get_or_none)
    monkeypatch.setattr(
        "apps.kuaizhizao.services.defect_record_service.today_site_str",
        lambda fmt="%Y%m%d": "2026-12-15" if fmt == "%Y-%m-%d" else "20261215",
    )

    snapshot = await DefectRecordService()._inspection_document_snapshot(
        tenant_id=3,
        created_by=7,
        document_by=None,
        document_date=None,
    )
    assert snapshot == {
        "document_by": 7,
        "document_by_name": "张三",
        "document_date": date(2026, 12, 15),
    }


@pytest.mark.asyncio
async def test_inspection_document_snapshot_uses_explicit_maker_and_date(monkeypatch):
    async def fake_get_or_none(**kwargs):
        assert kwargs["id"] == 11
        return _User("", "lisi")

    monkeypatch.setattr("infra.models.user.User.get_or_none", fake_get_or_none)
    snapshot = await DefectRecordService()._inspection_document_snapshot(
        tenant_id=3,
        created_by=7,
        document_by=11,
        document_date=date(2026, 11, 2),
    )
    assert snapshot["document_by"] == 11
    assert snapshot["document_by_name"] == "lisi"
    assert snapshot["document_date"] == date(2026, 11, 2)


@pytest.mark.asyncio
async def test_inspection_document_snapshot_rejects_user_outside_tenant(monkeypatch):
    async def fake_get_or_none(**kwargs):
        return None

    monkeypatch.setattr("infra.models.user.User.get_or_none", fake_get_or_none)
    with pytest.raises(ValidationError, match="制单人不属于当前组织或已停用"):
        await DefectRecordService()._inspection_document_snapshot(
            tenant_id=3,
            created_by=7,
            document_by=99,
            document_date=None,
        )

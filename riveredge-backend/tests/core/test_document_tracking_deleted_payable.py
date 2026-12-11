"""已删除应付的下推历史须传递删除标记，而非仍报告成功。"""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from apps.kuaicaiwu.models.payable import Payable
from apps.kuaizhizao.models.document_relation import DocumentRelation
from core.services.document_tracking_service import DocumentTrackingService


class _Relations:
    def __init__(self, rows):
        self.rows = rows

    async def all(self):
        return self.rows


@pytest.mark.asyncio
@pytest.mark.parametrize("deleted", [True, False])
async def test_push_history_carries_current_payable_deletion_state(monkeypatch, deleted):
    monkeypatch.setattr("apps.common.app_orm.finance_orm_ready", lambda: True)
    relation = SimpleNamespace(
        target_type="payable", target_id=3, target_code="PY-003", target_name="应付",
        relation_mode="push", relation_desc="采购入库确认自动生成应付单", created_at=None,
    )
    monkeypatch.setattr(DocumentRelation, "filter", lambda **kw: _Relations(
        [relation] if kw.get("source_type") == "purchase_receipt" else []
    ))
    monkeypatch.setattr(Payable, "get_or_none", AsyncMock(return_value=None if deleted else SimpleNamespace(
        payable_code="PY-003", deleted_at=None, updated_at=None,
    )))
    service = DocumentTrackingService()
    service._resolve_document_meta = AsyncMock(return_value=("RK-007", {}))
    response = await service.get_document_tracking(1, "purchase_receipt", 7)
    histories = [item for item in response["timeline"] if item["type"] == "push"]
    assert len(histories) == 1
    assert histories[0]["is_deleted"] is deleted
    assert response["relations"]["downstream"][0]["is_deleted"] is deleted

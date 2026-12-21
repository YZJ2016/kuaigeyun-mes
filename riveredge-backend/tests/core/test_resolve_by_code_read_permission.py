"""resolve-by-code：无读权限的单据类型不出现在结果里（spec 382）。"""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from core.api.document_tracking.document_tracking import resolve_document_by_code
from core.services.document_tracking_service import DocumentTrackingService


@pytest.mark.asyncio
async def test_resolve_by_code_filters_types_without_read_permission(monkeypatch):
    items = [
        {"document_type": "sales_order", "document_id": 11, "document_code": "SO-1"},
        {"document_type": "purchase_order", "document_id": 22, "document_code": "SO-1"},
    ]
    monkeypatch.setattr(
        DocumentTrackingService,
        "resolve_documents_by_code",
        AsyncMock(return_value=items),
    )
    monkeypatch.setattr(
        "apps.kuaizhizao.utils.document_chain_read_access.user_can_read_document_type",
        AsyncMock(side_effect=lambda user, tenant_id, doc_type: doc_type == "sales_order"),
    )

    result = await resolve_document_by_code(
        code="SO-1",
        current_user=SimpleNamespace(id=1),
        tenant_id=1,
    )

    assert result["total"] == 1
    assert result["items"] == [items[0]]

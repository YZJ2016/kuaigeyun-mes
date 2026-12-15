"""关联列表对端投影：业务日期、数量、金额来自单据头，缺列留空。"""

from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from apps.kuaizhizao.schemas.document_relation import DocumentRelationResponse
from apps.kuaizhizao.services.document_relation_new_service import (
    DocumentRelationNewService,
    _PeerSnapshot,
    project_peer_document,
)


class _Head:
    def __init__(self, fields: set[str], **values: object) -> None:
        self._meta = SimpleNamespace(fields_map={name: name for name in fields})
        for name, value in values.items():
            setattr(self, name, value)


def test_projection_uses_header_fields_not_created_at():
    row = _Head(
        {"status", "order_date", "total_quantity", "total_amount", "created_at"},
        status="已审核",
        order_date=date(2026, 12, 15),
        total_quantity=Decimal("3"),
        total_amount=Decimal("12.50"),
        created_at=datetime(2020, 1, 1),
    )
    projected = project_peer_document(row)
    assert projected["document_status"] == "已审核"
    assert projected["document_date"] == "2026-12-15"
    assert projected["document_quantity"] == Decimal("3")
    assert projected["document_amount"] == Decimal("12.50")


def test_projection_leaves_missing_date_and_amount_empty():
    row = _Head(
        {"status", "created_at", "order_date", "business_date", "total_amount"},
        status="草稿",
        created_at=datetime(2026, 1, 1),
        order_date=None,
        business_date=date(2026, 2, 2),
        total_amount=None,
    )
    projected = project_peer_document(row)
    assert projected["document_date"] is None
    assert projected["document_amount"] is None
    assert projected["document_quantity"] is None


def test_projection_keeps_stored_zero_amount():
    row = _Head({"total_amount"}, total_amount=Decimal("0"))
    assert project_peer_document(row)["document_amount"] == Decimal("0")


def test_projection_uses_computation_status_when_header_has_no_status():
    row = _Head({"computation_status"}, computation_status="已计算")
    assert project_peer_document(row)["document_status"] == "已计算"


def _relation_row() -> DocumentRelationResponse:
    return DocumentRelationResponse.model_construct(
        source_type="sales_order",
        source_id=8,
        source_code="SO-1",
        source_name=None,
        target_type="purchase_order",
        target_id=3,
        target_code=None,
        target_name=None,
        relation_type="source",
        relation_mode="push",
        relation_desc=None,
        business_mode=None,
        demand_id=None,
        notes=None,
        id=1,
        uuid="rel-1",
        tenant_id=1,
        created_at=datetime(2026, 12, 1),
        updated_at=datetime(2026, 12, 1),
    )


@pytest.mark.asyncio
async def test_deleted_peer_stays_closed_even_when_readable():
    service = DocumentRelationNewService()
    snapshots = {
        ("sales_order", 8): _PeerSnapshot(
            is_deleted=True,
            document_status="已审核",
            document_amount=None,
        )
    }
    with (
        patch.object(service, "_batch_peer_snapshots", AsyncMock(return_value=snapshots)),
        patch(
            "apps.kuaizhizao.utils.document_chain_read_access.user_can_read_document_type",
            AsyncMock(return_value=True),
        ),
    ):
        rows = await service._enrich_relations_deleted_flags(
            1,
            [_relation_row()],
            side="upstream",
            current_user=SimpleNamespace(id=4),
        )
    assert rows[0].is_deleted is True
    assert rows[0].can_open is False
    assert rows[0].document_status == "已审核"
    assert rows[0].document_amount is None
    assert rows[0].document_date is None


@pytest.mark.asyncio
async def test_live_peer_opens_only_with_read_permission():
    service = DocumentRelationNewService()
    snapshots = {
        ("sales_order", 8): _PeerSnapshot(
            is_deleted=False,
            document_status="已审核",
            document_date="2026-12-15",
            document_quantity=Decimal("1"),
            document_amount=Decimal("9"),
        )
    }
    with patch.object(service, "_batch_peer_snapshots", AsyncMock(return_value=snapshots)):
        with patch(
            "apps.kuaizhizao.utils.document_chain_read_access.user_can_read_document_type",
            AsyncMock(return_value=False),
        ):
            denied = await service._enrich_relations_deleted_flags(
                1,
                [_relation_row()],
                side="upstream",
                current_user=SimpleNamespace(id=4),
            )
        with patch(
            "apps.kuaizhizao.utils.document_chain_read_access.user_can_read_document_type",
            AsyncMock(return_value=True),
        ):
            allowed = await service._enrich_relations_deleted_flags(
                1,
                [_relation_row()],
                side="upstream",
                current_user=SimpleNamespace(id=4),
            )
    assert denied[0].can_open is False
    assert allowed[0].can_open is True
    assert allowed[0].document_amount == Decimal("9")
    assert allowed[0].source_code == "SO-1"

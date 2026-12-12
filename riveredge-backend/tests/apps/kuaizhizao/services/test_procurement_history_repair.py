"""spec 279/282 历史缺值修复机制聚焦测试（内存桩，不依赖数据库）。"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

from apps.kuaizhizao.services import procurement_history_repair_service as repair_mod
from apps.kuaizhizao.services.procurement_history_repair_service import (
    ProcurementHistoryRepairService,
    evaluate_inquiry_material_snapshot_repair,
)


class _Await:
    def __init__(self, value):
        self._value = value

    def __await__(self):
        async def _run():
            return self._value

        return _run().__await__()


class _Query:
    def __init__(self, rows):
        self._rows = list(rows or [])

    def filter(self, *args, **kwargs):
        return self

    def order_by(self, *args, **kwargs):
        return self

    def limit(self, *args, **kwargs):
        return self

    def all(self):
        return _Await(list(self._rows))


def _material(**overrides):
    base = dict(
        id=101,
        main_code="MAT-101",
        code="OLD-101",
        name="钢板",
        deleted_at=None,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def test_inquiry_repair_evaluation_fills_only_blank_fields_with_material_evidence():
    item = SimpleNamespace(
        id=1,
        inquiry_id=9,
        material_id=101,
        material_code="",
        material_name=None,
    )
    decision = evaluate_inquiry_material_snapshot_repair(item, _material())

    assert decision["exception"] is None
    assert decision["updates"] == {"material_code": "MAT-101", "material_name": "钢板"}
    assert decision["evidence"]["material_id"] == 101


def test_inquiry_repair_evaluation_never_overwrites_and_marks_conflict():
    item = SimpleNamespace(
        id=2,
        inquiry_id=9,
        material_id=101,
        material_code="HISTORICAL-OLD",
        material_name="",
    )
    decision = evaluate_inquiry_material_snapshot_repair(item, _material())

    assert decision["updates"] == {}
    assert decision["exception"]["reason"] == "conflicting_material_snapshot_evidence"
    assert decision["exception"]["conflict_fields"] == ["material_code"]


def test_inquiry_repair_evaluation_records_missing_or_deleted_material():
    item = SimpleNamespace(id=3, inquiry_id=9, material_id=101, material_code="", material_name="")
    missing = evaluate_inquiry_material_snapshot_repair(item, None)
    deleted = evaluate_inquiry_material_snapshot_repair(
        item,
        _material(deleted_at=datetime.now(timezone.utc)),
    )

    assert missing["exception"]["reason"] == "material_missing_or_cross_tenant"
    assert deleted["exception"]["reason"] == "material_deleted"
    assert missing["updates"] == {}
    assert deleted["updates"] == {}


def test_inquiry_repair_evaluation_uses_matching_nonempty_field_as_corroboration():
    item = SimpleNamespace(
        id=4,
        inquiry_id=9,
        material_id=101,
        material_code="MAT-101",
        material_name="",
    )
    decision = evaluate_inquiry_material_snapshot_repair(item, _material())

    assert decision["exception"] is None
    assert decision["updates"] == {"material_name": "钢板"}


def test_inquiry_repair_evaluation_does_not_use_legacy_code_as_canonical_evidence():
    item = SimpleNamespace(id=5, inquiry_id=9, material_id=101, material_code="", material_name="")
    decision = evaluate_inquiry_material_snapshot_repair(
        item,
        _material(main_code="", code="LEGACY-101", name=""),
    )

    assert decision["updates"] == {}
    assert decision["exception"]["reason"] == "material_code_evidence_empty"


@pytest.mark.asyncio
async def test_inquiry_repair_dry_run_reports_stats_changes_and_exceptions():
    service = ProcurementHistoryRepairService()
    items = [
        SimpleNamespace(id=1, inquiry_id=9, material_id=101, material_code="", material_name=""),
        SimpleNamespace(id=2, inquiry_id=9, material_id=102, material_code="", material_name=""),
    ]
    materials = [_material(id=101)]
    from apps.kuaizhizao.models.purchase_inquiry import PurchaseInquiry

    class _InquiryIdsQuery:
        def values_list(self, *_a, **_kw):
            async def _run():
                return [9]

            return _run()

    with (
        patch.object(PurchaseInquiry, "filter", lambda **kw: _InquiryIdsQuery()),
        patch.object(repair_mod.PurchaseInquiryItem, "filter", lambda **kw: _Query(items)),
        patch.object(repair_mod.Material, "filter", lambda **kw: _Query(materials)),
    ):
        report = await service.repair_inquiry_material_snapshots(tenant_id=7, dry_run=True)

    assert report["dry_run"] is True
    assert report["stats"]["scanned_rows"] == 2
    assert report["stats"]["planned_rows"] == 1
    assert report["stats"]["planned_fields"] == 2
    assert report["stats"]["applied_rows"] == 0
    assert report["changes"][0]["status"] == "planned"
    assert report["changes"][0]["updates"] == {"material_code": "MAT-101", "material_name": "钢板"}
    assert report["exceptions"][0]["row_id"] == 2
    assert report["exceptions"][0]["reason"] == "material_missing_or_cross_tenant"


@pytest.mark.asyncio
async def test_apply_blank_fields_writes_only_planned_fields_and_audit_operator():
    calls = []

    class FakeQuery:
        def filter(self, *args, **kwargs):
            calls.append(("nested_filter", args, kwargs))
            return self

        def select_for_update(self):
            return self

        async def first(self):
            return SimpleNamespace(id=5, material_code="   ", material_name="")

        async def update(self, **kwargs):
            calls.append(("update", kwargs))
            return 1

    class FakeModel:
        @classmethod
        def filter(cls, **kwargs):
            calls.append(("filter", kwargs))
            return FakeQuery()

    class FakeTx:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    with patch.object(repair_mod, "in_transaction", lambda: FakeTx()):
        applied = await repair_mod._apply_blank_fields(
            FakeModel,
            tenant_id=7,
            row_id=5,
            updates={"material_code": "MAT-101", "material_name": "钢板"},
            operator_id=88,
            operator_name="修复员",
        )

    assert applied == ["material_code", "material_name"]
    update_payloads = [call[1] for call in calls if call[0] == "update"]
    assert len(update_payloads) == 1
    assert update_payloads[0]["material_code"] == "MAT-101"
    assert update_payloads[0]["material_name"] == "钢板"
    assert update_payloads[0]["updated_by"] == 88
    assert update_payloads[0]["updated_by_name"] == "修复员"
    assert "updated_at" in update_payloads[0]


@pytest.mark.asyncio
async def test_requisition_source_resolution_uses_same_tenant_source_document():
    service = ProcurementHistoryRepairService()
    source = SimpleNamespace(order_code="SO-1001")
    with patch.object(
        repair_mod.SalesOrder,
        "get_or_none",
        AsyncMock(return_value=source),
    ) as get_source:
        resolved = await service.resolve_requisition_source_code_evidence(
            tenant_id=7,
            source_type="sales_order",
            source_id=11,
        )

    assert resolved["code"] == "SO-1001"
    assert resolved["exception"] is None
    get_source.assert_awaited_once_with(tenant_id=7, id=11, deleted_at__isnull=True)


@pytest.mark.asyncio
async def test_requisition_source_resolution_records_missing_deleted_or_unprovable_sources():
    service = ProcurementHistoryRepairService()
    with patch.object(repair_mod.WorkOrder, "get_or_none", AsyncMock(return_value=None)):
        missing = await service.resolve_requisition_source_code_evidence(
            tenant_id=7,
            source_type="work_order",
            source_id=21,
        )
    assert missing["code"] is None
    assert missing["exception"]["reason"] == "source_missing_or_deleted"

    with patch.object(
        repair_mod.ReplenishmentSuggestion,
        "get_or_none",
        AsyncMock(return_value=SimpleNamespace(id=31)),
    ):
        replenishment = await service.resolve_requisition_source_code_evidence(
            tenant_id=7,
            source_type="ReplenishmentSuggestion",
            source_id=31,
        )
    assert replenishment["code"] is None
    assert replenishment["exception"]["reason"] == "unprovable_replenishment_merge_count"


@pytest.mark.asyncio
async def test_requisition_source_code_dry_run_is_tenant_limited_and_planned_only():
    service = ProcurementHistoryRepairService()
    rows = [
        SimpleNamespace(
            id=5,
            requisition_code="PR-5",
            source_type="DemandComputation",
            source_id=41,
            source_code="",
        )
    ]
    computation = SimpleNamespace(computation_code="DC-41")
    from apps.kuaizhizao.models.document_relation import DocumentRelation

    with (
        patch.object(
            repair_mod.PurchaseRequisition,
            "filter",
            Mock(side_effect=lambda **kw: _Query(rows)),
        ) as req_filter,
        patch.object(DocumentRelation, "filter", lambda **kw: _Query([])),
        patch.object(repair_mod.DemandComputation, "get_or_none", AsyncMock(return_value=computation)),
    ):
        report = await service.repair_requisition_source_codes(tenant_id=7, dry_run=True)

    assert req_filter.call_args.kwargs["tenant_id"] == 7
    assert req_filter.call_args.kwargs["deleted_at__isnull"] is True
    assert report["stats"]["planned_rows"] == 1
    assert report["stats"]["planned_fields"] == 1
    assert report["stats"]["applied_rows"] == 0
    assert report["changes"][0]["status"] == "planned"
    assert report["changes"][0]["updates"] == {"source_code": "DC-41"}
    assert report["exceptions"] == []

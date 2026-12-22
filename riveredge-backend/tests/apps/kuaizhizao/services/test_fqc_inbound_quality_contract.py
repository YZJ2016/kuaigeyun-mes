"""FQC 合格数入库封顶与部分合格语义。"""

import asyncio
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from apps.kuaizhizao.services.inspection_policy_service import (
    assert_fqc_for_finished_goods_receipt,
    fqc_inspection_passed_for_inbound,
    get_fqc_inbound_remaining_quantity,
    sum_fqc_inbound_qualified_quantity,
)
from apps.kuaizhizao.services.quality_service import FinishedGoodsInspectionService
from infra.exceptions.exceptions import BusinessLogicError, ValidationError


def _item(*, material_id=1, receipt_quantity=10):
    return MagicMock(material_id=material_id, receipt_quantity=receipt_quantity, qualified_quantity=None)


def _fqc(*, qualified=60, status="已检验", review_status="通过", quality_status="不合格"):
    return MagicMock(
        material_id=1,
        qualified_quantity=qualified,
        status=status,
        review_status=review_status,
        quality_status=quality_status,
    )


def test_fqc_partial_unqualified_still_passes_when_qualified_positive():
    with patch(
        "infra.services.business_config_service.BusinessConfigService.check_audit_required",
        new=AsyncMock(return_value=True),
    ):
        ok = asyncio.run(
            fqc_inspection_passed_for_inbound(1, _fqc(qualified=30, quality_status="不合格"))
        )
    assert ok is True


def test_sum_fqc_qualified_aggregates_passed_inspections():
    inspections = [_fqc(qualified=40), _fqc(qualified=20)]

    async def _passed(_tenant, insp):
        return insp.qualified_quantity > 0

    class FakeQuery:
        def filter(self, *_args, **_kwargs):
            return self

        async def all(self):
            return inspections

    with patch(
        "apps.kuaizhizao.models.finished_goods_inspection.FinishedGoodsInspection.filter",
        return_value=FakeQuery(),
    ), patch(
        "apps.kuaizhizao.services.inspection_policy_service.fqc_inspection_passed_for_inbound",
        side_effect=_passed,
    ):
        total = asyncio.run(sum_fqc_inbound_qualified_quantity(1, 10, 1))
    assert total == Decimal("60")


def test_assert_fqc_rejects_receipt_over_qualified_remaining():
    line = _item(receipt_quantity=50)

    with patch(
        "apps.kuaizhizao.services.inspection_policy_service.get_quality_effective_config",
        new=AsyncMock(
            return_value={
                "gate": {"require_fqc_before_finished_goods_receipt": True},
                "stage_enabled": {},
                "module_enabled": {},
                "auto_create": {},
            }
        ),
    ), patch(
        "apps.kuaizhizao.services.inspection_policy_service.sum_defect_accept_quantity_for_finished_goods_receipt",
        new=AsyncMock(return_value=Decimal("0")),
    ), patch(
        "apps.kuaizhizao.services.inspection_policy_service.resolve_inspection_policy",
        new=AsyncMock(return_value=("plan", 1, None)),
    ), patch(
        "apps.kuaizhizao.services.inspection_policy_service.sum_fqc_inbound_qualified_quantity",
        new=AsyncMock(return_value=Decimal("60")),
    ), patch(
        "apps.kuaizhizao.services.inspection_policy_service.get_fqc_inbound_remaining_quantity",
        new=AsyncMock(return_value=Decimal("10")),
    ):
        with pytest.raises(BusinessLogicError, match="超过成品检验合格可入余量"):
            asyncio.run(assert_fqc_for_finished_goods_receipt(1, 99, 5, [line]))


def test_get_fqc_remaining_subtracts_confirmed_receipts():
    with patch(
        "apps.kuaizhizao.services.inspection_policy_service.sum_fqc_inbound_qualified_quantity",
        new=AsyncMock(return_value=Decimal("100")),
    ), patch(
        "apps.kuaizhizao.services.inspection_policy_service.sum_finished_goods_receipt_quantity_for_work_order",
        new=AsyncMock(return_value=Decimal("70")),
    ):
        remaining = asyncio.run(get_fqc_inbound_remaining_quantity(1, 5, 1))
    assert remaining == Decimal("30")


class _AwaitableValue:
    def __init__(self, value):
        self._value = value

    def __await__(self):
        async def _run():
            return self._value

        return _run().__await__()


class _AreaQuery:
    def values_list(self, *_args, **_kwargs):
        return _AwaitableValue([])


class _LocationQuery:
    def __init__(self, rows):
        self._rows = list(rows)

    def filter(self, *_args, **kwargs):
        rows = self._rows
        if "id" in kwargs:
            rows = [row for row in rows if int(row.id) == int(kwargs["id"])]
        if "code" in kwargs:
            rows = [row for row in rows if str(row.code) == str(kwargs["code"])]
        return _LocationQuery(rows)

    async def count(self):
        return len(self._rows)

    async def first(self):
        return self._rows[0] if self._rows else None


def _patch_location_rows(rows):
    return patch(
        "apps.master_data.models.warehouse.StorageLocation.filter",
        side_effect=lambda *_args, **_kwargs: _LocationQuery(rows),
    )


def test_fqc_push_inbound_location_requires_explicit_choice_when_locations_exist():
    rows = [SimpleNamespace(id=5, code="A01")]
    with patch(
        "apps.master_data.models.warehouse.StorageArea.filter",
        side_effect=lambda *_args, **_kwargs: _AreaQuery(),
    ), _patch_location_rows(rows):
        with pytest.raises(BusinessLogicError, match="请显式选择入库库位"):
            asyncio.run(
                FinishedGoodsInspectionService()._resolve_fqc_push_inbound_location(
                    1,
                    warehouse_id=9,
                    location_id=None,
                    location_code=None,
                )
            )


def test_fqc_push_inbound_location_returns_explicit_valid_choice():
    rows = [SimpleNamespace(id=5, code="A01")]
    with patch(
        "apps.master_data.models.warehouse.StorageArea.filter",
        side_effect=lambda *_args, **_kwargs: _AreaQuery(),
    ), _patch_location_rows(rows):
        resolved = asyncio.run(
            FinishedGoodsInspectionService()._resolve_fqc_push_inbound_location(
                1,
                warehouse_id=9,
                location_id=5,
                location_code="A01",
            )
        )
    assert resolved == (5, "A01")


def test_fqc_push_inbound_location_rejects_unknown_explicit_choice():
    rows = [SimpleNamespace(id=5, code="A01")]
    with patch(
        "apps.master_data.models.warehouse.StorageArea.filter",
        side_effect=lambda *_args, **_kwargs: _AreaQuery(),
    ), _patch_location_rows(rows):
        with pytest.raises(BusinessLogicError, match="所选库位不属于所选入库仓库"):
            asyncio.run(
                FinishedGoodsInspectionService()._resolve_fqc_push_inbound_location(
                    1,
                    warehouse_id=9,
                    location_id=6,
                    location_code=None,
                )
            )


def test_fqc_push_inbound_location_allows_unsplit_warehouse_for_whole_location_resolution():
    with patch(
        "apps.master_data.models.warehouse.StorageArea.filter",
        side_effect=lambda *_args, **_kwargs: _AreaQuery(),
    ), _patch_location_rows([]):
        resolved = asyncio.run(
            FinishedGoodsInspectionService()._resolve_fqc_push_inbound_location(
                1,
                warehouse_id=9,
                location_id=None,
                location_code=None,
            )
        )
    assert resolved == (None, None)


def test_fqc_push_inbound_preview_without_default_warehouse_remains_selectable():
    """多仓/无唯一默认仓只表示需用户选择，不把预览本身判为不可下推。"""
    from apps.kuaizhizao.models.finished_goods_inspection import FinishedGoodsInspection
    from apps.kuaizhizao.models.work_order import WorkOrder
    from apps.kuaizhizao.services.warehouse_service import FinishedGoodsReceiptService

    inspection = SimpleNamespace(
        id=7,
        inspection_code="FQC-7",
        work_order_id=11,
        material_id=21,
        material_code="FG-21",
        material_name="成品",
        material_spec=None,
    )
    with patch.object(
        FinishedGoodsInspection,
        "get_or_none",
        new=AsyncMock(return_value=inspection),
    ), patch.object(
        WorkOrder,
        "get_or_none",
        new=AsyncMock(return_value=SimpleNamespace(id=11)),
    ), patch.object(
        FinishedGoodsReceiptService,
        "resolve_default_inbound_warehouse_for_work_order",
        new=AsyncMock(
            side_effect=ValidationError(
                "存在多个可用的普通仓，请指定入库仓库",
                details={"reason": "inbound_warehouse_ambiguous"},
            )
        ),
    ), patch.object(
        FinishedGoodsInspectionService,
        "_fqc_enrich_context",
        new=AsyncMock(return_value={"pushed_inbound_quantity": 0, "fqc_audit_required": False}),
    ), patch.object(
        FinishedGoodsInspectionService,
        "_resolve_fqc_push_inbound_max_quantity",
        new=AsyncMock(return_value=10),
    ), patch(
        "apps.kuaizhizao.services.document_action_policy.quality_inspection_record.derive_quality_inspection_capabilities",
        return_value=SimpleNamespace(push_inbound=SimpleNamespace(allowed=True, reason=None)),
    ), patch(
        "apps.kuaizhizao.services.inspection_policy_service._fqc_transferable_qualified_quantity",
        return_value=10,
    ), patch(
        "apps.kuaizhizao.services.work_order_inbound_bom_role.is_semi_finished_product_by_bom_role",
        new=AsyncMock(return_value=False),
    ):
        result = asyncio.run(FinishedGoodsInspectionService().preview_push_to_inbound(1, 7))

    assert result["has_blocking_issues"] is False
    assert result["blocking_reason"] is None
    assert result["warehouse_id"] is None
    assert result["items"][0]["warehouse_id"] is None
    assert "请选择入库仓库" in result["tip"]

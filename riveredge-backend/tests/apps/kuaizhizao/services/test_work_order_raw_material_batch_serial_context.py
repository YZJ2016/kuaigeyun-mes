"""工单发号把本单原材料批次传入序列号规则上下文。"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from apps.kuaizhizao.schemas.work_order import WorkOrderTrackingPreviewRequest
from apps.kuaizhizao.services.work_order_tracking_service import (
    WorkOrderTrackingService,
    build_raw_material_batch_extra_context,
)
from apps.master_data.constants.material_inventory_category import INVENTORY_CATEGORY_RAW


class _AwaitableRows:
    def __init__(self, rows):
        self._rows = rows

    def order_by(self, *_args, **_kwargs):
        return self

    def __await__(self):
        async def _coro():
            return self._rows

        return _coro().__await__()


def test_preview_request_accepts_bom_lines():
    payload = WorkOrderTrackingPreviewRequest(
        product_id=10,
        quantity=2,
        serial_rule_id=3,
        bom_lines=[
            {"material_id": 101, "material_code": "RM-01", "batch_no": "B001"},
            {"material_id": 102, "material_code": "RM-02", "batch_no": "B002"},
        ],
    )
    assert payload.bom_lines is not None
    assert payload.bom_lines[1].material_code == "RM-02"
    assert payload.bom_lines[1].batch_no == "B002"


def test_build_context_keeps_material_code_for_multi_raw_lines():
    extra = build_raw_material_batch_extra_context(
        [
            {"material_code": "RM-01", "batch_no": "B001"},
            {"material_code": "RM-02", "batch_no": "B002"},
        ]
    )
    assert extra["raw_material_batch_lines"] == [
        {"material_code": "RM-01", "batch_no": "B001"},
        {"material_code": "RM-02", "batch_no": "B002"},
    ]
    assert "raw_material_batch" not in extra


def test_build_context_sets_unique_raw_material_batch():
    extra = build_raw_material_batch_extra_context(
        [{"material_code": "RM-01", "batch_no": "B001"}]
    )
    assert extra["raw_material_batch"] == "B001"


@pytest.mark.asyncio
async def test_load_context_keeps_only_raw_material_lines():
    raw = SimpleNamespace(
        id=101,
        main_code="RM-01",
        code="RM-01",
        inventory_category=INVENTORY_CATEGORY_RAW,
    )
    finished = SimpleNamespace(
        id=201,
        main_code="FG-01",
        code="FG-01",
        inventory_category="CHLB03_SYS",
    )

    with patch(
        "apps.master_data.models.material.Material.filter",
        return_value=_AwaitableRows([raw, finished]),
    ):
        extra = await WorkOrderTrackingService.load_raw_material_batch_extra_context(
            1,
            bom_lines=[
                {"material_id": 101, "material_code": "RM-01", "batch_no": "B001"},
                {"material_id": 201, "material_code": "FG-01", "batch_no": "SHOULD-SKIP"},
            ],
        )

    assert extra["raw_material_batch_lines"] == [
        {"material_code": "RM-01", "batch_no": "B001"}
    ]
    assert extra["raw_material_batch"] == "B001"


@pytest.mark.asyncio
async def test_allocate_serial_nos_passes_extra_context():
    material = SimpleNamespace(uuid="mat-uuid")
    extra = {
        "raw_material_batch_lines": [
            {"material_code": "RM-01", "batch_no": "B001"},
        ],
        "raw_material_batch": "B001",
    }
    generate = AsyncMock(return_value=["SN-1"])

    with patch(
        "apps.kuaizhizao.services.work_order_tracking_service.MaterialSerialService.generate_serial_no",
        generate,
    ):
        serials = await WorkOrderTrackingService.allocate_serial_nos(
            1,
            material,
            1,
            serial_rule_id=9,
            extra_context=extra,
        )

    assert serials == ["SN-1"]
    generate.assert_awaited_once()
    assert generate.await_args.kwargs["extra_context"] == extra


@pytest.mark.asyncio
async def test_preview_tracking_numbers_passes_extra_context():
    material = SimpleNamespace(
        uuid="mat-uuid",
        batch_managed=False,
        serial_managed=True,
        default_batch_rule_id=None,
    )
    extra = {
        "raw_material_batch_lines": [
            {"material_code": "RM-01", "batch_no": "B001"},
            {"material_code": "RM-02", "batch_no": "B002"},
        ]
    }
    generate = AsyncMock(return_value=["SN-1", "SN-2"])

    with patch(
        "apps.kuaizhizao.services.work_order_tracking_service.MaterialSerialService.generate_serial_no",
        generate,
    ):
        result = await WorkOrderTrackingService.preview_tracking_numbers(
            1,
            material,
            2,
            serial_rule_id=9,
            extra_context=extra,
        )

    assert result["planned_serial_nos"] == ["SN-1", "SN-2"]
    assert generate.await_args.kwargs["extra_context"] == extra


@pytest.mark.asyncio
async def test_split_child_loads_parent_bom_lines():
    child = SimpleNamespace(id=20, parent_work_order_id=10)
    parent_line = SimpleNamespace(
        material_id=101, material_code="RM-01", batch_no="B001"
    )
    raw = SimpleNamespace(
        id=101,
        main_code="RM-01",
        code="RM-01",
        inventory_category=INVENTORY_CATEGORY_RAW,
    )

    def _filter(**kwargs):
        if kwargs.get("work_order_id") == 20:
            return _AwaitableRows([])
        if kwargs.get("work_order_id") == 10:
            return _AwaitableRows([parent_line])
        return _AwaitableRows([])

    with patch(
        "apps.kuaizhizao.models.work_order_bom_line.WorkOrderBomLine.filter",
        side_effect=_filter,
    ), patch(
        "apps.master_data.models.material.Material.filter",
        return_value=_AwaitableRows([raw]),
    ):
        extra = await WorkOrderTrackingService.load_raw_material_batch_extra_context(
            1, work_order=child
        )

    assert extra["raw_material_batch"] == "B001"
    assert extra["raw_material_batch_lines"][0]["material_code"] == "RM-01"

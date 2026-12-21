"""工单手工 BOM 子件行与超报字段反序列化契约。"""

import asyncio
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from apps.kuaizhizao.schemas.work_order import WorkOrderCreate, WorkOrderUpdate
from apps.kuaizhizao.services import work_order_service as ws
from apps.kuaizhizao.services.manual_create_auto_lifecycle import explicit_save_draft_requested
from apps.kuaizhizao.services.work_order_service import (
    WorkOrderService,
    _max_reportable_quantity_for_op,
    _work_order_payload_has_manual_bom_lines,
)


def _bom_line(**overrides):
    data = {
        "material_id": 101,
        "material_code": "M-101",
        "material_name": "子件",
        "required_quantity": "2",
    }
    data.update(overrides)
    return data


def test_create_accepts_manual_bom_lines_and_detects_them():
    payload = WorkOrderCreate(
        code_rule="WORK_ORDER_CODE",
        product_id=10,
        quantity=5,
        bom_lines=[_bom_line()],
    )

    assert payload.bom_lines is not None
    assert payload.bom_lines[0].material_id == 101
    assert payload.bom_lines[0].required_quantity == Decimal("2")
    assert _work_order_payload_has_manual_bom_lines(payload) is True


def test_manual_bom_line_detection_ignores_empty_or_invalid_rows():
    empty = WorkOrderCreate(
        code_rule="WORK_ORDER_CODE",
        product_id=10,
        quantity=5,
        bom_lines=[],
    )
    invalid = WorkOrderCreate(
        code_rule="WORK_ORDER_CODE",
        product_id=10,
        quantity=5,
        bom_lines=[_bom_line(material_id=0)],
    )
    zero_qty = WorkOrderCreate(
        code_rule="WORK_ORDER_CODE",
        product_id=10,
        quantity=5,
        bom_lines=[_bom_line(required_quantity="0")],
    )

    assert _work_order_payload_has_manual_bom_lines(empty) is False
    assert _work_order_payload_has_manual_bom_lines(invalid) is False
    assert _work_order_payload_has_manual_bom_lines(zero_qty) is False


def test_create_accepts_explicit_save_draft_intent():
    camel = WorkOrderCreate.model_validate(
        {
            "code_rule": "WORK_ORDER_CODE",
            "product_id": 10,
            "quantity": 5,
            "skipPostCreateLifecycle": True,
        }
    )
    snake = WorkOrderCreate(
        code_rule="WORK_ORDER_CODE",
        product_id=10,
        quantity=5,
        skip_post_create_lifecycle=True,
    )
    omitted = WorkOrderCreate(
        code_rule="WORK_ORDER_CODE",
        product_id=10,
        quantity=5,
    )

    assert camel.skip_post_create_lifecycle is True
    assert explicit_save_draft_requested(camel) is True
    assert snake.skip_post_create_lifecycle is True
    assert explicit_save_draft_requested(snake) is True
    assert omitted.skip_post_create_lifecycle is False
    assert explicit_save_draft_requested(omitted) is False
    assert "skip_post_create_lifecycle" not in camel.model_dump()


def test_update_accepts_snake_case_over_report_fields():
    payload = WorkOrderUpdate.model_validate(
        {"over_report_mode": "percent", "over_report_value": "12.5"}
    )

    assert payload.over_report_mode == "percent"
    assert payload.over_report_value == Decimal("12.5")


def test_update_accepts_camel_case_over_report_aliases():
    payload = WorkOrderUpdate.model_validate(
        {"overReportMode": "fixed", "overReportValue": "3"}
    )

    assert payload.over_report_mode == "fixed"
    assert payload.over_report_value == Decimal("3")


def test_max_reportable_falls_back_to_work_order_header_when_line_inherits():
    work_order = SimpleNamespace(
        quantity=Decimal("100"),
        over_report_mode="percent",
        over_report_value=Decimal("10"),
    )
    operation = SimpleNamespace(over_report_mode="none", over_report_value=Decimal("0"))

    assert _max_reportable_quantity_for_op(work_order, operation) == Decimal("110.0")


def test_header_over_report_propagates_only_to_unreported_operations():
    service = WorkOrderService()
    work_order = SimpleNamespace(
        id=7,
        over_report_mode="fixed",
        over_report_value=Decimal("5"),
    )
    unreported = SimpleNamespace(
        id=1,
        over_report_mode="none",
        over_report_value=Decimal("0"),
        updated_by=None,
        save=AsyncMock(),
    )
    reported = SimpleNamespace(
        id=2,
        over_report_mode="none",
        over_report_value=Decimal("0"),
        updated_by=None,
        save=AsyncMock(),
    )
    queryset = SimpleNamespace(all=AsyncMock(return_value=[unreported, reported]))

    async def _run():
        with patch.object(ws.WorkOrderOperation, "filter", return_value=queryset), patch.object(
            service,
            "_work_order_operation_has_reporting_qty",
            new=AsyncMock(side_effect=[False, True]),
        ):
            return await service._propagate_header_over_report_to_unreported_operations(
                1, work_order, updated_by=99
            )

    changed = asyncio.run(_run())

    assert changed == 1
    assert unreported.over_report_mode == "fixed"
    assert unreported.over_report_value == Decimal("5")
    assert unreported.updated_by == 99
    unreported.save.assert_awaited_once()
    assert reported.over_report_mode == "none"
    reported.save.assert_not_awaited()

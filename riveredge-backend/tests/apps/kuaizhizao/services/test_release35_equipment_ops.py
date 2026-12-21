"""Release 35 GROUP 4：报修状态、保养逐项记录、点检审核开关。"""

import pytest

from apps.kuaizhizao.services.equipment_fault_service import resolve_synced_equipment_status
from apps.kuaizhizao.services.equipment_ops_service import (
    spot_check_editable_statuses,
    spot_check_status_after_save,
)
from apps.kuaizhizao.services.maintenance_plan_service import MaintenanceExecutionService
from infra.exceptions.exceptions import ValidationError


def test_resolve_synced_equipment_status_reported_before_arrive():
    assert (
        resolve_synced_equipment_status(
            has_open_fault=True,
            has_arrived_repair=False,
            has_active_repair=True,
        )
        == "报修中"
    )


def test_resolve_synced_equipment_status_repairing_after_arrive():
    assert (
        resolve_synced_equipment_status(
            has_open_fault=True,
            has_arrived_repair=True,
            has_active_repair=True,
        )
        == "维修中"
    )


def test_resolve_synced_equipment_status_active_repair_without_fault():
    assert (
        resolve_synced_equipment_status(
            has_open_fault=False,
            has_arrived_repair=False,
            has_active_repair=True,
        )
        == "维修中"
    )


def test_resolve_synced_equipment_status_idle():
    assert (
        resolve_synced_equipment_status(
            has_open_fault=False,
            has_arrived_repair=False,
            has_active_repair=False,
        )
        == "正常"
    )


def test_normalize_executed_items_requires_status_and_time():
    rows = MaintenanceExecutionService.normalize_executed_items_for_write(
        [
            {
                "item_id": 11,
                "item_name": "润滑",
                "status": "正常",
                "executed_at": "2026-12-18 09:10:00",
            },
            {
                "item_id": 12,
                "item_name": "紧固",
                "status": "异常",
                "executed_at": "2026-12-18 09:20:00",
            },
        ]
    )
    assert rows is not None
    assert [row["status"] for row in rows] == ["正常", "异常"]
    assert rows[0]["executed_at"] != rows[1]["executed_at"]


def test_normalize_executed_items_rejects_done_flag():
    with pytest.raises(ValidationError, match="status"):
        MaintenanceExecutionService.normalize_executed_items_for_write(
            [{"item_id": 11, "item_name": "润滑", "done": True}]
        )


def test_normalize_executed_items_rejects_missing_status():
    with pytest.raises(ValidationError, match="执行状态"):
        MaintenanceExecutionService.normalize_executed_items_for_write(
            [
                {
                    "item_id": 11,
                    "item_name": "润滑",
                    "executed_at": "2026-12-18 09:10:00",
                }
            ]
        )


def test_normalize_executed_items_rejects_missing_time():
    with pytest.raises(ValidationError, match="执行时间"):
        MaintenanceExecutionService.normalize_executed_items_for_write(
            [{"item_id": 11, "item_name": "润滑", "status": "正常"}]
        )


def test_spot_check_status_after_save_follows_audit_switch():
    assert spot_check_status_after_save(manual_audit_enabled=True) == "待审核"
    assert spot_check_status_after_save(manual_audit_enabled=False) == "已审核"


def test_spot_check_editable_statuses_allow_approved_when_audit_off():
    assert spot_check_editable_statuses(manual_audit_enabled=True) == ("待审核", "已驳回")
    assert spot_check_editable_statuses(manual_audit_enabled=False) == (
        "待审核",
        "已驳回",
        "已审核",
    )

"""手工开单工序写快照所依赖的路线计划委外解析。"""

from apps.kuaizhizao.services.work_order_service import (
    _route_step_by_operation_id,
    _route_step_by_operation_uuid,
)
from apps.kuaizhizao.utils.outsource_operation import parse_route_step_outsource


def test_operation_create_outsource_snapshot_reads_planned_route_step():
    step = {
        "is_outsourced": True,
        "outsource_lead_time_days": 3,
        "outsource_supplier_id": 88,
        "outsource_supplier_name": "外协供应商",
    }

    snapshot = parse_route_step_outsource(step)

    assert snapshot == {
        "outsource_kind": "planned",
        "outsource_lead_time_days": 3,
        "default_outsource_supplier_id": 88,
        "default_outsource_supplier_name": "外协供应商",
    }


def test_operation_create_outsource_snapshot_supports_camel_route_step_and_default_lead_time():
    step = {
        "isOutsourced": True,
        "outsourceSupplierId": "88",
        "outsourceSupplierName": "外协供应商",
    }

    snapshot = parse_route_step_outsource(step)

    assert snapshot["outsource_kind"] == "planned"
    assert snapshot["outsource_lead_time_days"] == 1
    assert snapshot["default_outsource_supplier_id"] == 88
    assert snapshot["default_outsource_supplier_name"] == "外协供应商"


def test_operation_create_outsource_snapshot_non_outsourced_step_is_none():
    snapshot = parse_route_step_outsource({"is_outsourced": False})

    assert snapshot == {
        "outsource_kind": "none",
        "outsource_lead_time_days": None,
        "default_outsource_supplier_id": None,
        "default_outsource_supplier_name": None,
    }


def test_manual_create_snapshots_planned_outsource_from_product_process_sequence():
    sequence = {
        "operations": [
            {
                "operation_id": 11,
                "uuid": "pp-op-11",
                "isOutsourced": True,
                "outsourceLeadTimeDays": 4,
                "outsourceSupplierId": 66,
                "outsourceSupplierName": "产品工艺委外单位",
            }
        ]
    }

    step = _route_step_by_operation_id(sequence)[11]
    snapshot = parse_route_step_outsource(step)

    assert snapshot == {
        "outsource_kind": "planned",
        "outsource_lead_time_days": 4,
        "default_outsource_supplier_id": 66,
        "default_outsource_supplier_name": "产品工艺委外单位",
    }


def test_manual_create_snapshots_planned_outsource_from_list_route_sequence():
    sequence = [
        {
            "operation_id": 21,
            "uuid": "route-op-21",
            "is_outsourced": True,
            "outsource_lead_time_days": 2,
            "outsource_supplier_id": 77,
            "outsource_supplier_name": "路线委外单位",
        }
    ]

    step = _route_step_by_operation_uuid(sequence)["route-op-21"]
    snapshot = parse_route_step_outsource(step)

    assert snapshot["outsource_kind"] == "planned"
    assert snapshot["outsource_lead_time_days"] == 2
    assert snapshot["default_outsource_supplier_id"] == 77
    assert snapshot["default_outsource_supplier_name"] == "路线委外单位"

"""手工开单派工默认：路线 step / 工序档案回落解析。"""

from apps.kuaizhizao.services.work_order_service import (
    _first_positive_int,
    _parse_assigned_worker_ids,
    _route_step_by_operation_id,
    _route_step_by_operation_uuid,
)


def test_parse_assigned_worker_ids_prefers_list_then_fallback():
    assert _parse_assigned_worker_ids([3, 3, 5], 9) == [3, 5]
    assert _parse_assigned_worker_ids(None, 9) == [9]
    assert _parse_assigned_worker_ids([], None) == []


def test_route_step_by_operation_id_indexes_payload():
    seq = {
        "operations": [
            {"operation_id": 11, "operator_ids": [101, 102]},
            {"operationId": "12", "assigned_worker_id": 201},
            {"operation_name": "skip-me"},
        ]
    }
    mapped = _route_step_by_operation_id(seq)
    assert set(mapped.keys()) == {11, 12}
    assert mapped[11]["operator_ids"] == [101, 102]
    assert mapped[12]["assigned_worker_id"] == 201


def test_route_step_indexes_list_format_route_sequence():
    seq = [
        {"operation_id": 21, "uuid": "op-uuid-21", "is_outsourced": True},
        {"operationId": "22", "operationUuid": "op-uuid-22"},
        "skip-me",
    ]

    by_id = _route_step_by_operation_id(seq)
    by_uuid = _route_step_by_operation_uuid(seq)

    assert set(by_id.keys()) == {21, 22}
    assert by_id[21]["is_outsourced"] is True
    assert set(by_uuid.keys()) == {"op-uuid-21", "op-uuid-22"}


def test_route_step_by_operation_uuid_indexes_route_template_steps():
    seq = {
        "operations": [
            {"uuid": "op-uuid-1", "is_outsourced": True},
            {"operationUuid": "op-uuid-2", "operator_ids": [101]},
            {"operation_name": "skip-me"},
        ]
    }

    mapped = _route_step_by_operation_uuid(seq)

    assert set(mapped.keys()) == {"op-uuid-1", "op-uuid-2"}
    assert mapped["op-uuid-1"]["is_outsourced"] is True
    assert mapped["op-uuid-2"]["operator_ids"] == [101]


def test_first_positive_int_from_list_or_scalar():
    assert _first_positive_int(None, [], [0, 7], 9) == 7
    assert _first_positive_int("8") == 8
    assert _first_positive_int(None, "x", 0) is None

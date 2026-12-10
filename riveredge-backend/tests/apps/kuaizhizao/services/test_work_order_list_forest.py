"""工单列表树由后端一次组好。"""

from datetime import datetime, timezone
from decimal import Decimal

from apps.kuaizhizao.schemas.work_order import WorkOrderListResponse
from apps.kuaizhizao.services.work_order_tree_service import WorkOrderTreeService


def _row(**overrides) -> WorkOrderListResponse:
    payload = {
        "id": 1,
        "uuid": "u1",
        "code": "WO-1",
        "product_name": "产品",
        "quantity": Decimal("2"),
        "production_mode": "自制",
        "status": "draft",
        "created_at": datetime.now(timezone.utc),
    }
    payload.update(overrides)
    return WorkOrderListResponse(**payload)


def test_compose_list_forest_groups_split_under_parent() -> None:
    parent = _row(
        id=1,
        work_order_group_id=9,
        group_code="G9",
        group_name="一组",
        group_role="root",
    )
    child = _row(
        id=2,
        uuid="u2",
        code="WO-1-001",
        row_kind="split",
        parent_work_order_id=1,
        work_order_group_id=9,
        group_code="G9",
    )
    forest = WorkOrderTreeService().compose_list_forest([parent, child])
    assert len(forest) == 1
    group = forest[0]
    assert group.row_kind == "work_order_group"
    assert group.id == -9
    assert [row.id for row in group.children or []] == [1]
    assert [row.id for row in (group.children or [])[0].children or []] == [2]


def test_compose_list_forest_attaches_code_suffix_without_parent_id() -> None:
    host = _row(id=3, uuid="u3", code="ABC")
    split = _row(id=4, uuid="u4", code="ABC-001")
    forest = WorkOrderTreeService().compose_list_forest([host, split])
    assert len(forest) == 1
    assert forest[0].id == 3
    assert [row.id for row in forest[0].children or []] == [4]

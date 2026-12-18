from datetime import datetime, timezone

from apps.kuaizhizao.services.customer_follow_up_service import pick_latest_follow_up_ids


def test_pick_latest_keeps_one_row_per_customer():
    early = datetime(2026, 1, 1, tzinfo=timezone.utc)
    later = datetime(2026, 3, 1, tzinfo=timezone.utc)
    ids = pick_latest_follow_up_ids(
        [
            {"id": 1, "customer_id": 7, "occurred_at": early},
            {"id": 2, "customer_id": 7, "occurred_at": later},
            {"id": 3, "customer_id": 8, "occurred_at": early},
        ]
    )
    assert set(ids) == {2, 3}


def test_pick_latest_breaks_same_time_by_larger_id():
    occurred = datetime(2026, 1, 1, tzinfo=timezone.utc)
    ids = pick_latest_follow_up_ids(
        [
            {"id": 4, "customer_id": 1, "occurred_at": occurred},
            {"id": 9, "customer_id": 1, "occurred_at": occurred},
        ]
    )
    assert ids == [9]

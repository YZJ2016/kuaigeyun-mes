"""收发存汇总/明细/台账：过账方向与期末等于即时库存。"""

from datetime import datetime, timedelta, timezone

from apps.kuaizhizao.services.report_enhancements import (
    apply_material_warehouse_running_balance,
    inventory_closing_opening,
    resolve_inventory_movement_report_quantities,
    split_movement_qty_by_cutoff,
)


def _posted(movement_type, quantity, source_doc_type, when, warehouse_id=3, movement_id=None):
    qty_in, qty_out = resolve_inventory_movement_report_quantities(
        movement_type=movement_type,
        quantity=quantity,
        source_doc_type=source_doc_type,
        movement_id=movement_id,
    )
    return {
        "event_time": when,
        "material_id": 11,
        "warehouse_id": warehouse_id,
        "material_code": "RM-1",
        "qty_in": qty_in,
        "qty_out": qty_out,
    }


def test_withdraw_reconfirm_chain_closing_equals_on_hand():
    """采购入库撤回再确认、销售出库/领料/借料撤回回库计入库，期末等于即时库存。"""
    start = datetime(2026, 12, 1, 1, 0, tzinfo=timezone.utc)
    steps = [
        ("purchase_receipt", 10.0, "purchase_receipt"),
        ("purchase_receipt_withdraw", -10.0, "purchase_receipt_revoke"),
        ("purchase_receipt", 10.0, "purchase_receipt"),
        ("sales_delivery", -4.0, "sales_delivery"),
        ("sales_delivery_withdraw", 4.0, "sales_delivery_withdraw"),
        ("production_issue", -3.0, "production_picking"),
        ("production_issue", 3.0, "production_picking_withdraw"),
        ("other_outbound", -2.0, "material_borrow"),
        ("other_outbound", 2.0, "material_borrow_withdraw"),
    ]
    period_events = [
        _posted(mt, qty, src, start + timedelta(hours=index))
        for index, (mt, qty, src) in enumerate(steps)
    ]
    cutoff = datetime(2026, 12, 10, 0, 0, tzinfo=timezone.utc)
    posted_after = _posted(
        "sales_delivery",
        -1.0,
        "sales_delivery",
        cutoff + timedelta(hours=2),
    )
    # 期间净额 +10，截止日后再出 1，此刻即时库存 9，截止日当时应为 10。
    on_hand_now = 9.0
    events = period_events + [posted_after]
    period, post = split_movement_qty_by_cutoff(events, cutoff)
    key = (11, 3)
    closing, opening = inventory_closing_opening(
        on_hand_now,
        period[key]["qty_in"],
        period[key]["qty_out"],
        post[key]["qty_in"],
        post[key]["qty_out"],
    )
    assert period[key]["qty_in"] == 19.0
    assert period[key]["qty_out"] == 9.0
    assert post[key]["qty_out"] == 1.0
    assert opening == 0.0
    assert closing == 10.0

    apply_material_warehouse_running_balance(period_events, {key: opening})
    assert period_events[-1]["balance_qty"] == 10.0
    restores = [
        ev for ev in period_events
        if ev["qty_in"] > 0 and ev["qty_out"] == 0 and ev is not period_events[0]
    ]
    assert sum(ev["qty_in"] for ev in period_events if ev["qty_in"] > 0) == 29.0
    assert any(ev["qty_in"] == 4.0 for ev in restores)
    assert any(ev["qty_in"] == 3.0 for ev in restores)
    assert any(ev["qty_in"] == 2.0 for ev in restores)


def test_post_cutoff_staging_and_quarantine_closing_equals_on_hand():
    """截止日后的线边备料按行符号入出，不良隔离增加计入库，期末等于截止日即时库存。"""
    start = datetime(2026, 12, 1, 1, 0, tzinfo=timezone.utc)
    cutoff = datetime(2026, 12, 10, 0, 0, tzinfo=timezone.utc)
    period_events = [
        _posted("purchase_receipt", 10.0, "purchase_receipt", start, warehouse_id=3, movement_id=1),
    ]
    source_out = _posted(
        "staging_to_line",
        -2.0,
        "batching_order",
        cutoff + timedelta(hours=1),
        warehouse_id=3,
        movement_id=2,
    )
    target_in = _posted(
        "staging_to_line",
        4.0,
        "batching_order",
        cutoff + timedelta(hours=1),
        warehouse_id=8,
        movement_id=3,
    )
    quarantine_in = _posted(
        "defect_quarantine",
        3.0,
        "defect_disposition",
        cutoff + timedelta(hours=2),
        warehouse_id=3,
        movement_id=4,
    )
    assert source_out["qty_out"] == 2.0 and source_out["qty_in"] == 0.0
    assert target_in["qty_in"] == 4.0 and target_in["qty_out"] == 0.0
    assert quarantine_in["qty_in"] == 3.0 and quarantine_in["qty_out"] == 0.0

    events = period_events + [source_out, target_in, quarantine_in]
    period, post = split_movement_qty_by_cutoff(events, cutoff)
    # 仓 3：截止日 10；此后出 2、隔离入 3，此刻 11。仓 8：截止日 0，此后入 4，此刻 4。
    closing_3, opening_3 = inventory_closing_opening(
        11.0,
        period[(11, 3)]["qty_in"],
        period[(11, 3)]["qty_out"],
        post[(11, 3)]["qty_in"],
        post[(11, 3)]["qty_out"],
    )
    closing_8, opening_8 = inventory_closing_opening(
        4.0,
        period.get((11, 8), {}).get("qty_in", 0.0),
        period.get((11, 8), {}).get("qty_out", 0.0),
        post[(11, 8)]["qty_in"],
        post[(11, 8)]["qty_out"],
    )
    assert post[(11, 3)]["qty_in"] == 3.0
    assert post[(11, 3)]["qty_out"] == 2.0
    assert post[(11, 8)]["qty_in"] == 4.0
    assert post[(11, 8)]["qty_out"] == 0.0
    assert closing_3 == 10.0
    assert opening_3 == 0.0
    assert closing_8 == 0.0
    assert opening_8 == 0.0

    apply_material_warehouse_running_balance(period_events, {(11, 3): opening_3})
    assert period_events[-1]["balance_qty"] == 10.0

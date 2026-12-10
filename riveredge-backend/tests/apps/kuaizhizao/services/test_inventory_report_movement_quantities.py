import pytest

from apps.kuaizhizao.services.report_enhancements import (
    resolve_inventory_movement_report_doc_type,
    resolve_inventory_movement_report_quantities,
)
from infra.exceptions.exceptions import ValidationError


def test_fg_receipt_confirm_counts_as_inbound():
    qty_in, qty_out = resolve_inventory_movement_report_quantities(
        movement_type="fg_receipt",
        quantity=5.0,
    )
    assert qty_in == 5.0
    assert qty_out == 0.0


def test_fg_receipt_withdraw_reduces_inbound_not_outbound():
    qty_in, qty_out = resolve_inventory_movement_report_quantities(
        movement_type="fg_receipt_withdraw",
        quantity=-5.0,
    )
    assert qty_in == -5.0
    assert qty_out == 0.0


def test_legacy_finished_goods_revoke_other_outbound_reclassified():
    qty_in, qty_out = resolve_inventory_movement_report_quantities(
        movement_type="other_outbound",
        quantity=-5.0,
        source_doc_type="finished_goods_receipt_revoke",
    )
    assert qty_in == -5.0
    assert qty_out == 0.0


def test_production_issue_still_counts_as_outbound():
    qty_in, qty_out = resolve_inventory_movement_report_quantities(
        movement_type="production_issue",
        quantity=-3.0,
    )
    assert qty_in == 0.0
    assert qty_out == 3.0


def test_staging_to_line_target_increase_counts_as_inbound():
    qty_in, qty_out = resolve_inventory_movement_report_quantities(
        movement_type="staging_to_line",
        quantity=4.0,
        source_doc_type="batching_order",
        movement_id=31,
    )
    assert qty_in == 4.0
    assert qty_out == 0.0


def test_staging_to_line_source_decrease_stays_outbound():
    qty_in, qty_out = resolve_inventory_movement_report_quantities(
        movement_type="staging_to_line",
        quantity=-4.0,
        source_doc_type="material_call",
        movement_id=32,
    )
    assert qty_in == 0.0
    assert qty_out == 4.0


def test_defect_quarantine_increase_counts_as_inbound():
    qty_in, qty_out = resolve_inventory_movement_report_quantities(
        movement_type="defect_quarantine",
        quantity=3.0,
        source_doc_type="defect_disposition",
        movement_id=41,
    )
    assert qty_in == 3.0
    assert qty_out == 0.0


def test_defect_quarantine_negative_stays_outbound():
    qty_in, qty_out = resolve_inventory_movement_report_quantities(
        movement_type="defect_quarantine",
        quantity=-3.0,
        source_doc_type="defect_disposition",
        movement_id=42,
    )
    revoke_in, revoke_out = resolve_inventory_movement_report_quantities(
        movement_type="defect_quarantine_revoke",
        quantity=-3.0,
        source_doc_type="defect_disposition",
        movement_id=43,
    )
    assert qty_in == 0.0
    assert qty_out == 3.0
    assert revoke_in == 0.0
    assert revoke_out == 3.0


def test_transfer_and_material_binding_follow_stored_sign():
    transfer_in, transfer_out = resolve_inventory_movement_report_quantities(
        movement_type="transfer",
        quantity=6.0,
        source_doc_type="inventory_transfer",
        movement_id=51,
    )
    transfer_src_in, transfer_src_out = resolve_inventory_movement_report_quantities(
        movement_type="transfer",
        quantity=-6.0,
        source_doc_type="inventory_transfer",
        movement_id=52,
    )
    binding_in, binding_out = resolve_inventory_movement_report_quantities(
        movement_type="material_binding",
        quantity=2.0,
        source_doc_type="material_binding",
        movement_id=53,
    )
    binding_src_in, binding_src_out = resolve_inventory_movement_report_quantities(
        movement_type="material_binding",
        quantity=-2.0,
        source_doc_type="material_binding",
        movement_id=54,
    )
    assert (transfer_in, transfer_out) == (6.0, 0.0)
    assert (transfer_src_in, transfer_src_out) == (0.0, 6.0)
    assert (binding_in, binding_out) == (2.0, 0.0)
    assert (binding_src_in, binding_src_out) == (0.0, 2.0)


def test_blank_movement_type_raises_and_is_not_inbound():
    with pytest.raises(ValidationError, match=r"movement_id=91") as raised:
        resolve_inventory_movement_report_quantities(
            movement_type="",
            quantity=4.0,
            movement_id=91,
        )
    message = str(raised.value)
    assert "movement_type=" in message
    assert "91" in message


def test_adjust_movement_type_raises_without_inventing_direction():
    with pytest.raises(ValidationError, match=r"movement_id=12") as raised:
        resolve_inventory_movement_report_quantities(
            movement_type="adjust",
            quantity=5.0,
            movement_id=12,
        )
    message = str(raised.value)
    assert "adjust" in message
    assert "12" in message


def test_production_picking_withdraw_counts_as_inbound():
    qty_in, qty_out = resolve_inventory_movement_report_quantities(
        movement_type="production_issue",
        quantity=3.0,
        source_doc_type="production_picking_withdraw",
    )
    assert qty_in == 3.0
    assert qty_out == 0.0
    assert resolve_inventory_movement_report_doc_type(
        movement_type="production_issue",
        source_doc_type="production_picking_withdraw",
        quantity=3.0,
    ) == "生产领料撤回"


def test_material_borrow_withdraw_counts_as_inbound():
    qty_in, qty_out = resolve_inventory_movement_report_quantities(
        movement_type="other_outbound",
        quantity=2.0,
        source_doc_type="material_borrow_withdraw",
    )
    assert qty_in == 2.0
    assert qty_out == 0.0
    assert resolve_inventory_movement_report_doc_type(
        movement_type="other_outbound",
        source_doc_type="material_borrow_withdraw",
        quantity=2.0,
    ) == "借料撤回"


def test_confirm_withdraw_reconfirm_net_inbound():
    events = [
        resolve_inventory_movement_report_quantities(movement_type="fg_receipt", quantity=5.0),
        resolve_inventory_movement_report_quantities(movement_type="fg_receipt_withdraw", quantity=-5.0),
        resolve_inventory_movement_report_quantities(movement_type="fg_receipt", quantity=5.0),
    ]
    inbound = sum(e[0] for e in events)
    outbound = sum(e[1] for e in events)
    assert inbound == 5.0
    assert outbound == 0.0


def test_legacy_finished_goods_revoke_doc_type_not_other_outbound():
    label = resolve_inventory_movement_report_doc_type(
        movement_type="other_outbound",
        source_doc_type="finished_goods_receipt_revoke",
        quantity=-5.0,
        default_labels={"other_outbound": "其他出库"},
    )
    assert label == "成品入库撤回"


def test_purchase_receipt_withdraw_doc_type():
    label = resolve_inventory_movement_report_doc_type(
        movement_type="purchase_receipt_withdraw",
        source_doc_type="purchase_receipt_revoke",
        quantity=-3.0,
    )
    assert label == "采购入库撤回"


def test_legacy_purchase_receipt_revoke_not_outbound_qty():
    qty_in, qty_out = resolve_inventory_movement_report_quantities(
        movement_type="other_outbound",
        quantity=-3.0,
        source_doc_type="purchase_receipt_revoke",
    )
    assert qty_in == -3.0
    assert qty_out == 0.0


def test_other_outbound_decrease_stays_outbound():
    qty_in, qty_out = resolve_inventory_movement_report_quantities(
        movement_type="other_outbound",
        quantity=-4.0,
    )
    assert qty_in == 0.0
    assert qty_out == 4.0


def test_sales_delivery_decrease_stays_outbound():
    qty_in, qty_out = resolve_inventory_movement_report_quantities(
        movement_type="sales_delivery",
        quantity=-6.0,
    )
    assert qty_in == 0.0
    assert qty_out == 6.0


def test_sales_delivery_doc_type_label_chinese():
    label = resolve_inventory_movement_report_doc_type(
        movement_type="sales_delivery",
        source_doc_type="sales_delivery",
        quantity=-2.0,
    )
    assert label == "销售出库"


def test_unknown_movement_falls_back_source_doc_label():
    label = resolve_inventory_movement_report_doc_type(
        movement_type="",
        source_doc_type="other_outbound",
        quantity=-1.0,
    )
    assert label == "其他出库"

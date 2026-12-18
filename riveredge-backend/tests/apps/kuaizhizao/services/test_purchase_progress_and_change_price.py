"""采购订单履约页签、已入库禁止变更、变更行价税拆分。"""

from decimal import Decimal
from types import SimpleNamespace

from apps.kuaizhizao.schemas.purchase import PurchaseOrderCreate, PurchaseOrderItemCreate
from apps.kuaizhizao.services.document_action_policy.purchase_order import (
    derive_purchase_order_capabilities,
)
from apps.kuaizhizao.services.document_action_policy.purchase_order_change import (
    derive_purchase_order_change_capabilities,
)
from apps.kuaizhizao.services.document_lifecycle_service import (
    get_purchase_order_lifecycle,
    normalize_purchase_order_progress_stage,
)
from apps.kuaizhizao.services.purchase_order_change_service import (
    _fill_purchase_change_price_split,
)


def _order(status: str = "CONFIRMED", review_status: str = "APPROVED"):
    return SimpleNamespace(status=status, review_status=review_status)


def test_confirmed_without_receipt_stays_confirmed():
    lifecycle = get_purchase_order_lifecycle(_order())
    assert lifecycle["current_stage_name"] == "已确认"


def test_in_progress_without_receipt_stays_confirmed():
    lifecycle = get_purchase_order_lifecycle(_order(status="IN_PROGRESS"))
    assert lifecycle["current_stage_name"] == "已确认"


def test_receipt_notice_is_executing_until_receipt_and_invoice():
    lifecycle = get_purchase_order_lifecycle(
        _order(status="IN_PROGRESS"),
        has_receipt_notice=True,
    )
    assert lifecycle["current_stage_name"] == "执行中"


def test_receipt_complete_with_invoice_progress_is_invoicing():
    lifecycle = get_purchase_order_lifecycle(
        _order(status="IN_PROGRESS"),
        has_purchase_receipt=True,
        receipt_complete=True,
        invoice_amount_progress=40,
        payment_progress=0,
    )
    assert lifecycle["current_stage_name"] == "账款发票"


def test_receipt_complete_without_finance_stays_executing():
    lifecycle = get_purchase_order_lifecycle(
        _order(status="IN_PROGRESS"),
        has_purchase_receipt=True,
        receipt_complete=True,
    )
    assert lifecycle["current_stage_name"] == "执行中"


def test_invoice_and_payment_complete_is_completed_without_rewriting_status():
    order = _order(status="IN_PROGRESS")
    lifecycle = get_purchase_order_lifecycle(
        order,
        has_purchase_receipt=True,
        receipt_complete=True,
        has_purchase_invoice=True,
        invoice_amount_progress=100,
        payment_progress=100,
    )
    assert lifecycle["current_stage_name"] == "已完成"
    assert order.status == "IN_PROGRESS"


def test_progress_stage_names_do_not_swallow_draft():
    assert normalize_purchase_order_progress_stage("已确认") == "已确认"
    assert normalize_purchase_order_progress_stage("草稿") == ""
    assert normalize_purchase_order_progress_stage("待审核") == ""


def test_confirmed_receipt_blocks_create_change():
    caps = derive_purchase_order_capabilities(
        _order(),
        has_items=True,
        has_confirmed_receipt=True,
    )
    assert caps.create_change_order.allowed is False
    assert caps.create_change_order.reason == "purchase_order.create_change.received"


def test_confirmed_receipt_blocks_apply():
    doc = SimpleNamespace(status="AUDITED", review_status="APPROVED", applied_at=None)
    caps = derive_purchase_order_change_capabilities(
        doc,
        source_has_confirmed_receipt=True,
    )
    assert caps.apply.allowed is False
    assert caps.apply.reason == "purchase_order_change.apply.received"


def test_purchase_change_split_keeps_inclusive_delta():
    row = {
        "before_quantity": Decimal("2"),
        "after_quantity": Decimal("2"),
        "before_unit_price": Decimal("113"),
        "after_unit_price": Decimal("226"),
        "before_tax_rate": Decimal("13"),
        "after_tax_rate": Decimal("13"),
    }
    _fill_purchase_change_price_split(row, price_type="tax_inclusive", amount_places=2)
    assert row["before_incl_amount"] == Decimal("226.00")
    assert row["after_incl_amount"] == Decimal("452.00")
    assert row["after_incl_amount"] - row["before_incl_amount"] == Decimal("226.00")
    assert row["before_excl_amount"] < row["before_incl_amount"]


def test_purchase_order_create_accepts_draft_skip_flag():
    payload = PurchaseOrderCreate.model_validate(
        {
            "supplier_id": 1,
            "supplier_name": "供应商",
            "order_date": "2026-12-15",
            "delivery_date": "2026-12-20",
            "skipPostCreateLifecycle": True,
            "items": [
                {
                    "material_id": 1,
                    "material_code": "M1",
                    "material_name": "物料",
                    "ordered_quantity": 1,
                    "unit": "件",
                    "unit_price": 0,
                    "total_price": 0,
                    "tax_rate": 0,
                    "required_date": "2026-12-20",
                }
            ],
        }
    )
    assert payload.skip_post_create_lifecycle is True
    snake = PurchaseOrderCreate.model_validate(
        {
            "supplier_id": 1,
            "supplier_name": "供应商",
            "order_date": "2026-12-15",
            "delivery_date": "2026-12-20",
            "skip_post_create_lifecycle": False,
            "items": [
                PurchaseOrderItemCreate(
                    material_id=1,
                    material_code="M1",
                    material_name="物料",
                    ordered_quantity=Decimal("1"),
                    unit="件",
                    unit_price=Decimal("0"),
                    total_price=Decimal("0"),
                    tax_rate=Decimal("0"),
                    required_date="2026-12-20",
                )
            ],
        }
    )
    assert snake.skip_post_create_lifecycle is False

"""发货通知单显式保存草稿意图（spec 473 / 18-22）。"""

from types import SimpleNamespace

from apps.kuaizhizao.schemas.shipment_notice import ShipmentNoticeCreate
from apps.kuaizhizao.services.document_action_policy.shipment_notice import (
    derive_shipment_notice_capabilities,
)
from apps.kuaizhizao.services.manual_create_auto_lifecycle import (
    explicit_save_draft_requested,
)


def _create_payload(**kwargs) -> ShipmentNoticeCreate:
    data = {
        "sales_order_id": 1,
        "sales_order_code": "SO001",
        "customer_id": 1,
        "customer_name": "客户A",
    }
    data.update(kwargs)
    return ShipmentNoticeCreate.model_validate(data)


def test_shipment_notice_create_accepts_skip_post_create_lifecycle_alias():
    payload = _create_payload(skipPostCreateLifecycle=True)
    assert payload.skip_post_create_lifecycle is True
    assert explicit_save_draft_requested(payload) is True
    dumped = payload.model_dump()
    assert "skip_post_create_lifecycle" not in dumped


def test_shipment_notice_create_without_skip_keeps_legacy_lifecycle():
    payload = _create_payload()
    assert payload.skip_post_create_lifecycle is False
    assert explicit_save_draft_requested(payload) is False


def test_saved_draft_shipment_notice_can_submit_not_notify():
    caps = derive_shipment_notice_capabilities(
        SimpleNamespace(status="草稿", review_status="草稿", warehouse_id=1),
        has_items=True,
        has_warehouse=True,
    )
    assert caps.update.allowed
    assert caps.delete.allowed
    assert caps.submit.allowed
    assert not caps.notify.allowed

"""覆盖 2A（Spec 323 采购退货↔付款退款互链）、3B（Spec 327 收货通知↔来料检验）、1B（Spec 328 销售出库缺应收检测）单测。"""

from __future__ import annotations

import importlib
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from apps.kuaizhizao.models.incoming_inspection import IncomingInspection
from apps.kuaizhizao.schemas.quality import IncomingInspectionCreate, IncomingInspectionResponse
from apps.kuaizhizao.schemas.warehouse import SalesDeliveryWithItemsResponse
from apps.kuaizhizao.services.document_relation_new_service import DocumentRelationNewService
from apps.kuaizhizao.services.warehouse_service import SalesDeliveryService


# ---------- 2A: Spec 323 采购退货 ↔ 付款退款 ----------


def test_relation_model_registry_registers_payment_refund():
    svc = DocumentRelationNewService()
    registry = svc._relation_model_registry()
    if "payment" in registry:
        assert "payment_refund" in registry
        assert registry["payment_refund"] == registry["payment"]


@pytest.mark.asyncio
async def test_enrich_voucher_detail_links_purchase_returns_for_payment_refund():
    from apps.kuaicaiwu.services import finance_voucher_enrichment as mod

    with (
        patch.object(mod, "_list_source_voucher_refs", new=AsyncMock(return_value=[])),
        patch.object(mod, "attach_refund_bank_flow_capabilities", new=AsyncMock()),
        patch.object(mod, "list_partner_statements_for_document", new=AsyncMock(return_value=[])),
        patch(
            "apps.kuaicaiwu.services.return_refund_bridge_service.ReturnRefundBridgeService.list_purchase_returns_for_refund_payment",
            new=AsyncMock(return_value=[{"id": 88, "code": "PR-088", "status": "已退货"}]),
        ),
    ):
        result = await mod.enrich_voucher_detail(
            1,
            {"id": 501, "settlement_type": "refund"},
            kind="payment",
        )

    assert result["linked_source_documents"] == [
        {"source_type": "purchase_return", "id": 88, "code": "PR-088"}
    ]


# ---------- 3B: Spec 327 收货通知 ↔ 来料检验 ----------


def test_incoming_inspection_model_and_schema_have_receipt_notice_fields():
    assert "receipt_notice_id" in IncomingInspection._meta.fields_map
    assert "receipt_notice_code" in IncomingInspection._meta.fields_map

    payload = IncomingInspectionCreate(
        source_type="receipt_notice",
        receipt_notice_id=12,
        receipt_notice_code="RN-20261218-001",
    )
    assert payload.receipt_notice_id == 12
    assert payload.receipt_notice_code == "RN-20261218-001"
    assert "receipt_notice_id" in IncomingInspectionResponse.model_fields
    assert "receipt_notice_code" in IncomingInspectionResponse.model_fields


def test_migration_20261218100000_has_upgrade_and_downgrade():
    mig = importlib.import_module("migrations.models.20261218100000_incoming_inspection_receipt_notice_link")
    assert hasattr(mig, "upgrade")
    assert hasattr(mig, "downgrade")


# ---------- 1B: Spec 328 销售出库缺应收检测 ----------


def test_sales_delivery_detail_schema_defaults_missing_receivable_false():
    assert SalesDeliveryWithItemsResponse.model_fields["missing_receivable"].default is False
    assert SalesDeliveryWithItemsResponse.model_fields["missing_receivable_reason"].default is None


@pytest.mark.asyncio
async def test_evaluate_missing_receivable_false_when_not_delivered():
    svc = SalesDeliveryService()
    delivery = SimpleNamespace(id=1, status="待出库", delivery_code="SD-1", sales_order_id=None)
    missing, reason = await svc._evaluate_missing_receivable(1, delivery)
    assert missing is False
    assert reason is None


@pytest.mark.asyncio
async def test_evaluate_missing_receivable_false_when_invoice_recognition():
    svc = SalesDeliveryService()
    delivery = SimpleNamespace(
        id=2,
        status="已出库",
        delivery_code="SD-2",
        sales_order_id=None,
        revenue_recognition_mode="invoice",
    )
    with (
        patch(
            "apps.kuaizhizao.services.document_recognition.revenue_recognition_from_doc",
            return_value="invoice",
        ),
        patch(
            "apps.kuaizhizao.services.document_recognition.should_auto_receivable_on_sales_delivery",
            return_value=False,
        ),
    ):
        missing, reason = await svc._evaluate_missing_receivable(1, delivery)
    assert missing is False
    assert reason is None


@pytest.mark.asyncio
async def test_evaluate_missing_receivable_true_when_delivered_and_pushable():
    svc = SalesDeliveryService()
    delivery = SimpleNamespace(id=3, status="已出库", delivery_code="SD-3", sales_order_id=None)
    with (
        patch(
            "apps.kuaizhizao.services.document_recognition.revenue_recognition_from_doc",
            return_value="delivery",
        ),
        patch(
            "apps.kuaizhizao.services.document_recognition.should_auto_receivable_on_sales_delivery",
            return_value=True,
        ),
        patch(
            "apps.kuaicaiwu.services.receivable_pull_service.ReceivablePullService.preview_pull_from_sales_delivery",
            new=AsyncMock(
                return_value={
                    "has_blocking_issues": False,
                    "items": [{"max_push_quantity": 1200.0}],
                }
            ),
        ),
    ):
        missing, reason = await svc._evaluate_missing_receivable(1, delivery)
    assert missing is True
    assert reason


@pytest.mark.asyncio
async def test_evaluate_missing_receivable_graceful_fallback_on_error():
    svc = SalesDeliveryService()
    delivery = SimpleNamespace(id=4, status="已出库", delivery_code="SD-4", sales_order_id=None)
    with (
        patch(
            "apps.kuaizhizao.services.document_recognition.revenue_recognition_from_doc",
            return_value="delivery",
        ),
        patch(
            "apps.kuaizhizao.services.document_recognition.should_auto_receivable_on_sales_delivery",
            return_value=True,
        ),
        patch(
            "apps.kuaicaiwu.services.receivable_pull_service.ReceivablePullService.preview_pull_from_sales_delivery",
            new=AsyncMock(side_effect=ImportError("kuaicaiwu unavailable")),
        ),
    ):
        missing, reason = await svc._evaluate_missing_receivable(1, delivery)
    assert missing is False
    assert reason is None

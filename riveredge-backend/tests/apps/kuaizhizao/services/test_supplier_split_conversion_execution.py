"""按供应商拆多张采购订单后的逐张独立执行回归（内存桩，不依赖数据库）。"""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from apps.kuaizhizao.models.purchase_order import PurchaseOrderItem
from apps.kuaizhizao.services.purchase_inquiry_service import PurchaseInquiryService
from apps.kuaizhizao.services.purchase_requisition_service import PurchaseRequisitionService
from infra.exceptions.exceptions import BusinessLogicError


class _FakeTx:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


class _Await:
    def __init__(self, value):
        self._value = value

    def __await__(self):
        async def _run():
            return self._value

        return _run().__await__()


class _Q:
    def __init__(self, rows):
        self._rows = list(rows or [])

    def all(self):
        return _Await(list(self._rows))

    def order_by(self, *_fields):
        return self

    def select_for_update(self):
        return self


@pytest.mark.asyncio
async def test_requisition_split_conversion_continues_after_one_order_failure():
    svc = PurchaseRequisitionService()
    plan_cls = svc._RequisitionPoPlan
    plans = [
        plan_cls(
            po_create=SimpleNamespace(),
            supplier_id=5,
            conversions=[(SimpleNamespace(id=21, requisition_id=7), Decimal("1"))],
            requisition_ids=[7],
        ),
        plan_cls(
            po_create=SimpleNamespace(),
            supplier_id=8,
            conversions=[(SimpleNamespace(id=22, requisition_id=7), Decimal("2"))],
            requisition_ids=[7],
        ),
    ]
    create_mock = AsyncMock(
        side_effect=[
            BusinessLogicError("第一张创建失败"),
            SimpleNamespace(id=902, order_code="PO-902"),
        ]
    )
    svc.purchase_service = SimpleNamespace(create_purchase_order=create_mock)

    with (
        patch.object(
            svc,
            "plan_purchase_orders_from_requisition_convert",
            AsyncMock(return_value=plans),
        ),
        patch(
            "apps.kuaizhizao.services.purchase_requisition_service.in_transaction",
            lambda: _FakeTx(),
        ),
        patch.object(PurchaseOrderItem, "filter", lambda **kw: _Q([])),
        patch.object(
            svc,
            "finalize_requisition_items_after_purchase_order_created",
            AsyncMock(return_value=[]),
        ) as finalize_mock,
    ):
        result = await svc.convert_selected_items_to_purchase_orders(1, [21, 22], 9)

    assert create_mock.await_count == 2
    assert finalize_mock.await_count == 1
    assert result["success"] is False
    assert result["partial_success"] is True
    assert result["purchase_orders"] == [
        {
            "supplier_id": 8,
            "requisition_ids": [7],
            "requisition_item_ids": [22],
            "success": True,
            "purchase_order_id": 902,
            "purchase_order_code": "PO-902",
        }
    ]
    assert result["failed_purchase_orders"] == [
        {
            "supplier_id": 5,
            "requisition_ids": [7],
            "requisition_item_ids": [21],
            "success": False,
            "error": "第一张创建失败",
        }
    ]
    assert [row["success"] for row in result["purchase_order_results"]] == [False, True]


@pytest.mark.asyncio
async def test_inquiry_split_conversion_continues_after_one_order_failure():
    svc = PurchaseInquiryService()
    plan_cls = svc._InquiryPoPlan
    plans = [
        plan_cls(
            po_create=SimpleNamespace(),
            supplier_id=5,
            inquiry_item_ids=[31],
            inquiry_ids=[1],
        ),
        plan_cls(
            po_create=SimpleNamespace(),
            supplier_id=8,
            inquiry_item_ids=[32],
            inquiry_ids=[1],
        ),
    ]
    create_mock = AsyncMock(
        side_effect=[
            BusinessLogicError("第一张创建失败"),
            SimpleNamespace(id=903, order_code="PO-903"),
        ]
    )
    svc.purchase_service = SimpleNamespace(create_purchase_order=create_mock)

    with (
        patch(
            "apps.kuaizhizao.services.purchase_inquiry_service.in_transaction",
            lambda: _FakeTx(),
        ),
        patch(
            "apps.kuaizhizao.services.purchase_inquiry_service.BusinessConfigService"
        ) as config_cls,
        patch.object(PurchaseOrderItem, "filter", lambda **kw: _Q([])),
        patch.object(
            svc,
            "finalize_inquiry_items_after_purchase_order_created",
            AsyncMock(),
        ) as finalize_mock,
    ):
        config_cls.return_value.get_push_default_mode = AsyncMock(return_value="draft")
        execution = await svc._execute_inquiry_po_plans(1, plans, 9)

    assert create_mock.await_count == 2
    assert finalize_mock.await_count == 1
    assert execution["purchase_orders"] == [
        {
            "supplier_id": 8,
            "inquiry_ids": [1],
            "inquiry_item_ids": [32],
            "success": True,
            "purchase_order_id": 903,
            "purchase_order_code": "PO-903",
        }
    ]
    assert execution["failed_purchase_orders"] == [
        {
            "supplier_id": 5,
            "inquiry_ids": [1],
            "inquiry_item_ids": [31],
            "success": False,
            "error": "第一张创建失败",
        }
    ]
    assert [row["success"] for row in execution["purchase_order_results"]] == [False, True]


@pytest.mark.asyncio
async def test_inquiry_finalize_recalculates_source_requisition_status():
    from apps.kuaizhizao.models.purchase_inquiry import PurchaseInquiry, PurchaseInquiryItem
    from apps.kuaizhizao.models.purchase_requisition import PurchaseRequisition, PurchaseRequisitionItem

    def row(**attrs):
        updates = attrs.pop("updates", {})

        def update_from_dict(values):
            updates.update(values)
            return SimpleNamespace(save=AsyncMock())

        return SimpleNamespace(updates=updates, update_from_dict=update_from_dict, **attrs)

    inquiry_item = row(
        id=31,
        inquiry_id=41,
        source_requisition_item_id=21,
        awarded_supplier_id=5,
    )
    inquiry = SimpleNamespace(id=41, inquiry_code="INQ-41", inquiry_name="询价41")
    pr_item = row(
        id=21,
        requisition_id=7,
        purchase_order_id=None,
        purchase_order_item_id=None,
    )
    req = SimpleNamespace(id=7, status="草稿")
    po_item = SimpleNamespace(id=91, source_type="PurchaseInquiry", source_id=31)
    recalc_mock = AsyncMock()

    with (
        patch.object(PurchaseInquiryItem, "filter", lambda **_kw: _Q([inquiry_item])),
        patch.object(PurchaseInquiry, "filter", lambda **_kw: _Q([inquiry])),
        patch.object(PurchaseOrderItem, "filter", lambda **_kw: _Q([])),
        patch.object(PurchaseRequisitionItem, "get_or_none", new=AsyncMock(return_value=pr_item)),
        patch.object(PurchaseRequisition, "filter", lambda **_kw: _Q([req])),
        patch(
            "apps.kuaizhizao.services.document_relation_new_service.DocumentRelationNewService.create_relation",
            new=AsyncMock(),
        ),
        patch.object(
            PurchaseInquiryService,
            "_refresh_inquiry_statuses_after_po_links",
            new=AsyncMock(),
        ),
        patch.object(
            PurchaseRequisitionService,
            "_recalc_conversion_status",
            new=recalc_mock,
        ),
    ):
        await PurchaseInquiryService().finalize_inquiry_items_after_purchase_order_created(
            tenant_id=1,
            purchase_order_id=901,
            purchase_order_code="PO-901",
            po_items=[po_item],
            inquiry_item_ids=[31],
            created_by=9,
        )

    recalc_mock.assert_awaited_once_with(1, req)


def test_inquiry_finalize_validation_rejects_over_occupied_line():
    items = [SimpleNamespace(id=31, quantity=Decimal("10"), material_code="M-31", material_name="物料31")]
    po_items = [SimpleNamespace(source_type="PurchaseInquiry", source_id=31, ordered_quantity=Decimal("4"))]
    with pytest.raises(BusinessLogicError, match="询价行可转数量不足"):
        PurchaseInquiryService._assert_inquiry_lines_open_for_po_finalize(
            items,
            po_items,
            {31: Decimal("7")},
        )


def test_inquiry_finalize_validation_allows_latest_remaining_quantity():
    items = [SimpleNamespace(id=31, quantity=Decimal("10"), material_code="M-31", material_name="物料31")]
    po_items = [SimpleNamespace(source_type="PurchaseInquiry", source_id=31, ordered_quantity=Decimal("3"))]
    PurchaseInquiryService._assert_inquiry_lines_open_for_po_finalize(
        items,
        po_items,
        {31: Decimal("7")},
    )


def test_inquiry_finalize_validation_rejects_duplicate_source_lines_in_same_order():
    items = [SimpleNamespace(id=31, quantity=Decimal("10"), material_code="M-31", material_name="物料31")]
    po_items = [
        SimpleNamespace(source_type="PurchaseInquiry", source_id=31, ordered_quantity=Decimal("1")),
        SimpleNamespace(source_type="PurchaseInquiry", source_id=31, ordered_quantity=Decimal("1")),
    ]
    with pytest.raises(BusinessLogicError, match="重复引用询价行"):
        PurchaseInquiryService._assert_inquiry_lines_open_for_po_finalize(items, po_items, {})


@pytest.mark.asyncio
async def test_inquiry_finalize_skips_handoff_line_deleted_from_po_form():
    from apps.kuaizhizao.models.purchase_inquiry import PurchaseInquiry, PurchaseInquiryItem
    from apps.kuaizhizao.models.purchase_requisition import PurchaseRequisitionItem

    def row(**attrs):
        updates = attrs.pop("updates", {})

        def update_from_dict(values):
            updates.update(values)
            return SimpleNamespace(save=AsyncMock())

        return SimpleNamespace(updates=updates, update_from_dict=update_from_dict, **attrs)

    inquiry_item = row(
        id=31,
        inquiry_id=41,
        source_requisition_item_id=21,
        awarded_supplier_id=5,
    )
    inquiry = SimpleNamespace(id=41, inquiry_code="INQ-41", inquiry_name="询价41")
    pr_item = row(id=21, requisition_id=7, purchase_order_id=None, purchase_order_item_id=None)

    with (
        patch.object(PurchaseInquiryItem, "filter", lambda **_kw: _Q([inquiry_item])),
        patch.object(PurchaseInquiry, "filter", lambda **_kw: _Q([inquiry])),
        patch.object(PurchaseOrderItem, "filter", lambda **_kw: _Q([])),
        patch.object(PurchaseRequisitionItem, "get_or_none", new=AsyncMock(return_value=pr_item)),
        patch.object(
            PurchaseInquiryService,
            "_refresh_inquiry_statuses_after_po_links",
            new=AsyncMock(),
        ),
    ):
        await PurchaseInquiryService().finalize_inquiry_items_after_purchase_order_created(
            tenant_id=1,
            purchase_order_id=901,
            purchase_order_code="PO-901",
            po_items=[],
            inquiry_item_ids=[31],
            created_by=9,
        )

    assert "purchase_order_id" not in inquiry_item.updates
    assert "purchase_order_item_id" not in inquiry_item.updates
    assert pr_item.updates == {}


@pytest.mark.asyncio
async def test_sync_inquiry_item_po_links_clears_deleted_downstream_link():
    from apps.kuaizhizao.models.purchase_inquiry import PurchaseInquiry, PurchaseInquiryItem

    def row(**attrs):
        updates = attrs.pop("updates", {})

        def update_from_dict(values):
            updates.update(values)
            return SimpleNamespace(save=AsyncMock())

        return SimpleNamespace(updates=updates, update_from_dict=update_from_dict, **attrs)

    inquiry_item = row(
        id=31,
        inquiry_id=41,
        source_requisition_item_id=None,
        purchase_order_id=901,
        purchase_order_item_id=91,
    )
    inquiry = SimpleNamespace(id=41)
    refresh_mock = AsyncMock()

    with (
        patch.object(PurchaseInquiryItem, "filter", lambda **_kw: _Q([inquiry_item])),
        patch.object(PurchaseOrderItem, "filter", lambda **_kw: _Q([])),
        patch.object(PurchaseInquiry, "filter", lambda **_kw: _Q([inquiry])),
        patch.object(
            PurchaseInquiryService,
            "_refresh_inquiry_statuses_after_po_links",
            new=refresh_mock,
        ),
    ):
        await PurchaseInquiryService().sync_inquiry_item_po_links(
            1, [31], operator_id=9
        )

    assert inquiry_item.updates == {
        "purchase_order_id": None,
        "purchase_order_item_id": None,
        "updated_by": 9,
    }
    refresh_mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_sync_inquiry_item_po_links_relinks_to_live_downstream_row():
    from apps.kuaizhizao.models.purchase_inquiry import PurchaseInquiry, PurchaseInquiryItem
    from apps.kuaizhizao.models.purchase_order import PurchaseOrder

    class _ValuesQ:
        def __init__(self, values):
            self._values = values

        def values_list(self, *_args, **_kwargs):
            return _Await(list(self._values))

    def row(**attrs):
        updates = attrs.pop("updates", {})

        def update_from_dict(values):
            updates.update(values)
            return SimpleNamespace(save=AsyncMock())

        return SimpleNamespace(updates=updates, update_from_dict=update_from_dict, **attrs)

    inquiry_item = row(
        id=31,
        inquiry_id=41,
        source_requisition_item_id=None,
        purchase_order_id=901,
        purchase_order_item_id=91,
    )
    live_po_item = SimpleNamespace(
        id=92,
        order_id=902,
        source_type="PurchaseInquiry",
        source_id=31,
    )
    inquiry = SimpleNamespace(id=41)

    with (
        patch.object(PurchaseInquiryItem, "filter", lambda **_kw: _Q([inquiry_item])),
        patch.object(PurchaseOrderItem, "filter", lambda **_kw: _Q([live_po_item])),
        patch.object(PurchaseOrder, "filter", lambda **_kw: _ValuesQ([902])),
        patch.object(PurchaseInquiry, "filter", lambda **_kw: _Q([inquiry])),
        patch.object(
            PurchaseInquiryService,
            "_refresh_inquiry_statuses_after_po_links",
            new=AsyncMock(),
        ),
    ):
        await PurchaseInquiryService().sync_inquiry_item_po_links(
            1, [31], operator_id=9
        )

    assert inquiry_item.updates == {
        "purchase_order_id": 902,
        "purchase_order_item_id": 92,
        "updated_by": 9,
    }


@pytest.mark.asyncio
async def test_purchase_order_edit_validation_rejects_requisition_line_occupied_by_other_order():
    from apps.kuaizhizao.models.purchase_requisition import PurchaseRequisitionItem
    from apps.kuaizhizao.services.purchase_service import (
        _assert_purchase_order_source_lines_open_for_edit,
    )

    rows = [SimpleNamespace(id=21, quantity=Decimal("10"))]
    items = [
        SimpleNamespace(
            source_type="purchase_requisition",
            source_id=21,
            ordered_quantity=Decimal("1"),
        )
    ]
    with (
        patch.object(PurchaseRequisitionItem, "filter", lambda **_kw: _Q(rows)),
        patch(
            "apps.kuaizhizao.services.downstream_draft_occupancy.occupied_purchase_order_qty_by_requisition_item_ids",
            new=AsyncMock(return_value=({21: Decimal("2")}, {})),
        ),
        pytest.raises(BusinessLogicError, match="已被其他采购订单占用"),
    ):
        await _assert_purchase_order_source_lines_open_for_edit(1, 901, items)


@pytest.mark.asyncio
async def test_purchase_order_edit_validation_rejects_inquiry_line_over_remaining():
    from apps.kuaizhizao.models.purchase_inquiry import PurchaseInquiryItem
    from apps.kuaizhizao.services.purchase_service import (
        _assert_purchase_order_source_lines_open_for_edit,
    )

    rows = [
        SimpleNamespace(
            id=31,
            quantity=Decimal("10"),
            material_code="M-31",
            material_name="物料31",
        )
    ]
    items = [
        SimpleNamespace(
            source_type="PurchaseInquiry",
            source_id=31,
            ordered_quantity=Decimal("4"),
        )
    ]
    with (
        patch.object(PurchaseInquiryItem, "filter", lambda **_kw: _Q(rows)),
        patch.object(
            PurchaseInquiryService,
            "_occupied_purchase_order_qty_by_inquiry_item_ids",
            new=AsyncMock(return_value=({31: Decimal("7")}, {})),
        ),
        patch.object(PurchaseInquiryService, "__init__", lambda self: None),
        pytest.raises(BusinessLogicError, match="询价行可转数量不足"),
    ):
        await _assert_purchase_order_source_lines_open_for_edit(1, 901, items)

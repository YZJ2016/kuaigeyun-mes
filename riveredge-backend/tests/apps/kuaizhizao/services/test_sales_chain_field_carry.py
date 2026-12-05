"""销售链字段随单携带（内存桩，不依赖数据库）。

批次 1 流转修复的回归：订单评审→销售订单带行税率/行交期/行号/附件；发货通知建单把价格类型落到头上、
把税率落到行上；报价/合同→销售订单带汇率、行号与附件；变更单生效不再把新增行税率写死 0、
改行税率回写订单行、行号续编；销售退货确认按行退货仓过账，不再读表头仓。

批次 1 建议项：评审单价格口径（价类/币种/汇率）与行双计量、往来料号随单带到销售订单；
变更单副数量变化单独成一类并在生效时回写订单行。
"""

from __future__ import annotations

import asyncio
from contextlib import ExitStack
from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any, List, Optional
from unittest.mock import AsyncMock, patch

import pytest

from apps.kuaizhizao.constants.order_change import OrderChangeApplyStatus, OrderChangeLineType
from apps.kuaizhizao.models.quotation import Quotation
from apps.kuaizhizao.models.quotation_item import QuotationItem
from apps.kuaizhizao.models.sales_order import SalesOrder
from apps.kuaizhizao.models.sales_order_change_order import SalesOrderChangeOrder
from apps.kuaizhizao.models.sales_order_item import SalesOrderItem
from apps.kuaizhizao.models.sales_review import SalesReview
from apps.kuaizhizao.models.sales_review_item import SalesReviewItem
from apps.kuaizhizao.models.shipment_notice import ShipmentNotice
from apps.kuaizhizao.models.shipment_notice_item import ShipmentNoticeItem
from apps.kuaizhizao.schemas.shipment_notice import ShipmentNoticeCreate, ShipmentNoticeItemCreate
from apps.kuaizhizao.services.quotation_service import QuotationService
from apps.kuaizhizao.services.sales_contract_service import SalesContractService
from apps.kuaizhizao.services.sales_order_change_service import SalesOrderChangeService
from apps.kuaizhizao.services.sales_order_service import SalesOrderService
from apps.kuaizhizao.services.sales_review_service import SalesReviewService
from apps.kuaizhizao.services.shipment_notice_service import ShipmentNoticeService


class _Await:
    """把现成值包装成可 await 的查询结果。"""

    def __init__(self, value: Any):
        self._value = value

    def __await__(self):
        async def _run():
            return self._value

        return _run().__await__()


class _FakeTx:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


class _Q:
    """最小的 filter() 替身：自身可 await，all/count/update/values_list/order_by 都返回给定行。"""

    def __init__(self, rows: Optional[List[Any]] = None):
        self._rows = list(rows or [])

    def __await__(self):
        return _Await(list(self._rows)).__await__()

    def all(self):
        return _Await(list(self._rows))

    def count(self):
        return _Await(len(self._rows))

    def update(self, **kwargs):
        return _Await(None)

    def values_list(self, *fields, flat=False):
        field = fields[0]
        return _Await([r[field] if isinstance(r, dict) else getattr(r, field) for r in self._rows])

    def order_by(self, *a, **k):
        return self

    def delete(self):
        return _Await(None)


def _query(rows: Optional[List[Any]] = None) -> _Q:
    return _Q(rows)


def _has_live_sales_order_link_stub(*args, **kwargs):
    return False


# ---------------------------------------------------------------- 订单评审 → 销售订单

def _review_row() -> SimpleNamespace:
    return SimpleNamespace(
        id=7,
        review_code="PS001",
        status="passed",
        sales_order_id=None,
        delivery_date=date(2026, 12, 20),
        customer_id=1,
        customer_name="甲客户",
        customer_contact=None,
        customer_phone=None,
        total_quantity=Decimal("1"),
        salesman_id=5,
        salesman_name="销售员",
        delivery_location="上海",
        transport_method="汽运",
        payment_cycle=None,
        settlement_method="月结30",
        remarks=None,
        attachments=[{"name": "评审附件.pdf"}],
        project_name="项目甲",
        quotation_id=None,
        # 价格口径读评审单表头（评审由报价带入或建单时填写），下推订单不再写死
        price_type="tax_exclusive",
        currency_code="USD",
        exchange_rate=Decimal("7.1000"),
    )


def _review_items() -> List[SimpleNamespace]:
    return [
        SimpleNamespace(
            id=101,
            line_no=1,
            material_id=10,
            material_code="M10",
            material_name="物料十",
            material_spec=None,
            material_model="X10",
            partner_material_code="C-10",
            partner_material_name="客户料名",
            material_unit="件",
            quantity=Decimal("2"),
            unit_price=Decimal("100"),
            tax_rate=Decimal("13"),
            amount=Decimal("200"),
            delivery_date=date(2026, 12, 15),
            tech_requirements=None,
            notes="行备注",
            aux_quantity=Decimal("20"),
            aux_unit="箱",
            unit_conversion_rate=Decimal("10"),
        )
    ]


def _build_order_from_review(items: List[SimpleNamespace]):
    preview = SimpleNamespace(can_push=True, blocking_reason=None)

    with patch.object(
        SalesReviewService, "preview_push_to_sales_order", new=AsyncMock(return_value=preview)
    ), patch.object(
        SalesReview, "get", new=AsyncMock(return_value=_review_row())
    ), patch.object(
        SalesReviewItem, "filter", return_value=_query(items)
    ):
        return asyncio.run(
            SalesReviewService().build_sales_order_create_from_sales_review(1, 7)
        )


def test_review_to_order_carries_line_tax_date_line_no_and_attachments():
    _row, _items, so_create = _build_order_from_review(_review_items())

    line = so_create.items[0]
    assert line.tax_rate == Decimal("13"), "税率读评审行，不再写死 0"
    assert line.delivery_date == date(2026, 12, 15), "行交期读评审行，不再退化成表头交期"
    assert line.line_no == 1
    assert so_create.delivery_date == date(2026, 12, 20)
    assert so_create.attachments == [{"name": "评审附件.pdf"}]
    # 价格口径与行双计量 / 往来料号随评审带到订单
    assert so_create.price_type == "tax_exclusive", "价类读评审单表头，不再写死含税"
    assert so_create.currency_code == "USD" and so_create.exchange_rate == Decimal("7.1000")
    assert line.aux_quantity == Decimal("20") and line.aux_unit == "箱"
    assert line.unit_conversion_rate == Decimal("10")
    assert line.material_model == "X10"
    assert line.partner_material_code == "C-10" and line.partner_material_name == "客户料名"


def test_review_items_persist_dual_quantity_snapshot_and_amount_by_price_type():
    """评审行落库：副数量三字段、客户料号/型号快照都写进行；行金额按表头价类
    （不含税存未税金额，含税存价税合计）。"""
    created: List[dict] = []

    async def _create(**kwargs):
        created.append(kwargs)
        return SimpleNamespace(id=len(created))

    async def _no_snapshots(tenant_id, **kwargs):
        return {}

    from apps.kuaizhizao.schemas.sales_review import SalesReviewItemCreate, SalesReviewUpdate
    from apps.kuaizhizao.utils.sales_price_amount import stored_sales_line_amount

    with patch.object(
        SalesReview, "get_or_none", new=AsyncMock(return_value=SimpleNamespace(customer_id=1))
    ), patch.object(
        SalesReviewItem, "filter", return_value=_query([])
    ), patch.object(
        SalesReviewItem, "create", new=_create
    ), patch(
        "apps.kuaizhizao.utils.document_line_material_snapshot.resolve_line_material_snapshots",
        new=_no_snapshots,
    ):
        row = SalesReviewItemCreate(
            material_id=10, material_code="M10", material_name="物料十", material_unit="件",
            quantity=Decimal("2"), unit_price=Decimal("100"), tax_rate=Decimal("13"),
            material_model="X10", partner_material_code="C-10", partner_material_name="客户料名",
            aux_quantity=Decimal("20"), aux_unit="箱", unit_conversion_rate=Decimal("10"),
        )
        total_qty, total_amt = asyncio.run(
            SalesReviewService()._replace_items(
                1, 7, [row], created_by=1, price_type="tax_exclusive"
            )
        )

    line = created[0]
    assert line["aux_quantity"] == Decimal("20") and line["aux_unit"] == "箱"
    assert line["unit_conversion_rate"] == Decimal("10")
    assert line["material_model"] == "X10"
    assert line["partner_material_code"] == "C-10" and line["partner_material_name"] == "客户料名"
    assert total_qty == Decimal("2")
    # 不含税：金额 = 2 × 100（未税），而不是价税合计 226
    assert total_amt == stored_sales_line_amount(
        Decimal("2"), Decimal("100"), Decimal("13"), "tax_exclusive"
    ).quantize(Decimal("0.0001"))
    assert total_amt == Decimal("200.0000")

    # 价类字段进 schema：非法值直接拒绝，不静默归一
    import pydantic

    with pytest.raises(pydantic.ValidationError):
        SalesReviewUpdate(price_type="half_tax")


def test_sales_change_diff_tracks_aux_quantity_change():
    """变更行 diff：副数量变化单独成一类变更；原单行没启用副数量时不允许变更副数量。"""
    from apps.kuaizhizao.services.order_change.helpers import (
        diff_sales_item,
        item_has_change_content,
        optional_decimals_differ,
    )

    src = SimpleNamespace(
        material_code="M10", order_quantity=Decimal("100"), unit_price=Decimal("5"),
        delivery_date=None, delivered_quantity=Decimal("0"), aux_quantity=Decimal("1000"),
    )
    change_type, diff = diff_sales_item(
        src, None, None, None, after_aux_quantity=Decimal("800")
    )
    assert change_type == OrderChangeLineType.AUX_QUANTITY.value
    assert diff["before_aux_quantity"] == Decimal("1000")
    assert diff["after_aux_quantity"] == Decimal("800")
    # 没传副数量：沿用原值，不算副数量变更
    _type, diff = diff_sales_item(src, Decimal("80"), None, None)
    assert diff["after_aux_quantity"] == Decimal("1000")
    assert optional_decimals_differ(diff["after_aux_quantity"], diff["before_aux_quantity"]) is False

    without_aux = SimpleNamespace(
        material_code="M11", order_quantity=Decimal("1"), unit_price=Decimal("5"),
        delivery_date=None, delivered_quantity=Decimal("0"), aux_quantity=None,
    )
    from infra.exceptions.exceptions import BusinessLogicError

    with pytest.raises(BusinessLogicError):
        diff_sales_item(without_aux, None, None, None, after_aux_quantity=Decimal("1"))

    # 仅副数量变化也算实质变更内容（变更单不能存成「无变更」）
    assert item_has_change_content(
        SimpleNamespace(
            change_type="QUANTITY", delta_amount=Decimal("0"),
            before_quantity=Decimal("1"), after_quantity=Decimal("1"),
            before_unit_price=Decimal("5"), after_unit_price=Decimal("5"),
            before_delivery_date=None, after_delivery_date=None,
            before_aux_quantity=Decimal("10"), after_aux_quantity=Decimal("8"),
        )
    ) is True


def test_review_to_order_line_without_date_uses_order_delivery_date():
    items = _review_items()
    items[0].delivery_date = None

    _row, _items, so_create = _build_order_from_review(items)

    assert so_create.items[0].delivery_date == date(2026, 12, 20)


# ---------------------------------------------------------------- 发货通知建单

def test_notice_create_puts_price_type_on_header_and_tax_rate_on_lines():
    order = SimpleNamespace(
        id=3, price_type="tax_exclusive", currency_code="CNY", exchange_rate=Decimal("1")
    )
    order_line = SimpleNamespace(id=21, tax_rate=Decimal("13"))
    line_created: List[dict] = []
    notice_row = SimpleNamespace(
        id=5,
        tenant_id=1,
        notice_code="SN1",
        sales_order_id=3,
        sales_order_code="SO1",
        customer_id=1,
        customer_name="甲客户",
        customer_contact=None,
        customer_phone=None,
        warehouse_id=None,
        warehouse_name=None,
        planned_ship_date=None,
        shipping_address=None,
        status="待发货",
        review_status="草稿",
        notified_at=None,
        sales_delivery_id=None,
        sales_delivery_code=None,
        related_sales_delivery_ids=None,
        total_quantity=0,
        total_amount=0,
        currency_code="CNY",
        exchange_rate=Decimal("1"),
        price_type=None,
        notes=None,
        attachments=None,
        lifecycle=None,
        capabilities=None,
        created_by=1,
        created_by_name="制单",
        updated_by=1,
        updated_by_name="制单",
        created_at=datetime(2026, 12, 5, 9, 0, 0),
        updated_at=datetime(2026, 12, 5, 9, 0, 0),
    )

    async def _create_line(**kwargs):
        line_created.append(kwargs)
        return SimpleNamespace(id=len(line_created))

    header_create = AsyncMock(return_value=notice_row)
    payload = ShipmentNoticeCreate(
        sales_order_id=3,
        sales_order_code="SO1",
        customer_id=1,
        customer_name="甲客户",
        items=[
            # 第一行不传税率：从来源订单行带过来落在行上；第二行显式传 9：用传的
            ShipmentNoticeItemCreate(
                material_id=10, material_code="M10", material_name="物料十", material_unit="件",
                notice_quantity=2, unit_price=100, sales_order_item_id=21,
            ),
            ShipmentNoticeItemCreate(
                material_id=11, material_code="M11", material_name="物料十一", material_unit="件",
                notice_quantity=1, unit_price=50, tax_rate=9, sales_order_item_id=21,
            ),
        ],
    )

    with patch(
        "infra.services.business_config_service.BusinessConfigService.check_node_enabled",
        new=AsyncMock(return_value=True),
    ), patch.object(
        SalesOrder, "get_or_none", new=AsyncMock(return_value=order)
    ), patch.object(
        ShipmentNotice, "get_or_none", new=AsyncMock(return_value=None)
    ), patch.object(
        ShipmentNotice, "create", new=header_create
    ), patch.object(
        ShipmentNotice, "get", new=AsyncMock(return_value=notice_row)
    ), patch.object(
        ShipmentNotice, "filter", return_value=_query()
    ), patch.object(
        ShipmentNoticeItem, "create", new=_create_line
    ), patch.object(
        SalesOrderItem, "filter", return_value=_query([order_line])
    ), patch(
        "apps.kuaizhizao.utils.document_line_material_snapshot.enrich_line_dicts_with_partner_snapshots",
        new=AsyncMock(side_effect=lambda tenant_id, **kwargs: list(kwargs["lines"])),
    ), patch(
        "apps.kuaizhizao.services.manual_create_auto_lifecycle.apply_manual_create_auto_submit",
        new=AsyncMock(return_value=False),
    ), patch(
        "apps.kuaizhizao.services.shipment_notice_service.in_transaction",
        new=lambda *a, **k: _FakeTx(),
    ), patch.object(
        ShipmentNoticeService, "generate_code", new=AsyncMock(return_value="SN1")
    ), patch.object(
        ShipmentNoticeService, "get_user_info", new=AsyncMock(return_value={"id": 1, "name": "制单"})
    ), patch.object(
        ShipmentNoticeService, "_enrich_notice_response",
        new=AsyncMock(return_value="ok"),
    ):
        asyncio.run(ShipmentNoticeService().create_shipment_notice(1, payload, created_by=1))

    assert header_create.await_args.kwargs["price_type"] == "tax_exclusive", "价格类型从订单带到通知头"
    first, second = line_created[0], line_created[1]
    assert first["tax_rate"] == Decimal("13") and first["line_no"] == 1
    assert second["tax_rate"] == Decimal("9") and second["line_no"] == 2


def test_notice_line_amount_uses_row_gift_flag_and_row_tax():
    gross = ShipmentNoticeService._shipment_notice_line_amount(
        Decimal("10"), Decimal("11.30"), tax_rate=Decimal("13"), price_type="tax_inclusive"
    )
    assert gross == Decimal("113.00")
    gift = ShipmentNoticeService._shipment_notice_line_amount(
        Decimal("10"), Decimal("11.30"), tax_rate=Decimal("13"), price_type="tax_inclusive", is_gift=True
    )
    assert gift == Decimal("0")


# ---------------------------------------------------------------- 报价单 → 销售订单

def _quotation_row() -> SimpleNamespace:
    return SimpleNamespace(
        id=4,
        quotation_code="Q1",
        quotation_series_code="Q1",
        quotation_date=date(2026, 12, 1),
        delivery_date=date(2026, 12, 18),
        customer_id=1,
        customer_name="甲客户",
        customer_contact=None,
        customer_phone=None,
        price_type="tax_inclusive",
        salesman_id=5,
        salesman_name="销售员",
        shipping_address="上海",
        shipping_method="汽运",
        payment_terms="月结30",
        currency_code="USD",
        exchange_rate=Decimal("7.1000"),
        notes=None,
        attachments=[{"name": "报价附件.pdf"}],
        total_amount=Decimal("226"),
        discount_amount=Decimal("0"),
        sales_order_id=None,
        contract_id=None,
        sales_review_id=None,
    )


def _quotation_items() -> List[SimpleNamespace]:
    return [
        SimpleNamespace(
            id=31, line_no=1, material_id=10, material_code="M10", material_name="物料十",
            material_spec=None, material_model=None, material_unit="件", quote_quantity=Decimal("2"),
            unit_price=Decimal("100"), tax_rate=Decimal("13"), total_amount=Decimal("226"),
            delivery_date=date(2026, 12, 15), notes="行备注", attachments=[{"name": "行附件.pdf"}],
            partner_material_code="C-10", partner_material_name="客户料名", variant_attributes=None,
            is_gift=False, gift_ref_unit_price=None,
            aux_quantity=Decimal("20"), aux_unit="箱", unit_conversion_rate=Decimal("10"),
        )
    ]


def test_quotation_to_order_carries_exchange_rate_line_no_and_attachments():
    with patch.object(
        QuotationService, "_detach_quotation_if_downstream_sales_order_deleted", new=AsyncMock()
    ), patch.object(
        QuotationService, "_detach_quotation_if_contract_deleted", new=AsyncMock()
    ), patch.object(
        QuotationService, "_detach_quotation_if_sales_review_deleted", new=AsyncMock()
    ), patch.object(
        Quotation, "get_or_none", new=AsyncMock(return_value=_quotation_row())
    ), patch.object(
        Quotation, "get", new=AsyncMock(return_value=_quotation_row())
    ), patch.object(
        QuotationService, "_heal_series_live_latest", new=AsyncMock(return_value=None)
    ), patch.object(
        QuotationService, "_quotation_conversion_downstream_missing", new=AsyncMock(return_value=False)
    ), patch.object(
        QuotationService, "_quotation_contract_downstream_missing", new=AsyncMock(return_value=False)
    ), patch.object(
        QuotationService, "_quotation_sales_review_downstream_missing", new=AsyncMock(return_value=False)
    ), patch.object(
        QuotationService, "_assert_quotation_capability", new=AsyncMock()
    ), patch.object(
        QuotationItem, "filter", return_value=_query(_quotation_items())
    ):
        _row, _used, so_create = asyncio.run(
            QuotationService().build_sales_order_create_from_quotation(1, 4)
        )

    assert so_create.exchange_rate == Decimal("7.1000")
    assert so_create.currency_code == "USD"
    assert so_create.attachments == [{"name": "报价附件.pdf"}]
    line = so_create.items[0]
    assert line.line_no == 1
    assert line.attachments == [{"name": "行附件.pdf"}]
    # 报价行的副数量随订单行带过去（此前报价明细能填副数量但不落库、不下推）
    assert line.aux_quantity == Decimal("20") and line.aux_unit == "箱"
    assert line.unit_conversion_rate == Decimal("10")


def test_quotation_to_review_carries_pricing_and_line_dual_quantity():
    """报价→订单评审：价类/币种/汇率与行副数量、往来料号一起带到评审。"""
    with patch.object(
        QuotationService, "_detach_quotation_if_downstream_sales_order_deleted", new=AsyncMock()
    ), patch.object(
        QuotationService, "_detach_quotation_if_contract_deleted", new=AsyncMock()
    ), patch.object(
        QuotationService, "_detach_quotation_if_sales_review_deleted", new=AsyncMock()
    ), patch.object(
        Quotation, "get_or_none", new=AsyncMock(return_value=_quotation_row())
    ), patch.object(
        QuotationService, "_quotation_conversion_downstream_missing", new=AsyncMock(return_value=False)
    ), patch.object(
        QuotationService, "_quotation_contract_downstream_missing", new=AsyncMock(return_value=False)
    ), patch.object(
        QuotationService, "_quotation_sales_review_downstream_missing", new=AsyncMock(return_value=False)
    ), patch.object(
        QuotationService, "_assert_quotation_capability", new=AsyncMock()
    ), patch.object(
        QuotationItem, "filter", return_value=_query(_quotation_items())
    ):
        _quotation, _items, review_create = asyncio.run(
            QuotationService().build_sales_review_create_from_quotation(1, 4)
        )

    assert review_create.price_type == "tax_inclusive"
    assert review_create.currency_code == "USD" and review_create.exchange_rate == Decimal("7.1000")
    line = review_create.items[0]
    assert line.aux_quantity == Decimal("20") and line.aux_unit == "箱"
    assert line.material_model is None
    assert line.partner_material_code == "C-10" and line.partner_material_name == "客户料名"


def test_contract_backfill_from_order_carries_line_dual_quantity():
    """销售订单补签合同：订单行的副数量与往来料号带到合同行。"""
    order = SimpleNamespace(
        id=3, order_code="SO1", customer_id=1, customer_name="甲客户", customer_contact=None,
        customer_phone=None, order_date=date(2026, 12, 1), delivery_date=date(2026, 12, 30),
        price_type="tax_inclusive", currency_code="CNY", exchange_rate=Decimal("1"),
        salesman_id=5, salesman_name="销售员", shipping_address=None, shipping_method=None,
        payment_terms=None, discount_amount=Decimal("0"), total_amount=Decimal("500"),
        notes=None,
    )
    order_line = SimpleNamespace(
        id=21, line_no=1, material_id=10, material_code="M10", material_name="物料十",
        material_spec=None, material_model="X10", partner_material_code="C-10",
        partner_material_name="客户料名", material_unit="件", order_quantity=Decimal("2"),
        unit_price=Decimal("100"), tax_rate=Decimal("13"), total_amount=Decimal("226"),
        variant_attributes=None, delivery_date=date(2026, 12, 15), notes=None,
        aux_quantity=Decimal("20"), aux_unit="箱", unit_conversion_rate=Decimal("10"),
    )
    create_contract = AsyncMock(return_value=SimpleNamespace(id=8))

    service = SalesContractService()
    service.business_config_service = SimpleNamespace(
        get_push_default_mode=AsyncMock(return_value="draft")
    )
    with patch.object(
        SalesContractService, "_load_sales_order_backfill_context",
        new=AsyncMock(return_value=(order, [order_line], {})),
    ), patch.object(
        SalesContractService, "_sales_order_backfill_relation_exists", new=AsyncMock(return_value=False)
    ), patch(
        # convert_from_sales_order 在函数内从策略包导入，补丁要打在包属性上
        "apps.kuaizhizao.services.document_action_policy.assert_sales_order_capability",
        new=lambda *a, **k: None,
    ), patch.object(
        SalesContractService, "create_contract", new=create_contract
    ), patch.object(
        SalesContractService, "_apply_release_to_contract", new=AsyncMock()
    ), patch.object(
        SalesContractService, "get_contract_by_id", new=AsyncMock(return_value="ok")
    ), patch(
        "apps.kuaizhizao.services.sales_contract_service.SalesContractItem",
        new=SimpleNamespace(filter=lambda **kwargs: _query([])),
    ), patch(
        "apps.kuaizhizao.services.sales_contract_service.SalesContract.get",
        new=AsyncMock(return_value=SimpleNamespace(id=8, contract_code="SC1")),
    ), patch.object(
        SalesOrder, "filter", return_value=_query([])
    ), patch(
        "apps.kuaizhizao.services.sales_contract_service.in_transaction",
        new=lambda *a, **k: _FakeTx(),
    ), patch(
        "apps.kuaizhizao.services.document_relation_new_service.DocumentRelationNewService.create_relation",
        new=AsyncMock(),
    ):
        asyncio.run(service.convert_from_sales_order(1, 3, created_by=1))

    contract_create = create_contract.await_args.args[1]
    line = contract_create.items[0]
    assert line.contract_quantity == Decimal("2")
    assert line.aux_quantity == Decimal("20") and line.aux_unit == "箱"
    assert line.unit_conversion_rate == Decimal("10")
    assert line.material_model == "X10" and line.partner_material_code == "C-10"


def test_delivery_notice_push_carries_dual_quantity_and_partner_snapshot():
    """销售出库→送货单：出库行的副数量（按通知量缩放）与往来料号带到送货单行。"""
    from apps.kuaizhizao.services.delivery_notice_service import DeliveryNoticeService
    from apps.kuaizhizao.models.delivery_notice import DeliveryNotice
    from apps.kuaizhizao.models.delivery_notice_item import DeliveryNoticeItem
    from apps.kuaizhizao.models.sales_delivery import SalesDelivery
    from apps.kuaizhizao.models.sales_delivery_item import SalesDeliveryItem

    delivery = SimpleNamespace(
        id=11, delivery_code="CK1", status="已出库", customer_id=1, customer_name="甲客户",
        sales_order_id=3, sales_order_code="SO1", customer_contact=None, customer_phone=None,
        shipping_method="汽运", tracking_number=None, shipping_address="上海", delivery_time=None,
    )
    delivery_item = SimpleNamespace(
        id=77, delivery_id=11, line_no=1, material_id=10, material_code="M10",
        material_name="物料十", material_spec=None, material_unit="件", delivery_quantity=Decimal("10"),
        unit_price=Decimal("5"), tax_rate=Decimal("13"), is_gift=False, notes=None,
        aux_quantity=Decimal("100"), aux_unit="箱", unit_conversion_rate=Decimal("10"),
        partner_material_code="C-10", partner_material_name="客户料名", material_model="X10",
    )
    create_notice = AsyncMock(return_value=SimpleNamespace(id=5, notice_code="DN1"))

    with patch.object(
        SalesDeliveryItem, "filter", return_value=_query([delivery_item])
    ), patch.object(
        SalesDelivery, "filter", return_value=_query([delivery])
    ), patch.object(
        DeliveryNoticeService, "noticed_qty_by_sales_delivery_item_ids",
        new=AsyncMock(return_value={77: 4.0}),
    ), patch.object(
        DeliveryNoticeService, "create_delivery_notice", new=create_notice
    ):
        result = asyncio.run(
            DeliveryNoticeService().create_delivery_notices_from_sales_delivery_items(
                1, [77], created_by=1
            )
        )

    assert result["notices"][0]["notice_code"] == "DN1"
    notice_create = create_notice.await_args.args[1]
    line = notice_create.items[0]
    # 已通知 4，本次通知 6：副数量 100 × 6 / 10 = 60
    assert line.notice_quantity == 6
    assert line.aux_quantity == Decimal("60") and line.aux_unit == "箱"
    assert line.unit_conversion_rate == Decimal("10")
    assert line.partner_material_code == "C-10" and line.material_model == "X10"


def test_sales_return_from_delivery_carries_dual_quantity_and_partner_snapshot():
    """销售出库→销售退货：退货行的副数量（按退货量缩放）与往来料号读原出库行。"""
    from apps.kuaizhizao.services.warehouse_service import SalesReturnService
    from apps.kuaizhizao.models.sales_delivery import SalesDelivery
    from apps.kuaizhizao.models.sales_delivery_item import SalesDeliveryItem

    delivery = SimpleNamespace(
        id=11, delivery_code="CK1", status="已出库", customer_id=1, customer_name="甲客户",
        sales_order_id=3, sales_order_code="SO1",
    )
    delivery_item = SimpleNamespace(
        id=77, sales_order_item_id=21, tax_rate=Decimal("13"), delivery_quantity=Decimal("10"),
        aux_quantity=Decimal("100"), aux_unit="箱", unit_conversion_rate=Decimal("10"),
        partner_material_code="C-10", partner_material_name="客户料名", material_model="X10",
    )
    preview = SimpleNamespace(lines=[
        SimpleNamespace(
            sales_delivery_item_id=77, material_id=10, material_code="M10", material_name="物料十",
            material_spec=None, material_unit="件", batch_number=None, unit_price=Decimal("5"),
            source_pending_quantity=Decimal("10"),
        )
    ])
    create_return = AsyncMock(return_value=SimpleNamespace(id=2, return_code="SR1"))

    with patch.object(
        SalesReturnService, "get_sales_delivery_return_preview", new=AsyncMock(return_value=preview)
    ), patch.object(
        SalesDelivery, "get_or_none", new=AsyncMock(return_value=delivery)
    ), patch.object(
        SalesDeliveryItem, "get_or_none", new=AsyncMock(return_value=delivery_item)
    ), patch(
        "apps.kuaizhizao.services.warehouse_service._resolve_warehouse_name_by_id",
        new=AsyncMock(return_value="一仓"),
    ), patch.object(
        SalesReturnService, "create_sales_return", new=create_return
    ), patch(
        "apps.kuaizhizao.services.document_relation_new_service.DocumentRelationNewService.create_relation",
        new=AsyncMock(),
    ):
        asyncio.run(
            SalesReturnService().pull_from_sales_delivery(
                1, 11, created_by=1, warehouse_id=9,
                return_quantities={77: 4}, return_code=None,
            )
        )

    return_create = create_return.await_args.kwargs["return_data"]
    line = return_create.items[0]
    assert line.return_quantity == 4
    # 退 4 / 出库 10：副数量 100 × 4 / 10 = 40
    assert line.aux_quantity == Decimal("40") and line.aux_unit == "箱"
    assert line.unit_conversion_rate == Decimal("10")
    assert line.partner_material_code == "C-10" and line.material_model == "X10"
    assert line.sales_order_item_id == 21


# ---------------------------------------------------------------- 销售合同 → 销售订单

def test_contract_to_order_carries_exchange_rate_attachments_and_line_snapshots():
    contract = SimpleNamespace(
        id=8,
        contract_code="SC1",
        contract_type=SalesContractService.CONTRACT_TYPE_FRAMEWORK,
        enter_line_items=True,
        customer_id=1,
        customer_name="甲客户",
        customer_contact=None,
        customer_phone=None,
        contract_date=date(2026, 12, 1),
        price_type="tax_inclusive",
        currency_code="USD",
        exchange_rate=Decimal("7.1000"),
        salesman_id=5,
        salesman_name="销售员",
        shipping_address=None,
        shipping_method=None,
        payment_terms=None,
        term_group_id=None,
        contract_terms=None,
        notes=None,
        attachments=[{"name": "合同附件.pdf"}],
    )
    item = SimpleNamespace(
        id=41, line_no=3, material_id=10, material_code="M10", material_name="物料十",
        material_spec=None, material_model="X1", partner_material_code="C-10",
        partner_material_name="客户料名", material_unit="件", contract_quantity=Decimal("10"),
        released_quantity=Decimal("0"), unit_price=Decimal("100"), tax_rate=Decimal("13"),
        total_amount=Decimal("1130"), variant_attributes=None, delivery_date=date(2026, 12, 15),
        notes=None,
    )

    with patch.object(
        SalesContractService, "_get_contract_checked", new=AsyncMock(return_value=contract)
    ), patch.object(
        SalesContractService,
        "_contract_capability_context",
        new=lambda self, contract, items: {
            "has_items": True, "has_releasable_items": True, "remaining_amount": Decimal("9999"),
        },
    ), patch.object(
        SalesContractService,
        "_resolve_release_plan",
        # 原实现是同步静态方法：直接给 (计划行, 行数量映射, 订单数量, 订单金额)
        new=lambda *a, **k: ([(item, Decimal("4"))], {41: Decimal("4")}, Decimal("4"), Decimal("452")),
    ), patch.object(
        SalesContractService, "_validate_release_capacity", new=AsyncMock()
    ), patch.object(
        SalesContractService, "_allocate_release_discount", new=lambda *a, **k: Decimal("0")
    ), patch(
        "infra.services.business_config_service.BusinessConfigService.get_amount_decimal_places",
        new=AsyncMock(return_value=2),
    ), patch(
        "apps.kuaizhizao.services.sales_contract_service.SalesContractItem",
        new=SimpleNamespace(filter=lambda **kwargs: _query([item])),
    ), patch(
        "apps.kuaizhizao.services.sales_contract_service.assert_sales_contract_capability",
        new=lambda *a, **k: None,
    ):
        _contract, _items, so_create = asyncio.run(
            SalesContractService().build_sales_order_create_from_sales_contract(1, 8)
        )

    assert so_create.exchange_rate == Decimal("7.1000")
    assert so_create.attachments == [{"name": "合同附件.pdf"}]
    line = so_create.items[0]
    assert line.line_no == 3
    assert line.material_model == "X1"
    assert line.partner_material_code == "C-10"
    assert line.required_quantity == Decimal("4")


# ---------------------------------------------------------------- 销售变更单生效

def _change_doc_and_items() -> tuple[SimpleNamespace, List[SimpleNamespace]]:
    doc = SimpleNamespace(
        id=9, source_order_id=3, status="audited", header_changes=None,
        applied_at=None, save=AsyncMock(),
    )
    items = [
        # 新增行：税率取变更行自己（13），不再写死 0；副数量读变更行的变更后副数量与副单位
        SimpleNamespace(
            change_type=OrderChangeLineType.LINE_ADD.value, source_item_id=None,
            after_quantity=Decimal("2"), after_unit_price=Decimal("100"),
            after_delivery_date=date(2026, 12, 20), material_id=10, material_code="M10",
            material_name="物料十", material_spec=None, material_unit="件",
            tax_rate=Decimal("13"), notes="新增行备注",
            after_aux_quantity=Decimal("6"), after_aux_unit="箱",
            material_model="X10", partner_material_code="C-ADD", partner_material_name=None,
        ),
        # 改行：数量与税率都改，生效要回写到订单行；副数量填了变更后值才改订单行
        SimpleNamespace(
            change_type=OrderChangeLineType.QUANTITY.value, source_item_id=21,
            after_quantity=Decimal("5"), after_unit_price=Decimal("100"),
            after_delivery_date=date(2026, 12, 22), material_id=None, material_code=None,
            material_name=None, material_spec=None, material_unit=None,
            tax_rate=Decimal("9"), notes=None,
            after_aux_quantity=Decimal("50"), after_aux_unit=None,
            material_model=None, partner_material_code="C-10", partner_material_name="客户料名",
        ),
    ]
    return doc, items


def test_change_apply_writes_tax_rate_and_continues_line_no():
    doc, change_items = _change_doc_and_items()
    order = SimpleNamespace(
        id=3, delivery_date=date(2026, 12, 30), price_type="tax_inclusive",
        customer_order_no="PO-1", total_amount=Decimal("0"), total_quantity=Decimal("0"),
        save=AsyncMock(),
    )
    order_line = SimpleNamespace(
        id=21, order_quantity=Decimal("3"), unit_price=Decimal("100"),
        delivery_date=date(2026, 12, 10), delivered_quantity=Decimal("0"),
        tax_rate=Decimal("13"), is_gift=False, total_amount=Decimal("339"),
        aux_quantity=Decimal("30"), save=AsyncMock(),
    )
    created: List[dict] = []

    async def _create(**kwargs):
        created.append(kwargs)
        return SimpleNamespace(id=len(created))

    with patch.object(
        SalesOrderChangeOrder, "get_or_none", new=AsyncMock(return_value=doc)
    ), patch(
        "apps.kuaizhizao.services.sales_order_change_service.assert_sales_order_change_capability",
        new=lambda *a, **k: None,
    ), patch.object(
        SalesOrder, "get_or_none", new=AsyncMock(return_value=order)
    ), patch.object(
        SalesOrder, "get", new=AsyncMock(return_value=SimpleNamespace(
            total_quantity=Decimal("7"), total_amount=Decimal("790"),
        )),
    ), patch(
        "apps.kuaizhizao.services.sales_order_change_service.SalesOrderChangeItem",
        new=SimpleNamespace(filter=lambda **kwargs: _query(change_items)),
    ), patch.object(
        SalesOrderItem, "create", new=_create
    ), patch.object(
        SalesOrderItem, "get_or_none", new=AsyncMock(return_value=order_line)
    ), patch.object(
        SalesOrderItem, "filter", return_value=_query([{"line_no": 4}])
    ), patch.object(
        SalesOrderService, "_sync_sales_order_header_from_items", new=AsyncMock()
    ), patch.object(
        SalesOrderService, "_sync_demand_if_exists", new=AsyncMock()
    ), patch.object(
        SalesOrderChangeService, "get_user_info", new=AsyncMock(return_value={"name": "操作员"})
    ), patch.object(
        SalesOrderChangeService, "_to_detail", new=AsyncMock(return_value="ok")
    ), patch(
        "apps.kuaizhizao.services.sales_order_change_service.in_transaction",
        new=lambda *a, **k: _FakeTx(),
    ):
        asyncio.run(SalesOrderChangeService().apply(1, 9, operator_id=1))

    added = created[0]
    assert added["tax_rate"] == Decimal("13")
    assert added["line_no"] == 5, "新增行行号接着原订单最大行号往下编"
    assert added["notes"] == "新增行备注"
    # 新增行的副数量 / 副单位 / 往来料号读变更行（没有来源订单行可沿用）
    assert added["aux_quantity"] == Decimal("6") and added["aux_unit"] == "箱"
    assert added["material_model"] == "X10" and added["partner_material_code"] == "C-ADD"
    # 改行：税率回写订单行，行金额按新数量重算（含税：5 × 100）；副数量按变更后值回写
    assert order_line.tax_rate == Decimal("9")
    assert order_line.order_quantity == Decimal("5")
    assert order_line.total_amount == Decimal("500.00")
    assert order_line.aux_quantity == Decimal("50")
    assert order_line.save.await_count == 1
    assert order.total_amount == Decimal("790"), "表头合计取销售订单明细汇总入口的结果"
    assert doc.status == OrderChangeApplyStatus.APPLIED.value


def test_change_update_keeps_dates_unless_sent_and_accepts_change_date_in_approval_edit():
    """页面每次保存都带申请日期：没传沿用原值（原先计划生效日期每次保存都被清空）；
    审核中编辑时申请日期必须在可编辑字段内，否则整单保存被拦。"""
    from apps.kuaizhizao.constants import DocumentStatus
    from apps.kuaizhizao.schemas.order_change import SalesOrderChangeUpdate
    from core.config.audit_editable_fields import is_field_editable

    doc = SimpleNamespace(
        id=9, source_order_id=3, status=DocumentStatus.DRAFT.value, deleted_at=None,
        change_date=date(2026, 12, 1), effective_date=date(2026, 12, 15),
        header_changes=None, attachments=None, save=AsyncMock(),
    )
    created: List[dict] = []

    async def _create(**kwargs):
        created.append(kwargs)
        return SimpleNamespace(id=len(created))

    async def _build_items(*_args, **_kwargs):
        return [{"line_no": 1}], Decimal("1"), Decimal("2"), Decimal("0"), Decimal("0"), set()

    item_model = SimpleNamespace(
        filter=lambda **kwargs: _query([]),
        create=_create,
    )

    item = {
        "id": 91, "line_no": 1, "source_item_id": 21, "change_type": "QUANTITY",
        "after_quantity": Decimal("5"), "after_unit_price": Decimal("100"), "tax_rate": Decimal("9"),
    }
    common_patches = [
        patch.object(SalesOrderChangeOrder, "get_or_none", new=AsyncMock(return_value=doc)),
        patch(
            "apps.kuaizhizao.services.sales_order_change_service.assert_sales_order_change_capability",
            new=lambda *a, **k: None,
        ),
        patch.object(SalesOrder, "get_or_none", new=AsyncMock(return_value=SimpleNamespace(id=3))),
        patch.object(SalesOrderChangeService, "_build_items_from_payload", new=_build_items),
        patch.object(SalesOrderChangeService, "get_user_info", new=AsyncMock(return_value={"name": "操作员"})),
        patch.object(SalesOrderChangeService, "_to_detail", new=AsyncMock(return_value="ok")),
        patch("apps.kuaizhizao.services.sales_order_change_service.in_transaction", new=lambda *a, **k: _FakeTx()),
        patch("apps.kuaizhizao.services.sales_order_change_service.SalesOrderChangeItem", new=item_model),
    ]

    def _run_update(payload: SalesOrderChangeUpdate, **kwargs: Any) -> None:
        service = SalesOrderChangeService()
        service.business_config_service = SimpleNamespace(
            check_audit_required=AsyncMock(return_value=True)
        )
        with ExitStack() as stack:
            for context in common_patches:
                stack.enter_context(context)
            asyncio.run(service.update_change_order(1, 9, payload, updated_by=1, **kwargs))

    # 草稿保存：只带申请日期，不带计划生效日期
    doc.status = DocumentStatus.DRAFT.value
    _run_update(SalesOrderChangeUpdate(
        change_reason="改数量", change_date=date(2026, 12, 2), items=[item],
    ))
    assert doc.change_date == date(2026, 12, 2)
    assert doc.effective_date == date(2026, 12, 15), "没传计划生效日期不得清空"

    # 审核中编辑（无节点级配置）：页面带的字段必须都在默认可编辑目录里
    doc.status = DocumentStatus.PENDING_REVIEW.value
    _run_update(
        SalesOrderChangeUpdate(change_reason="改数量", change_date=date(2026, 12, 3), items=[item]),
        approval_edit_context={"editable_fields": None},
    )
    assert doc.change_date == date(2026, 12, 3)
    assert is_field_editable("sales_order_change", "change_date") is True


# ---------------------------------------------------------------- 销售退货确认入库

def test_sales_return_confirm_posts_stock_by_line_warehouse():
    from apps.kuaizhizao.services.inventory_service import InventoryService
    from apps.kuaizhizao.services.warehouse_service import SalesReturnService

    return_obj = SimpleNamespace(
        id=2, review_status="草稿", return_time=None, return_code="SR1", customer_id=1,
        total_amount=Decimal("0"),
    )
    rows = [
        SimpleNamespace(
            id=1, material_id=10, material_name="物料十", material_code="M10",
            return_quantity=Decimal("2"), warehouse_id=11, warehouse_name="一仓",
            batch_number=None, serial_numbers=None, location_id=None, location_code=None,
        ),
        SimpleNamespace(
            id=2, material_id=11, material_name="物料十一", material_code="M11",
            return_quantity=Decimal("1"), warehouse_id=12, warehouse_name="二仓",
            batch_number=None, serial_numbers=None, location_id=None, location_code=None,
        ),
    ]
    material = SimpleNamespace(batch_managed=False, serial_managed=False)
    increase = AsyncMock()

    with patch.object(
        SalesReturnService, "get_user_name", new=AsyncMock(return_value="入库人")
    ), patch.object(
        SalesReturnService, "_sync_sales_return_header_totals",
        new=AsyncMock(return_value=(Decimal("3"), Decimal("0"))),
    ), patch.object(
        SalesReturnService, "get_sales_return_by_id", new=AsyncMock(return_value="ok")
    ), patch(
        "apps.kuaizhizao.services.warehouse_service.SalesReturn",
        new=SimpleNamespace(
            get_or_none=AsyncMock(return_value=return_obj),
            get=AsyncMock(return_value=return_obj),
            filter=lambda **kwargs: _query([]),
        ),
    ), patch(
        "apps.kuaizhizao.services.warehouse_service.SalesReturnItem",
        new=SimpleNamespace(filter=lambda **kwargs: _query(rows)),
    ), patch(
        "apps.kuaizhizao.services.warehouse_service._hydrate_item_material_snapshot",
        new=AsyncMock(),
    ), patch(
        "apps.kuaizhizao.services.warehouse_service.in_transaction",
        new=lambda *a, **k: _FakeTx(),
    ), patch(
        "apps.master_data.models.material.Material.get_or_none",
        new=AsyncMock(return_value=material),
    ), patch(
        "infra.services.business_config_service.BusinessConfigService.check_audit_required",
        new=AsyncMock(return_value=False),
    ), patch(
        "apps.kuaizhizao.services.document_action_policy.sales_return.assert_sales_return_capability",
        new=lambda *a, **k: None,
    ), patch.object(
        InventoryService, "_increase_stock_no_atomic", new=increase
    ):
        asyncio.run(SalesReturnService().confirm_return(1, 2, confirmed_by=1))

    assert increase.await_count == 2
    warehouses = [call.kwargs["warehouse_id"] for call in increase.await_args_list]
    assert warehouses == [11, 12], "按行退货仓过账，表头仓不再参与"

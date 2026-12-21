"""期初数据列表与上线日默认（spec 385）。

- 默认计划上线日 = 站点业务日当天 23:59（不再是「当天 + 30 天」）。
- 期初库存页签列表带出「已记入即时库存」状态：全部明细行写过流水才记满。
- 期初应收应付页签合并应收/应付单，按单号、名称搜索。
"""

import uuid as uuid_module
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
import pytest_asyncio
from tortoise import Tortoise

from apps.kuaicaiwu.models.payable import Payable
from apps.kuaicaiwu.models.receivable import Receivable
from apps.kuaizhizao.models.material_stock_movement import MaterialStockMovement
from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt
from apps.kuaizhizao.models.purchase_receipt_item import PurchaseReceiptItem
from apps.kuaizhizao.services.initial_data_service import InitialDataService
from apps.kuaizhizao.services.launch_countdown_service import LaunchCountdownService
from core.utils.timezone_utils import (
    make_aware,
    now_utc,
    to_site_date,
    to_site_timezone,
)
from infra.domain.tenant_context import with_tenant
from infra.exceptions.exceptions import ValidationError


@pytest.fixture(autouse=True)
def _tenant_ctx():
    with with_tenant(1):
        yield


@pytest_asyncio.fixture
async def db():
    await Tortoise.init(
        db_url="sqlite://:memory:",
        modules={
            "models": [
                "apps.kuaizhizao.models.launch_countdown",
                "apps.kuaizhizao.models.purchase_receipt",
                "apps.kuaizhizao.models.purchase_receipt_item",
                "apps.kuaizhizao.models.material_stock_movement",
                "apps.kuaicaiwu.models.receivable",
                "apps.kuaicaiwu.models.payable",
            ]
        },
    )
    await Tortoise.generate_schemas()
    try:
        yield
    finally:
        await Tortoise.close_connections()


@pytest.mark.asyncio
async def test_default_launch_date_is_site_today_2359(db):
    svc = LaunchCountdownService()
    countdown = await svc.ensure_countdown_for_wizard(tenant_id=1, created_by=1)
    site_dt = to_site_timezone(make_aware(countdown.launch_date, "UTC"))
    assert (site_dt.hour, site_dt.minute) == (23, 59)
    assert site_dt.date() == to_site_date(now_utc())
    assert countdown.status == "in_progress"


async def _make_opening_receipt(**kw) -> PurchaseReceipt:
    fields = dict(
        tenant_id=1,
        uuid=str(uuid_module.uuid4()),
        receipt_code="INIT-INV-001",
        purchase_order_id=None,
        purchase_order_code="期初库存",
        supplier_id=0,
        supplier_name="期初库存导入",
        warehouse_id=1,
        warehouse_name="主仓",
        receipt_time=datetime(2026, 12, 15, 23, 59, tzinfo=timezone.utc),
        status="已入库",
        review_status="已审核",
        total_quantity=Decimal("10"),
        total_amount=Decimal("100"),
        notes="期初库存导入（快照时间点：2026-12-15 23:59:00）",
    )
    fields.update(kw)
    return await PurchaseReceipt.create(**fields)


async def _make_receipt_item(receipt_id: int, material_id: int, qty: str) -> PurchaseReceiptItem:
    return await PurchaseReceiptItem.create(
        tenant_id=1,
        receipt_id=receipt_id,
        purchase_order_item_id=None,
        material_id=material_id,
        material_code=f"M{material_id}",
        material_name=f"物料{material_id}",
        material_unit="个",
        receipt_quantity=Decimal(qty),
        qualified_quantity=Decimal(qty),
        unqualified_quantity=Decimal("0"),
        unit_price=Decimal("10"),
        total_amount=Decimal("100"),
        status="已入库",
    )


@pytest.mark.asyncio
async def test_inventory_list_stock_posted_flag(db):
    receipt = await _make_opening_receipt()
    item1 = await _make_receipt_item(receipt.id, 1, "10")
    await _make_receipt_item(receipt.id, 2, "5")

    svc = InitialDataService()
    res = await svc.list_initial_documents(tenant_id=1, stage="inventory")
    assert res["total"] == 1
    row = res["items"][0]
    assert row["code"] == "INIT-INV-001"
    assert row["item_count"] == 2
    assert row["posted_count"] == 0
    assert row["stock_posted"] is False

    # 只记一行 → 未记满
    await MaterialStockMovement.create(
        tenant_id=1,
        material_id=1,
        material_code="M1",
        material_name="物料1",
        movement_type="purchase_receipt",
        quantity=Decimal("10"),
        base_quantity=Decimal("10"),
        to_warehouse_id=1,
        source_doc_type="initial_inventory",
        source_doc_id=receipt.id,
        idempotency_key=f"initial_inventory:{receipt.id}:inc:{item1.id}",
    )
    res = await svc.list_initial_documents(tenant_id=1, stage="inventory")
    row = res["items"][0]
    assert row["posted_count"] == 1
    assert row["stock_posted"] is False

    # 第二行补记 → 已记满
    item2 = await PurchaseReceiptItem.get(tenant_id=1, receipt_id=receipt.id, material_id=2)
    await MaterialStockMovement.create(
        tenant_id=1,
        material_id=2,
        material_code="M2",
        material_name="物料2",
        movement_type="purchase_receipt",
        quantity=Decimal("5"),
        base_quantity=Decimal("5"),
        to_warehouse_id=1,
        source_doc_type="initial_inventory",
        source_doc_id=receipt.id,
        idempotency_key=f"initial_inventory:{receipt.id}:inc:{item2.id}",
    )
    res = await svc.list_initial_documents(tenant_id=1, stage="inventory")
    assert res["items"][0]["stock_posted"] is True


@pytest.mark.asyncio
async def test_inventory_list_keyword_and_non_opening_excluded(db):
    await _make_opening_receipt()
    # 非期初采购入库单不得混入
    await _make_opening_receipt(
        receipt_code="PR-001",
        purchase_order_code="PO-1",
        supplier_name="正常供应商",
        notes=None,
    )
    svc = InitialDataService()
    res = await svc.list_initial_documents(tenant_id=1, stage="inventory")
    assert res["total"] == 1
    res = await svc.list_initial_documents(
        tenant_id=1, stage="inventory", keyword="INIT-INV"
    )
    assert res["total"] == 1
    res = await svc.list_initial_documents(
        tenant_id=1, stage="inventory", keyword="主仓"
    )
    assert res["total"] == 1
    res = await svc.list_initial_documents(
        tenant_id=1, stage="inventory", keyword="不存在"
    )
    assert res["total"] == 0


@pytest.mark.asyncio
async def test_arap_list_merges_and_searches(db):
    await Receivable.create(
        tenant_id=1,
        uuid=str(uuid_module.uuid4()),
        receivable_code="INIT-AR-1",
        source_type="销售订单",
        source_id=0,
        source_code="SO-1",
        customer_id=1,
        customer_name="客户甲",
        total_amount=Decimal("100"),
        received_amount=Decimal("0"),
        remaining_amount=Decimal("100"),
        due_date=date(2026, 12, 31),
        business_date=date(2026, 12, 1),
        status="未收款",
        review_status="已审核",
    )
    await Payable.create(
        tenant_id=1,
        uuid=str(uuid_module.uuid4()),
        payable_code="INIT-AP-1",
        source_type="采购订单",
        source_id=0,
        source_code="PO-1",
        supplier_id=1,
        supplier_name="供应商乙",
        total_amount=Decimal("200"),
        paid_amount=Decimal("0"),
        remaining_amount=Decimal("200"),
        due_date=date(2026, 12, 31),
        business_date=date(2026, 12, 1),
        status="未付款",
        review_status="已审核",
    )
    svc = InitialDataService()
    res = await svc.list_initial_documents(tenant_id=1, stage="receivables_payables")
    assert res["total"] == 2
    types = {r["type"] for r in res["items"]}
    assert types == {"应收", "应付"}
    res = await svc.list_initial_documents(
        tenant_id=1, stage="receivables_payables", keyword="客户甲"
    )
    assert res["total"] == 1
    assert res["items"][0]["code"] == "INIT-AR-1"


@pytest.mark.asyncio
async def test_list_documents_invalid_stage(db):
    svc = InitialDataService()
    with pytest.raises(ValidationError):
        await svc.list_initial_documents(tenant_id=1, stage="bogus")

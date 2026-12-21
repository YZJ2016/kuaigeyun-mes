"""销售预测执行下推余量与草稿。

一行一个余量池：预测数量减去窗口冲销、显式转销售订单（写入 consumed_quantity）、
工单占用、采购占用（未转采购订单的申请与直推/转出的采购订单不重复计）。
需求计算与直接工单、采购、转销售订单互斥。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Dict, Iterable, List, Optional, Sequence

from infra.exceptions.exceptions import BusinessLogicError, NotFoundError

from apps.kuaizhizao.services.sales_order_purchase_push import (
    material_is_buy_eligible,
    material_is_production_eligible,
    require_purchase_requisition_for_tenant,
)
from apps.kuaizhizao.utils.material_source_helper import (
    resolve_default_supplier_id_from_material,
    resolve_default_supplier_name_from_material,
)
from core.utils.timezone_utils import resolve_business_datetime, to_site_date

CHANNEL_SALES_ORDER = "sales_order"
CHANNEL_WORK_ORDER = "work_order"
CHANNEL_PURCHASE_REQUISITION = "purchase_requisition"
CHANNEL_PURCHASE_ORDER = "purchase_order"

_CANCELLED = ("CANCELLED", "cancelled", "已取消")
_SOURCE_FORECAST_ITEM = "sales_forecast_item"


def _d(value: Any) -> Decimal:
    try:
        return Decimal(str(value or 0))
    except Exception:
        return Decimal("0")


def _line_remaining(
    forecast_qty: Decimal,
    consumed: Decimal,
    work_order_qty: Decimal,
    purchase_qty: Decimal,
) -> Decimal:
    left = forecast_qty - consumed - work_order_qty - purchase_qty
    return left if left > 0 else Decimal("0")


@dataclass
class ForecastLinePush:
    forecast_id: int
    forecast_code: str
    forecast_name: str
    customer_id: Optional[int]
    customer_name: Optional[str]
    item_id: int
    material_id: int
    material_code: str
    material_name: str
    material_spec: Optional[str]
    material_unit: str
    forecast_date: Optional[date]
    variant_attributes: Any
    forecast_quantity: Decimal
    consumed_quantity: Decimal
    work_order_quantity: Decimal
    purchase_quantity: Decimal
    remaining_quantity: Decimal
    buy_eligible: bool
    make_eligible: bool


def resolve_forecast_lines_customer(
    lines: Iterable[ForecastLinePush],
) -> Optional[tuple[int, str]]:
    """全部来源预测客户一致时返回 (customer_id, customer_name)；不一致或未填返回 None。

    任一明细行缺客户即视为不一致：不私自取第一张预测的客户。
    """
    customer_ids: set[Optional[int]] = set()
    name_by_id: Dict[int, str] = {}
    for ln in lines:
        cid = getattr(ln, "customer_id", None)
        customer_ids.add(int(cid) if cid else None)
        if cid and getattr(ln, "customer_name", None) and int(cid) not in name_by_id:
            name_by_id[int(cid)] = str(ln.customer_name)
    if len(customer_ids) != 1:
        return None
    only = next(iter(customer_ids))
    if only is None:
        return None
    return only, name_by_id.get(only, "")


@dataclass
class ForecastPushFacts:
    has_direct_downstream: bool
    has_any_remaining: bool
    has_make_remaining: bool
    has_buy_remaining: bool
    procurement_mode: Optional[str]
    push_progress: float


def _progress(lines: Sequence[ForecastLinePush], *, computation_pushed: bool) -> float:
    if computation_pushed:
        return 100.0
    total = sum((ln.forecast_quantity for ln in lines), Decimal("0"))
    if total <= 0:
        return 0.0
    occupied = sum(
        (
            min(
                ln.forecast_quantity,
                ln.consumed_quantity + ln.work_order_quantity + ln.purchase_quantity,
            )
            for ln in lines
        ),
        Decimal("0"),
    )
    return float(min(Decimal("100"), (occupied / total) * Decimal("100")))


async def _live_id_set(model: Any, tenant_id: int, ids: Iterable[int]) -> set[int]:
    id_list = [int(x) for x in ids if int(x) > 0]
    if not id_list:
        return set()
    rows = await model.filter(
        tenant_id=tenant_id,
        id__in=id_list,
        deleted_at__isnull=True,
    ).exclude(status__in=list(_CANCELLED)).values_list("id", flat=True)
    return {int(x) for x in rows}


async def _occupancy_maps(
    tenant_id: int,
    item_ids: List[int],
) -> tuple[Dict[int, Decimal], Dict[int, Decimal], Dict[int, Decimal], Dict[int, str]]:
    """item_id → 工单占用、采购占用、以及预测单采购路径。"""
    from apps.kuaizhizao.models.purchase_order import PurchaseOrder, PurchaseOrderItem
    from apps.kuaizhizao.models.purchase_requisition import (
        PurchaseRequisition,
        PurchaseRequisitionItem,
    )
    from apps.kuaizhizao.models.work_order import WorkOrder

    wo_qty: Dict[int, Decimal] = {}
    pr_open: Dict[int, Decimal] = {}
    po_qty: Dict[int, Decimal] = {}
    mode_by_forecast: Dict[int, str] = {}

    if not item_ids:
        return wo_qty, pr_open, po_qty, mode_by_forecast

    wo_rows = await WorkOrder.filter(
        tenant_id=tenant_id,
        sales_forecast_item_id__in=item_ids,
        deleted_at__isnull=True,
    ).exclude(status__in=list(_CANCELLED)).values_list(
        "sales_forecast_item_id", "quantity"
    )
    for item_id, qty in wo_rows:
        iid = int(item_id or 0)
        if iid <= 0:
            continue
        wo_qty[iid] = wo_qty.get(iid, Decimal("0")) + _d(qty)

    pr_rows = await PurchaseRequisitionItem.filter(
        tenant_id=tenant_id,
        sales_forecast_item_id__in=item_ids,
    ).values_list(
        "id",
        "requisition_id",
        "sales_forecast_item_id",
        "quantity",
        "purchase_order_id",
    )
    if pr_rows:
        req_ids = {int(r[1]) for r in pr_rows if r[1]}
        live_req = await _live_id_set(PurchaseRequisition, tenant_id, req_ids)
        for _row_id, req_id, item_id, qty, po_id in pr_rows:
            if int(req_id or 0) not in live_req:
                continue
            iid = int(item_id or 0)
            if iid <= 0:
                continue
            if po_id:
                continue
            pr_open[iid] = pr_open.get(iid, Decimal("0")) + _d(qty)

    po_rows = await PurchaseOrderItem.filter(
        tenant_id=tenant_id,
        sales_forecast_item_id__in=item_ids,
        deleted_at__isnull=True,
    ).values_list("order_id", "sales_forecast_item_id", "ordered_quantity")
    if po_rows:
        order_ids = {int(r[0]) for r in po_rows if r[0]}
        live_orders = await _live_id_set(PurchaseOrder, tenant_id, order_ids)
        for order_id, item_id, qty in po_rows:
            if int(order_id or 0) not in live_orders:
                continue
            iid = int(item_id or 0)
            if iid <= 0:
                continue
            po_qty[iid] = po_qty.get(iid, Decimal("0")) + _d(qty)

    return wo_qty, pr_open, po_qty, mode_by_forecast


def _purchase_qty(pr_open: Decimal, po_qty: Decimal) -> tuple[Decimal, Optional[str]]:
    if pr_open > 0 and po_qty <= 0:
        return pr_open, CHANNEL_PURCHASE_REQUISITION
    if po_qty > 0 and pr_open <= 0:
        return po_qty, CHANNEL_PURCHASE_ORDER
    if pr_open > 0 and po_qty > 0:
        return pr_open + po_qty, CHANNEL_PURCHASE_REQUISITION
    return Decimal("0"), None


async def _explicit_sales_order_forecast_ids(tenant_id: int, forecast_ids: List[int]) -> set[int]:
    if not forecast_ids:
        return set()
    from apps.kuaizhizao.models.document_relation import DocumentRelation

    rows = await DocumentRelation.filter(
        tenant_id=tenant_id,
        source_type="sales_forecast",
        source_id__in=forecast_ids,
        target_type="sales_order",
    ).values_list("source_id", flat=True)
    return {int(x) for x in rows}


async def load_forecast_push_lines(
    tenant_id: int,
    *,
    forecast_ids: Optional[Sequence[int]] = None,
    item_ids: Optional[Sequence[int]] = None,
    keyword: Optional[str] = None,
    only_audited: bool = True,
) -> List[ForecastLinePush]:
    from apps.kuaizhizao.models.sales_forecast import SalesForecast
    from apps.kuaizhizao.models.sales_forecast_item import SalesForecastItem
    from apps.master_data.models.material import Material

    item_query = SalesForecastItem.filter(tenant_id=tenant_id)
    if item_ids:
        item_query = item_query.filter(id__in=[int(x) for x in item_ids])
    if forecast_ids:
        item_query = item_query.filter(forecast_id__in=[int(x) for x in forecast_ids])
    items = await item_query.order_by("forecast_date", "id").all()
    if not items:
        return []

    fids = sorted({int(it.forecast_id) for it in items})
    forecasts = await SalesForecast.filter(
        tenant_id=tenant_id,
        id__in=fids,
        deleted_at__isnull=True,
    ).all()
    forecast_by_id = {int(f.id): f for f in forecasts}
    kw = (keyword or "").strip().lower()

    mids = sorted({int(it.material_id) for it in items if it.material_id})
    materials = (
        await Material.filter(tenant_id=tenant_id, id__in=mids, deleted_at__isnull=True).all()
        if mids
        else []
    )
    material_by_id = {int(m.id): m for m in materials}

    ids = [int(it.id) for it in items]
    wo_map, pr_map, po_map, _mode = await _occupancy_maps(tenant_id, ids)

    lines: List[ForecastLinePush] = []
    for it in items:
        forecast = forecast_by_id.get(int(it.forecast_id))
        if forecast is None:
            continue
        if only_audited:
            from apps.kuaizhizao.services.document_action_policy.sales_forecast import (
                forecast_header_push_block_reason,
            )

            if forecast_header_push_block_reason(forecast, has_items=True):
                continue
        if kw:
            blob = " ".join(
                [
                    str(forecast.forecast_code or ""),
                    str(forecast.forecast_name or ""),
                    str(it.material_code or ""),
                    str(it.material_name or ""),
                ]
            ).lower()
            if kw not in blob:
                continue
        material = material_by_id.get(int(it.material_id or 0))
        iid = int(it.id)
        purchase, _track = _purchase_qty(pr_map.get(iid, Decimal("0")), po_map.get(iid, Decimal("0")))
        forecast_qty = _d(it.forecast_quantity)
        consumed = _d(getattr(it, "consumed_quantity", 0))
        wo = wo_map.get(iid, Decimal("0"))
        lines.append(
            ForecastLinePush(
                forecast_id=int(forecast.id),
                forecast_code=str(forecast.forecast_code or ""),
                forecast_name=str(forecast.forecast_name or ""),
                customer_id=(
                    int(forecast.customer_id)
                    if getattr(forecast, "customer_id", None)
                    else None
                ),
                customer_name=(
                    str(forecast.customer_name)
                    if getattr(forecast, "customer_name", None)
                    else None
                ),
                item_id=iid,
                material_id=int(it.material_id or 0),
                material_code=str(it.material_code or ""),
                material_name=str(it.material_name or ""),
                material_spec=getattr(it, "material_spec", None),
                material_unit=str(it.material_unit or ""),
                forecast_date=it.forecast_date if isinstance(it.forecast_date, date) else None,
                variant_attributes=getattr(it, "variant_attributes", None),
                forecast_quantity=forecast_qty,
                consumed_quantity=consumed,
                work_order_quantity=wo,
                purchase_quantity=purchase,
                remaining_quantity=_line_remaining(forecast_qty, consumed, wo, purchase),
                buy_eligible=bool(material and material_is_buy_eligible(material)),
                make_eligible=bool(material and material_is_production_eligible(material)),
            )
        )
    return lines


async def batch_forecast_push_facts(
    tenant_id: int,
    forecast_ids: Sequence[int],
    *,
    pushed_to_computation_by_id: Optional[Dict[int, bool]] = None,
) -> Dict[int, ForecastPushFacts]:
    ids = [int(x) for x in forecast_ids if int(x) > 0]
    if not ids:
        return {}
    lines = await load_forecast_push_lines(
        tenant_id,
        forecast_ids=ids,
        only_audited=False,
    )
    by_forecast: Dict[int, List[ForecastLinePush]] = {fid: [] for fid in ids}
    for ln in lines:
        by_forecast.setdefault(ln.forecast_id, []).append(ln)
    explicit = await _explicit_sales_order_forecast_ids(tenant_id, ids)
    pushed_map = pushed_to_computation_by_id or {}
    out: Dict[int, ForecastPushFacts] = {}
    for fid in ids:
        group = by_forecast.get(fid) or []
        pr_mode: Optional[str] = None
        direct = fid in explicit or any(
            ln.work_order_quantity > 0 or ln.purchase_quantity > 0 for ln in group
        )
        out[fid] = ForecastPushFacts(
            has_direct_downstream=direct,
            has_any_remaining=any(ln.remaining_quantity > 0 for ln in group),
            has_make_remaining=any(ln.make_eligible and ln.remaining_quantity > 0 for ln in group),
            has_buy_remaining=any(ln.buy_eligible and ln.remaining_quantity > 0 for ln in group),
            procurement_mode=pr_mode,
            push_progress=_progress(group, computation_pushed=bool(pushed_map.get(fid))),
        )
    return out


async def forecast_procurement_mode_by_id(
    tenant_id: int,
    forecast_ids: Sequence[int],
) -> Dict[int, Optional[str]]:
    """预测单采购路径：存在未转采购订单的申请则为请购轨，否则有直推采购订单则为订单轨。"""
    from apps.kuaizhizao.models.purchase_order import PurchaseOrder, PurchaseOrderItem
    from apps.kuaizhizao.models.purchase_requisition import (
        PurchaseRequisition,
        PurchaseRequisitionItem,
    )
    from apps.kuaizhizao.models.sales_forecast_item import SalesForecastItem

    ids = [int(x) for x in forecast_ids if int(x) > 0]
    if not ids:
        return {}
    items = await SalesForecastItem.filter(tenant_id=tenant_id, forecast_id__in=ids).values_list(
        "id", "forecast_id"
    )
    item_to_forecast = {int(iid): int(fid) for iid, fid in items}
    item_ids = list(item_to_forecast.keys())
    mode: Dict[int, Optional[str]] = {fid: None for fid in ids}
    if not item_ids:
        return mode
    pr_rows = await PurchaseRequisitionItem.filter(
        tenant_id=tenant_id,
        sales_forecast_item_id__in=item_ids,
        purchase_order_id__isnull=True,
    ).values_list("requisition_id", "sales_forecast_item_id")
    if pr_rows:
        live_req = await _live_id_set(
            PurchaseRequisition, tenant_id, {int(r[0]) for r in pr_rows if r[0]}
        )
        for req_id, iid in pr_rows:
            if int(req_id or 0) not in live_req:
                continue
            fid = item_to_forecast.get(int(iid or 0))
            if fid:
                mode[fid] = CHANNEL_PURCHASE_REQUISITION
    po_rows = await PurchaseOrderItem.filter(
        tenant_id=tenant_id,
        sales_forecast_item_id__in=item_ids,
        deleted_at__isnull=True,
    ).values_list("order_id", "sales_forecast_item_id")
    if po_rows:
        live_orders = await _live_id_set(
            PurchaseOrder, tenant_id, {int(r[0]) for r in po_rows if r[0]}
        )
        for order_id, iid in po_rows:
            if int(order_id or 0) not in live_orders:
                continue
            fid = item_to_forecast.get(int(iid or 0))
            if fid and mode.get(fid) is None:
                mode[fid] = CHANNEL_PURCHASE_ORDER
    return mode


async def batch_forecast_push_facts_resolved(
    tenant_id: int,
    forecast_ids: Sequence[int],
    *,
    pushed_to_computation_by_id: Optional[Dict[int, bool]] = None,
) -> Dict[int, ForecastPushFacts]:
    facts = await batch_forecast_push_facts(
        tenant_id,
        forecast_ids,
        pushed_to_computation_by_id=pushed_to_computation_by_id,
    )
    modes = await forecast_procurement_mode_by_id(tenant_id, forecast_ids)
    explicit = await _explicit_sales_order_forecast_ids(tenant_id, list(forecast_ids))
    resolved: Dict[int, ForecastPushFacts] = {}
    for fid, fact in facts.items():
        mode = modes.get(fid) or fact.procurement_mode
        direct = fact.has_direct_downstream or fid in explicit or mode is not None
        resolved[fid] = ForecastPushFacts(
            has_direct_downstream=direct,
            has_any_remaining=fact.has_any_remaining,
            has_make_remaining=fact.has_make_remaining,
            has_buy_remaining=fact.has_buy_remaining,
            procurement_mode=mode,
            push_progress=fact.push_progress,
        )
    return resolved


async def reserved_non_consumed_qty_by_item(
    tenant_id: int,
    item_ids: Sequence[int],
) -> Dict[int, Decimal]:
    """自动冲销可用量要躲开的工单与采购占用（不含 consumed_quantity）。"""
    ids = [int(x) for x in item_ids if int(x) > 0]
    wo_map, pr_map, po_map, _mode = await _occupancy_maps(tenant_id, ids)
    out: Dict[int, Decimal] = {}
    for iid in ids:
        purchase, _track = _purchase_qty(pr_map.get(iid, Decimal("0")), po_map.get(iid, Decimal("0")))
        total = wo_map.get(iid, Decimal("0")) + purchase
        if total > 0:
            out[iid] = total
    return out


async def assert_forecast_push_quantities(
    tenant_id: int,
    picks: Sequence[tuple[int, Decimal]],
    channel: str,
) -> List[ForecastLinePush]:
    if not picks:
        raise BusinessLogicError("请选择至少一条销售预测明细")
    requested: Dict[int, Decimal] = {}
    for item_id, qty in picks:
        iid = int(item_id)
        take = _d(qty)
        if iid <= 0 or take <= 0:
            raise BusinessLogicError("下推数量必须大于 0")
        requested[iid] = requested.get(iid, Decimal("0")) + take
    lines = await load_forecast_push_lines(
        tenant_id,
        item_ids=list(requested.keys()),
        only_audited=True,
    )
    by_id = {ln.item_id: ln for ln in lines}
    if len(by_id) != len(requested):
        raise BusinessLogicError("销售预测明细不存在，或预测单未审核通过")
    modes = await forecast_procurement_mode_by_id(
        tenant_id, sorted({ln.forecast_id for ln in lines})
    )
    explicit = await _explicit_sales_order_forecast_ids(
        tenant_id, sorted({ln.forecast_id for ln in lines})
    )
    from apps.kuaizhizao.models.sales_forecast import SalesForecast

    forecasts = await SalesForecast.filter(
        tenant_id=tenant_id,
        id__in=sorted({ln.forecast_id for ln in lines}),
        deleted_at__isnull=True,
    ).all()
    forecast_by_id = {int(f.id): f for f in forecasts}
    require_pr = await require_purchase_requisition_for_tenant(tenant_id)
    selected: List[ForecastLinePush] = []
    for iid, qty in requested.items():
        ln = by_id[iid]
        forecast = forecast_by_id[ln.forecast_id]
        if bool(getattr(forecast, "planning_pushed_to_computation", False)):
            raise BusinessLogicError("该销售预测已下推需求计算，不能再直接下推")
        if channel == CHANNEL_WORK_ORDER:
            if not ln.make_eligible:
                raise BusinessLogicError(f"物料 {ln.material_code} 不可下推工单")
        elif channel in (CHANNEL_PURCHASE_REQUISITION, CHANNEL_PURCHASE_ORDER):
            if not ln.buy_eligible:
                raise BusinessLogicError(f"物料 {ln.material_code} 不可下推采购")
            mode = modes.get(ln.forecast_id)
            if channel == CHANNEL_PURCHASE_REQUISITION and mode == CHANNEL_PURCHASE_ORDER:
                raise BusinessLogicError("该销售预测已走采购订单，不能再下推采购申请")
            if channel == CHANNEL_PURCHASE_ORDER:
                if require_pr:
                    raise BusinessLogicError("组织要求先下推采购申请")
                if mode == CHANNEL_PURCHASE_REQUISITION:
                    raise BusinessLogicError("该销售预测已走采购申请，不能再直接下推采购订单")
        elif channel == CHANNEL_SALES_ORDER:
            pass
        else:
            raise BusinessLogicError("未知的销售预测下推目标")
        if qty > ln.remaining_quantity:
            raise BusinessLogicError(
                f"物料 {ln.material_code} 可下推数量为 {ln.remaining_quantity}，本次 {qty} 超出"
            )
        selected.append(ln)
    direct_forecasts = {ln.forecast_id for ln in selected}
    if channel == "demand_computation":
        blocked = [
            fid
            for fid in direct_forecasts
            if fid in explicit
            or any(
                row.work_order_quantity > 0 or row.purchase_quantity > 0
                for row in lines
                if row.forecast_id == fid
            )
        ]
        if blocked:
            raise BusinessLogicError("销售预测已有工单、采购或销售订单，不能再下推需求计算")
    return selected


async def list_push_candidates(
    tenant_id: int,
    channel: str,
    *,
    keyword: Optional[str] = None,
    forecast_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    forecast_ids = [int(forecast_id)] if forecast_id else None
    lines = await load_forecast_push_lines(
        tenant_id,
        forecast_ids=forecast_ids,
        keyword=keyword,
        only_audited=True,
    )
    from apps.kuaizhizao.models.sales_forecast import SalesForecast

    fids = sorted({ln.forecast_id for ln in lines})
    forecasts = (
        await SalesForecast.filter(tenant_id=tenant_id, id__in=fids, deleted_at__isnull=True).all()
        if fids
        else []
    )
    pushed = {
        int(f.id)
        for f in forecasts
        if bool(getattr(f, "planning_pushed_to_computation", False))
    }
    modes = await forecast_procurement_mode_by_id(tenant_id, fids)
    require_pr = await require_purchase_requisition_for_tenant(tenant_id)
    rows: List[Dict[str, Any]] = []
    for ln in lines:
        if ln.forecast_id in pushed:
            continue
        if channel == CHANNEL_WORK_ORDER and not ln.make_eligible:
            continue
        if channel in (CHANNEL_PURCHASE_REQUISITION, CHANNEL_PURCHASE_ORDER) and not ln.buy_eligible:
            continue
        mode = modes.get(ln.forecast_id)
        if channel == CHANNEL_PURCHASE_REQUISITION and mode == CHANNEL_PURCHASE_ORDER:
            continue
        if channel == CHANNEL_PURCHASE_ORDER and (require_pr or mode == CHANNEL_PURCHASE_REQUISITION):
            continue
        if ln.remaining_quantity <= 0:
            continue
        rows.append(
            {
                "id": ln.item_id,
                "forecast_id": ln.forecast_id,
                "forecast_code": ln.forecast_code,
                "forecast_name": ln.forecast_name,
                "item_id": ln.item_id,
                "material_id": ln.material_id,
                "material_code": ln.material_code,
                "material_name": ln.material_name,
                "material_spec": ln.material_spec,
                "material_unit": ln.material_unit,
                "forecast_date": ln.forecast_date.isoformat() if ln.forecast_date else None,
                "variant_attributes": ln.variant_attributes,
                "forecast_quantity": float(ln.forecast_quantity),
                "consumed_quantity": float(ln.consumed_quantity),
                "pushed_work_order_quantity": float(ln.work_order_quantity),
                "pushed_purchase_quantity": float(ln.purchase_quantity),
                "max_push_quantity": float(ln.remaining_quantity),
            }
        )
    return rows


def _selected_quantities(
    lines: Sequence[ForecastLinePush],
    quantities: Optional[Dict[int, Decimal]],
) -> List[tuple[ForecastLinePush, Decimal]]:
    out: List[tuple[ForecastLinePush, Decimal]] = []
    for ln in lines:
        qty = ln.remaining_quantity
        if quantities and ln.item_id in quantities:
            qty = quantities[ln.item_id]
        if qty > 0:
            out.append((ln, qty))
    return out


async def resolve_push_selection(
    tenant_id: int,
    channel: str,
    *,
    forecast_id: Optional[int] = None,
    item_ids: Optional[Sequence[int]] = None,
    quantities: Optional[Dict[int, Decimal]] = None,
) -> List[tuple[ForecastLinePush, Decimal]]:
    if item_ids:
        picks = []
        for iid in item_ids:
            qty = quantities.get(int(iid)) if quantities else None
            if qty is None:
                lines = await load_forecast_push_lines(
                    tenant_id, item_ids=[int(iid)], only_audited=True
                )
                if not lines or lines[0].remaining_quantity <= 0:
                    raise BusinessLogicError("所选销售预测明细没有可下推数量")
                qty = lines[0].remaining_quantity
            picks.append((int(iid), qty))
    elif forecast_id:
        lines = await load_forecast_push_lines(
            tenant_id, forecast_ids=[int(forecast_id)], only_audited=True
        )
        eligible = []
        for ln in lines:
            if channel == CHANNEL_WORK_ORDER and not ln.make_eligible:
                continue
            if channel in (CHANNEL_PURCHASE_REQUISITION, CHANNEL_PURCHASE_ORDER) and not ln.buy_eligible:
                continue
            if ln.remaining_quantity <= 0:
                continue
            qty = quantities.get(ln.item_id) if quantities and ln.item_id in quantities else ln.remaining_quantity
            eligible.append((ln.item_id, qty))
        picks = eligible
    else:
        raise BusinessLogicError("请指定销售预测或明细")
    checked = await assert_forecast_push_quantities(tenant_id, picks, channel)
    qty_by_id = {int(iid): qty for iid, qty in picks}
    return [(ln, qty_by_id[ln.item_id]) for ln in checked]


async def draft_sales_order_from_forecast(
    tenant_id: int,
    *,
    forecast_id: Optional[int] = None,
    item_ids: Optional[Sequence[int]] = None,
    quantities: Optional[Dict[int, Decimal]] = None,
) -> Dict[str, Any]:
    from apps.master_data.models.material import Material
    from apps.master_data.services.partner_material_price_defaults import material_default_tax_rate

    selected = await resolve_push_selection(
        tenant_id,
        CHANNEL_SALES_ORDER,
        forecast_id=forecast_id,
        item_ids=item_ids,
        quantities=quantities,
    )
    mids = [ln.material_id for ln, _qty in selected]
    materials = await Material.filter(tenant_id=tenant_id, id__in=mids, deleted_at__isnull=True).all()
    material_by_id = {int(m.id): m for m in materials}
    today = to_site_date(resolve_business_datetime())
    items = []
    dates: List[date] = []
    codes: List[str] = []
    forecast_ids: List[int] = []
    for ln, qty in selected:
        material = material_by_id.get(ln.material_id)
        tax = material_default_tax_rate(getattr(material, "defaults", None) or {}) if material else Decimal("0")
        delivery = ln.forecast_date or today
        dates.append(delivery)
        if ln.forecast_code not in codes:
            codes.append(ln.forecast_code)
        if ln.forecast_id not in forecast_ids:
            forecast_ids.append(ln.forecast_id)
        items.append(
            {
                "material_id": ln.material_id,
                "material_code": ln.material_code,
                "material_name": ln.material_name,
                "material_spec": ln.material_spec,
                "material_unit": ln.material_unit,
                "order_quantity": float(qty),
                "required_quantity": float(qty),
                "delivery_date": delivery.isoformat(),
                "unit_price": 0,
                "tax_rate": float(tax),
                "forecast_item_id": ln.item_id,
                "variant_attributes": ln.variant_attributes,
                "notes": f"销售预测 {ln.forecast_code} 明细#{ln.item_id}",
            }
        )
    primary = forecast_ids[0]
    code_label = "、".join(codes)
    create_payload: Dict[str, Any] = {
        "order_date": today.isoformat(),
        "delivery_date": min(dates).isoformat() if dates else today.isoformat(),
        "currency_code": "CNY",
        "exchange_rate": 1,
        "status": "草稿",
        "notes": f"由销售预测 {code_label} 转入，请补客户与价格",
        "items": items,
    }
    customer = resolve_forecast_lines_customer(ln for ln, _qty in selected)
    if customer is not None:
        create_payload["customer_id"] = customer[0]
        create_payload["customer_name"] = customer[1]
    return {
        "target_type": "sales_order",
        "source_type": "sales_forecast",
        "source_id": primary,
        "source_code": codes[0] if codes else "",
        "document_flow": {
            "documentFlowSourceType": "sales_forecast",
            "documentFlowSourceId": primary,
            "documentFlowSourceItemIds": [ln.item_id for ln, _qty in selected],
        },
        "create_payload": create_payload,
    }


async def draft_purchase_requisition_from_forecast(
    tenant_id: int,
    *,
    forecast_id: Optional[int] = None,
    item_ids: Optional[Sequence[int]] = None,
    quantities: Optional[Dict[int, Decimal]] = None,
) -> Dict[str, Any]:
    selected = await resolve_push_selection(
        tenant_id,
        CHANNEL_PURCHASE_REQUISITION,
        forecast_id=forecast_id,
        item_ids=item_ids,
        quantities=quantities,
    )
    today = to_site_date(resolve_business_datetime())
    items = []
    dates: List[date] = []
    codes: List[str] = []
    forecast_ids: List[int] = []
    for ln, qty in selected:
        req_date = ln.forecast_date or today
        dates.append(req_date)
        if ln.forecast_code not in codes:
            codes.append(ln.forecast_code)
        if ln.forecast_id not in forecast_ids:
            forecast_ids.append(ln.forecast_id)
        items.append(
            {
                "material_id": ln.material_id,
                "material_code": ln.material_code,
                "material_name": ln.material_name,
                "material_spec": ln.material_spec,
                "unit": ln.material_unit or "件",
                "quantity": float(qty),
                "suggested_unit_price": 0,
                "required_date": req_date.isoformat(),
                "sales_forecast_item_id": ln.item_id,
                "notes": f"销售预测 {ln.forecast_code} 明细#{ln.item_id}",
            }
        )
    primary = forecast_ids[0]
    code_label = "、".join(codes)
    return {
        "target_type": "purchase_requisition",
        "source_type": "sales_forecast",
        "source_id": primary,
        "source_code": codes[0] if codes else "",
        "document_flow": {
            "documentFlowSourceType": "sales_forecast",
            "documentFlowSourceId": primary,
        },
        "create_payload": {
            "requisition_code": "",
            "requisition_name": f"销售预测{code_label}请购",
            "requisition_date": today.isoformat(),
            "required_date": min(dates).isoformat() if dates else today.isoformat(),
            "source_type": "sales_forecast",
            "source_id": primary,
            "source_code": codes[0] if codes else "",
            "notes": f"由销售预测 {code_label} 直推生成",
            "items": items,
        },
    }


async def draft_purchase_order_from_forecast(
    tenant_id: int,
    *,
    forecast_id: Optional[int] = None,
    item_ids: Optional[Sequence[int]] = None,
    quantities: Optional[Dict[int, Decimal]] = None,
) -> Dict[str, Any]:
    from apps.master_data.models.material import Material
    from apps.master_data.models.supplier import Supplier
    from apps.master_data.services.partner_material_price_defaults import material_default_tax_rate

    selected = await resolve_push_selection(
        tenant_id,
        CHANNEL_PURCHASE_ORDER,
        forecast_id=forecast_id,
        item_ids=item_ids,
        quantities=quantities,
    )
    mids = [ln.material_id for ln, _qty in selected]
    materials = await Material.filter(tenant_id=tenant_id, id__in=mids, deleted_at__isnull=True).all()
    material_by_id = {int(m.id): m for m in materials}
    supplier_ids = set()
    for ln, _qty in selected:
        material = material_by_id.get(ln.material_id)
        sid = resolve_default_supplier_id_from_material(material) if material else None
        supplier_ids.add(int(sid or 0))
    supplier_id = next(iter(supplier_ids)) if len(supplier_ids) == 1 else 0
    if supplier_id > 0:
        supplier = await Supplier.get_or_none(tenant_id=tenant_id, id=supplier_id, deleted_at__isnull=True)
        supplier_name = supplier.name if supplier else resolve_default_supplier_name_from_material(
            material_by_id.get(selected[0][0].material_id)
        ) or f"供应商({supplier_id})"
    else:
        supplier_id = 0
        supplier_name = "待定供应商"
    today = to_site_date(resolve_business_datetime())
    items = []
    dates: List[date] = []
    codes: List[str] = []
    forecast_ids: List[int] = []
    for ln, qty in selected:
        material = material_by_id.get(ln.material_id)
        raw_tax = material_default_tax_rate(getattr(material, "defaults", None) or {}) if material else Decimal("0")
        from apps.kuaizhizao.utils.purchase_order_line_amounts import coalesce_purchase_tax_percent

        tax = coalesce_purchase_tax_percent(None, raw_tax)
        req_date = ln.forecast_date or today
        dates.append(req_date)
        if ln.forecast_code not in codes:
            codes.append(ln.forecast_code)
        if ln.forecast_id not in forecast_ids:
            forecast_ids.append(ln.forecast_id)
        items.append(
            {
                "material_id": ln.material_id,
                "material_code": ln.material_code,
                "material_name": ln.material_name,
                "material_spec": ln.material_spec,
                "ordered_quantity": float(qty),
                "unit": ln.material_unit or "件",
                "unit_price": 0,
                "display_unit_price": 0,
                "total_price": 0,
                "tax_rate": float(tax),
                "received_quantity": 0,
                "outstanding_quantity": float(qty),
                "required_date": req_date.isoformat(),
                "source_type": _SOURCE_FORECAST_ITEM,
                "source_id": ln.item_id,
                "sales_forecast_item_id": ln.item_id,
                "notes": f"销售预测 {ln.forecast_code} 明细#{ln.item_id}",
            }
        )
    primary = forecast_ids[0]
    code_label = "、".join(codes)
    delivery = min(dates) if dates else today
    return {
        "target_type": "purchase_order",
        "source_type": "sales_forecast",
        "source_id": primary,
        "source_code": codes[0] if codes else "",
        "document_flow": {
            "documentFlowSourceType": "sales_forecast",
            "documentFlowSourceId": primary,
        },
        "create_payload": {
            "supplier_id": supplier_id,
            "supplier_name": supplier_name,
            "order_date": today.isoformat(),
            "delivery_date": delivery.isoformat(),
            "order_type": "标准采购",
            "price_type": "tax_exclusive",
            "status": "草稿",
            "currency": "CNY",
            "exchange_rate": 1,
            "source_type": "sales_forecast",
            "source_id": primary,
            "notes": f"由销售预测 {code_label} 直推生成。默认供应商不一致时表头为待定供应商，可在新建页改选。",
            "items": items,
        },
    }


async def bind_explicit_sales_order_forecast_items(tenant_id: int, sales_order_id: int) -> None:
    """显式转销售订单：累加 consumed_quantity，并写预测到订单的单据关联。"""
    from apps.kuaizhizao.models.document_relation import DocumentRelation
    from apps.kuaizhizao.models.sales_forecast import SalesForecast
    from apps.kuaizhizao.models.sales_forecast_item import SalesForecastItem
    from apps.kuaizhizao.models.sales_order import SalesOrder
    from apps.kuaizhizao.models.sales_order_item import SalesOrderItem

    already = await DocumentRelation.filter(
        tenant_id=tenant_id,
        source_type="sales_forecast",
        target_type="sales_order",
        target_id=int(sales_order_id),
    ).exists()
    if already:
        return
    so_items = await SalesOrderItem.filter(
        tenant_id=tenant_id,
        sales_order_id=sales_order_id,
        forecast_item_id__isnull=False,
        deleted_at__isnull=True,
    ).all()
    if not so_items:
        return
    order = await SalesOrder.get_or_none(tenant_id=tenant_id, id=sales_order_id)
    qty_by_item: Dict[int, Decimal] = {}
    for it in so_items:
        iid = int(it.forecast_item_id or 0)
        if iid <= 0:
            continue
        qty_by_item[iid] = qty_by_item.get(iid, Decimal("0")) + _d(it.order_quantity)
    forecast_items = await SalesForecastItem.filter(tenant_id=tenant_id, id__in=list(qty_by_item)).all()
    forecast_ids = set()
    for fi in forecast_items:
        add = qty_by_item.get(int(fi.id), Decimal("0"))
        if add <= 0:
            continue
        fi.consumed_quantity = _d(getattr(fi, "consumed_quantity", 0)) + add
        await fi.save(update_fields=["consumed_quantity", "updated_at"])
        forecast_ids.add(int(fi.forecast_id))
    forecasts = await SalesForecast.filter(tenant_id=tenant_id, id__in=list(forecast_ids)).all()
    for forecast in forecasts:
        exists = await DocumentRelation.filter(
            tenant_id=tenant_id,
            source_type="sales_forecast",
            source_id=int(forecast.id),
            target_type="sales_order",
            target_id=int(sales_order_id),
        ).exists()
        if exists:
            continue
        await DocumentRelation.create(
            tenant_id=tenant_id,
            source_type="sales_forecast",
            source_id=int(forecast.id),
            source_code=forecast.forecast_code,
            source_name=forecast.forecast_name,
            target_type="sales_order",
            target_id=int(sales_order_id),
            target_code=getattr(order, "order_code", None) if order else None,
            target_name=getattr(order, "order_name", None) if order else None,
            relation_type="source",
            relation_mode="push",
            relation_desc="销售预测转销售订单",
        )


async def release_sales_order_forecast_consumption(tenant_id: int, sales_order_id: int) -> None:
    from apps.kuaizhizao.models.document_relation import DocumentRelation
    from apps.kuaizhizao.models.sales_forecast_item import SalesForecastItem
    from apps.kuaizhizao.models.sales_order_item import SalesOrderItem

    await DocumentRelation.filter(
        tenant_id=tenant_id,
        source_type="sales_forecast",
        target_type="sales_order",
        target_id=int(sales_order_id),
    ).delete()

    so_items = await SalesOrderItem.filter(
        tenant_id=tenant_id,
        sales_order_id=sales_order_id,
        forecast_item_id__isnull=False,
    ).all()
    qty_by_item: Dict[int, Decimal] = {}
    for it in so_items:
        iid = int(it.forecast_item_id or 0)
        if iid <= 0:
            continue
        qty_by_item[iid] = qty_by_item.get(iid, Decimal("0")) + _d(it.order_quantity)
    if not qty_by_item:
        return
    forecast_items = await SalesForecastItem.filter(tenant_id=tenant_id, id__in=list(qty_by_item)).all()
    for fi in forecast_items:
        sub = qty_by_item.get(int(fi.id), Decimal("0"))
        nxt = _d(getattr(fi, "consumed_quantity", 0)) - sub
        fi.consumed_quantity = nxt if nxt > 0 else Decimal("0")
        await fi.save(update_fields=["consumed_quantity", "updated_at"])


async def assert_forecast_direct_push_allowed(tenant_id: int, forecast_id: int) -> None:
    """下推需求计算前：已有工单、采购或显式转销售订单则拒绝。"""
    lines = await load_forecast_push_lines(
        tenant_id, forecast_ids=[forecast_id], only_audited=False
    )
    explicit = await _explicit_sales_order_forecast_ids(tenant_id, [forecast_id])
    if forecast_id in explicit or any(
        ln.work_order_quantity > 0 or ln.purchase_quantity > 0 for ln in lines
    ):
        raise BusinessLogicError("销售预测已有工单、采购或销售订单，不能再下推需求计算")

"""采购订单指标卡统计：计数、金额合计、本月到货全部集合化聚合（规范 L3：统计不得把整列取回内存再算）。

改造前每个计数各发一条 COUNT，年度与近 7 月金额把整列取回内存求和，本月到货率把当月全部订单行取回
内存累加——一次请求 17 条 SQL，取回的行数随订单量增长。现在计数合并成一条；当月订单 id 一条；
年度、近 7 月金额与本月到货的数量合计在数据库里算、合并成一条。供应商准时交货率的逐行逻辑未动。
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Any

from loguru import logger
from tortoise.functions import Count, Sum
from tortoise.queryset import QuerySet

from apps.kuaizhizao.models.purchase_order import PurchaseOrder, PurchaseOrderItem
from core.utils.multi_count import count_many, scalar_many
from core.utils.timezone_utils import coerce_business_datetime_to_utc, to_site_date
from core.utils.trend_periods import recent_months

AUDITED = ("AUDITED", "已审核", "CONFIRMED", "已确认", "audited", "已通过")
PENDING_REVIEW = ("PENDING", "PENDING_REVIEW", "待审核", "pending_review")
# 活跃订单不含草稿与已取消；金额合计只排除已取消
INACTIVE = ["DRAFT", "草稿", "draft", "CANCELLED", "已取消", "cancelled"]
CANCELLED = ["CANCELLED", "已取消", "cancelled"]
REJECTED = ["REJECTED", "已驳回", "审核驳回", "驳回", "rejected"]
ARRIVED = list(AUDITED) + ["received", "partial_received", "completed", "已收货", "部分收货", "已完成"]
TREND_MONTHS = 7


def _amount_total(query: QuerySet) -> QuerySet:
    """金额合计（数据库聚合，一行一列；没有匹配订单时为 None）。"""
    return query.annotate(total=Sum("total_amount")).values("total")


async def _supplier_on_time_rate(tenant_id: int, year_start: date) -> float:
    """供应商准时交货率：与「供应商交货统计」同口径。

    当年已确认入库行：站点日历入库日 <= 采购订单行要求到货日。
    """
    from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt
    from apps.kuaizhizao.models.purchase_receipt_item import PurchaseReceiptItem

    year_start_utc = coerce_business_datetime_to_utc(datetime.combine(year_start, time.min))
    year_receipts = await PurchaseReceipt.filter(
        tenant_id=tenant_id,
        deleted_at__isnull=True,
        receipt_time__isnull=False,
        receipt_time__gte=year_start_utc,
    ).values("id", "receipt_time")
    receipt_map = {r["id"]: r for r in year_receipts}
    timed_count = 0
    ontime_count = 0
    if receipt_map:
        year_lines = await PurchaseReceiptItem.filter(
            tenant_id=tenant_id,
            deleted_at__isnull=True,
            receipt_id__in=list(receipt_map.keys()),
        ).values("receipt_id", "purchase_order_item_id", "receipt_time")
        poi_ids = [int(ln["purchase_order_item_id"]) for ln in year_lines if ln.get("purchase_order_item_id")]
        required_map: dict[int, Any] = {}
        if poi_ids:
            for poi in await PurchaseOrderItem.filter(id__in=poi_ids).values("id", "required_date"):
                required_map[int(poi["id"])] = poi.get("required_date")
        for ln in year_lines:
            head = receipt_map.get(ln.get("receipt_id"), {})
            raw_rt = ln.get("receipt_time") or head.get("receipt_time")
            if isinstance(raw_rt, datetime):
                rec_d = to_site_date(raw_rt)
            elif isinstance(raw_rt, date):
                rec_d = raw_rt
            else:
                continue
            req_raw = required_map.get(int(ln["purchase_order_item_id"])) if ln.get("purchase_order_item_id") else None
            if isinstance(req_raw, datetime):
                req_d = to_site_date(req_raw)
            elif type(req_raw) is date:
                req_d = req_raw
            else:
                continue
            timed_count += 1
            if rec_d <= req_d:
                ontime_count += 1
    return round(ontime_count / timed_count * 100, 1) if timed_count else 0.0


async def collect_purchase_order_statistics(tenant_id: int, today: date) -> dict[str, Any]:
    """采购订单指标卡数据。与改造前一致：按租户取全部订单，不排除已软删除的订单。"""
    base = PurchaseOrder.filter(tenant_id=tenant_id)

    try:
        active_count, pending_review_count, in_progress_count = await count_many([
            base.exclude(status__in=INACTIVE).exclude(review_status__in=REJECTED),
            base.filter(review_status__in=list(PENDING_REVIEW)),
            base.filter(status__in=list(AUDITED)).exclude(review_status__in=REJECTED),
        ])
    except Exception as e:
        logger.warning(f"purchase-statistics counts: {e}")
        active_count = pending_review_count = in_progress_count = 0

    try:
        from apps.kuaizhizao.services.purchase_arrival_warning_service import (
            PurchaseArrivalWarningService,
        )

        overdue_count = await PurchaseArrivalWarningService().count_overdue_open_lines(tenant_id)
    except Exception as e:
        logger.warning(f"purchase-statistics overdue: {e}")
        overdue_count = 0

    try:
        year_start = date(today.year, 1, 1)
        month_start = date(today.year, today.month, 1)
        month_orders = base.filter(order_date__gte=month_start).exclude(status__in=CANCELLED)
        month_order_ids = [int(pk) for pk in await month_orders.values_list("id", flat=True)]
        aggregate_queries = [
            _amount_total(base.filter(order_date__gte=year_start).exclude(status__in=CANCELLED)),  # 年度总额
            *(  # 近 7 月每月签约额
                _amount_total(base.filter(order_date__gte=start, order_date__lte=end).exclude(status__in=CANCELLED))
                for _, start, end in recent_months(today, TREND_MONTHS)
            ),
        ]
        if month_order_ids:
            month_items = PurchaseOrderItem.filter(order_id__in=month_order_ids)
            aggregate_queries += [
                month_items.annotate(value=Sum("ordered_quantity")).values("value"),  # 本月订购数量
                month_items.annotate(value=Sum("received_quantity")).values("value"),  # 本月已到货数量
                month_orders.filter(status__in=ARRIVED).annotate(value=Count("id")).values("value"),  # 本月已到货订单
                month_orders.annotate(value=Count("id")).values("value"),  # 本月订单
            ]
        values = [float(value or 0) for value in await scalar_many(aggregate_queries)]
        annual_total_amount, *trend_annual = values[: TREND_MONTHS + 1]
        monthly_arrival_rate = 0.0
        if month_order_ids:
            month_total_qty, month_received_qty, month_arrived, month_total = values[TREND_MONTHS + 1 :]
            if month_total_qty > 0:
                monthly_arrival_rate = round(min(100.0, month_received_qty / month_total_qty * 100), 1)
            else:
                monthly_arrival_rate = round(month_arrived / month_total * 100, 1) if month_total else 0.0
        supplier_on_time_rate = await _supplier_on_time_rate(tenant_id, year_start)
    except Exception as e:
        logger.warning(f"purchase-statistics amounts: {e}")
        annual_total_amount = 0
        monthly_arrival_rate = 0
        supplier_on_time_rate = 0
        trend_annual = [0] * TREND_MONTHS

    return {
        "active_count": active_count,
        "pending_review_count": pending_review_count,
        "in_progress_count": in_progress_count,
        "overdue_count": overdue_count,
        "total_amount": round(annual_total_amount, 2),
        "annual_total_amount": round(annual_total_amount, 2),
        "monthly_arrival_rate": monthly_arrival_rate,
        "supplier_on_time_rate": supplier_on_time_rate,
        "trends": {
            "arrival_rate": [monthly_arrival_rate] * TREND_MONTHS,
            "annual_total": trend_annual,
        },
    }

"""销售订单指标卡统计：全部数值固定两条 SQL（规范 L3：统计必须集合化聚合，条数不随数据量变化）。

改造前每个指标各发一条 COUNT，金额把整列取回内存求和，近 7 天、近 7 月在循环里逐日逐月查库，
一次请求 46 条 SQL。现在全部 COUNT 合并成一条、全部金额合计在数据库里算并合并成一条。
"""

from __future__ import annotations

from datetime import date
from typing import Any

from loguru import logger
from tortoise.functions import Sum
from tortoise.queryset import QuerySet

from core.utils.multi_count import count_many, scalar_many
from core.utils.trend_periods import recent_days, recent_months

AUDITED = ("AUDITED", "已审核", "CONFIRMED", "已确认")
PENDING_REVIEW = ("PENDING", "PENDING_REVIEW", "待审核")
REJECTED = ["REJECTED", "已驳回", "审核驳回", "驳回"]
CANCELLED = ["CANCELLED", "已取消"]
CLOSED = ["CANCELLED", "已取消", "COMPLETED", "已完成", "FINISHED"]
TREND_DAYS = 7
TREND_MONTHS = 7


def _overdue(query: QuerySet, day: date) -> QuerySet:
    """交货日期早于 day、已审核/已确认且未驳回。"""
    return query.filter(delivery_date__lt=day, status__in=list(AUDITED)).exclude(review_status__in=REJECTED)


def _amount_total(query: QuerySet) -> QuerySet:
    """金额合计（数据库聚合，一行一列；没有匹配订单时为 None）。"""
    return query.annotate(total=Sum("total_amount")).values("total")


async def collect_sales_order_statistics(query: QuerySet, today: date) -> dict[str, Any]:
    """对已施加租户隔离与数据范围的查询集取指标卡的全部数值。"""
    days = recent_days(today, TREND_DAYS)
    months = recent_months(today, TREND_MONTHS)

    count_queries = [
        query.exclude(status__in=CANCELLED).exclude(review_status__in=REJECTED),  # 活跃订单
        query.filter(review_status__in=list(PENDING_REVIEW)),  # 待审核
        query.filter(order_date=today),  # 今日新签
        query.filter(status__in=list(AUDITED)).exclude(review_status__in=REJECTED),  # 执行中
        query.exclude(status__in=CLOSED).exclude(review_status__in=REJECTED),  # 未清订单
        _overdue(query, today),  # 逾期未交
        *(query.filter(order_date=day) for day in days),  # 近 7 天每日新签
        *(_overdue(query, day) for day in days),  # 近 7 天每日逾期
    ]
    try:
        counts = await count_many(count_queries)
    except Exception as e:
        logger.warning(f"sales-order-statistics counts: {e}")
        counts = [0] * len(count_queries)

    (active_count, pending_review_count, today_new_count, in_progress_count, unfulfilled_count, overdue_count, *trend_counts) = counts
    trend_new_counts = trend_counts[:TREND_DAYS]
    trend_overdue_counts = trend_counts[TREND_DAYS:]

    try:
        last_year_today = today.replace(year=today.year - 1)
        effective = query.exclude(status__in=CANCELLED).exclude(review_status__in=REJECTED)
        amounts = await scalar_many([
            _amount_total(query.filter(order_date=today).exclude(status__in=CANCELLED)),  # 今日新签总额
            _amount_total(effective.filter(order_date__gte=date(today.year, 1, 1))),  # 年度总额
            _amount_total(query.filter(  # 去年同期累计
                order_date__gte=date(today.year - 1, 1, 1),
                order_date__lte=last_year_today,
            ).exclude(status__in=CANCELLED)),
            *(_amount_total(query.filter(order_date=day).exclude(status__in=CANCELLED)) for day in days),  # 近 7 天每日新签额
            *(  # 近 7 月每月新签额
                _amount_total(effective.filter(order_date__gte=month_start, order_date__lte=month_end))
                for _, month_start, month_end in months
            ),
        ])
        values = [float(value or 0) for value in amounts]
        today_new_amount, annual_total_amount, last_annual_total, *trend_amounts = values
        trend_amount_values = trend_amounts[:TREND_DAYS]
        trend_annual_values = trend_amounts[TREND_DAYS:]

        annual_total_yoy = (
            round((annual_total_amount - last_annual_total) / last_annual_total * 100, 1)
            if last_annual_total > 0
            else 0
        )
        avg_delivery_cycle = 5.2
        trend_today_new = [{"date": day.isoformat(), "value": value} for day, value in zip(days, trend_new_counts)]
        trend_today_amount = [
            {"date": day.isoformat(), "value": round(value, 2)} for day, value in zip(days, trend_amount_values)
        ]
        trend_overdue = [{"date": day.isoformat(), "value": value} for day, value in zip(days, trend_overdue_counts)]
        trend_annual = [
            {"date": label, "value": round(value, 2)} for (label, _, _), value in zip(months, trend_annual_values)
        ]
    except Exception as e:
        logger.warning(f"sales-order-statistics amount/trends error: {e}")
        today_new_amount = 0
        annual_total_amount = 0
        annual_total_yoy = 0
        avg_delivery_cycle = 0
        trend_today_new = [{"date": day.isoformat(), "value": 0} for day in days]
        trend_today_amount = [{"date": day.isoformat(), "value": 0} for day in days]
        trend_overdue = [{"date": day.isoformat(), "value": 0} for day in days]
        trend_annual = [{"date": label, "value": 0} for label, _, _ in months]

    trend_unfulfilled = [{"date": item["date"], "value": unfulfilled_count} for item in trend_today_new]
    trend_pending_review = [{"date": item["date"], "value": pending_review_count} for item in trend_today_new]

    # 昨日对比值（用于「较昨日」展示）
    yesterday_today_new = trend_today_new[-2]["value"] if len(trend_today_new) > 1 else 0
    yesterday_today_amount = trend_today_amount[-2]["value"] if len(trend_today_amount) > 1 else 0
    yesterday_overdue = trend_overdue[-2]["value"] if len(trend_overdue) > 1 else 0
    yesterday_unfulfilled = trend_unfulfilled[-2]["value"] if len(trend_unfulfilled) > 1 else 0
    yesterday_pending_review = trend_pending_review[-2]["value"] if len(trend_pending_review) > 1 else 0

    return {
        "active_count": active_count,
        "pending_review_count": pending_review_count,
        "today_new_count": today_new_count,
        "today_new_amount": round(today_new_amount, 2),
        "in_progress_count": in_progress_count,
        "unfulfilled_count": unfulfilled_count,
        "overdue_count": overdue_count,
        "annual_total_amount": round(annual_total_amount, 2),
        "annual_total_yoy": annual_total_yoy,
        "avg_delivery_cycle": avg_delivery_cycle,
        "yesterday_today_new": yesterday_today_new,
        "yesterday_today_amount": yesterday_today_amount,
        "yesterday_overdue": yesterday_overdue,
        "yesterday_unfulfilled": yesterday_unfulfilled,
        "yesterday_pending_review": yesterday_pending_review,
        "trend_today_new": trend_today_new,
        "trend_today_amount": trend_today_amount,
        "trend_overdue": trend_overdue,
        "trend_unfulfilled": trend_unfulfilled,
        "trend_pending_review": trend_pending_review,
        "trend_annual": trend_annual,
        "trends": {
            "today_new": [item["value"] for item in trend_today_new],
            "today_new_amount": [item["value"] for item in trend_today_amount],
            "unfulfilled": [item["value"] for item in trend_unfulfilled],
            "annual_total": [item["value"] for item in trend_annual],
        },
    }

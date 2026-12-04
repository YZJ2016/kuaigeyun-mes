"""工单指标卡统计：KPI 计数、近 7 天趋势、报工汇总固定两条 SQL（规范 L3：统计必须集合化聚合）。

改造前 KPI 用一条原生 SQL（失败再逐条 COUNT 兜底），7 天趋势在循环里每天 2 条 COUNT、并把当天全部
报工记录取回内存逐行累加，今天再取一次——一次请求 24 条 SQL，取回的行数还随报工量增长。
现在全部 COUNT 合并成一条，每天的报工汇总（合格/不合格/工序数/直通）在数据库里聚合后合并成一条。
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Any

from tortoise.expressions import Q
from tortoise.functions import Count, Sum
from tortoise.queryset import QuerySet

from apps.kuaizhizao.models.reporting_record import ReportingRecord
from apps.kuaizhizao.models.work_order import WorkOrder
from core.utils.multi_count import count_many, scalar_many
from core.utils.trend_periods import recent_days

IN_PROGRESS = ("released", "in_progress")
TREND_DAYS = 7
AGGREGATES_PER_DAY = 7


def _day_bounds(day: date) -> tuple[datetime, datetime]:
    """一个自然日的起止时刻；与列表页其它日期筛选一样由 ORM 解释。"""
    return datetime.combine(day, time.min), datetime.combine(day, time.max)


def _report_aggregates(records: QuerySet, start: datetime, end: datetime) -> list[QuerySet]:
    """一个自然日的报工汇总，拆成 7 个单值聚合（一行一列），空集为 None。

    直通率口径：只有非返工报工（rework_order_id 为空）参与；报工数量不大于 0 或为空时，
    该行的报工数量取「合格 + 不合格」。带条件的聚合只支持单个字段（条件求和时 ORM 会忽略
    算术表达式上的条件），所以「合格 + 不合格」拆成两项分别求和。
    """
    scoped = records.filter(reported_at__gte=start, reported_at__lte=end)
    first_pass = Q(rework_order_id__isnull=True)
    reported_as_is = first_pass & Q(reported_quantity__gt=0)
    reported_by_result = first_pass & (Q(reported_quantity__lte=0) | Q(reported_quantity__isnull=True))
    return [
        scoped.annotate(value=Sum("qualified_quantity")).values("value"),
        scoped.annotate(value=Sum("unqualified_quantity")).values("value"),
        scoped.annotate(value=Count("id")).values("value"),
        scoped.annotate(value=Sum("qualified_quantity", _filter=first_pass)).values("value"),
        scoped.annotate(value=Sum("reported_quantity", _filter=reported_as_is)).values("value"),
        scoped.annotate(value=Sum("qualified_quantity", _filter=reported_by_result)).values("value"),
        scoped.annotate(value=Sum("unqualified_quantity", _filter=reported_by_result)).values("value"),
    ]


async def collect_work_order_statistics(tenant_id: int, today: date, *, include_trends: bool) -> dict[str, Any]:
    """工单指标卡数据。``include_trends=False`` 只取 KPI 计数（手机工作台），固定 1 条 SQL。"""
    days = recent_days(today, TREND_DAYS)
    today_start, today_end = _day_bounds(today)
    work_orders = WorkOrder.filter(tenant_id=tenant_id, deleted_at__isnull=True)

    count_queries = [
        work_orders,  # 总数
        work_orders.filter(status__in=list(IN_PROGRESS)),  # 进行中
        work_orders.filter(status="completed", actual_end_date__gte=today_start, actual_end_date__lte=today_end),  # 今日完成
        work_orders.filter(status__in=list(IN_PROGRESS), planned_end_date__lt=today_start),  # 逾期
        work_orders.filter(status="draft"),  # 草稿
        work_orders.filter(status="completed"),  # 已完成
    ]
    if include_trends:
        # 趋势里「今天完成」与 KPI 同口径，直接复用 KPI 的数
        for day in days[:-1]:
            start, end = _day_bounds(day)
            count_queries.append(
                work_orders.filter(status="completed", actual_end_date__gte=start, actual_end_date__lte=end)
            )
        for day in days:
            # 当日逾期：计划结束日早于当日结束，且当日结束时未完成（进行中，或实际完成日晚于当日）
            _, end = _day_bounds(day)
            count_queries.append(
                work_orders.filter(planned_end_date__lt=end).filter(
                    Q(status__in=list(IN_PROGRESS)) | Q(status="completed", actual_end_date__gt=end)
                )
            )
    (total_count, in_progress_count, completed_today_count, overdue_count, draft_count, completed_count, *trend_counts) = (
        await count_many(count_queries)
    )

    if not include_trends:
        return {
            "in_progress_count": in_progress_count,
            "completed_today_count": completed_today_count,
            "overdue_count": overdue_count,
            "draft_count": draft_count,
            "completed_count": completed_count,
        }

    records = ReportingRecord.filter(tenant_id=tenant_id)
    aggregates = await scalar_many(
        [query for day in days for query in _report_aggregates(records, *_day_bounds(day))]
    )
    daily: list[dict[str, int | float]] = []
    for index in range(TREND_DAYS):
        out_sum, unq_sum, operation_count, first_pass_out, reported_as_is, qualified_by_result, unqualified_by_result = (
            float(value or 0) for value in aggregates[index * AGGREGATES_PER_DAY : (index + 1) * AGGREGATES_PER_DAY]
        )
        total_qty = out_sum + unq_sum
        first_pass_total = reported_as_is + qualified_by_result + unqualified_by_result
        daily.append(
            {
                "output": int(out_sum),
                "operation_count": int(operation_count),
                "yield": round(out_sum / total_qty * 100, 1) if total_qty > 0 else 0,  # 合格率 = 合格 / 总报工
                "first_pass_yield": (
                    round(first_pass_out / first_pass_total * 100, 1) if first_pass_total > 0 else 0
                ),
            }
        )

    def _trend(key: str) -> list[dict[str, Any]]:
        return [
            {"date": day.isoformat(), "value": item[key]} for day, item in zip(days, daily)
        ]

    trend_completed = [
        {"date": day.isoformat(), "value": value}
        for day, value in zip(days, [*trend_counts[: TREND_DAYS - 1], completed_today_count])
    ]
    trend_overdue = [
        {"date": day.isoformat(), "value": value} for day, value in zip(days, trend_counts[TREND_DAYS - 1 :])
    ]
    trend_output = _trend("output")
    trend_operation_count = _trend("operation_count")
    trend_yield = _trend("yield")
    trend_first_pass_yield = _trend("first_pass_yield")

    # 今日数值就是趋势的最后一天
    qualified_output_today = daily[-1]["output"]
    qualified_rate_today = daily[-1]["yield"]
    operation_completed_today = daily[-1]["operation_count"]

    total_wip = in_progress_count  # 在制品数 = 进行中工单数
    completion_rate = round(completed_count / total_count * 100, 1) if total_count > 0 else 0
    on_time_completion_proxy = round(completed_count / (completed_count + overdue_count or 1) * 100, 1)
    # 计划达成率：completed_today / (completed_today + overdue) 的简化近似
    plan_denom = completed_today_count + overdue_count or 1
    plan_achievement_rate = round(completed_today_count / plan_denom * 100, 1)
    manufacturing_lead_time = 0  # 需复杂计算，暂返回 0

    trend_wip = [{"date": item["date"], "value": total_wip} for item in trend_completed]
    trend_draft = [{"date": item["date"], "value": draft_count} for item in trend_completed]

    # 昨日对比值（趋势倒数第二天，用于「较昨日」展示）
    def _yesterday(trend: list[dict[str, Any]]) -> Any:
        return trend[-2]["value"] if len(trend) > 1 else 0

    return {
        "in_progress_count": in_progress_count,
        "completed_today_count": completed_today_count,
        "overdue_count": overdue_count,
        "draft_count": draft_count,
        "completed_count": completed_count,
        "total_count": total_count,
        "completion_rate": completion_rate,
        "qualified_output_today": qualified_output_today,
        "qualified_rate_today": qualified_rate_today,
        "operation_completed_today": operation_completed_today,
        "total_wip": total_wip,
        "yesterday_completed_count": _yesterday(trend_completed),
        "yesterday_operation_count": _yesterday(trend_operation_count),
        "yesterday_qualified_output": _yesterday(trend_output),
        "yesterday_qualified_rate": _yesterday(trend_yield),
        "yesterday_first_pass_yield": _yesterday(trend_first_pass_yield),
        "yesterday_wip": _yesterday(trend_wip),
        "yesterday_overdue_count": _yesterday(trend_overdue),
        "yesterday_draft_count": _yesterday(trend_draft),
        "first_pass_yield": trend_first_pass_yield[-1]["value"] if trend_first_pass_yield else 0,
        "on_time_completion_proxy": on_time_completion_proxy,
        "plan_achievement_rate": plan_achievement_rate,
        "manufacturing_lead_time": manufacturing_lead_time,
        "trend_completed": trend_completed,
        "trend_output": trend_output,
        "trend_yield": trend_yield,
        "trend_first_pass_yield": trend_first_pass_yield,
        "trend_operation_count": trend_operation_count,
        "trend_wip": trend_wip,
        "trend_overdue": trend_overdue,
        "trend_draft": trend_draft,
        "trends": {
            "output": [item["value"] for item in trend_output],
            "completed": [item["value"] for item in trend_completed],
            "yield": [item["value"] for item in trend_yield],
            "first_pass_yield": [item["value"] for item in trend_first_pass_yield],
            "operation_count": [item["value"] for item in trend_operation_count],
            "wip": [total_wip] * TREND_DAYS,
            "overdue": [item["value"] for item in trend_overdue],
            "draft": [item["value"] for item in trend_draft],
        },
    }

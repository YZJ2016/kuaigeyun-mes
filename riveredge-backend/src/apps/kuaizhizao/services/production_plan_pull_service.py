"""生产计划 -> 工单取单/带入服务（spec 428）。

生产计划已从计划管理侧栏撤下，工单侧按已审核计划的明细剩余数量带入：
剩余 = planned_quantity - 该明细已关联工单（ProductionPlanItem.work_order_id，
未删除）的 quantity；无关联工单则剩余 = planned_quantity。剩余 <= 0 的行不带入。
不新增已下推数量或剩余数量列。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from infra.exceptions.exceptions import BusinessLogicError, NotFoundError


_PRODUCTION_PLAN_APPROVED_STATUSES = (
    "APPROVED",
    "已通过",
    "审核通过",
    "通过",
    "已审核",
)


def _dec(v: Any) -> Decimal:
    try:
        return Decimal(str(v or 0))
    except Exception:
        return Decimal("0")


def production_plan_is_approved(plan: Any) -> bool:
    """生产计划是否已审核：审核状态通过或流程状态 approved。"""
    review_status = str(getattr(plan, "review_status", "") or "").strip()
    plan_status = str(getattr(plan, "plan_status", "") or "").strip().lower()
    return review_status in _PRODUCTION_PLAN_APPROVED_STATUSES or plan_status == "approved"


async def _linked_work_order_quantities(
    tenant_id: int, items: List[Any]
) -> Dict[int, Decimal]:
    """plan_item_id -> 已关联工单（未删除）的计划生产数量 quantity。"""
    from apps.kuaizhizao.models.work_order import WorkOrder

    wo_ids = {
        int(it.work_order_id)
        for it in items
        if getattr(it, "work_order_id", None)
    }
    if not wo_ids:
        return {}
    wos = await WorkOrder.filter(
        tenant_id=tenant_id, id__in=list(wo_ids), deleted_at__isnull=True
    ).all()
    wo_qty = {int(w.id): _dec(w.quantity) for w in wos}
    result: Dict[int, Decimal] = {}
    for it in items:
        wid = getattr(it, "work_order_id", None)
        if wid and int(wid) in wo_qty:
            result[int(it.id)] = wo_qty[int(wid)]
    return result


async def production_plan_item_remaining(
    tenant_id: int, item: Any
) -> Decimal:
    """单条计划明细剩余可带数量。"""
    linked = await _linked_work_order_quantities(tenant_id, [item])
    pushed = linked.get(int(item.id), Decimal("0"))
    return _dec(item.planned_quantity) - pushed


async def assert_production_plan_item_pushable(
    tenant_id: int, production_plan_item_id: int, quantity: Any
) -> Tuple[Any, Any]:
    """校验计划明细可带入工单：计划已审核且本次数量不超过剩余。

    返回 (plan, item)。校验失败抛业务异常。
    """
    from apps.kuaizhizao.models.production_plan import ProductionPlan
    from apps.kuaizhizao.models.production_plan_item import ProductionPlanItem

    item = await ProductionPlanItem.get_or_none(
        tenant_id=tenant_id, id=int(production_plan_item_id)
    )
    if not item:
        raise NotFoundError(f"生产计划明细不存在: {production_plan_item_id}")
    plan = await ProductionPlan.get_or_none(
        tenant_id=tenant_id, id=int(item.plan_id), deleted_at__isnull=True
    )
    if not plan:
        raise NotFoundError(f"生产计划不存在: {item.plan_id}")
    if not production_plan_is_approved(plan):
        raise BusinessLogicError(
            f"生产计划 {plan.plan_code} 未审核，不能下推生产工单"
        )
    remaining = await production_plan_item_remaining(tenant_id, item)
    qty = _dec(quantity)
    if qty <= 0:
        raise BusinessLogicError("带入数量必须大于 0")
    if qty > remaining:
        raise BusinessLogicError(
            f"生产计划 {plan.plan_code} 物料 {item.material_code} "
            f"剩余可下推数量为 {remaining}，不能超过剩余数量"
        )
    return plan, item


async def list_production_plan_work_order_pull_lines(
    tenant_id: int,
    *,
    skip: int = 0,
    limit: int = 20,
    keyword: Optional[str] = None,
    production_plan_id: Optional[int] = None,
    pullable_only: bool = True,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
) -> Dict[str, Any]:
    """已审核生产计划明细的工单开口行（按剩余数量带入）。"""
    from apps.kuaizhizao.models.production_plan import ProductionPlan
    from apps.kuaizhizao.models.production_plan_item import ProductionPlanItem
    from apps.kuaizhizao.utils.inventory_helper import paginate_pull_lines_with_stock
    from apps.kuaizhizao.utils.pull_query_date_filter import (
        apply_pull_query_document_date_filter,
    )

    pq = ProductionPlan.filter(tenant_id=tenant_id, deleted_at__isnull=True)
    if production_plan_id is not None:
        pq = pq.filter(id=int(production_plan_id))
    pq = apply_pull_query_document_date_filter(
        pq, field="plan_start_date", date_from=date_from, date_to=date_to
    )
    plans = await pq.all()
    plans = [p for p in plans if production_plan_is_approved(p)]
    if not plans:
        return {"data": [], "total": 0}
    plan_by_id = {int(p.id): p for p in plans}
    items = await ProductionPlanItem.filter(
        tenant_id=tenant_id, plan_id__in=list(plan_by_id.keys())
    ).order_by("id")
    linked_qty = await _linked_work_order_quantities(tenant_id, items)
    kw = (keyword or "").strip().lower()
    lines: List[Dict[str, Any]] = []
    for it in items:
        plan = plan_by_id.get(int(it.plan_id))
        if not plan:
            continue
        planned = _dec(it.planned_quantity)
        pushed = linked_qty.get(int(it.id), Decimal("0"))
        remaining = planned - pushed
        if pullable_only and remaining <= 0:
            continue
        if kw:
            hay = " ".join(
                [
                    str(plan.plan_code or ""),
                    str(plan.plan_name or ""),
                    str(it.material_code or ""),
                    str(it.material_name or ""),
                    str(it.notes or ""),
                ]
            ).lower()
            if kw not in hay:
                continue
        planned_date = getattr(it, "planned_date", None)
        lines.append(
            {
                "id": int(it.id),
                "line_id": int(it.id),
                "production_plan_item_id": int(it.id),
                "production_plan_id": int(plan.id),
                "plan_code": plan.plan_code,
                "plan_name": plan.plan_name,
                "plan_date": str(planned_date) if planned_date else None,
                "material_id": it.material_id,
                "material_code": it.material_code,
                "material_name": it.material_name,
                "unit": None,
                "quantity": float(planned),
                "transferred_quantity": float(pushed),
                "remaining_quantity": float(remaining),
                "required_date": str(planned_date) if planned_date else None,
                "line_notes": (str(it.notes).strip() if it.notes else None),
                "work_order_id": it.work_order_id,
            }
        )
    lines.sort(
        key=lambda r: (
            str(r.get("plan_date") or ""),
            str(r.get("plan_code") or ""),
            int(r.get("id") or 0),
        ),
        reverse=True,
    )
    return await paginate_pull_lines_with_stock(tenant_id, lines, skip, limit)


async def link_production_plan_item_to_work_order(
    tenant_id: int,
    *,
    plan: Any,
    item: Any,
    work_order: Any,
    created_by: int,
) -> None:
    """工单保存后回写计划明细来源：标记已关联工单 + DocumentRelation。

    调用方须在事务内（create_work_order 已包 in_transaction）。
    """
    from apps.kuaizhizao.schemas.document_relation import DocumentRelationCreate
    from apps.kuaizhizao.services.document_relation_new_service import (
        DocumentRelationNewService,
    )

    item.work_order_id = int(work_order.id)
    if hasattr(item, "updated_by"):
        item.updated_by = created_by
    await item.save()
    await DocumentRelationNewService().create_relation(
        tenant_id=tenant_id,
        relation_data=DocumentRelationCreate(
            source_type="production_plan",
            source_id=int(plan.id),
            source_code=str(plan.plan_code or ""),
            source_name=str(plan.plan_name or ""),
            target_type="work_order",
            target_id=int(work_order.id),
            target_code=str(work_order.code or ""),
            target_name=str(work_order.name or ""),
            relation_type="source",
            relation_mode="pull",
            relation_desc="生产计划带入工单",
        ),
        created_by=created_by,
    )

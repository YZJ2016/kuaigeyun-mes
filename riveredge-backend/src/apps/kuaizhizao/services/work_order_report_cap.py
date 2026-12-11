"""领料可支撑的报工数量。报工与工单执行都走这里。"""

from __future__ import annotations

from decimal import Decimal
from typing import List, Optional, Tuple

from apps.kuaizhizao.models.work_order import WorkOrder
from apps.kuaizhizao.services.work_order_service import WorkOrderService
from infra.exceptions.exceptions import NotFoundError
from loguru import logger


async def resolve_max_reportable_qty_from_confirmed_picking(
    tenant_id: int,
    work_order_id: int,
) -> Optional[Decimal]:
    """正式领料可支撑的最大报工量。无事前领料件时返回 None。"""
    from apps.kuaizhizao.utils.issue_method_resolver import is_pick_list_material
    from apps.kuaizhizao.utils.picking_posting import (
        max_reportable_units_from_picked,
        sum_confirmed_picked_by_material,
    )

    work_order = await WorkOrder.get_or_none(
        tenant_id=tenant_id, id=work_order_id, deleted_at__isnull=True
    )
    if not work_order:
        raise NotFoundError(f"工单不存在: {work_order_id}")

    plan_qty = Decimal(str(work_order.quantity or 0))
    try:
        requirements = await WorkOrderService.component_requirements_saved_or_bom(
            tenant_id, work_order
        )
    except Exception as exc:
        logger.warning(
            "报工领料上限：BOM 展开失败 wo=%s err=%s，跳过数量门禁",
            work_order_id,
            exc,
        )
        return None

    pick_reqs: List[Tuple[int, Decimal]] = []
    for req in requirements or []:
        if not is_pick_list_material(
            getattr(req, "issue_method", None),
            getattr(req, "component_type", None),
        ):
            continue
        mid = int(getattr(req, "component_id", 0) or 0)
        if mid <= 0:
            continue
        required = Decimal(
            str(
                getattr(req, "gross_requirement", None)
                or getattr(req, "net_requirement", None)
                or 0
            )
        )
        pick_reqs.append((mid, required))

    if not pick_reqs:
        return None

    picked_map = await sum_confirmed_picked_by_material(tenant_id, work_order_id)
    max_units = max_reportable_units_from_picked(plan_qty, pick_reqs, picked_map)
    if max_units is None:
        return None
    return max(Decimal("0"), max_units)

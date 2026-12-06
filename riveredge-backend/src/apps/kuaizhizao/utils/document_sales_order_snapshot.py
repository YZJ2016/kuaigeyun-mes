"""关联销售订单的建单快照：销售订单编号 / 名称、客户、客户订单号、项目名称、优先级（写路径真源）。

需求计算生成的工单与委外工单只带销售订单 ID，编号、客户、项目名称都从销售订单补；
工单转出的下游单据（返工单、工序委外）直接拷来源工单上的快照，不经过这里。
优先级与项目名称同一个规则：请求体显式传了用请求体，否则随销售订单（工单自己另有一套同口径的取值）。

Author: RiverEdge Team
Date: 2026-12-07
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from apps.kuaizhizao.utils.production_record_snapshot import clean_snapshot_text

# 可由销售订单补全的表头快照键
SALES_ORDER_SNAPSHOT_KEYS = (
    "sales_order_code",
    "sales_order_name",
    "customer_id",
    "customer_name",
    "customer_order_no",
    "project_name",
    "priority",
)


def _filled(key: str, value: Any) -> bool:
    if key == "customer_id":
        return value is not None
    return bool(str(value or "").strip())


async def resolve_sales_order_snapshot(
    tenant_id: int,
    sales_order_id: Optional[int],
    current: Dict[str, Any],
) -> Dict[str, Any]:
    """按销售订单补全 ``current`` 里仍为空的键；``current`` 里没有的键不补。

    没有关联销售订单、或给出的键都已有值时不查库，原样返回。
    """
    if not sales_order_id:
        return current
    wanted = [key for key in SALES_ORDER_SNAPSHOT_KEYS if key in current]
    if all(_filled(key, current.get(key)) for key in wanted):
        return current

    from apps.kuaizhizao.models.sales_order import SalesOrder

    sales_order = await SalesOrder.get_or_none(
        id=sales_order_id,
        tenant_id=tenant_id,
        deleted_at__isnull=True,
    )
    if not sales_order:
        return current

    resolved = dict(current)
    if "sales_order_code" in current:
        resolved["sales_order_code"] = (
            clean_snapshot_text(current.get("sales_order_code"), 50)
            or clean_snapshot_text(sales_order.order_code, 50)
        )
    if "sales_order_name" in current and not _filled("sales_order_name", current.get("sales_order_name")):
        customer_name = clean_snapshot_text(sales_order.customer_name, 200)
        resolved["sales_order_name"] = clean_snapshot_text(
            f"{sales_order.order_code} - {customer_name}" if customer_name else sales_order.order_code,
            200,
        )
    if "customer_id" in current and current.get("customer_id") is None:
        resolved["customer_id"] = int(sales_order.customer_id) if sales_order.customer_id else None
    if "customer_name" in current:
        resolved["customer_name"] = (
            clean_snapshot_text(current.get("customer_name"), 200)
            or clean_snapshot_text(sales_order.customer_name, 200)
        )
    if "customer_order_no" in current:
        resolved["customer_order_no"] = (
            clean_snapshot_text(current.get("customer_order_no"), 100)
            or clean_snapshot_text(getattr(sales_order, "customer_order_no", None), 100)
            or clean_snapshot_text(sales_order.order_code, 100)
        )
    if "project_name" in current:
        resolved["project_name"] = (
            clean_snapshot_text(current.get("project_name"), 200)
            or clean_snapshot_text(getattr(sales_order, "project_name", None), 200)
        )
    if "priority" in current:
        resolved["priority"] = (
            clean_snapshot_text(current.get("priority"), 10)
            or clean_snapshot_text(getattr(sales_order, "priority", None), 10)
        )
    return resolved

"""委外发料明细行读取：按物料统计发料数量的唯一口径。

委外发料单是多行单据（一张单多种物料，同物料按批号拆行），表头的物料 / 单位 / 仓库只是首行的兼容值、
quantity 是合计。净发数量、BOM 待发上限、已发套数、超耗扣款、成本结转、退料可退量一律从这里读明细行，
不要直接拿表头的 material_id / quantity 当一条发料记录。
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, Iterable, List, Optional, Sequence

from apps.kuaizhizao.models.outsource_work_order import (
    OutsourceMaterialIssue,
    OutsourceMaterialIssueItem,
)


def line_quantity(line: Any) -> Decimal:
    return Decimal(str(getattr(line, "quantity", None) or 0))


def _header_query(
    tenant_id: int,
    *,
    outsource_work_order_id: Optional[int] = None,
    outsource_order_id: Optional[int] = None,
    outsource_work_order_ids: Optional[Sequence[int]] = None,
    outsource_order_ids: Optional[Sequence[int]] = None,
    issue_ids: Optional[Sequence[int]] = None,
    completed_only: bool = False,
):
    query = OutsourceMaterialIssue.filter(tenant_id=tenant_id, deleted_at__isnull=True)
    if completed_only:
        query = query.filter(status="completed")
    if outsource_work_order_id is not None:
        query = query.filter(outsource_work_order_id=int(outsource_work_order_id))
    if outsource_order_id is not None:
        query = query.filter(outsource_order_id=int(outsource_order_id))
    if outsource_work_order_ids:
        query = query.filter(outsource_work_order_id__in=[int(v) for v in outsource_work_order_ids])
    if outsource_order_ids:
        query = query.filter(outsource_order_id__in=[int(v) for v in outsource_order_ids])
    if issue_ids is not None:
        query = query.filter(id__in=[int(v) for v in issue_ids])
    return query


async def load_issue_lines(
    tenant_id: int,
    *,
    outsource_work_order_id: Optional[int] = None,
    outsource_order_id: Optional[int] = None,
    outsource_work_order_ids: Optional[Sequence[int]] = None,
    outsource_order_ids: Optional[Sequence[int]] = None,
    issue_ids: Optional[Sequence[int]] = None,
    completed_only: bool = False,
) -> Dict[int, List[OutsourceMaterialIssueItem]]:
    """按发料单分组的明细行 {发料单ID: [行…]}，行按行号升序。

    发料单与明细各查一次；没有任何匹配的发料单时返回空字典。
    """
    header_ids = [
        int(v)
        for v in await _header_query(
            tenant_id,
            outsource_work_order_id=outsource_work_order_id,
            outsource_order_id=outsource_order_id,
            outsource_work_order_ids=outsource_work_order_ids,
            outsource_order_ids=outsource_order_ids,
            issue_ids=issue_ids,
            completed_only=completed_only,
        ).values_list("id", flat=True)
    ]
    return await load_lines_by_issue_ids(tenant_id, header_ids)


async def load_lines_by_issue_ids(
    tenant_id: int,
    issue_ids: Sequence[int],
) -> Dict[int, List[OutsourceMaterialIssueItem]]:
    """已知发料单 ID 时的明细行 {发料单ID: [行…]}（列表 / 详情装配用，只查明细一次）。"""
    ids = sorted({int(v) for v in issue_ids if v})
    if not ids:
        return {}
    rows = await OutsourceMaterialIssueItem.filter(
        tenant_id=tenant_id,
        issue_id__in=ids,
        deleted_at__isnull=True,
    ).order_by("issue_id", "line_no", "id").all()
    grouped: Dict[int, List[OutsourceMaterialIssueItem]] = {}
    for row in rows:
        grouped.setdefault(int(row.issue_id), []).append(row)
    return grouped


def sum_lines_by_material(lines: Iterable[Any]) -> Dict[int, Decimal]:
    """一组明细行按物料求和 {物料ID: 发料数量}。"""
    totals: Dict[int, Decimal] = {}
    for line in lines:
        mid = int(line.material_id)
        totals[mid] = totals.get(mid, Decimal("0")) + line_quantity(line)
    return totals


async def sum_issued_by_material(
    tenant_id: int,
    *,
    outsource_work_order_id: Optional[int] = None,
    outsource_order_id: Optional[int] = None,
    completed_only: bool = False,
) -> Dict[int, Decimal]:
    """一张委外工单 / 工序委外单下已发料数量 {物料ID: 数量}。"""
    grouped = await load_issue_lines(
        tenant_id,
        outsource_work_order_id=outsource_work_order_id,
        outsource_order_id=outsource_order_id,
        completed_only=completed_only,
    )
    return sum_lines_by_material(line for lines in grouped.values() for line in lines)


def is_product_issue_line(line: Any, product_id: int) -> bool:
    """工序委外产品级发料行：物料记产品本身且不选仓库（历史子件发料行一定有出库仓）。"""
    return int(line.material_id) == int(product_id) and getattr(line, "warehouse_id", None) is None


async def sum_issued_product_quantity_per_outsource_order(
    tenant_id: int,
    product_by_order: Dict[int, int],
) -> Dict[int, Decimal]:
    """列表批量：{工序委外单ID: 产品级已发数量}，product_by_order={工序委外单ID: 产品ID}。"""
    order_ids = sorted({int(v) for v in product_by_order.keys() if v})
    if not order_ids:
        return {}
    headers = await _header_query(
        tenant_id, outsource_order_ids=order_ids
    ).values("id", "outsource_order_id")
    order_by_issue = {int(row["id"]): int(row["outsource_order_id"] or 0) for row in headers}
    grouped = await load_lines_by_issue_ids(tenant_id, list(order_by_issue.keys()))
    result: Dict[int, Decimal] = {}
    for issue_id, lines in grouped.items():
        oid = order_by_issue.get(issue_id, 0)
        product_id = product_by_order.get(oid)
        if not product_id:
            continue
        for line in lines:
            if is_product_issue_line(line, int(product_id)):
                result[oid] = result.get(oid, Decimal("0")) + line_quantity(line)
    return result


async def sum_issued_by_material_per_outsource_order(
    tenant_id: int,
    outsource_order_ids: Sequence[int],
) -> Dict[int, Dict[int, Decimal]]:
    """列表批量：{工序委外单ID: {物料ID: 已发数量}}（发料单、明细各查一次）。"""
    order_ids = sorted({int(v) for v in outsource_order_ids if v})
    if not order_ids:
        return {}
    headers = await _header_query(
        tenant_id, outsource_order_ids=order_ids
    ).values("id", "outsource_order_id")
    order_by_issue = {int(row["id"]): int(row["outsource_order_id"] or 0) for row in headers}
    grouped = await load_lines_by_issue_ids(tenant_id, list(order_by_issue.keys()))
    result: Dict[int, Dict[int, Decimal]] = {}
    for issue_id, lines in grouped.items():
        oid = order_by_issue.get(issue_id, 0)
        target = result.setdefault(oid, {})
        for mid, qty in sum_lines_by_material(lines).items():
            target[mid] = target.get(mid, Decimal("0")) + qty
    return result

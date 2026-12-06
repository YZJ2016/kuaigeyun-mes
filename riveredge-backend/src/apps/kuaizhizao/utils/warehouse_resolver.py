"""仓库解析：主仓 / 线边仓（配料、叫料、采购下推共用）。

真源顺序一律是：显式指定 → 单据 / 工单关联的仓库 → 主数据默认仓 → 租户里唯一的候选仓。
多仓且都关联不上时不再按 id 取「首个启用仓」顶替（多仓租户会静默入错仓 / 出错仓），
报错让用户指定；候选恰好一个时没有歧义，才直接取它。
"""

from __future__ import annotations

from typing import Optional, Tuple, Type

from apps.kuaizhizao.models.work_order import WorkOrder
from apps.master_data.models.warehouse import Warehouse
from infra.exceptions.exceptions import BusinessLogicError, ValidationError


async def _sole_candidate(query, *, error: Type[Exception], ambiguous: str, reason: str):
    """候选恰好一个才算解析到；多个即歧义，直接报错，不按 id 取首个。"""
    rows = await query.all()
    if len(rows) > 1:
        raise error(ambiguous, details={"reason": reason})
    return rows[0] if rows else None


async def resolve_source_warehouse_for_work_order(
    tenant_id: int,
    work_order: Optional[WorkOrder],
    explicit_warehouse_id: Optional[int] = None,
) -> Tuple[int, str]:
    """工单备料的拣选来源仓（主仓）：显式指定 → 工单所在车间关联的普通仓 → 租户唯一的启用普通仓。"""
    if explicit_warehouse_id:
        wh = await Warehouse.get_or_none(
            id=explicit_warehouse_id, tenant_id=tenant_id, deleted_at__isnull=True
        )
        if not wh:
            raise BusinessLogicError(f"指定的来源仓库不存在: {explicit_warehouse_id}")
        return wh.id, wh.name or ""

    qn = Warehouse.filter(
        tenant_id=tenant_id, is_active=True, deleted_at__isnull=True, warehouse_type="normal"
    )
    if work_order and getattr(work_order, "workshop_id", None):
        wh = await _sole_candidate(
            qn.filter(workshop_id=work_order.workshop_id),
            error=BusinessLogicError,
            ambiguous="工单所在车间关联了多个普通仓，请指定拣选来源仓库",
            reason="source_warehouse_ambiguous",
        )
        if wh:
            return wh.id, wh.name or ""
    wh = await _sole_candidate(
        qn,
        error=BusinessLogicError,
        ambiguous="存在多个可用主仓，请指定拣选来源仓库",
        reason="source_warehouse_ambiguous",
    )
    if wh:
        return wh.id, wh.name or ""
    raise BusinessLogicError("未找到可用主仓，请维护普通仓库或指定来源仓库")


async def resolve_inbound_warehouse_for_purchase_push(
    tenant_id: int,
    *,
    material_id: Optional[int] = None,
    explicit_warehouse_id: Optional[int] = None,
    document_warehouse_id: Optional[int] = None,
) -> Tuple[int, str]:
    """
    采购下推收货通知 / 入库的行级入库仓库：
    显式指定（下推弹窗每行所选 / 取单表单行仓库）→ 来源采购订单表头的入库仓库
    → 物料默认仓库 → 租户唯一的启用普通仓。
    """
    from apps.master_data.services.material_service import (
        resolve_primary_default_warehouse_from_material,
    )

    if explicit_warehouse_id:
        wh = await Warehouse.get_or_none(
            id=int(explicit_warehouse_id),
            tenant_id=tenant_id,
            deleted_at__isnull=True,
            is_active=True,
        )
        if not wh:
            raise ValidationError(
                f"指定的入库仓库不存在或已停用: {explicit_warehouse_id}",
                details={"reason": "inbound_warehouse_invalid"},
            )
        return wh.id, wh.name or ""

    if document_warehouse_id:
        wh = await Warehouse.get_or_none(
            id=int(document_warehouse_id),
            tenant_id=tenant_id,
            deleted_at__isnull=True,
        )
        if not wh:
            raise ValidationError(
                "采购订单上的入库仓库已不存在，请重新指定入库仓库",
                details={"reason": "inbound_warehouse_invalid"},
            )
        if not wh.is_active:
            raise ValidationError(
                f"采购订单上的入库仓库 {wh.name or wh.code or wh.id} 已停用，请重新指定入库仓库",
                details={"reason": "inbound_warehouse_invalid"},
            )
        return wh.id, wh.name or ""

    if material_id:
        material_wh = await resolve_primary_default_warehouse_from_material(
            tenant_id,
            material_id=int(material_id),
        )
        if material_wh:
            return material_wh

    wh = await _sole_candidate(
        Warehouse.filter(
            tenant_id=tenant_id,
            is_active=True,
            deleted_at__isnull=True,
            warehouse_type="normal",
        ),
        error=ValidationError,
        ambiguous="存在多个可用入库仓库，请指定入库仓库",
        reason="inbound_warehouse_ambiguous",
    )
    if wh:
        return wh.id, wh.name or ""

    raise ValidationError("未配置可用入库仓库，请先在主数据维护仓库或为物料指定默认仓库")


async def resolve_inbound_warehouse_for_work_order(
    tenant_id: int,
    work_order: Optional[WorkOrder],
    *,
    explicit_warehouse_id: Optional[int] = None,
    material_id: Optional[int] = None,
) -> Optional[Tuple[int, str]]:
    """
    工单成品 / 半成品入库的入库仓库（成品入库、半成品入库、生产入库通知、报工自动入库、成品检验转入库共用）：

    显式指定 → 工单成品的默认仓库 → 工单工作中心关联的启用仓 → 工单车间关联的启用仓 → 租户里唯一的启用普通仓。
    任一层候选恰好一个才算解析到，多个即歧义报错（不再按 id 取「首个启用仓」）；一层都没有返回 None。
    """
    from apps.master_data.services.material_service import (
        resolve_primary_default_warehouse_from_material,
    )

    if explicit_warehouse_id:
        wh = await Warehouse.get_or_none(
            id=int(explicit_warehouse_id),
            tenant_id=tenant_id,
            deleted_at__isnull=True,
            is_active=True,
        )
        if not wh:
            raise ValidationError(
                f"指定的入库仓库不存在或已停用: {explicit_warehouse_id}",
                details={"reason": "inbound_warehouse_invalid"},
            )
        return wh.id, wh.name or ""

    if material_id:
        material_wh = await resolve_primary_default_warehouse_from_material(
            tenant_id,
            material_id=int(material_id),
        )
        if material_wh:
            return int(material_wh[0]), str(material_wh[1] or "")

    base = Warehouse.filter(
        tenant_id=tenant_id,
        is_active=True,
        deleted_at__isnull=True,
        # 成品 / 半成品只入普通仓，线边仓等不参与解析
        warehouse_type="normal",
    )
    scoped = []
    if work_order and getattr(work_order, "work_center_id", None):
        scoped.append(("工单工作中心", base.filter(work_center_id=work_order.work_center_id)))
    if work_order and getattr(work_order, "workshop_id", None):
        scoped.append(("工单车间", base.filter(workshop_id=work_order.workshop_id)))
    for scope, query in scoped:
        wh = await _sole_candidate(
            query,
            error=ValidationError,
            ambiguous=f"{scope}关联了多个启用仓库，请指定入库仓库",
            reason="inbound_warehouse_ambiguous",
        )
        if wh:
            return wh.id, wh.name or ""

    wh = await _sole_candidate(
        base.filter(warehouse_type="normal"),
        error=ValidationError,
        ambiguous="存在多个可用的普通仓，请指定入库仓库",
        reason="inbound_warehouse_ambiguous",
    )
    if wh:
        return wh.id, wh.name or ""
    return None


async def resolve_line_side_warehouse_for_work_order(
    tenant_id: int,
    work_order: Optional[WorkOrder],
    explicit_target_id: Optional[int] = None,
) -> Tuple[int, str]:
    """工单备料的目标线边仓：显式指定 → 工单工作中心 → 工单车间（车间级优先）→ 租户唯一候选。"""
    if explicit_target_id:
        wh = await Warehouse.get_or_none(
            id=explicit_target_id,
            tenant_id=tenant_id,
            deleted_at__isnull=True,
            is_active=True,
        )
        if wh:
            return wh.id, wh.name or ""
        raise BusinessLogicError(f"目标仓库不存在或已停用: {explicit_target_id}")

    ql = Warehouse.filter(
        tenant_id=tenant_id, is_active=True, deleted_at__isnull=True, warehouse_type="line_side"
    )
    # 由具体到宽泛；任一层候选恰好一个即取它，多个即歧义
    tiers = []
    if work_order and getattr(work_order, "work_center_id", None):
        tiers.append(("工作中心", ql.filter(work_center_id=work_order.work_center_id)))
    if work_order and getattr(work_order, "workshop_id", None):
        # 优先车间级（无工位/工作中心），避免历史工位级线边仓抢默认目标
        tiers.append(
            (
                "所在车间",
                ql.filter(
                    workshop_id=work_order.workshop_id,
                    workstation_id__isnull=True,
                    work_center_id__isnull=True,
                ),
            )
        )
        tiers.append(
            (
                "所在车间",
                ql.filter(workshop_id=work_order.workshop_id, workstation_id__isnull=True),
            )
        )
        tiers.append(("所在车间", ql.filter(workshop_id=work_order.workshop_id)))
    tiers.append(("", ql.filter(workstation_id__isnull=True)))
    tiers.append(("", ql))

    for scope, query in tiers:
        wh = await _sole_candidate(
            query,
            error=BusinessLogicError,
            ambiguous=(
                f"工单{scope}关联了多个线边仓，请指定目标线边仓"
                if scope
                else "存在多个线边仓，请指定目标线边仓"
            ),
            reason="line_side_warehouse_ambiguous",
        )
        if wh:
            return wh.id, wh.name or ""

    raise BusinessLogicError(
        "未找到线边仓，请维护 warehouse_type=line_side 的仓库",
        details={"reason": "line_side_warehouse_not_found"},
    )

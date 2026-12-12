"""确认落行：确认体变成明细方案，不写单据表，也不做库存过账。"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional, Protocol, Sequence

from infra.exceptions.exceptions import BusinessLogicError, ValidationError

_QTY_EPS = Decimal("0.000001")


class LocationLookup(Protocol):
    async def resolve_location(
        self,
        *,
        tenant_id: int,
        warehouse_id: Optional[int],
        location_id: Optional[int],
        material_label: str,
        direction_label: str,
    ) -> tuple[int, str]:
        """正数库位 id 返回主数据编码。未给出有效 id 时由 adapter 决定整仓。"""


@dataclass(frozen=True)
class ConfirmLocationWrite:
    location_id: Optional[int]
    location_code: Optional[str]


@dataclass(frozen=True)
class ConfirmBatchDraft:
    batch_number: str
    quantity: Decimal
    location_id: Optional[int]
    location_code: Optional[str]


@dataclass(frozen=True)
class BatchSplitPlan:
    first: ConfirmBatchDraft
    drafts: tuple[ConfirmBatchDraft, ...]


class InMemoryLocationLookup:
    """测试用库位对照表。不创建整仓。"""

    def __init__(
        self,
        codes: dict[tuple[int, int], str],
        whole_warehouse: Optional[dict[int, tuple[int, str]]] = None,
    ) -> None:
        self._codes = codes
        self._whole_warehouse = whole_warehouse or {}

    async def resolve_location(
        self,
        *,
        tenant_id: int,
        warehouse_id: Optional[int],
        location_id: Optional[int],
        material_label: str,
        direction_label: str,
    ) -> tuple[int, str]:
        del tenant_id
        wh_id = int(warehouse_id or 0)
        if location_id is None or int(location_id) <= 0:
            preset = self._whole_warehouse.get(wh_id)
            if preset is None:
                raise ValidationError(
                    f"物料 {material_label} 的{direction_label}仓库无法确定库位"
                )
            return preset
        code = self._codes.get((wh_id, int(location_id)))
        if code is None:
            raise ValidationError(
                f"物料 {material_label} 的{direction_label}库位不存在或已停用"
            )
        text = str(code).strip()
        if not text:
            raise ValidationError(f"物料 {material_label} 的{direction_label}库位缺少编码")
        return int(location_id), text


class StorageLocationLookup:
    """生产 adapter：库位主数据。整仓只在这里创建。"""

    async def resolve_location(
        self,
        *,
        tenant_id: int,
        warehouse_id: Optional[int],
        location_id: Optional[int],
        material_label: str,
        direction_label: str,
    ) -> tuple[int, str]:
        from apps.kuaizhizao.services.warehouse_service import _require_line_location

        if warehouse_id is None:
            raise ValidationError(f"物料 {material_label} 的{direction_label}仓库无法确定库位")
        return await _require_line_location(
            tenant_id,
            int(warehouse_id),
            location_id,
            material_label=material_label,
            direction_label=direction_label,
        )


def confirm_line_quantities(
    *,
    primary_quantity: object,
    secondary_quantity: object,
) -> tuple[Optional[Decimal], Optional[Decimal]]:
    """明细上的主数量、副数量。库存单位换算不在这里。"""
    primary: Optional[Decimal] = None
    if primary_quantity is not None:
        primary = Decimal(str(primary_quantity))
        if primary <= 0:
            raise BusinessLogicError("确认主数量须大于 0")
    secondary: Optional[Decimal] = None
    if secondary_quantity is not None:
        secondary = Decimal(str(secondary_quantity))
    return primary, secondary


async def plan_confirm_location(
    *,
    tenant_id: int,
    warehouse_id: Optional[int],
    location_id: Optional[int],
    location_code: Optional[str],
    material_label: str,
    direction_label: str,
    lookup: LocationLookup,
    accept_code_without_id: bool = False,
) -> Optional[ConfirmLocationWrite]:
    """有库位 id 时编码只取主数据。返回 None 表示这次确认不改库位。"""
    supplied_code = location_code
    if location_id is not None and int(location_id) == 0 and direction_label != "入库":
        return ConfirmLocationWrite(location_id=0, location_code="")
    if location_id is not None and int(location_id) > 0:
        resolved_id, resolved_code = await lookup.resolve_location(
            tenant_id=tenant_id,
            warehouse_id=warehouse_id,
            location_id=int(location_id),
            material_label=material_label,
            direction_label=direction_label,
        )
        return ConfirmLocationWrite(location_id=resolved_id, location_code=resolved_code)
    if location_id is not None and int(location_id) <= 0 and direction_label == "入库":
        resolved_id, resolved_code = await lookup.resolve_location(
            tenant_id=tenant_id,
            warehouse_id=warehouse_id,
            location_id=int(location_id),
            material_label=material_label,
            direction_label=direction_label,
        )
        return ConfirmLocationWrite(location_id=resolved_id, location_code=resolved_code)
    if accept_code_without_id and supplied_code is not None:
        code = str(supplied_code).strip()
        if not code:
            return ConfirmLocationWrite(location_id=None, location_code=None)
        return ConfirmLocationWrite(location_id=None, location_code=code)
    return None


def plan_batch_split(
    *,
    allocations: Sequence[tuple[str, Decimal]],
    target_quantity: Decimal,
    material_label: str,
    quantity_name: str,
    location_id: Optional[int] = None,
    location_code: Optional[str] = None,
) -> BatchSplitPlan:
    """多批拆行方案。调用方负责落库，并沿用自己的日期规则。"""
    if len(allocations) <= 1:
        raise ValidationError(f"物料 {material_label} 没有多批可拆")
    alloc_sum = sum((qty for _, qty in allocations), Decimal(0))
    if abs(alloc_sum - target_quantity) > _QTY_EPS:
        raise ValidationError(
            f"物料 {material_label} 多批分摊合计({alloc_sum})须等于本行{quantity_name}({target_quantity})"
        )
    drafts = tuple(
        ConfirmBatchDraft(
            batch_number=batch_no,
            quantity=qty,
            location_id=location_id,
            location_code=location_code,
        )
        for batch_no, qty in allocations
    )
    return BatchSplitPlan(first=drafts[0], drafts=drafts[1:])

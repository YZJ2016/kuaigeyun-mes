"""生产领料 / 退料明细行的建单收尾（写路径真源）：行号、规格、批次日期快照。

领料 / 退料有多个建单入口（手工建单、整单下推、工单取单、齐套批量领料、补料申请下推、退料取单、按批拆行），
各入口构造完模型实例、bulk_create / create 之前统一走这里，避免逐个入口各写一套。
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, Iterable, List, Optional, Sequence

from apps.kuaizhizao.utils.document_batch_snapshot import (
    apply_batch_date_snapshot,
    load_batch_date_snapshots,
    normalize_batch_date_key,
)
from apps.kuaizhizao.utils.material_dual_quantity_utils import (
    document_line_dual_quantity_for_push,
)


def inherit_return_line_from_picking_line(payload: Dict[str, Any], source: Any) -> None:
    """退料行回链了领料行、行上没给的字段随领料行带过来（写路径继承，请求体显式给了的不动）。

    规格、批号、批次日期；退料行没给仓库时回到领料行所在的仓；库位属于仓库，只有退回同一个仓才带；
    副数量三字段按「退料数量 ÷ 领料行主数量」折算。
    """
    def blank(key: str) -> bool:
        value = payload.get(key)
        return value is None or (isinstance(value, str) and not value.strip())

    for field in ("material_spec", "batch_number", "production_date", "expiry_date"):
        if not blank(field):
            continue
        value = getattr(source, field, None)
        if value not in (None, ""):
            payload[field] = value

    source_warehouse_id = getattr(source, "warehouse_id", None)
    if blank("warehouse_id") and source_warehouse_id:
        payload["warehouse_id"] = int(source_warehouse_id)
        if blank("warehouse_name"):
            payload["warehouse_name"] = getattr(source, "warehouse_name", None)
    if source_warehouse_id and int(payload.get("warehouse_id") or 0) == int(source_warehouse_id):
        for field in ("location_id", "location_code"):
            if not blank(field):
                continue
            value = getattr(source, field, None)
            if value not in (None, ""):
                payload[field] = value

    # 副数量三字段：领料行记了副数量、退料行没录时，按「退料数量 ÷ 领料行主数量」比例折算（与下推同一口径）
    if blank("aux_quantity") and getattr(source, "aux_quantity", None) is not None:
        source_primary = getattr(source, "required_quantity", 0) or 0
        if Decimal(str(source_primary)) <= 0:
            source_primary = getattr(source, "picked_quantity", 0) or 0
        payload.update(
            document_line_dual_quantity_for_push(
                source,
                source_primary_qty=source_primary,
                push_primary_qty=payload.get("return_quantity") or 0,
            )
        )


def resolve_line_numbers(
    count: int,
    requested: Optional[Sequence[Any]] = None,
    *,
    start: int = 1,
) -> List[int]:
    """一批新建明细的行号。

    请求体带了正整数、且本批内没重复的按带来的（补一行插在中间时行号不必连续）；
    其余（没带 / 非正数 / 重复）从 start 起按明细顺序续编，跳过已被占用的号。
    """
    requested_list: List[Optional[int]] = []
    for index in range(count):
        raw = requested[index] if requested is not None and index < len(requested) else None
        try:
            value = int(raw) if raw is not None and str(raw).strip() != "" else None
        except (TypeError, ValueError):
            value = None
        requested_list.append(value if value is not None and value > 0 else None)

    # 第一遍：合法且不重复的按带来的，其余（没带 / 非正数 / 重复）先记空
    numbers: List[Optional[int]] = []
    taken: set = set()
    for value in requested_list:
        if value is not None and value not in taken:
            taken.add(value)
            numbers.append(value)
        else:
            numbers.append(None)

    # 第二遍：空位从 start 起按明细顺序续编，跳过已被占用的号
    next_number = max(int(start), 1)
    for index, value in enumerate(numbers):
        if value is not None:
            continue
        while next_number in taken:
            next_number += 1
        numbers[index] = next_number
        taken.add(next_number)
        next_number += 1
    return [int(value) for value in numbers]


async def finalize_production_lines(
    tenant_id: int,
    rows: Sequence[Any],
    *,
    requested_line_nos: Optional[Sequence[Any]] = None,
    start: int = 1,
) -> None:
    """直接改明细模型实例（落库之前调用）：

    - 行号：见 resolve_line_numbers；
    - 规格：行上没给取物料主数据；
    - 批次日期快照：带批号的行按批号档案补生产日期 / 有效期（行上已有的不动）。
    """
    if not rows:
        return
    for row, number in zip(rows, resolve_line_numbers(len(rows), requested_line_nos, start=start)):
        setattr(row, "line_no", number)

    # 规格：只给没写的行取主数据
    missing_spec_ids = sorted(
        {
            int(row.material_id)
            for row in rows
            if int(getattr(row, "material_id", 0) or 0) > 0
            and not str(getattr(row, "material_spec", None) or "").strip()
        }
    )
    if missing_spec_ids:
        from apps.kuaizhizao.services.warehouse_service import _load_document_line_materials

        materials = await _load_document_line_materials(tenant_id, missing_spec_ids, alive_only=False)
        for row in rows:
            if str(getattr(row, "material_spec", None) or "").strip():
                continue
            material = materials.get(int(getattr(row, "material_id", 0) or 0))
            specification = str(getattr(material, "specification", None) or "").strip() if material else ""
            if specification:
                row.material_spec = specification

    # 批次日期快照：行上没显式给的，按批号档案补
    keys = [
        normalize_batch_date_key(
            getattr(row, "material_id", None), str(getattr(row, "batch_number", None) or "").strip()
        )
        for row in rows
    ]
    snapshots = await load_batch_date_snapshots(tenant_id, [key for key in keys if key])
    if not snapshots:
        return
    for row, key in zip(rows, keys):
        target: Dict[str, Any] = {
            "production_date": getattr(row, "production_date", None),
            "expiry_date": getattr(row, "expiry_date", None),
        }
        apply_batch_date_snapshot(target, key, snapshots)
        for field in ("production_date", "expiry_date"):
            if target.get(field):
                setattr(row, field, target[field])


async def snapshot_batch_dates_for_rows(tenant_id: int, rows: Iterable[Any]) -> None:
    """给已存在的明细行按当前批号补批次日期快照（只补空值），例如改了批号之后。"""
    row_list = list(rows)
    if not row_list:
        return
    keys = [
        normalize_batch_date_key(
            getattr(row, "material_id", None), str(getattr(row, "batch_number", None) or "").strip()
        )
        for row in row_list
    ]
    snapshots = await load_batch_date_snapshots(tenant_id, [key for key in keys if key])
    if not snapshots:
        return
    for row, key in zip(row_list, keys):
        target: Dict[str, Any] = {
            "production_date": getattr(row, "production_date", None),
            "expiry_date": getattr(row, "expiry_date", None),
        }
        apply_batch_date_snapshot(target, key, snapshots)
        for field in ("production_date", "expiry_date"):
            if target.get(field):
                setattr(row, field, target[field])

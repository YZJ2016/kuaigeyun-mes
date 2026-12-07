"""出库类单据行的批号日期快照（写路径真源）。

出库 / 领料 / 调拨行的生产日期、有效期是「所发那个批号」的属性：行上没显式给时，建单那一刻按
（物料, 批号, 仓库）从批号档案取一次落到行上，之后读行上的值，不在读侧回查批号档案。
"""

from __future__ import annotations

from datetime import date
from typing import Dict, Iterable, Optional, Tuple

BatchDateKey = Tuple[int, str]
BatchDates = Tuple[Optional[date], Optional[date]]


def normalize_batch_date_key(material_id, batch_no) -> Optional[BatchDateKey]:
    """(物料 id, 批号) 规整；物料或批号为空的行不参与（空批号 = 未启用批号管理）。"""
    try:
        material = int(material_id or 0)
    except (TypeError, ValueError):
        return None
    batch = str(batch_no or "").strip()
    if material <= 0 or not batch:
        return None
    return material, batch


async def load_batch_date_snapshots(
    tenant_id: int,
    keys: Iterable,
) -> Dict[BatchDateKey, BatchDates]:
    """按 (物料, 批号) 取批号档案上的（生产日期, 有效期）。

    同一批号可能按仓库 / 库位 / 质量态分成多行，生产日期与有效期取有值的那一行（多行不一致时取最新一行）。
    """
    from apps.master_data.models.material_batch import MaterialBatch

    wanted = {key for key in (normalize_batch_date_key(m, b) for m, b in keys) if key}
    if not wanted:
        return {}
    material_ids = sorted({m for m, _ in wanted})
    batch_nos = sorted({b for _, b in wanted})
    rows = await MaterialBatch.filter(
        tenant_id=tenant_id,
        deleted_at__isnull=True,
        material_id__in=material_ids,
        batch_no__in=batch_nos,
    ).order_by("id").values_list("material_id", "batch_no", "production_date", "expiry_date")

    out: Dict[BatchDateKey, BatchDates] = {}
    for material_id, batch_no, production_date, expiry_date in rows:
        key = normalize_batch_date_key(material_id, batch_no)
        if key is None or key not in wanted:
            continue
        current = out.get(key)
        if current is None:
            out[key] = (production_date, expiry_date)
            continue
        # 后出现的行（id 更大）有日期就覆盖，没有日期保留先前取到的
        out[key] = (
            production_date or current[0],
            expiry_date or current[1],
        )
    return out


def apply_batch_date_snapshot(
    target: Dict,
    key: Optional[BatchDateKey],
    snapshots: Dict[BatchDateKey, BatchDates],
) -> None:
    """行上没给生产日期 / 有效期时，用批号档案的快照补上并落到行（请求体显式给了的不动）。"""
    if key is None:
        return
    production_date, expiry_date = snapshots.get(key, (None, None))
    if not target.get("production_date") and production_date:
        target["production_date"] = production_date
    if not target.get("expiry_date") and expiry_date:
        target["expiry_date"] = expiry_date

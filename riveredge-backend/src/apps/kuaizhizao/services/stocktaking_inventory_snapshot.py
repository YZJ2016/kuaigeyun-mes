"""
盘点单库存快照模块

根据仓库账面库存生成盘点明细快照行，复用报表服务的库存加载逻辑。

快照行带上台账行的库位、批次日期、单位、规格：盘点差异调整库存时靠库位编码定位到具体的台账行
（同一批次按库位分多行记账时，丢了库位就分不清哪行是哪行）。

Author: AI Assistant
Date: 2026-06-15
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, List, Optional

from apps.kuaizhizao.services.report_service import ReportService


@dataclass
class InventorySnapshotLine:
    material_id: int
    material_code: str
    material_name: str
    warehouse_id: int
    batch_no: Optional[str]
    book_quantity: Decimal
    unit_price: Decimal
    # 台账行的定位键：批次按库位分行记账时，盘点差异只调整该库位行。
    # 空串 = 该批次行未分库位；None = 物料汇总粒度，不对应具体台账行
    location_code: Optional[str]
    location_id: Optional[int] = None
    material_spec: Optional[str] = None
    material_unit: Optional[str] = None
    production_date: Optional[date] = None
    expiry_date: Optional[date] = None


def _snapshot_date(value: Any) -> Optional[date]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


async def build_inventory_snapshot(
    tenant_id: int,
    warehouse_id: int,
    granularity: str = "batch",
    include_zero_stock: bool = False,
) -> List[InventorySnapshotLine]:
    """
    构建仓库账面库存快照。

    Args:
        tenant_id: 组织ID
        warehouse_id: 仓库ID
        granularity: material（物料汇总）| batch（批次行）
        include_zero_stock: 是否包含零库存行
    """
    report_service = ReportService()
    rows = await report_service._load_inventory_rows(
        tenant_id=tenant_id,
        warehouse_id=warehouse_id,
        include_expired=False,
    )
    if not include_zero_stock:
        rows = [r for r in rows if Decimal(str(r.get("quantity") or 0)) > 0]

    if granularity == "material":
        grouped: dict[int, dict] = {}
        for row in rows:
            material_id = int(row.get("material_id") or 0)
            if not material_id:
                continue
            if material_id not in grouped:
                grouped[material_id] = {
                    "material_id": material_id,
                    "material_code": str(row.get("material_code") or ""),
                    "material_name": str(row.get("material_name") or ""),
                    "material_spec": str(row.get("material_spec") or "").strip() or None,
                    "material_unit": str(row.get("material_unit") or "").strip() or None,
                    "quantity": Decimal("0"),
                }
            grouped[material_id]["quantity"] += Decimal(str(row.get("quantity") or 0))
        return [
            InventorySnapshotLine(
                material_id=item["material_id"],
                material_code=item["material_code"],
                material_name=item["material_name"],
                material_spec=item["material_spec"],
                material_unit=item["material_unit"],
                warehouse_id=warehouse_id,
                batch_no=None,
                location_code=None,
                book_quantity=item["quantity"],
                unit_price=Decimal("0"),
            )
            for item in grouped.values()
            if include_zero_stock or item["quantity"] > 0
        ]

    lines: List[InventorySnapshotLine] = []
    for row in rows:
        material_id = int(row.get("material_id") or 0)
        if not material_id:
            continue
        qty = Decimal(str(row.get("quantity") or 0))
        if not include_zero_stock and qty <= 0:
            continue
        location_id = row.get("location_id")
        lines.append(
            InventorySnapshotLine(
                material_id=material_id,
                material_code=str(row.get("material_code") or ""),
                material_name=str(row.get("material_name") or ""),
                material_spec=str(row.get("material_spec") or "").strip() or None,
                material_unit=str(row.get("material_unit") or "").strip() or None,
                warehouse_id=int(row.get("warehouse_id") or warehouse_id),
                batch_no=row.get("batch_no"),
                # 库位编码原样带走（未分库位行是空串），完成盘点时按它定位台账行
                location_code=str(row.get("location_code") or ""),
                location_id=int(location_id) if location_id else None,
                production_date=_snapshot_date(row.get("production_date")),
                expiry_date=_snapshot_date(row.get("expiry_date")),
                book_quantity=qty,
                unit_price=Decimal("0"),
            )
        )
    return lines

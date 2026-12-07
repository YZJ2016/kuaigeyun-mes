"""组装 / 拆卸组件行的写入字段归一（两种单据同一口径）。

组件行记录行号、单位与规格（行上没给取物料主数据）、仓库（没给取单头仓）与库位、副数量三字段，
以及所涉批号的生产日期 / 有效期快照；执行时按行上的单位换算库存单位数量、按行仓库与库位过账。
此前组件行不记单位 / 仓库 / 库位：扣减与加账直接拿行数量当库存单位数量、一律落单头仓，不带库位。

Author: RiverEdge Team
Date: 2026-12-06
"""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, Optional, Tuple

from apps.kuaizhizao.utils.document_batch_snapshot import (
    apply_batch_date_snapshot,
    load_batch_date_snapshots,
    normalize_batch_date_key,
)


async def batch_date_pair(
    tenant_id: int, material_id: int, batch_no: Optional[str]
) -> Tuple[Optional[date], Optional[date]]:
    """按（物料，批号）从批号档案取生产日期 / 有效期；批号为空或档案里没有返回 (None, None)。"""
    key = normalize_batch_date_key(material_id, batch_no)
    if key is None:
        return None, None
    snapshots = await load_batch_date_snapshots(tenant_id, [key])
    return snapshots.get(key, (None, None))


async def next_component_line_no(
    model: Any, tenant_id: int, *, fk_field: str, header_id: int
) -> int:
    """单据内下一个行号：从已有明细的最大行号顺延（删除的明细软删，不占号段）。"""
    existing = await model.filter(
        tenant_id=tenant_id, **{fk_field: header_id}, deleted_at__isnull=True
    ).values_list("line_no", flat=True)
    return max((int(v or 0) for v in existing), default=0) + 1


async def resolve_component_line_write_fields(
    tenant_id: int,
    item_data: Any,
    *,
    order: Any,
    line_no: int,
    materials: Optional[Dict[int, Any]] = None,
) -> Dict[str, Any]:
    """组件行建单 / 套模板时的写入字段：行号、单位 / 规格、仓库 / 库位、副数量、批号日期快照。"""
    from apps.kuaizhizao.services.warehouse_service import (
        _canonical_material_unit,
        _document_line_dual_quantity_write_kwargs,
        _load_document_line_materials,
    )

    material_id = int(item_data.material_id)
    material = (materials or {}).get(material_id)
    if material is None:
        loaded = await _load_document_line_materials(tenant_id, [material_id], alive_only=True)
        material = loaded.get(material_id)
    material_unit = await _canonical_material_unit(
        tenant_id, unit=getattr(item_data, "material_unit", None), material=material
    )
    material_spec = str(getattr(item_data, "material_spec", None) or "").strip() or (
        str(getattr(material, "specification", None) or "").strip() or None if material else None
    )
    fields: Dict[str, Any] = {
        "line_no": line_no,
        "material_spec": material_spec,
        "material_unit": material_unit,
        # 仓库：行上没给取单头仓（组装 / 拆卸默认全部组件在同一仓）
        "warehouse_id": int(getattr(item_data, "warehouse_id", None) or order.warehouse_id),
        "warehouse_name": (
            str(getattr(item_data, "warehouse_name", None) or "").strip()
            or str(getattr(order, "warehouse_name", None) or "").strip()
            or None
        ),
        "location_id": getattr(item_data, "location_id", None),
        "location_code": str(getattr(item_data, "location_code", None) or "").strip() or None,
        **_document_line_dual_quantity_write_kwargs(item_data),
    }
    if getattr(item_data, "production_date", None):
        fields["production_date"] = item_data.production_date
    if getattr(item_data, "expiry_date", None):
        fields["expiry_date"] = item_data.expiry_date
    batch_no = str(getattr(item_data, "batch_number", None) or "").strip() or None
    batch_key = normalize_batch_date_key(material_id, batch_no)
    if batch_key is not None:
        apply_batch_date_snapshot(
            fields, batch_key, await load_batch_date_snapshots(tenant_id, [batch_key])
        )
    return fields


async def apply_component_line_warehouse_update(
    tenant_id: int,
    item: Any,
    item_data: Any,
    *,
    order_model: Any,
    order_fk_field: str,
) -> None:
    """修改组件行时的仓库 / 库位写入（请求体显式带了才改）。

    行仓库没给（显式置空）取单头仓，与建单同一口径；仓库名称跟新仓库走，仓库没动才保留行上的名称快照。
    仓库变了且请求没带库位时清掉行上的库位：原仓库的库位不能带到新仓库去过账。
    库位 id 与编码成对写：请求带了其中一个就整对按请求落，不留新编码配旧 id。
    """
    from apps.kuaizhizao.services.warehouse_service import _resolve_warehouse_name_by_id

    fields_set = item_data.model_fields_set
    location_provided = bool({"location_id", "location_code"} & fields_set)
    if "warehouse_id" not in fields_set and "warehouse_name" not in fields_set:
        if not location_provided:
            return
    previous_warehouse_id = getattr(item, "warehouse_id", None)
    if "warehouse_id" in fields_set:
        line_warehouse_id = item_data.warehouse_id
        if line_warehouse_id is None:
            order = await order_model.get_or_none(
                id=getattr(item, order_fk_field), tenant_id=tenant_id, deleted_at__isnull=True
            )
            item.warehouse_id = getattr(order, "warehouse_id", None)
            item.warehouse_name = getattr(order, "warehouse_name", None)
        elif line_warehouse_id == previous_warehouse_id and "warehouse_name" not in fields_set:
            pass
        else:
            item.warehouse_id = line_warehouse_id
            item.warehouse_name = await _resolve_warehouse_name_by_id(
                tenant_id, line_warehouse_id, item_data.warehouse_name or None
            )
    elif "warehouse_name" in fields_set:
        item.warehouse_name = item_data.warehouse_name
    if getattr(item, "warehouse_id", None) != previous_warehouse_id and not location_provided:
        item.location_id = None
        item.location_code = None
    if location_provided:
        item.location_id = item_data.location_id or None
        item.location_code = str(item_data.location_code or "").strip() or None

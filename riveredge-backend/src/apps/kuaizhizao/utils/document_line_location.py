"""单据行过账库位（仓储库位约定的收口）。

约定（见 `warehouse_service._require_line_location`）：库位非必填，但**入库**行没选库位时写路径要补上仓库默认库位
（首个可用库位，仓下无库位时自动建「整仓」），否则会再造出无库位维度的台账行——这类库存在线边 / 出库下拉里
只在「整仓」或唯一库位的仓才看得到。出库行没选库位则保持仓级 FIFO，不在这里补。
"""

from __future__ import annotations

from typing import Dict, Optional, Tuple


async def resolve_inbound_posting_location(
    tenant_id: int,
    warehouse_id: int,
    *,
    location_id: Optional[int] = None,
    location_code: Optional[str] = None,
    material_label: str = "",
    default_cache: Optional[Dict[int, Tuple[int, str]]] = None,
) -> Tuple[int, str]:
    """入库过账用的行库位：行上选了就校验归属本仓，没选则取仓库默认库位。

    `default_cache` 按仓库缓存默认库位，同一仓的多行只解析一次（查询约 50ms 一次，避免逐行 N+1）。
    """
    from apps.kuaizhizao.services.warehouse_service import _resolve_line_location_pair

    wid = int(warehouse_id or 0)
    if wid <= 0:
        raise ValueError(f"物料 {material_label} 入库过账缺少仓库，无法确定库位")
    has_id = location_id is not None and int(location_id) > 0
    has_code = bool(str(location_code or "").strip())
    if not has_id and not has_code and default_cache is not None and wid in default_cache:
        return default_cache[wid]

    resolved_id, resolved_code = await _resolve_line_location_pair(
        tenant_id,
        warehouse_id=wid,
        location_id=location_id,
        location_code=location_code,
        material_label=material_label,
        direction_label="入库",
    )
    if resolved_id is None or not str(resolved_code or "").strip():
        from infra.exceptions.exceptions import ValidationError

        raise ValidationError(f"物料 {material_label or '…'} 的入库仓库 {wid} 无法确定库位")
    resolved = (int(resolved_id), str(resolved_code))
    if not has_id and not has_code and default_cache is not None:
        default_cache[wid] = resolved
    return resolved

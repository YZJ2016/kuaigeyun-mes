"""
BOM辅助工具模块

提供调用master_data APP的BOM API的辅助函数。

Author: Luigi Lu
Date: 2025-01-01
"""

from collections import defaultdict
from datetime import datetime
from typing import List, Dict, Any, Optional
from decimal import Decimal
from loguru import logger

from tortoise.expressions import Q

from apps.master_data.models.material import BOM
from infra.exceptions.exceptions import ValidationError


def bom_item_base_quantity(bom_item: BOM) -> Decimal:
    """读取 BOM 行所属版本的基准数量（默认 1）。"""
    value = getattr(bom_item, "base_quantity", None)
    if value is None:
        return Decimal("1")
    return Decimal(str(value))


def bom_component_lines_filter(header: BOM, material_id: int) -> Dict[str, Any]:
    """
    同一 BOM 版本下子件行的查询条件。

    升版后可能共用 bom_code 但 version 不同；仅按 bom_code 会混入旧版明细导致 MRP 重复累计。
    """
    kwargs: Dict[str, Any] = {
        "tenant_id": header.tenant_id,
        "material_id": material_id,
        "deleted_at__isnull": True,
    }
    if header.bom_code:
        kwargs["bom_code"] = header.bom_code
        if header.version:
            kwargs["version"] = header.version
    else:
        kwargs["version"] = header.version
    return kwargs


def bom_line_unit_quantity(quantity: Decimal, base_quantity: Optional[Decimal] = None) -> Decimal:
    """单位用量 = 行用量 / 基准数量。"""
    base = Decimal(str(base_quantity if base_quantity is not None else 1))
    if base <= 0:
        raise ValidationError("基准数量必须大于 0")
    return Decimal(str(quantity)) / base


def bom_line_required_quantity(
    quantity: Decimal,
    base_quantity: Optional[Decimal],
    parent_qty: Any,
    waste_rate: Decimal = Decimal("0"),
) -> Decimal:
    """子件实际需求 = (行用量/基准数量) × 父件数量 × (1 + 损耗率%)，全程 Decimal。"""
    unit = bom_line_unit_quantity(quantity, base_quantity)
    waste = Decimal(str(waste_rate or 0))
    return unit * Decimal(str(parent_qty)) * (Decimal("1") + waste / Decimal("100"))


def bom_line_required_quantity_decimal(
    quantity: Decimal,
    base_quantity: Optional[Decimal],
    parent_qty: Decimal,
    waste_rate: Decimal = Decimal("0"),
) -> Decimal:
    """Decimal 版子件实际需求（成本核算等场景）。"""
    unit = bom_line_unit_quantity(quantity, base_quantity)
    waste = Decimal(str(waste_rate or 0))
    return unit * Decimal(str(parent_qty)) * (Decimal("1") + waste / Decimal("100"))


def _select_alternatives(bom_items: List[BOM]) -> List[BOM]:
    """
    替代料组内互斥选择：主料优先，否则按 priority 升序选第一个。
    按 alternative_group_id 分组；None 视为独立组（仅自身）。
    """
    by_group = defaultdict(list)
    result = []
    for b in bom_items:
        gid = getattr(b, "alternative_group_id", None)
        if gid is None:
            result.append(b)
        else:
            by_group[gid].append(b)
            
    for group in by_group.values():
        mains = [x for x in group if not getattr(x, "is_alternative", False)]
        if mains:
            result.append(mains[0])
        else:
            chosen = min(group, key=lambda x: (getattr(x, "priority", 0) or 0, x.id))
            result.append(chosen)
    return result


def _select_configurable(
    bom_items: List[BOM],
    material_id: int,
    configurable_selections: Optional[Dict[str, int]] = None,
) -> List[BOM]:
    """
    配置位组内选择：按用户选择或默认选项保留。
    configurable_selections 格式: { "parentMaterialId_configurableGroupId": componentId }
    非配置位行保持；配置位行按选择或 is_default_configurable 保留。
    """
    configurable_selections = configurable_selections or {}
    result = []
    by_cfg_group = defaultdict(list)
    for b in bom_items:
        is_cfg = getattr(b, "is_configurable", False)
        cfg_gid = getattr(b, "configurable_group_id", None)
        if is_cfg and cfg_gid is not None:
            by_cfg_group[cfg_gid].append(b)
        else:
            result.append(b)
    for cfg_gid, group in by_cfg_group.items():
        key = f"{material_id}_{cfg_gid}"
        selected_component_id = configurable_selections.get(key) or configurable_selections.get(str(key))
        if selected_component_id is not None:
            try:
                target_id = int(selected_component_id)
            except (TypeError, ValueError):
                target_id = None
            chosen = next((x for x in group if x.component_id == target_id), None) if target_id is not None else None
            if chosen:
                result.append(chosen)
                continue
        default_item = next((x for x in group if getattr(x, "is_default_configurable", False)), None)
        result.append(default_item if default_item else group[0])
    return result
from apps.master_data.schemas.material_schemas import BOMResponse
from infra.exceptions.exceptions import NotFoundError


def _bom_effective_filter(as_of_date: Optional[datetime]):
    """构建 BOM 生效/失效过滤条件：effective_date <= as_of_date 且 (expiry_date is null or expiry_date >= as_of_date)"""
    if not as_of_date:
        return None
    return (Q(effective_date__isnull=True) | Q(effective_date__lte=as_of_date)) & (
        Q(expiry_date__isnull=True) | Q(expiry_date__gte=as_of_date)
    )


def _dt_naive(v: Any) -> Any:
    """比较前去掉 tzinfo：与 DB 存储/业务时间一致按本地墙钟比较。"""
    if v is None:
        return None
    if getattr(v, "tzinfo", None) is not None:
        return v.replace(tzinfo=None)
    return v


def _bom_row_effective_on(row: BOM, as_of_date: Optional[datetime]) -> bool:
    """_bom_effective_filter 的内存等价判断（用于已批量取出的 BOM 行）。"""
    if not as_of_date:
        return True
    as_of = _dt_naive(as_of_date)
    eff = _dt_naive(getattr(row, "effective_date", None))
    exp = _dt_naive(getattr(row, "expiry_date", None))
    if eff is not None and eff > as_of:
        return False
    if exp is not None and exp < as_of:
        return False
    return True


def _bom_row_matches_header(row: BOM, header: BOM, material_id: int) -> bool:
    """bom_component_lines_filter 的内存等价判断。"""
    if int(row.material_id) != int(material_id):
        return False
    if header.bom_code:
        if (row.bom_code or None) != header.bom_code:
            return False
        if header.version:
            return (row.version or None) == header.version
        return True
    return (row.version or None) == header.version


class MrpBomLayerCache:
    """
    需求计算按层批量取数缓存。

    物料行、BOM 行、工艺路线按「层」一次批量取回后复用；
    未预取的键回落到与原先一致的单条查询，保证语义不变。
    """

    def __init__(self, tenant_id: int):
        self.tenant_id = tenant_id
        # 物料行：与 explode/get_material_source_type 一致，不按 deleted_at 过滤
        self._materials: Dict[int, Optional["Material"]] = {}
        # 每个父件的全部未删除 BOM 行（含各版本明细行），按 id 排序
        self._bom_rows: Dict[int, List[BOM]] = {}
        # 批量解析后的生效工艺路线（None=未批量解析）
        self._route_by_material: Optional[Dict[int, Any]] = None

    def seed_materials(self, materials: Any) -> None:
        for m in materials or []:
            if m is not None and getattr(m, "id", None) is not None:
                self._materials[int(m.id)] = m

    async def get_material(self, material_id: int) -> Optional["Material"]:
        mid = int(material_id)
        if mid not in self._materials:
            from apps.master_data.models.material import Material

            self._materials[mid] = await Material.get_or_none(
                tenant_id=self.tenant_id, id=mid
            )
        return self._materials[mid]

    async def load_materials(self, material_ids: Any) -> None:
        missing = [
            int(m) for m in dict.fromkeys(int(x) for x in material_ids if x is not None)
            if int(m) not in self._materials
        ]
        if not missing:
            return
        from apps.master_data.models.material import Material

        rows = await Material.filter(tenant_id=self.tenant_id, id__in=missing).all()
        for m in rows:
            self._materials[int(m.id)] = m
        for mid in missing:
            self._materials.setdefault(mid, None)

    async def load_bom_rows(self, material_ids: Any) -> None:
        missing = [
            int(m) for m in dict.fromkeys(int(x) for x in material_ids if x is not None)
            if int(m) not in self._bom_rows
        ]
        if not missing:
            return
        rows = await BOM.filter(
            tenant_id=self.tenant_id,
            material_id__in=missing,
            deleted_at__isnull=True,
        ).order_by("id").all()
        for r in rows:
            self._bom_rows.setdefault(int(r.material_id), []).append(r)
        for mid in missing:
            self._bom_rows.setdefault(mid, [])

    async def bom_rows(self, material_id: int) -> List[BOM]:
        mid = int(material_id)
        if mid not in self._bom_rows:
            await self.load_bom_rows([mid])
        return self._bom_rows[mid]

    async def load_level(self, material_ids: Any) -> None:
        """同层一次取回：本层物料行 + 本层 BOM 行 + 子件物料行。"""
        ids = [int(m) for m in dict.fromkeys(int(x) for x in material_ids if x is not None)]
        if not ids:
            return
        await self.load_materials(ids)
        await self.load_bom_rows(ids)
        component_ids = {
            int(r.component_id)
            for rows in self._bom_rows.values()
            for r in rows
            if getattr(r, "component_id", None)
        }
        await self.load_materials(component_ids)

    async def get_component(self, bom_item: BOM) -> Optional["Material"]:
        cid = getattr(bom_item, "component_id", None)
        if not cid:
            return None
        if int(cid) in self._materials:
            return self._materials[int(cid)]
        # 未预取（例如穿透到更深层）时沿用 FK 懒加载语义
        try:
            return await bom_item.component
        except Exception:
            return None

    async def resolve_bom_for_mrp(
        self,
        material_id: int,
        *,
        only_approved: bool,
        bom_version: Optional[str],
        use_default_bom: bool,
        material_bom_versions: Optional[Dict[int, str]],
        as_of_date: Optional[datetime],
        apply_global_version: bool = True,
        version_context: bool = False,
        bom_id: Optional[int] = None,
    ) -> Optional[BOM]:
        """material_source_helper._get_bom_for_material 的批量等价实现。"""
        mid = int(material_id)
        versions = material_bom_versions or {}
        version = versions.get(mid) or versions.get(str(mid))
        if not version and apply_global_version:
            version = bom_version

        if bom_id and apply_global_version:
            anchored = await BOM.get_or_none(
                id=bom_id,
                tenant_id=self.tenant_id,
                material_id=mid,
                deleted_at__isnull=True,
            )
            if anchored is None:
                raise NotFoundError(
                    f"快照 BOM 不存在或已删除: bom_id={bom_id}, material_id={mid}"
                )
            return anchored

        rows = [r for r in await self.bom_rows(mid) if _bom_row_effective_on(r, as_of_date)]
        if only_approved:
            rows = [r for r in rows if r.approval_status == "approved"]

        if version:
            hit = next((r for r in rows if (r.version or None) == version), None)
            if hit is None:
                raise NotFoundError(
                    f"物料 {mid} 指定 BOM 版本 \"{version}\" 不存在或未审核"
                )
            return hit
        if use_default_bom or version_context:
            hit = next((r for r in rows if r.is_default), None)
            if hit is not None:
                return hit
            return max(
                rows,
                key=lambda r: (_dt_naive(r.created_at) or datetime.min, r.id),
                default=None,
            )
        return max(
            rows,
            key=lambda r: (r.version or "", _dt_naive(r.created_at) or datetime.min, r.id),
            default=None,
        )

    async def resolve_bom_for_helper(
        self,
        material_id: int,
        *,
        only_approved: bool = True,
        version: Optional[str] = None,
        use_default: bool = False,
        as_of_date: Optional[datetime] = None,
        strict_version: bool = False,
        bom_id: Optional[int] = None,
    ) -> Optional[BOM]:
        """get_bom_by_material_id 的批量等价实现。"""
        mid = int(material_id)
        if bom_id:
            anchored = await BOM.get_or_none(
                id=bom_id,
                tenant_id=self.tenant_id,
                material_id=mid,
                deleted_at__isnull=True,
            )
            if anchored is None:
                raise NotFoundError(
                    f"快照 BOM 不存在或已删除: bom_id={bom_id}, material_id={mid}"
                )
            return anchored

        rows = [r for r in await self.bom_rows(mid) if _bom_row_effective_on(r, as_of_date)]
        if only_approved:
            rows = [r for r in rows if r.approval_status == "approved"]

        def _default_or_latest() -> Optional[BOM]:
            hit = next((r for r in rows if r.is_default), None)
            if hit is not None:
                return hit
            return max(
                rows,
                key=lambda r: (_dt_naive(r.created_at) or datetime.min, r.id),
                default=None,
            )

        if version:
            hit = next((r for r in rows if (r.version or None) == version), None)
            if not hit and strict_version:
                raise ValidationError(
                    f"物料 {mid} 指定 BOM 版本 \"{version}\" 不存在或未审核"
                )
            if not hit and use_default is False:
                hit = _default_or_latest()
            return hit
        if use_default:
            return _default_or_latest()
        return max(
            rows,
            key=lambda r: (r.version or "", _dt_naive(r.created_at) or datetime.min, r.id),
            default=None,
        )

    async def component_lines(
        self,
        header: BOM,
        material_id: int,
        *,
        only_approved: bool,
        as_of_date: Optional[datetime] = None,
    ) -> List[BOM]:
        """指定版本下的子件行（与 bom_component_lines_filter + 排序一致）。"""
        rows = await self.bom_rows(material_id)
        out = [r for r in rows if _bom_row_matches_header(r, header, material_id)]
        out = [r for r in out if _bom_row_effective_on(r, as_of_date)]
        if only_approved:
            out = [r for r in out if r.approval_status == "approved"]
        out.sort(key=lambda r: ((r.priority or 0), r.id))
        return out

    async def preload_process_routes(self, material_ids: Any) -> None:
        from apps.master_data.services.material_product_process_service import (
            MaterialProductProcessService,
        )

        self._route_by_material = (
            await MaterialProductProcessService.resolve_process_routes_for_materials(
                self.tenant_id,
                [int(m) for m in dict.fromkeys(int(x) for x in material_ids if x is not None)],
            )
        )

    async def resolve_process_route(self, material_id: int) -> Any:
        from apps.master_data.services.material_product_process_service import (
            MaterialProductProcessService,
        )

        mid = int(material_id)
        if self._route_by_material is not None and mid in self._route_by_material:
            return self._route_by_material[mid]
        return await MaterialProductProcessService.resolve_process_route_for_material(
            self.tenant_id, mid
        )


async def get_bom_by_material_id(
    tenant_id: int,
    material_id: int,
    only_approved: bool = True,
    version: Optional[str] = None,
    use_default: bool = False,
    as_of_date: Optional[datetime] = None,
    strict_version: bool = False,
    bom_id: Optional[int] = None,
) -> Optional[BOM]:
    """
    根据物料ID获取BOM（从master_data）

    Args:
        tenant_id: 租户ID
        material_id: 物料ID
        only_approved: 是否只返回已审核的BOM（默认：True）
        version: 指定版本号（可选），若提供则按版本查询
        use_default: 是否使用默认版本（is_default=True），当 version 未指定时生效
        as_of_date: 基准日期（可选），仅返回该日期生效的 BOM（effective_date<=as_of_date 且 expiry_date>=as_of_date 或 null）
        strict_version: version 显式指定但未命中时抛 ValidationError（fail fast），否则静默回退默认/最新
        bom_id: 快照锚点（可选），精确指向一行 BOM 时优先生效，不走版本/默认解析与生效期过滤

    Returns:
        BOM对象或None
    """
    if bom_id:
        # 快照锚点：锁定的是「那一行 BOM」，不再走版本/默认解析与生效期过滤
        anchored = await BOM.get_or_none(
            id=bom_id,
            tenant_id=tenant_id,
            material_id=material_id,
            deleted_at__isnull=True,
        )
        if anchored is None:
            raise NotFoundError(
                f"快照 BOM 不存在或已删除: bom_id={bom_id}, material_id={material_id}"
            )
        return anchored

    query = BOM.filter(
        tenant_id=tenant_id,
        material_id=material_id,
        deleted_at__isnull=True
    )
    eff_filter = _bom_effective_filter(as_of_date)
    if eff_filter:
        query = query.filter(eff_filter)
    
    if only_approved:
        query = query.filter(approval_status="approved")
    
    if version:
        query = query.filter(version=version)
        bom = await query.first()
        if not bom and strict_version:
            raise ValidationError(
                f"物料 {material_id} 指定 BOM 版本 \"{version}\" 不存在或未审核"
            )
        # 指定版本查不到时回退到默认版本，避免因版本格式/审核状态差异导致无法展开下层 BOM
        if not bom and use_default is False:
            fallback = BOM.filter(
                tenant_id=tenant_id,
                material_id=material_id,
                deleted_at__isnull=True,
            )
            if eff_filter:
                fallback = fallback.filter(eff_filter)
            if only_approved:
                fallback = fallback.filter(approval_status="approved")
            bom = await fallback.filter(is_default=True).first()
            if not bom:
                bom = await fallback.order_by("-created_at").first()
    elif use_default:
        query = query.filter(is_default=True)
        bom = await query.first()
        if not bom:
            # 无默认版本时回退到最新版本
            query = BOM.filter(
                tenant_id=tenant_id,
                material_id=material_id,
                deleted_at__isnull=True
            )
            if eff_filter:
                query = query.filter(eff_filter)
            if only_approved:
                query = query.filter(approval_status="approved")
            bom = await query.order_by("-created_at").first()
    else:
        # 获取最新版本的BOM
        bom = await query.order_by("-version", "-created_at").first()
    
    return bom


async def get_bom_items_by_material_id(
    tenant_id: int,
    material_id: int,
    only_approved: bool = True,
    version: Optional[str] = None,
    use_default: bool = False,
    apply_alternative_selection: bool = True,
    as_of_date: Optional[datetime] = None,
    strict_version: bool = False,
    bom_id: Optional[int] = None,
) -> List[BOM]:
    """
    根据物料ID获取BOM明细列表（从master_data）

    Args:
        tenant_id: 租户ID
        material_id: 物料ID
        only_approved: 是否只返回已审核的BOM（默认：True）
        version: 指定版本号（可选）
        use_default: 是否使用默认版本（is_default=True），当 version 未指定时生效
        apply_alternative_selection: 是否应用替代料选择（默认：True），同组互斥选一
        as_of_date: 基准日期（可选），仅返回该日期生效的 BOM 明细
        strict_version: version 显式指定但未命中时抛 ValidationError
        bom_id: 快照锚点（可选），优先生效

    Returns:
        BOM明细列表
    """
    bom = await get_bom_by_material_id(
        tenant_id=tenant_id,
        material_id=material_id,
        only_approved=only_approved,
        version=version,
        use_default=use_default,
        as_of_date=as_of_date,
        strict_version=strict_version,
        bom_id=bom_id,
    )
    if not bom:
        return []
    
    # 获取该 BOM 下的所有明细：优先用 bom_code+version；bom_code 为空时用 material_id+version
    items_query = BOM.filter(**bom_component_lines_filter(bom, material_id))
    eff_filter = _bom_effective_filter(as_of_date)
    if eff_filter:
        items_query = items_query.filter(eff_filter)
    if only_approved:
        items_query = items_query.filter(approval_status="approved")
    items = await items_query.prefetch_related("component").order_by("priority", "id").all()
    if apply_alternative_selection:
        items = _select_alternatives(items)
    return items


async def calculate_material_requirements_from_bom(
    tenant_id: int,
    material_id: int,
    required_quantity: Any,
    only_approved: bool = True,
    as_of_date: Optional[datetime] = None,
    variant_attributes: Optional[Dict[str, Any]] = None,
    configurable_selections: Optional[Dict[str, int]] = None,
    for_kitting_analysis: bool = False,
    bom_version: Optional[str] = None,
    use_default_bom: bool = False,
    material_bom_versions: Optional[Dict[int, str]] = None,
    bom_id: Optional[int] = None,
) -> List[Any]:
    """
    根据BOM计算物料需求（从master_data）

    Args:
        tenant_id: 租户ID
        material_id: 物料ID（成品物料ID）
        required_quantity: 需求数量
        only_approved: 是否只使用已审核的BOM（默认：True）
        as_of_date: 基准日期（可选），仅使用该日期生效的 BOM
        variant_attributes: 配置件属性（可选），当产品为 Configure 时用于 BOM 匹配
        configurable_selections: 配置位选择（可选），格式 {"parentMaterialId_configurableGroupId": componentId}
        for_kitting_analysis: True 时自制/委外子件不拆子 BOM（工单齐套）；False 时多阶展开（缺料/MRP 等）

    Returns:
        物料需求列表，返回MaterialRequirement对象列表（兼容原BOMService的返回格式）
    """
    from apps.kuaizhizao.schemas.bom import MaterialRequirement
    from apps.kuaizhizao.utils.material_source_helper import expand_bom_with_source_control
    from apps.kuaizhizao.utils.issue_method_resolver import ISSUE_METHOD_PICK, resolve_issue_method
    from apps.master_data.constants.material_source_type import require_canonical_material_source_type

    # 始终优先按来源控制展开 BOM：穿透虚拟件（Phantom）、处理配置件/配置位与子件递归。
    # 此前仅在传入 variant/config 时才展开，导致齐套/叫料等界面把虚拟件当作单行实体、库存为 0。
    expanded = await expand_bom_with_source_control(
        tenant_id=tenant_id,
        material_id=material_id,
        required_quantity=required_quantity,
        only_approved=only_approved,
        variant_attributes=variant_attributes,
        configurable_selections=configurable_selections,
        as_of_date=as_of_date,
        flatten_intermediate_subassemblies=for_kitting_analysis,
        bom_version=bom_version,
        use_default_bom=use_default_bom,
        material_bom_versions=material_bom_versions,
        bom_id=bom_id,
    )

    if expanded:
        # 按 component_id 聚合（同一物料可能从多路径展开）
        by_component: Dict[int, Dict[str, Any]] = {}
        for item in expanded:
            mid = item.get("material_id")
            if not mid:
                continue
            if mid not in by_component:
                by_component[mid] = {
                    "material_id": mid,
                    "material_code": item.get("material_code", ""),
                    "material_name": item.get("material_name", ""),
                    "source_type": item.get("source_type"),
                    "issue_method": item.get("issue_method"),
                    "required_quantity": Decimal("0"),
                    "unit": item.get("unit", ""),
                }
            by_component[mid]["required_quantity"] += Decimal(str(item.get("required_quantity", 0) or 0))

        requirements = []
        for req in by_component.values():
            im = resolve_issue_method(
                req.get("issue_method") or ISSUE_METHOD_PICK,
                req.get("source_type"),
            )
            requirements.append(MaterialRequirement(
                component_id=req["material_id"],
                component_code=req["material_code"],
                component_name=req["material_name"],
                component_type=require_canonical_material_source_type(
                    req.get("source_type"),
                    material_id=req["material_id"],
                    material_code=req["material_code"],
                    material_name=req["material_name"],
                ),
                gross_requirement=req["required_quantity"],
                net_requirement=req["required_quantity"],
                available_inventory=Decimal("0"),
                planned_receipt=Decimal("0"),
                unit=req["unit"] or "",
                lead_time=0,
                issue_method=im,
            ))
        return requirements

    strict_configure = (
        (variant_attributes and isinstance(variant_attributes, dict) and len(variant_attributes) > 0)
        or (configurable_selections and isinstance(configurable_selections, dict) and len(configurable_selections) > 0)
    )
    if strict_configure:
        raise NotFoundError(f"物料 {material_id} 的BOM不存在或未审核（配置件需匹配属性）")

    # 带版本/快照上下文的回退必须沿用同一解析口径（快照锚点>显式版本>默认版），
    # 否则展开为空时会静默换到最新版 BOM 明细
    has_version_ctx = bool(bom_version or material_bom_versions or bom_id)
    top_version = None
    if has_version_ctx and not bom_id:
        mbv = material_bom_versions or {}
        top_version = mbv.get(material_id) or mbv.get(str(material_id)) or bom_version
    bom_items = await get_bom_items_by_material_id(
        tenant_id=tenant_id,
        material_id=material_id,
        only_approved=only_approved,
        apply_alternative_selection=True,
        as_of_date=as_of_date,
        bom_id=bom_id,
        version=top_version if has_version_ctx else None,
        use_default=has_version_ctx and not top_version and not bom_id,
        strict_version=has_version_ctx,
    )
    
    if not bom_items:
        raise NotFoundError(f"物料 {material_id} 的BOM不存在或未审核")
    
    requirements = []
    for item in bom_items:
        # 计算需求数量
        component = await item.component
        if not component:
            continue
        
        required_qty = bom_line_required_quantity(
            item.quantity,
            bom_item_base_quantity(item),
            required_quantity,
            item.waste_rate or Decimal("0"),
        )
        gross_requirement = required_qty
        
        # 创建MaterialRequirement对象（兼容原格式）
        requirement = MaterialRequirement(
            component_id=item.component_id,
            component_code=component.code,
            component_name=component.name,
            component_type=require_canonical_material_source_type(
                component.source_type,
                material_id=component.id,
                material_code=component.code,
                material_name=component.name,
            ),
            gross_requirement=gross_requirement,
            net_requirement=gross_requirement,  # 暂时不考虑库存和计划入库
            available_inventory=Decimal("0"),  # TODO: 从库存系统获取
            planned_receipt=Decimal("0"),  # TODO: 从计划系统获取
            unit=item.unit,
            lead_time=0,  # TODO: 从物料主数据获取
            issue_method=resolve_issue_method(
                getattr(item, "issue_method", None) or ISSUE_METHOD_PICK,
                getattr(component, "source_type", None),
            ),
        )
        
        requirements.append(requirement)
    
    return requirements


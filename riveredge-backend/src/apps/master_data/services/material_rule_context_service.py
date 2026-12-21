"""物料批号/序列号规则上下文取值服务。

集中解析发布 35 引入的规则字段：图号、材质编码、供应商序列号标识码。
规则渲染引擎只读取 context；本服务负责在发号前从物料、材质档案、
默认 BOM 与供应商资料取值，避免各入库/生产入口重复实现。
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from apps.master_data.constants.material_inventory_category import INVENTORY_CATEGORY_RAW
from apps.master_data.models.material import BOM, Material
from apps.master_data.models.material_texture import MaterialTexture
from apps.master_data.models.supplier import Supplier
from apps.master_data.services.material_field_layout_service import (
    EXT_FIELD_CODES,
    MaterialFieldLayoutService,
)
from infra.exceptions.exceptions import ValidationError

DRAWING_NUMBER_FIELD = "drawing_number"
TEXTURE_CODE_FIELD = "texture_code"
SUPPLIER_SERIAL_IDENTIFIER_FIELD = "supplier_serial_identifier"
RAW_MATERIAL_BATCH_FIELD = "raw_material_batch"

DRAWING_NUMBER_DISPLAY_NAME = "图号"


def _clean(value: Any) -> str:
    return str(value or "").strip()


class MaterialRuleContextService:
    """物料批号/序列号规则上下文取值。"""

    @staticmethod
    async def resolve_texture_code(tenant_id: int, material: Material) -> str:
        """取物料引用材质档案的编码；历史自由文本不能冒充材质编码。"""
        texture_id = getattr(material, "texture_ref_id", None)
        if not texture_id:
            return ""
        texture = await MaterialTexture.get_or_none(
            tenant_id=tenant_id,
            id=texture_id,
            deleted_at=None,
        )
        return _clean(getattr(texture, "code", None)) if texture else ""

    @staticmethod
    async def resolve_drawing_number(tenant_id: int, material: Material) -> str:
        """从显示名为「图号」的物料扩展字段取值。"""
        layout = await MaterialFieldLayoutService.get_layout(tenant_id)
        ext_names = layout.get("extNames") or {}
        for field_code in EXT_FIELD_CODES:
            if _clean(ext_names.get(field_code)) == DRAWING_NUMBER_DISPLAY_NAME:
                return _clean(getattr(material, field_code, None))
        return ""

    @staticmethod
    def resolve_default_supplier_id(material: Material) -> Optional[int]:
        """取物料采购来源中的默认供应商。

        当前物料资料的真源是 source_config.default_supplier_id；历史数据中
        该值可能只存在于 defaults.defaultSuppliers，而物料保存规则已明确
        第一项为优先供应商并同步写回 source_config，因此此处按同一优先级
        取第一项，不另行猜测。
        """
        source_config = getattr(material, "source_config", None)
        if isinstance(source_config, dict):
            supplier_id = source_config.get("default_supplier_id")
            if supplier_id:
                return int(supplier_id)

        defaults = getattr(material, "defaults", None)
        if not isinstance(defaults, dict):
            return None
        rows = defaults.get("defaultSuppliers") or defaults.get("default_suppliers")
        if not isinstance(rows, list) or not rows:
            return None

        def priority(row: Any) -> int:
            if not isinstance(row, dict):
                return 10**9
            try:
                return int(row.get("priority") or 10**9)
            except (TypeError, ValueError):
                return 10**9

        first = sorted((row for row in rows if isinstance(row, dict)), key=priority)[0]
        supplier_id = first.get("supplierId") or first.get("supplier_id")
        return int(supplier_id) if supplier_id else None

    @staticmethod
    async def resolve_supplier_serial_identifier(
        tenant_id: int,
        *,
        supplier_id: Optional[int] = None,
        supplier_code: Optional[str] = None,
    ) -> str:
        """从供应商资料取序列号标识码（当前存储列为 short_name）。"""
        supplier = None
        if supplier_id:
            supplier = await Supplier.get_or_none(
                tenant_id=tenant_id,
                id=int(supplier_id),
                deleted_at=None,
            )
        elif _clean(supplier_code):
            supplier = await Supplier.get_or_none(
                tenant_id=tenant_id,
                code=_clean(supplier_code),
                deleted_at=None,
            )
        return _clean(getattr(supplier, "short_name", None)) if supplier else ""

    @staticmethod
    async def resolve_blade_source_material(tenant_id: int, material: Material) -> Material:
        """解析刀片材质/供应商取值所用原材料。

        原材料本身直接取自身；成品按默认 BOM 第一层的唯一原材料取值。
        默认 BOM 中有多个不同原材料时无法唯一确定，直接拒绝发号。
        """
        if _clean(getattr(material, "inventory_category", None)) == INVENTORY_CATEGORY_RAW:
            return material

        rows = await BOM.filter(
            tenant_id=tenant_id,
            material_id=material.id,
            deleted_at=None,
            is_active=True,
            is_obsolete=False,
            is_default=True,
        ).prefetch_related("component").all()
        if not rows:
            return material

        candidates: Dict[int, Material] = {}
        for row in rows:
            component = getattr(row, "component", None)
            if not component or getattr(component, "deleted_at", None) is not None:
                continue
            if _clean(getattr(component, "inventory_category", None)) == INVENTORY_CATEGORY_RAW:
                candidates[int(component.id)] = component

        if len(candidates) > 1:
            raise ValidationError("默认 BOM 含多个原材料，无法唯一确定刀片序列号取值来源")
        if not candidates:
            raise ValidationError("默认 BOM 未包含原材料，无法确定刀片序列号材质来源")
        return next(iter(candidates.values()))

    @staticmethod
    async def build_blade_serial_context(tenant_id: int, material: Material) -> Dict[str, str]:
        """构建刀片序列号规则上下文。"""
        source_material = await MaterialRuleContextService.resolve_blade_source_material(
            tenant_id, material
        )
        supplier_id = MaterialRuleContextService.resolve_default_supplier_id(source_material)
        supplier_identifier = ""
        if supplier_id:
            supplier_identifier = await MaterialRuleContextService.resolve_supplier_serial_identifier(
                tenant_id,
                supplier_id=supplier_id,
            )
        return {
            DRAWING_NUMBER_FIELD: await MaterialRuleContextService.resolve_drawing_number(
                tenant_id, material
            ),
            TEXTURE_CODE_FIELD: await MaterialRuleContextService.resolve_texture_code(
                tenant_id, source_material
            ),
            SUPPLIER_SERIAL_IDENTIFIER_FIELD: supplier_identifier,
        }

    @staticmethod
    async def build_purchase_batch_context(
        tenant_id: int,
        material: Material,
        *,
        supplier_id: Optional[int] = None,
        supplier_code: Optional[str] = None,
    ) -> Dict[str, str]:
        """构建采购入库原材料批次规则上下文。"""
        return {
            TEXTURE_CODE_FIELD: await MaterialRuleContextService.resolve_texture_code(
                tenant_id, material
            ),
            SUPPLIER_SERIAL_IDENTIFIER_FIELD: await MaterialRuleContextService.resolve_supplier_serial_identifier(
                tenant_id,
                supplier_id=supplier_id,
                supplier_code=supplier_code,
            ),
        }

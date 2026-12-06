"""报工 / 报废 / 返工三张生产记录的表头快照（写路径真源）。

- 工单产品快照：id / 编码 / 名称取工单，规格型号 / 单位取物料主数据。报工记录、报废记录、返工单都记这一份，
  列表与下游单据直接读记录自己，不再回查工单和物料主数据；
- 经办部门：报工记录取生产人员所在部门，小组报工或生产人员没有部门时取记录人所在部门
  （``document_staff_snapshot.resolve_department_snapshot``）；报废记录、返工单先认来源单据上的部门。

Author: RiverEdge Team
Date: 2026-12-07
"""

from __future__ import annotations

from typing import Any, Dict, Optional


def _clean(value: Any, max_len: int) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    return text[:max_len] if text else None


def clean_snapshot_text(value: Any, max_len: int) -> Optional[str]:
    """快照文本：去首尾空白、超长截断，空串归 None。"""
    return _clean(value, max_len)


async def load_product_master_snapshot(tenant_id: int, product_id: Any) -> Dict[str, Any]:
    """产品的规格型号 / 单位（取物料主数据；单位写成目录里的单位名称）。

    产品不存在时三项留空，不猜：编码 / 名称由调用方从单据真源（工单 / 来源记录 / 请求体）带。
    """
    from apps.master_data.models.material import Material
    from apps.master_data.services.sync_association_service import material_snapshot_unit_name

    empty: Dict[str, Any] = {"product_spec": None, "product_model": None, "product_unit": None}
    if product_id is None or product_id == "":
        return empty
    material = await Material.get_or_none(
        tenant_id=tenant_id,
        id=int(product_id),
        deleted_at__isnull=True,
    )
    if material is None:
        return empty
    return {
        "product_spec": _clean(getattr(material, "specification", None), 200),
        "product_model": _clean(getattr(material, "model", None), 200),
        "product_unit": _clean(await material_snapshot_unit_name(tenant_id, material), 20),
    }


async def load_work_order_product_snapshot(tenant_id: int, work_order: Any) -> Dict[str, Any]:
    """工单产品快照（六个字段的 create 关键字）：id / 编码 / 名称取工单，规格型号 / 单位取物料主数据。"""
    product_id = getattr(work_order, "product_id", None)
    snapshot: Dict[str, Any] = {
        "product_id": int(product_id) if product_id is not None else None,
        "product_code": _clean(getattr(work_order, "product_code", None), 50),
        "product_name": _clean(getattr(work_order, "product_name", None), 200),
    }
    snapshot.update(await load_product_master_snapshot(tenant_id, product_id))
    return snapshot


async def load_work_order_snapshot_product(tenant_id: int, work_order: Any) -> Dict[str, Any]:
    """工序委外这类「工单一道工序的下游单据」的产品快照（六个字段的 create 关键字）。

    id / 编码 / 名称 / 规格型号读工单自己的快照（工单建单时落的物料主数据），规格型号缺的才取物料主数据；
    单位取物料主数据（工单不存单位）。与存量回填（迁移 1148）同一口径。
    """
    snapshot: Dict[str, Any] = {
        "product_id": getattr(work_order, "product_id", None),
        "product_code": _clean(getattr(work_order, "product_code", None), 50),
        "product_name": _clean(getattr(work_order, "product_name", None), 200),
        "product_spec": _clean(getattr(work_order, "product_spec", None), 200),
        "product_model": _clean(getattr(work_order, "product_model", None), 200),
    }
    master = await load_product_master_snapshot(tenant_id, snapshot["product_id"])
    snapshot["product_spec"] = snapshot["product_spec"] or master["product_spec"]
    snapshot["product_model"] = snapshot["product_model"] or master["product_model"]
    snapshot["product_unit"] = master["product_unit"]
    return snapshot


def product_snapshot_from_record(record: Any) -> Dict[str, Any]:
    """从已带产品快照的来源记录（报工记录）原样取六个字段，不再回查工单和物料主数据。"""
    return {
        "product_id": getattr(record, "product_id", None),
        "product_code": _clean(getattr(record, "product_code", None), 50),
        "product_name": _clean(getattr(record, "product_name", None), 200),
        "product_spec": _clean(getattr(record, "product_spec", None), 200),
        "product_model": _clean(getattr(record, "product_model", None), 200),
        "product_unit": _clean(getattr(record, "product_unit", None), 20),
    }


def department_snapshot_from_record(record: Any) -> Dict[str, Any]:
    """从来源记录原样取经办部门（id + 名称快照）。"""
    return {
        "department_id": getattr(record, "department_id", None),
        "department_name": _clean(getattr(record, "department_name", None), 100),
    }


def workshop_snapshot_from_work_order(work_order: Any) -> Dict[str, Any]:
    """原工单的车间快照（id + 名称）。"""
    return {
        "workshop_id": getattr(work_order, "workshop_id", None),
        "workshop_name": _clean(getattr(work_order, "workshop_name", None), 200),
    }


def sales_snapshot_from_work_order(work_order: Any) -> Dict[str, Any]:
    """原工单的销售订单与客户（id + 名称快照）；没有原工单时全部留空。"""
    return {
        "sales_order_id": getattr(work_order, "sales_order_id", None),
        "sales_order_code": _clean(getattr(work_order, "sales_order_code", None), 50),
        "customer_id": getattr(work_order, "customer_id", None),
        "customer_name": _clean(getattr(work_order, "customer_name", None), 200),
        "customer_order_no": _clean(getattr(work_order, "customer_order_no", None), 100),
        "project_name": _clean(getattr(work_order, "project_name", None), 200),
    }


def manufacturing_department_snapshot_from_work_order(work_order: Any) -> Dict[str, Any]:
    """原工单的生产部门（id + 名称快照）；工序委外的经办部门默认取它。"""
    return {
        "department_id": getattr(work_order, "manufacturing_department_id", None),
        "department_name": _clean(getattr(work_order, "manufacturing_department_name", None), 100),
    }


async def load_work_center_snapshot(tenant_id: int, work_center_id: Any) -> Dict[str, Any]:
    """工作中心 id + 名称快照（名称取工作中心主数据）。

    id 为空时两项都留空；工作中心不存在时只保留 id、名称留空，由调用方决定是否沿用已有的名称。
    """
    from apps.master_data.models.factory import WorkCenter

    if work_center_id is None or work_center_id == "":
        return {"work_center_id": None, "work_center_name": None}
    center = await WorkCenter.get_or_none(
        tenant_id=tenant_id,
        id=int(work_center_id),
        deleted_at__isnull=True,
    )
    return {
        "work_center_id": int(work_center_id),
        "work_center_name": _clean(getattr(center, "name", None), 200) if center else None,
    }

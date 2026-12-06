"""拆分子单 / 序列子单 / 合并单从来源工单原样带过来的表头字段。

拆分、按序列号拆子单、合并都是同一张工单的延续：客户与交期、仓库与生产部门、项目名称、规格型号、BOM 与变体、
需求 / 预测来源编码都应原样带过去，此前这些派生建单只带了产品、销售订单号、车间与工作中心。
不带 sales_order_item_id / demand_item_id / sales_forecast_item_id 这类「按来源行占用数量」的回链：
占用仍记在来源工单上，子单再带一份会让占用量重复计算。

Author: RiverEdge Team
Date: 2026-12-07
"""

from __future__ import annotations

from typing import Any, Dict

DERIVED_WORK_ORDER_CARRY_FIELDS = (
    "sales_forecast_id",
    "sales_forecast_code",
    "customer_id",
    "customer_name",
    "customer_order_no",
    "required_date",
    "warehouse_id",
    "warehouse_name",
    "manufacturing_department_id",
    "manufacturing_department_name",
    "project_name",
    "product_spec",
    "product_model",
    "bom_id",
    "bom_version",
    "material_bom_versions",
    "product_bom_version",
    "variant_attributes",
    "configurable_selections",
)


def derived_work_order_carry_kwargs(source: Any) -> Dict[str, Any]:
    """派生工单的 create 关键字：来源工单上这些字段的现值（没有就带 None）。"""
    return {field: getattr(source, field, None) for field in DERIVED_WORK_ORDER_CARRY_FIELDS}

"""
收货通知单数据验证schema

采购通知仓库收货，不直接动库存。

Author: RiverEdge Team
Date: 2026-02-22
"""

from __future__ import annotations

from datetime import datetime, date
from typing import Optional, List
from pydantic import Field
from core.schemas.base import BaseSchema
from apps.kuaizhizao.schemas.document_lifecycle import DocumentLifecycleIntentMixin
from apps.kuaizhizao.services.document_action_policy.types import ReceiptNoticeCapabilities


# === 收货通知单 ===

class ReceiptNoticeBase(BaseSchema):
    """收货通知单基础schema"""
    notice_code: Optional[str] = Field(None, max_length=50, description="通知单编码（可选，不提供则自动生成）")
    notice_date: Optional[date] = Field(None, description="通知日期（不传取创建当天）")
    purchase_order_id: int = Field(..., description="采购订单ID")
    purchase_order_code: str = Field(..., max_length=50, description="采购订单编码")
    supplier_id: int = Field(..., description="供应商ID")
    supplier_name: str = Field(..., max_length=200, description="供应商名称")
    supplier_contact: Optional[str] = Field(None, max_length=100, description="供应商联系人")
    supplier_phone: Optional[str] = Field(None, max_length=50, description="供应商电话")
    department_id: Optional[int] = Field(None, description="部门ID")
    department_name: Optional[str] = Field(None, max_length=100, description="部门名称")
    warehouse_id: Optional[int] = Field(None, description="入库仓库ID")
    warehouse_name: Optional[str] = Field(None, max_length=100, description="入库仓库名称")
    planned_receipt_date: Optional[date] = Field(None, description="计划收货日期")
    currency: str = Field("CNY", max_length=10, description="币种（未传取来源采购订单）")
    exchange_rate: float = Field(1, gt=0, description="汇率（未传取来源采购订单）")
    status: str = Field("待收货", max_length=20, description="通知状态")
    notes: Optional[str] = Field(None, description="备注")
    attachments: Optional[List[dict]] = Field(None, description="附件列表")

    review_status: str = Field("草稿", max_length=20, description="审核状态")


class ReceiptNoticeCreate(DocumentLifecycleIntentMixin, ReceiptNoticeBase):
    """收货通知单创建schema"""
    items: Optional[List["ReceiptNoticeItemCreate"]] = Field(None, description="通知明细列表")


class ReceiptNoticeUpdate(BaseSchema):
    """收货通知单更新 schema（字段均可选，与 service exclude_unset 部分更新一致）。"""
    notice_code: Optional[str] = Field(None, max_length=50, description="通知单编码")
    notice_date: Optional[date] = Field(None, description="通知日期")
    purchase_order_id: Optional[int] = Field(None, description="采购订单ID")
    purchase_order_code: Optional[str] = Field(None, max_length=50, description="采购订单编码")
    supplier_id: Optional[int] = Field(None, description="供应商ID")
    supplier_name: Optional[str] = Field(None, max_length=200, description="供应商名称")
    supplier_contact: Optional[str] = Field(None, max_length=100, description="供应商联系人")
    supplier_phone: Optional[str] = Field(None, max_length=50, description="供应商电话")
    department_id: Optional[int] = Field(None, description="部门ID")
    department_name: Optional[str] = Field(None, max_length=100, description="部门名称")
    warehouse_id: Optional[int] = Field(None, description="入库仓库ID")
    warehouse_name: Optional[str] = Field(None, max_length=100, description="入库仓库名称")
    planned_receipt_date: Optional[date] = Field(None, description="计划收货日期")
    currency: Optional[str] = Field(None, max_length=10, description="币种")
    exchange_rate: Optional[float] = Field(None, gt=0, description="汇率")
    status: Optional[str] = Field(None, max_length=20, description="通知状态")
    notes: Optional[str] = Field(None, description="备注")
    attachments: Optional[List[dict]] = Field(None, description="附件列表")
    items: Optional[List["ReceiptNoticeItemCreate"]] = Field(None, description="通知明细列表")


class ReceiptNoticeResponse(ReceiptNoticeBase):
    """收货通知单响应schema"""
    id: int = Field(..., description="通知单ID")
    tenant_id: int = Field(..., description="租户ID")
    review_status: Optional[str] = Field("草稿", description="审核状态")
    notified_at: Optional[datetime] = Field(None, description="通知仓库时间")
    purchase_receipt_id: Optional[int] = Field(None, description="采购入库单ID")
    purchase_receipt_code: Optional[str] = Field(None, max_length=50, description="采购入库单编码")
    total_quantity: float = Field(0, description="总数量")
    total_amount: float = Field(0, description="总金额")
    created_by: Optional[int] = Field(None, description="创建人ID")
    created_by_name: Optional[str] = Field(None, description="创建人姓名")
    updated_by: Optional[int] = Field(None, description="更新人ID")
    updated_by_name: Optional[str] = Field(None, description="更新人姓名")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")
    capabilities: Optional[ReceiptNoticeCapabilities] = Field(
        None,
        description="业务态动作 capabilities（不含 RBAC，与 service 门禁一致）",
    )
    lifecycle: Optional[dict] = Field(None, description="生命周期（后端计算，供 UniLifecycle/Stepper 展示）")

    class Config:
        from_attributes = True


class ReceiptNoticeListResponse(ReceiptNoticeResponse):
    """收货通知单列表响应schema"""
    items: Optional[List["ReceiptNoticeItemResponse"]] = Field(
        None, description="通知明细（include_items 时返回）"
    )


class ReceiptNoticeListPaginatedResponse(BaseSchema):
    """收货通知单分页列表响应"""
    data: List[ReceiptNoticeListResponse]
    total: int
    success: bool = True


class ReceiptNoticeStatisticsResponse(BaseSchema):
    """收货通知单 KPI：按 status GROUP BY COUNT"""
    total: int = 0
    pending: int = 0
    notified: int = 0
    received: int = 0


# === 收货通知单明细 ===

class ReceiptNoticeItemBase(BaseSchema):
    """收货通知单明细基础schema"""
    line_no: Optional[int] = Field(None, ge=1, description="行号")
    material_id: int = Field(..., description="物料ID")
    material_code: str = Field(..., max_length=50, description="物料编码")
    material_name: str = Field(..., max_length=200, description="物料名称")
    material_spec: Optional[str] = Field(None, max_length=200, description="物料规格")
    material_model: Optional[str] = Field(None, max_length=200, description="物料型号")
    partner_material_code: Optional[str] = Field(None, max_length=100, description="供应商料号")
    partner_material_name: Optional[str] = Field(None, max_length=200, description="供应商品名")
    material_unit: str = Field(..., max_length=20, description="物料单位")
    notice_quantity: float = Field(..., gt=0, description="通知数量")
    unit_price: float = Field(0, ge=0, description="未税单价")
    display_unit_price: Optional[float] = Field(None, ge=0, description="含税录入单价（承接采购订单行）")
    tax_rate: Optional[float] = Field(None, ge=0, description="行税率（%），未传取来源采购订单行")
    total_amount: Optional[float] = Field(None, ge=0, description="未税金额")
    purchase_order_item_id: Optional[int] = Field(None, description="采购订单明细ID")
    warehouse_id: Optional[int] = Field(None, description="行入库仓库ID")
    warehouse_name: Optional[str] = Field(None, max_length=100, description="行入库仓库名称")
    inspection_required: Optional[bool] = Field(None, description="是否检验（承接采购订单行）")
    quality_requirements: Optional[str] = Field(None, description="质量要求（承接采购订单行）")
    required_date: Optional[date] = Field(
        None, description="要求到货日期（未传取来源采购订单行，再没有取表头计划收货日期）"
    )
    notes: Optional[str] = Field(None, description="备注")
    attachments: Optional[List[dict]] = Field(None, description="行附件列表")
    aux_quantity: Optional[float] = Field(None, ge=0, description="副数量")
    aux_unit: Optional[str] = Field(None, max_length=20, description="副单位")
    unit_conversion_rate: Optional[float] = Field(None, gt=0, description="行换算率")


class ReceiptNoticeItemCreate(ReceiptNoticeItemBase):
    """收货通知单明细创建schema"""
    pass


class ReceiptNoticeItemUpdate(ReceiptNoticeItemBase):
    """收货通知单明细更新schema"""
    pass


class ReceiptNoticeItemResponse(ReceiptNoticeItemBase):
    """收货通知单明细响应schema"""
    id: int = Field(..., description="明细ID")
    tenant_id: int = Field(..., description="租户ID")
    notice_id: int = Field(..., description="通知单ID")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")

    class Config:
        from_attributes = True


class ReceiptNoticeWithItemsResponse(ReceiptNoticeResponse):
    """收货通知单详情响应（含明细）"""
    items: List[ReceiptNoticeItemResponse] = Field(default_factory=list, description="通知明细列表")

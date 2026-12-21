"""生产入库通知单 schema"""

from __future__ import annotations

from datetime import date, datetime
from typing import List, Optional

from pydantic import Field

from core.schemas.base import BaseSchema
from apps.kuaizhizao.schemas.document_lifecycle import DocumentLifecycleIntentMixin
from apps.kuaizhizao.schemas.document_line_dual_quantity import (
    DocumentLineDualQuantitySchemaMixin,
)
from apps.kuaizhizao.services.document_action_policy.types import (
    ProductionInboundNoticeCapabilities,
)


class ProductionInboundNoticeItemCreate(DocumentLineDualQuantitySchemaMixin, BaseSchema):
    line_no: Optional[int] = Field(None, ge=1, description="行号（没带按明细顺序续编）")
    material_id: int = Field(..., description="物料ID")
    material_code: str = Field(..., max_length=50)
    material_name: str = Field(..., max_length=200)
    material_spec: Optional[str] = Field(None, max_length=200)
    material_unit: str = Field("件", max_length=20)
    notice_quantity: float = Field(..., gt=0)
    receipt_kind: str = Field("finished_goods", description="finished_goods | semi_finished_goods")
    warehouse_id: Optional[int] = None
    warehouse_name: Optional[str] = None
    location_id: Optional[int] = None
    location_code: Optional[str] = None
    batch_number: Optional[str] = Field(None, max_length=50, description="批次号")
    production_date: Optional[date] = Field(None, description="生产日期")
    expiry_date: Optional[date] = Field(None, description="有效期至")
    work_order_reporting_id: Optional[int] = None
    notes: Optional[str] = None


class ProductionInboundNoticeItemResponse(ProductionInboundNoticeItemCreate):
    id: int
    notice_id: int
    tenant_id: int
    # 已入库 / 待入库数量：按回链本行的成品 / 半成品入库明细（已入库单据）汇总，响应派生，不落模型列
    received_quantity: float = Field(0, description="已入库数量（回链本行的已入库单据明细合计）")
    remaining_quantity: float = Field(0, description="待入库数量（通知数量 − 已入库数量）")

    class Config:
        from_attributes = True


class ProductionInboundNoticeBase(BaseSchema):
    notice_code: Optional[str] = Field(None, max_length=50)
    work_order_id: int
    work_order_code: str = Field(..., max_length=50)
    product_id: Optional[int] = None
    product_code: Optional[str] = None
    product_name: Optional[str] = None
    department_id: Optional[int] = None
    department_name: Optional[str] = None
    warehouse_id: Optional[int] = None
    warehouse_name: Optional[str] = None
    planned_inbound_date: Optional[date] = None
    status: str = Field("待入库", max_length=20)
    review_status: str = Field("草稿", max_length=20)
    notes: Optional[str] = None
    attachments: Optional[List[dict]] = None


class ProductionInboundNoticeCreate(DocumentLifecycleIntentMixin, ProductionInboundNoticeBase):
    items: Optional[List[ProductionInboundNoticeItemCreate]] = None


class ProductionInboundNoticeUpdate(BaseSchema):
    department_id: Optional[int] = Field(None, description="通知部门（名称以部门主数据为准）")
    warehouse_id: Optional[int] = None
    warehouse_name: Optional[str] = None
    planned_inbound_date: Optional[date] = None
    notes: Optional[str] = None
    attachments: Optional[List[dict]] = None
    items: Optional[List[ProductionInboundNoticeItemCreate]] = None


class ProductionInboundNoticeResponse(ProductionInboundNoticeBase):
    id: int
    tenant_id: int
    # 车间随工单带出（通知单一张只对应一个工单）
    workshop_id: Optional[int] = Field(None, description="车间ID（随工单带出）")
    workshop_name: Optional[str] = Field(None, description="车间名称")
    notified_at: Optional[datetime] = None
    finished_goods_receipt_id: Optional[int] = None
    finished_goods_receipt_code: Optional[str] = None
    semi_finished_goods_receipt_id: Optional[int] = None
    semi_finished_goods_receipt_code: Optional[str] = None
    related_receipt_ids: Optional[list] = None
    total_quantity: float = 0
    created_by: Optional[int] = None
    created_by_name: Optional[str] = None
    updated_by: Optional[int] = None
    updated_by_name: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    capabilities: Optional[ProductionInboundNoticeCapabilities] = None

    class Config:
        from_attributes = True


class ProductionInboundNoticeWithItemsResponse(ProductionInboundNoticeResponse):
    items: List[ProductionInboundNoticeItemResponse] = Field(default_factory=list)


class ProductionInboundNoticeListPaginatedResponse(BaseSchema):
    data: List[ProductionInboundNoticeResponse]
    total: int
    success: bool = True

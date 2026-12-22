"""订单变更单 schemas（销售/采购对称）"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field
from apps.kuaizhizao.services.document_action_policy.types import SalesOrderChangeCapabilities
from core.schemas.base import BaseSchema


class OrderChangeItemBase(BaseModel):
    source_item_id: Optional[int] = None
    change_type: str
    material_id: Optional[int] = None
    material_code: Optional[str] = None
    material_name: Optional[str] = None
    material_spec: Optional[str] = None
    material_model: Optional[str] = Field(None, max_length=200, description="物料型号")
    partner_material_code: Optional[str] = Field(None, max_length=100, description="客户/供应商料号")
    partner_material_name: Optional[str] = Field(None, max_length=200, description="客户/供应商品名")
    material_unit: Optional[str] = None
    before_quantity: Optional[Decimal] = None
    after_quantity: Optional[Decimal] = None
    before_aux_quantity: Optional[Decimal] = None
    after_aux_quantity: Optional[Decimal] = None
    after_aux_unit: Optional[str] = Field(
        None, max_length=20, description="变更后副单位（新增行生效时落到订单行）"
    )
    after_unit_conversion_rate: Optional[Decimal] = Field(
        None, gt=0, description="变更后行换算率（采购变更新增行生效时落到订单行）"
    )
    after_is_gift: Optional[bool] = Field(
        None, description="新增行是否赠品（生效时落到订单行；赠品行金额为 0）"
    )
    after_variant_attributes: Optional[Dict[str, Any]] = Field(
        None, description="新增行属性（配置件专用，生效时落到订单行）"
    )
    before_unit_price: Optional[Decimal] = None
    after_unit_price: Optional[Decimal] = None
    tax_rate: Optional[Decimal] = Field(None, ge=0, le=100, description="税率（%），默认取原订单行")
    before_tax_rate: Optional[Decimal] = Field(None, ge=0, le=100, description="变更前行税率（%）")
    after_tax_rate: Optional[Decimal] = Field(None, ge=0, le=100, description="变更后行税率（%），生效时写回订单行")
    before_delivery_date: Optional[date] = None
    after_delivery_date: Optional[date] = None
    before_amount: Optional[Decimal] = None
    after_amount: Optional[Decimal] = None
    before_excl_amount: Optional[Decimal] = Field(None, description="变更前不含税金额")
    before_tax_amount: Optional[Decimal] = Field(None, description="变更前税额")
    before_incl_amount: Optional[Decimal] = Field(None, description="变更前价税合计")
    after_excl_amount: Optional[Decimal] = Field(None, description="变更后不含税金额")
    after_tax_amount: Optional[Decimal] = Field(None, description="变更后税额")
    after_incl_amount: Optional[Decimal] = Field(None, description="变更后价税合计")
    incl_delta_amount: Optional[Decimal] = Field(None, description="变更后价税合计减变更前价税合计")
    delta_amount: Optional[Decimal] = None
    after_quality_requirements: Optional[str] = Field(
        None, description="变更后质量要求（采购变更新增行生效时落到订单行）"
    )
    after_inspection_required: Optional[bool] = Field(
        None, description="变更后是否检验（采购变更新增行生效时落到订单行）"
    )
    notes: Optional[str] = None
    attachments: Optional[List[dict]] = Field(
        None, description="行附件（采购变更新增行生效时落到订单行）"
    )


class OrderChangeItemCreate(OrderChangeItemBase):
    line_no: Optional[int] = None


class OrderChangeItemUpdate(OrderChangeItemBase):
    id: Optional[int] = None
    line_no: Optional[int] = None


class OrderChangeItemResponse(OrderChangeItemBase):
    id: int
    line_no: int
    change_order_id: Optional[int] = None

    class Config:
        from_attributes = True


class OrderChangeListLinePreview(BaseSchema):
    """列表明细预览（仅物料名等展示字段）"""

    material_name: str = ""
    material_code: Optional[str] = None
    line_no: Optional[int] = None
    change_type: Optional[str] = None


class OrderChangeOrderBase(BaseModel):
    change_code: Optional[str] = Field(None, max_length=50, description="变更单号（可选，不提供则按编号规则生成）")
    change_reason: str = Field(..., min_length=1)
    change_category: Optional[str] = "MIXED"
    # 变更申请日期：销售 / 采购变更单都落库（不传取创建当天）
    change_date: Optional[date] = None
    effective_date: Optional[date] = None
    header_changes: Optional[Dict[str, Any]] = None
    attachments: Optional[List[Any]] = None
    notes: Optional[str] = None


class SalesOrderChangeCreate(OrderChangeOrderBase):
    source_order_id: int
    items: List[OrderChangeItemCreate] = Field(default_factory=list)


class SalesOrderChangeUpdate(OrderChangeOrderBase):
    items: Optional[List[OrderChangeItemUpdate]] = None


class PurchaseOrderChangeCreate(OrderChangeOrderBase):
    source_order_id: int
    items: List[OrderChangeItemCreate] = Field(default_factory=list)


class PurchaseOrderChangeUpdate(OrderChangeOrderBase):
    items: Optional[List[OrderChangeItemUpdate]] = None


class OrderChangeListResponse(BaseSchema):
    id: int
    change_code: str
    source_order_id: int
    source_order_code: str
    change_version: int
    change_category: str
    change_reason: str
    status: str
    review_status: str
    before_total_amount: Optional[Decimal] = None
    after_total_amount: Optional[Decimal] = None
    delta_amount: Decimal
    applied_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    created_by: Optional[int] = None
    created_by_name: Optional[str] = None
    updated_by: Optional[int] = None
    updated_by_name: Optional[str] = None
    # 变更申请日期 / 计划生效日期（列表与详情都带，列表按申请日期展示）
    change_date: Optional[date] = None
    effective_date: Optional[date] = None
    lifecycle: Optional[Dict[str, Any]] = None
    partner_name: Optional[str] = None
    capabilities: Optional[SalesOrderChangeCapabilities] = Field(
        None,
        description="业务态动作 capabilities（不含 RBAC）",
    )
    # 列表附带明细预览（include_items=true）
    items: Optional[List[OrderChangeListLinePreview]] = None


class SalesOrderChangeListResponse(OrderChangeListResponse):
    customer_id: int
    customer_name: str
    # 来源销售订单的业务员 / 部门快照（建变更单时带过来落库）
    salesman_id: Optional[int] = None
    salesman_name: Optional[str] = None
    department_id: Optional[int] = None
    department_name: Optional[str] = None


class SalesOrderChangePagedListResponse(BaseModel):
    items: List[SalesOrderChangeListResponse]
    total: int


class PurchaseOrderChangeListResponse(OrderChangeListResponse):
    supplier_id: int
    supplier_name: str
    department_id: Optional[int] = None
    department_name: Optional[str] = None


class PurchaseOrderChangePagedListResponse(BaseModel):
    items: List[PurchaseOrderChangeListResponse]
    total: int


class SalesOrderChangeResponse(SalesOrderChangeListResponse):
    pass


class PurchaseOrderChangeResponse(PurchaseOrderChangeListResponse):
    pass


class OrderChangeWithItemsResponse(OrderChangeListResponse):
    items: List[OrderChangeItemResponse] = Field(default_factory=list)
    change_date: Optional[date] = None
    effective_date: Optional[date] = None
    header_changes: Optional[Dict[str, Any]] = None
    attachments: Optional[List[Any]] = None
    notes: Optional[str] = None
    reviewer_name: Optional[str] = None
    review_time: Optional[datetime] = None
    review_remarks: Optional[str] = None
    before_total_quantity: Optional[Decimal] = None
    after_total_quantity: Optional[Decimal] = None


class SalesOrderChangeWithItemsResponse(OrderChangeWithItemsResponse):
    customer_id: int
    customer_name: str
    salesman_id: Optional[int] = None
    salesman_name: Optional[str] = None
    department_id: Optional[int] = None
    department_name: Optional[str] = None


class PurchaseOrderChangeWithItemsResponse(OrderChangeWithItemsResponse):
    supplier_id: int
    supplier_name: str
    department_id: Optional[int] = None
    department_name: Optional[str] = None
    source_price_type: Optional[str] = Field(
        None, description="来源采购订单价类：tax_inclusive / tax_exclusive"
    )


class ChangeImpactPreviewResponse(BaseModel):
    blocking_errors: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    affected_demands: List[Dict[str, Any]] = Field(default_factory=list)
    affected_computations: List[Dict[str, Any]] = Field(default_factory=list)
    affected_plans: List[Dict[str, Any]] = Field(default_factory=list)
    affected_work_orders: List[Dict[str, Any]] = Field(default_factory=list)
    affected_receipt_notices: List[Dict[str, Any]] = Field(default_factory=list)
    affected_inbounds: List[Dict[str, Any]] = Field(default_factory=list)
    recommended_actions: List[str] = Field(default_factory=list)


class ApproveChangeRequest(BaseModel):
    approved: bool = True
    review_remarks: Optional[str] = None

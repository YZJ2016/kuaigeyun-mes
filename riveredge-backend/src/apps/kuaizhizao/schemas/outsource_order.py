"""
委外单数据验证Schema模块

定义委外单相关的Pydantic数据验证Schema。

Author: Luigi Lu
Date: 2025-01-04
"""

from datetime import date, datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, ConfigDict, field_validator
from decimal import Decimal

from apps.kuaizhizao.constants.price_type import DEFAULT_PURCHASE_PRICE_TYPE, normalize_price_type


class OutsourceOrderBase(BaseModel):
    """
    委外单基础Schema

    包含所有委外单的基本字段。
    """
    model_config = ConfigDict(from_attributes=True)

    code: Optional[str] = Field(None, description="委外单编码（可选，创建时自动生成）")
    work_order_id: int = Field(..., description="工单ID")
    work_order_code: str = Field(..., description="工单编码")
    work_order_operation_id: int = Field(..., description="工单工序ID")
    operation_id: int = Field(..., description="工序ID")
    operation_code: str = Field(..., description="工序编码")
    operation_name: str = Field(..., description="工序名称")
    supplier_id: int = Field(..., description="供应商ID")
    supplier_code: str = Field(..., description="供应商编码")
    supplier_name: str = Field(..., description="供应商名称")
    outsource_quantity: Decimal = Field(..., description="委外数量")
    unit_price: Optional[Decimal] = Field(None, description="单价")
    total_amount: Decimal = Field(Decimal("0"), description="总金额")

    # 时间信息
    planned_start_date: Optional[datetime] = Field(None, description="计划开始日期")
    planned_end_date: Optional[datetime] = Field(None, description="计划结束日期")
    actual_start_date: Optional[datetime] = Field(None, description="实际开始日期")
    actual_end_date: Optional[datetime] = Field(None, description="实际结束日期")

    # 状态信息
    status: str = Field("draft", description="委外单状态（draft/released/in_progress/completed/cancelled）")

    # 完成信息
    received_quantity: Decimal = Field(Decimal("0"), description="已接收数量")
    qualified_quantity: Decimal = Field(Decimal("0"), description="合格数量")
    unqualified_quantity: Decimal = Field(Decimal("0"), description="不合格数量")

    # 采购入库关联
    purchase_receipt_id: Optional[int] = Field(None, description="采购入库单ID")
    purchase_receipt_code: Optional[str] = Field(None, description="采购入库单编码")

    payable_recognition: Optional[str] = Field(
        None,
        description="应付立账策略（on_receipt/on_purchase_invoice/on_partner_statement/manual）",
    )

    # 备注
    remarks: Optional[str] = Field(None, description="备注")
    attachments: Optional[List[dict]] = Field(None, description="附件列表")

    # 单据日期：没填取建单当天
    order_date: Optional[date] = Field(None, description="单据日期（没填取建单当天）")
    # 价格与账款：单价与总金额口径不变；没填税率不拆未税金额 / 税额
    currency: Optional[str] = Field(None, max_length=10, description="币种（没传按单据本币 CNY、汇率 1）")
    exchange_rate: Optional[Decimal] = Field(None, gt=0, description="汇率")
    price_type: str = Field(
        DEFAULT_PURCHASE_PRICE_TYPE,
        max_length=20,
        description="价格类型：含税(tax_inclusive)/不含税(tax_exclusive)",
    )
    tax_rate: Optional[Decimal] = Field(None, ge=0, le=100, description="税率（百分数；不填不拆未税金额 / 税额）")
    # 经办部门（没传取来源工单的生产部门）与供应商联系人（没传取供应商主数据）
    department_id: Optional[int] = Field(None, description="经办部门ID")
    supplier_contact: Optional[str] = Field(None, max_length=100, description="供应商联系人")
    supplier_phone: Optional[str] = Field(None, max_length=30, description="供应商联系电话")
    priority: Optional[str] = Field(
        None, max_length=10, description="优先级（low/normal/high/urgent；没传取来源工单的优先级）"
    )

    @field_validator("price_type", mode="before")
    @classmethod
    def validate_price_type(cls, v):
        return normalize_price_type(v, fallback=DEFAULT_PURCHASE_PRICE_TYPE)


class OutsourceOrderCreate(OutsourceOrderBase):
    """
    委外单创建Schema

    用于创建新委外单的数据验证。
    """
    code: Optional[str] = Field(None, description="委外单编码（可选，如果不提供则自动生成）")


class OutsourceOptionResponse(BaseModel):
    """工单工序委外可选信息（含可委外数量）"""

    work_order_operation_id: int = Field(..., description="工单工序ID")
    operation_id: int = Field(..., description="工序ID")
    operation_code: str = Field(..., description="工序编码")
    operation_name: str = Field(..., description="工序名称")
    sequence: int = Field(..., description="工序序号")
    work_order_code: str = Field(..., description="工单编码")
    material_code: str = Field(..., description="品号（工单产品编码）")
    material_name: str = Field(..., description="品名（工单产品名称）")
    specification: Optional[str] = Field(None, description="规格（物料主数据）")
    quantity: Decimal = Field(..., description="工单计划数量")
    prev_operation_reported_quantity: Decimal = Field(
        ...,
        description="上道工序报工/转入数量（工艺流转转入上限）",
    )
    max_quantity: Decimal = Field(..., description="累计完成上限（含超报）")
    completed_quantity: Decimal = Field(..., description="已报工完成数量")
    already_outsourced_quantity: Decimal = Field(..., description="已创建委外单数量（未取消）")
    outsourceable_quantity: Decimal = Field(..., description="可委外数量")
    default_outsource_supplier_id: Optional[int] = Field(
        None, description="工序默认委外供应商（计划委外落章）"
    )
    planned_start_date: Optional[datetime] = Field(None, description="工序计划开始时间")
    planned_end_date: Optional[datetime] = Field(None, description="工序计划结束时间")


class OutsourceOrderCreateFromWorkOrder(BaseModel):
    """
    从工单创建委外单请求Schema

    用于从工单工序创建委外单的简化请求。
    """
    work_order_operation_id: int = Field(..., description="工单工序ID")
    supplier_id: int = Field(..., description="供应商ID")
    outsource_quantity: Decimal = Field(..., description="委外数量")
    unit_price: Optional[Decimal] = Field(None, description="单价")
    planned_start_date: Optional[datetime] = Field(None, description="计划开始日期")
    planned_end_date: Optional[datetime] = Field(None, description="计划结束日期")
    payable_recognition: Optional[str] = Field(None, description="应付立账策略")
    remarks: Optional[str] = Field(None, description="备注")
    # 单据日期 / 币种 / 汇率 / 价格类型 / 税率 / 经办部门 / 供应商联系人 / 附件：没传的按建单口径取
    order_date: Optional[date] = Field(None, description="单据日期（没填取建单当天）")
    currency: Optional[str] = Field(None, max_length=10, description="币种（没传按单据本币 CNY、汇率 1）")
    exchange_rate: Optional[Decimal] = Field(None, gt=0, description="汇率")
    price_type: str = Field(
        DEFAULT_PURCHASE_PRICE_TYPE,
        max_length=20,
        description="价格类型：含税(tax_inclusive)/不含税(tax_exclusive)",
    )
    tax_rate: Optional[Decimal] = Field(None, ge=0, le=100, description="税率（百分数；不填不拆未税金额 / 税额）")
    department_id: Optional[int] = Field(None, description="经办部门ID（没传取来源工单的生产部门）")
    supplier_contact: Optional[str] = Field(None, max_length=100, description="供应商联系人（没传取供应商主数据）")
    supplier_phone: Optional[str] = Field(None, max_length=30, description="供应商联系电话")
    attachments: Optional[List[dict]] = Field(None, description="附件列表")
    priority: Optional[str] = Field(
        None, max_length=10, description="优先级（low/normal/high/urgent；没传取来源工单的优先级）"
    )

    @field_validator("price_type", mode="before")
    @classmethod
    def validate_price_type(cls, v):
        return normalize_price_type(v, fallback=DEFAULT_PURCHASE_PRICE_TYPE)


class OutsourceOrderRegisterReceipt(BaseModel):
    """登记工序委外收货数量（执行阶段）。"""

    received_quantity: Decimal = Field(..., description="已接收数量")
    qualified_quantity: Decimal = Field(..., description="合格数量")
    unqualified_quantity: Decimal = Field(..., description="不合格数量")


class OutsourceOrderUpdate(BaseModel):
    """
    委外单更新Schema

    用于更新委外单的数据验证，允许部分字段更新。
    """
    model_config = ConfigDict(from_attributes=True)

    supplier_id: Optional[int] = Field(None, description="供应商ID")
    supplier_code: Optional[str] = Field(None, description="供应商编码")
    supplier_name: Optional[str] = Field(None, description="供应商名称")
    outsource_quantity: Optional[Decimal] = Field(None, description="委外数量")
    unit_price: Optional[Decimal] = Field(None, description="单价")
    total_amount: Optional[Decimal] = Field(None, description="总金额")
    status: Optional[str] = Field(None, description="委外单状态")
    planned_start_date: Optional[datetime] = Field(None, description="计划开始日期")
    planned_end_date: Optional[datetime] = Field(None, description="计划结束日期")
    actual_start_date: Optional[datetime] = Field(None, description="实际开始日期")
    actual_end_date: Optional[datetime] = Field(None, description="实际结束日期")
    received_quantity: Optional[Decimal] = Field(None, description="已接收数量")
    qualified_quantity: Optional[Decimal] = Field(None, description="合格数量")
    unqualified_quantity: Optional[Decimal] = Field(None, description="不合格数量")
    purchase_receipt_id: Optional[int] = Field(None, description="采购入库单ID")
    purchase_receipt_code: Optional[str] = Field(None, description="采购入库单编码")
    remarks: Optional[str] = Field(None, description="备注")
    attachments: Optional[List[dict]] = Field(None, description="附件列表")
    # 单据日期、币种 / 汇率 / 价格类型 / 税率（未税金额 / 税额随之重算）、经办部门、供应商联系人：传了的才改；
    # 税率与部门传空即清空
    order_date: Optional[date] = Field(None, description="单据日期")
    currency: Optional[str] = Field(None, max_length=10, description="币种")
    exchange_rate: Optional[Decimal] = Field(None, gt=0, description="汇率")
    price_type: Optional[str] = Field(None, max_length=20, description="价格类型：含税(tax_inclusive)/不含税(tax_exclusive)")
    tax_rate: Optional[Decimal] = Field(None, ge=0, le=100, description="税率（百分数；传空即不拆未税金额 / 税额）")
    department_id: Optional[int] = Field(None, description="经办部门ID（传空即清空）")
    supplier_contact: Optional[str] = Field(None, max_length=100, description="供应商联系人")
    supplier_phone: Optional[str] = Field(None, max_length=30, description="供应商联系电话")
    priority: Optional[str] = Field(None, max_length=10, description="优先级（传了的才改）")

    @field_validator("price_type", mode="before")
    @classmethod
    def validate_price_type(cls, v):
        if v is None:
            return None
        return normalize_price_type(v, fallback=DEFAULT_PURCHASE_PRICE_TYPE)


class OutsourceOrderResponse(OutsourceOrderBase):
    """
    委外单响应Schema

    用于API响应的数据格式。
    """
    id: int = Field(..., description="委外单ID")
    uuid: str = Field(..., description="业务ID")
    tenant_id: int = Field(..., description="组织ID")
    created_by: Optional[int] = Field(None, description="创建人ID")
    created_by_name: Optional[str] = Field(None, description="创建人姓名")
    updated_by: Optional[int] = Field(None, description="更新人ID")
    updated_by_name: Optional[str] = Field(None, description="更新人姓名")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")
    lifecycle: Optional[Dict[str, Any]] = Field(None, description="生命周期（后端计算）")
    capabilities: Optional[Dict[str, Any]] = Field(None, description="动作能力（后端计算）")
    receipt_batches: Optional[List[Dict[str, Any]]] = Field(None, description="收货批次")
    issued_batch_quantity: Optional[Decimal] = Field(None, description="已累计发料套数")
    suggested_receipt_quantity: Optional[Decimal] = Field(None, description="登记收货建议本批数量")
    # 以下由建单时落值：产品与销售订单 / 客户 / 需求日期取来源工单的快照，未税金额 / 税额按税率拆分
    required_date: Optional[datetime] = Field(None, description="需求日期（工单的需求交期）")
    product_id: Optional[int] = Field(None, description="产品ID（工单产品）")
    product_code: Optional[str] = Field(None, description="产品编码")
    product_name: Optional[str] = Field(None, description="产品名称")
    product_spec: Optional[str] = Field(None, description="产品规格")
    product_model: Optional[str] = Field(None, description="产品型号")
    product_unit: Optional[str] = Field(None, description="产品单位")
    net_amount: Optional[Decimal] = Field(None, description="未税金额（填了税率才拆分）")
    tax_amount: Optional[Decimal] = Field(None, description="税额（填了税率才拆分）")
    department_name: Optional[str] = Field(None, description="经办部门名称")
    sales_order_id: Optional[int] = Field(None, description="销售订单ID")
    sales_order_code: Optional[str] = Field(None, description="销售订单编码")
    customer_id: Optional[int] = Field(None, description="客户ID")
    customer_name: Optional[str] = Field(None, description="客户名称快照")
    customer_order_no: Optional[str] = Field(None, description="客户订单号")
    project_name: Optional[str] = Field(None, description="项目名称")


class OutsourceOrderListResponse(BaseModel):
    """
    委外单列表响应Schema

    用于委外单列表API的响应数据格式。
    """
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(..., description="委外单ID")
    uuid: str = Field(..., description="业务ID")
    code: str = Field(..., description="委外单编码")
    work_order_id: int = Field(..., description="工单ID")
    work_order_code: str = Field(..., description="工单编码")
    operation_name: str = Field(..., description="工序名称")
    supplier_name: str = Field(..., description="供应商名称")
    outsource_quantity: Decimal = Field(..., description="委外数量")
    received_quantity: Decimal = Field(..., description="已接收数量")
    qualified_quantity: Decimal = Field(..., description="合格数量")
    status: str = Field(..., description="委外单状态")
    planned_start_date: Optional[datetime] = Field(None, description="计划开始日期")
    planned_end_date: Optional[datetime] = Field(None, description="计划结束日期")
    unit_price: Optional[Decimal] = Field(None, description="单价")
    total_amount: Decimal = Field(..., description="总金额")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: Optional[datetime] = Field(None, description="更新时间")
    created_by: Optional[int] = Field(None, description="创建人ID")
    created_by_name: Optional[str] = Field(None, description="创建人姓名")
    updated_by: Optional[int] = Field(None, description="更新人ID")
    updated_by_name: Optional[str] = Field(None, description="更新人姓名")
    lifecycle: Optional[Dict[str, Any]] = Field(None, description="生命周期（后端计算）")
    issued_batch_quantity: Decimal = Field(Decimal("0"), description="已累计发料套数")
    suggested_receipt_quantity: Optional[Decimal] = Field(None, description="登记收货建议本批数量")
    # 表头快照（建单时落值，列表直接读）
    order_date: Optional[date] = Field(None, description="单据日期")
    required_date: Optional[datetime] = Field(None, description="需求日期")
    product_id: Optional[int] = Field(None, description="产品ID（工单产品）")
    product_code: Optional[str] = Field(None, description="产品编码")
    product_name: Optional[str] = Field(None, description="产品名称")
    product_spec: Optional[str] = Field(None, description="产品规格")
    product_unit: Optional[str] = Field(None, description="产品单位")
    operation_code: Optional[str] = Field(None, description="工序编码")
    supplier_code: Optional[str] = Field(None, description="供应商编码")
    supplier_contact: Optional[str] = Field(None, description="供应商联系人")
    supplier_phone: Optional[str] = Field(None, description="供应商联系电话")
    currency: Optional[str] = Field(None, description="币种")
    price_type: Optional[str] = Field(None, description="价格类型")
    tax_rate: Optional[Decimal] = Field(None, description="税率（百分数）")
    net_amount: Optional[Decimal] = Field(None, description="未税金额")
    tax_amount: Optional[Decimal] = Field(None, description="税额")
    department_id: Optional[int] = Field(None, description="经办部门ID")
    department_name: Optional[str] = Field(None, description="经办部门名称")
    sales_order_id: Optional[int] = Field(None, description="销售订单ID")
    sales_order_code: Optional[str] = Field(None, description="销售订单编码")
    customer_id: Optional[int] = Field(None, description="客户ID")
    customer_name: Optional[str] = Field(None, description="客户名称")
    customer_order_no: Optional[str] = Field(None, description="客户订单号")
    project_name: Optional[str] = Field(None, description="项目名称")
    priority: Optional[str] = Field(None, description="优先级（建单时取来源工单的快照）")
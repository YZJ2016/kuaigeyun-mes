"""
工序委外数据模型模块

定义工序委外数据模型，用于管理工序委外业务，支持多组织隔离。

Author: Luigi Lu
Date: 2025-01-04
Updated: 2026-01-20（重命名为工序委外）
"""

from tortoise import fields
from core.models.base import BaseModel


class OutsourceOrder(BaseModel):
    """
    工序委外模型

    用于管理工序委外业务，关联工单和工序，支持委外入库关联。

    Attributes:
        id: 主键ID（自增ID，内部使用）
        uuid: 业务ID（UUID，对外暴露，安全且唯一，继承自BaseModel）
        tenant_id: 组织ID（用于多组织数据隔离，继承自BaseModel）
        code: 工序委外单编码（组织内唯一）
        work_order_id: 工单ID（关联WorkOrder）
        work_order_code: 工单编码
        work_order_operation_id: 工单工序ID（关联WorkOrderOperation）
        operation_id: 工序ID（关联master-data的Operation）
        operation_code: 工序编码
        operation_name: 工序名称
        supplier_id: 供应商ID（关联master-data的Supplier）
        supplier_code: 供应商编码
        supplier_name: 供应商名称
        outsource_quantity: 委外数量
        received_quantity: 已接收数量
        qualified_quantity: 合格数量
        unqualified_quantity: 不合格数量
        unit_price: 单价
        total_amount: 总金额
        planned_start_date: 计划开始日期
        planned_end_date: 计划结束日期
        actual_start_date: 实际开始日期
        actual_end_date: 实际结束日期
        status: 委外单状态（draft/released/in_progress/completed/cancelled）
        purchase_receipt_id: 采购入库单ID（关联PurchaseReceipt，用于委外入库）
        purchase_receipt_code: 采购入库单编码
        remarks: 备注
        created_by: 创建人ID
        created_by_name: 创建人姓名
        updated_by: 更新人ID
        updated_by_name: 更新人姓名
        created_at: 创建时间（继承自BaseModel）
        updated_at: 更新时间（继承自BaseModel）
        deleted_at: 删除时间（软删除）
    """

    class Meta:
        """
        模型元数据
        """
        table = "apps_kuaizhizao_outsource_orders"
        table_description = "快格轻制造 - 委外单"
        indexes = [
            ("tenant_id",),
            ("code",),
            ("uuid",),
            ("work_order_id",),
            ("work_order_operation_id",),
            ("operation_id",),
            ("supplier_id",),
            ("status",),
            ("planned_start_date",),
            ("purchase_receipt_id",),
            ("created_at",),
        ]
        unique_together = [("tenant_id", "code")]

    # 主键
    id = fields.IntField(pk=True, description="主键ID")

    # 基本信息
    code = fields.CharField(max_length=50, description="委外单编码（组织内唯一）")

    # 工单和工序关联
    work_order_id = fields.IntField(description="工单ID（关联WorkOrder）")
    work_order_code = fields.CharField(max_length=50, description="工单编码")
    work_order_operation_id = fields.IntField(description="工单工序ID（关联WorkOrderOperation）")
    operation_id = fields.IntField(description="工序ID（关联master-data的Operation）")
    operation_code = fields.CharField(max_length=50, description="工序编码")
    operation_name = fields.CharField(max_length=200, description="工序名称")

    # 供应商信息
    supplier_id = fields.IntField(description="供应商ID（关联master-data的Supplier）")
    supplier_code = fields.CharField(max_length=50, description="供应商编码")
    supplier_name = fields.CharField(max_length=200, description="供应商名称")

    # 委外数量和金额
    outsource_quantity = fields.DecimalField(max_digits=20, decimal_places=6, description="委外数量")
    received_quantity = fields.DecimalField(max_digits=20, decimal_places=6, default=0, description="已接收数量")
    qualified_quantity = fields.DecimalField(max_digits=20, decimal_places=6, default=0, description="合格数量")
    unqualified_quantity = fields.DecimalField(max_digits=20, decimal_places=6, default=0, description="不合格数量")
    unit_price = fields.DecimalField(max_digits=14, decimal_places=4, null=True, description="单价")
    total_amount = fields.DecimalField(max_digits=14, decimal_places=4, default=0, description="总金额")

    # 时间信息
    planned_start_date = fields.DatetimeField(null=True, description="计划开始日期")
    planned_end_date = fields.DatetimeField(null=True, description="计划结束日期")
    actual_start_date = fields.DatetimeField(null=True, description="实际开始日期")
    actual_end_date = fields.DatetimeField(null=True, description="实际结束日期")

    # 状态信息
    status = fields.CharField(max_length=20, default="draft", description="委外单状态（draft/released/in_progress/completed/cancelled）")

    payable_recognition = fields.CharField(
        max_length=40,
        null=True,
        description="应付立账策略（on_receipt/on_purchase_invoice/on_partner_statement/manual）",
    )

    # 采购入库关联（用于委外入库）
    purchase_receipt_id = fields.IntField(null=True, description="采购入库单ID（关联PurchaseReceipt）")
    purchase_receipt_code = fields.CharField(max_length=50, null=True, description="采购入库单编码")

    # 备注
    remarks = fields.TextField(null=True, description="备注")
    attachments = fields.JSONField(null=True, description="附件列表")

    # 单据日期：没填取建单当天
    order_date = fields.DateField(null=True, description="单据日期")
    # 需求日期（工单的需求交期，建单时从工单带）
    required_date = fields.DatetimeField(null=True, description="需求日期")

    # 产品快照：工序委外的产品即工单产品（建单时从工单带）
    product_id = fields.IntField(null=True, description="产品ID（工单产品）")
    product_code = fields.CharField(max_length=50, null=True, description="产品编码")
    product_name = fields.CharField(max_length=200, null=True, description="产品名称")
    product_spec = fields.CharField(max_length=200, null=True, description="产品规格")
    product_model = fields.CharField(max_length=200, null=True, description="产品型号")
    product_unit = fields.CharField(max_length=20, null=True, description="产品单位")

    # 价格与账款：单价与总金额沿用既有口径（数量 × 单价）；未税金额 / 税额按价格类型与税率拆分，没填税率不拆
    currency = fields.CharField(max_length=10, null=True, description="币种")
    exchange_rate = fields.DecimalField(max_digits=8, decimal_places=4, null=True, description="汇率")
    price_type = fields.CharField(max_length=20, null=True, description="价格类型：含税(tax_inclusive)/不含税(tax_exclusive)")
    tax_rate = fields.DecimalField(max_digits=5, decimal_places=2, null=True, description="税率（百分数）")
    net_amount = fields.DecimalField(max_digits=14, decimal_places=4, null=True, description="未税金额")
    tax_amount = fields.DecimalField(max_digits=14, decimal_places=4, null=True, description="税额")

    # 经办部门（id + 名称快照）：建单时可选；没传取来源工单的生产部门
    department_id = fields.IntField(null=True, description="经办部门ID")
    department_name = fields.CharField(max_length=100, null=True, description="经办部门名称快照")

    # 供应商联系人（建单时取供应商主数据的首条联系人）
    supplier_contact = fields.CharField(max_length=100, null=True, description="供应商联系人")
    supplier_phone = fields.CharField(max_length=30, null=True, description="供应商联系电话")

    # 销售订单与客户（id + 名称快照）：读工单自己的快照带过来，列表与详情不再回查工单
    sales_order_id = fields.IntField(null=True, description="销售订单ID")
    sales_order_code = fields.CharField(max_length=50, null=True, description="销售订单编码")
    customer_id = fields.IntField(null=True, description="客户ID")
    customer_name = fields.CharField(max_length=200, null=True, description="客户名称快照")
    customer_order_no = fields.CharField(max_length=100, null=True, description="客户订单号")
    project_name = fields.CharField(max_length=200, null=True, description="项目名称")

    # 优先级（来源工单的快照）：建单时没显式传就随工单，列表按它排优先次序，不再回查工单
    priority = fields.CharField(max_length=10, null=True, description="优先级（low/normal/high/urgent）")

    # 软删除字段
    deleted_at = fields.DatetimeField(null=True, description="删除时间（软删除）")

    def __str__(self):
        """字符串表示"""
        return f"{self.code} - {self.operation_name} ({self.supplier_name})"


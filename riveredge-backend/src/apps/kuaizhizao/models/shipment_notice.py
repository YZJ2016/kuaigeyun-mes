"""
发货通知单模型

销售通知仓库发货，不直接动库存。来源为销售订单。

Author: RiverEdge Team
Date: 2026-02-22
"""

from tortoise import fields
from core.models.base import BaseModel


class ShipmentNotice(BaseModel):
    """
    发货通知单

    销售创建，通知仓库发货；不直接动库存。
    """
    tenant_id = fields.IntField(description="租户ID")
    notice_code = fields.CharField(max_length=50, db_index=True, description="通知单编码")  # 租户内未删除唯一，见迁移 462

    # 关联单据
    sales_order_id = fields.IntField(description="销售订单ID")
    sales_order_code = fields.CharField(max_length=50, description="销售订单编码")

    # 客户信息
    customer_id = fields.IntField(description="客户ID")
    customer_name = fields.CharField(max_length=200, description="客户名称")
    customer_contact = fields.CharField(max_length=100, null=True, description="客户联系人")
    customer_phone = fields.CharField(max_length=50, null=True, description="客户电话")
    # 来源销售订单的客户订单号：建通知单时带过来并落库
    customer_order_no = fields.CharField(max_length=100, null=True, description="客户订单号（来源销售订单）")

    # 来源订单的业务员 / 部门快照：建通知单时带过来并落库
    salesman_id = fields.IntField(null=True, description="业务员ID（来源销售订单）")
    salesman_name = fields.CharField(max_length=100, null=True, description="业务员姓名快照")
    department_id = fields.IntField(null=True, description="部门ID（来源销售订单）")
    department_name = fields.CharField(max_length=100, null=True, description="部门名称快照")

    # 出库仓库
    warehouse_id = fields.IntField(null=True, description="出库仓库ID")
    warehouse_name = fields.CharField(max_length=100, null=True, description="出库仓库名称")

    # 计划发货日期
    planned_ship_date = fields.DateField(null=True, description="计划发货日期")
    shipping_address = fields.TextField(null=True, description="收货地址")
    shipping_method = fields.CharField(max_length=50, null=True, description="发货方式（来源销售订单）")

    # 状态：待发货/已通知/已出库。审核看 review_status，已提交不写进 status。
    status = fields.CharField(max_length=20, default="待发货", description="通知状态")
    review_status = fields.CharField(max_length=20, default="草稿", description="审核状态")
    notified_at = fields.DatetimeField(null=True, description="通知仓库时间")
    sales_delivery_id = fields.IntField(
        null=True,
        description="关联销售出库单ID（通知仓库时生成待出库单即回填；确认出库后通知单 status 才变为已出库）",
    )
    sales_delivery_code = fields.CharField(max_length=50, null=True, description="销售出库单编码")
    related_sales_delivery_ids = fields.JSONField(
        null=True,
        description="关联销售出库单列表（多仓发货时 [{id, code}, ...]）",
    )

    total_quantity = fields.DecimalField(max_digits=12, decimal_places=4, default=0, description="总数量")
    total_amount = fields.DecimalField(max_digits=14, decimal_places=4, default=0, description="总金额")
    # 未税金额 / 税额：按通知行金额与行税率拆分汇总，由明细派生
    untaxed_amount = fields.DecimalField(max_digits=14, decimal_places=4, default=0, description="未税金额（明细行拆分汇总）")
    tax_amount = fields.DecimalField(max_digits=14, decimal_places=4, default=0, description="税额（明细行拆分汇总）")

    # 币种（继承销售订单）
    currency_code = fields.CharField(max_length=20, null=True, default="CNY", description="币种代码")
    exchange_rate = fields.DecimalField(
        max_digits=8, decimal_places=4, default=1, description="汇率（相对本位币）"
    )
    price_type = fields.CharField(
        max_length=20, null=True, description="价格类型：含税/不含税（继承销售订单）"
    )

    notes = fields.TextField(null=True, description="备注")
    attachments = fields.JSONField(null=True, description="附件列表")
    is_active = fields.BooleanField(default=True, description="是否有效")
    deleted_at = fields.DatetimeField(null=True, description="删除时间")

    class Meta:
        table = "apps_kuaizhizao_shipment_notices"
        table_description = "快格轻制造 - 发货通知单"
        indexes = [
            ("tenant_id",),
            ("notice_code",),
            ("sales_order_id",),
            ("customer_id",),
            ("status",),
        ]

    class PydanticMeta:
        exclude = ["deleted_at"]

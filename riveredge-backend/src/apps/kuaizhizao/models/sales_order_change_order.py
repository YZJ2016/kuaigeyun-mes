"""销售变更单模型"""

from tortoise import fields
from core.models.base import BaseModel
from apps.kuaizhizao.constants import DocumentStatus, ReviewStatus
from apps.kuaizhizao.models.mixins.document_line_partner_material import (
    DocumentLinePartnerMaterialSnapshotMixin,
)


class SalesOrderChangeOrder(BaseModel):
    tenant_id = fields.IntField(description="租户ID")
    change_code = fields.CharField(max_length=50, db_index=True, description="变更单编码")  # 租户内未删除唯一，见迁移 462

    source_order_id = fields.IntField(description="原销售订单ID")
    source_order_code = fields.CharField(max_length=50, description="原销售订单编码")
    change_version = fields.IntField(default=1, description="同原单第N次变更")

    customer_id = fields.IntField(description="客户ID")
    customer_name = fields.CharField(max_length=200, description="客户名称")

    change_reason = fields.TextField(description="变更原因")
    change_category = fields.CharField(max_length=30, default="MIXED", description="变更类别")
    effective_date = fields.DateField(null=True, description="计划生效日期")
    change_date = fields.DateField(null=True, description="变更申请日期")

    status = fields.CharField(max_length=20, default=DocumentStatus.DRAFT.value, description="状态")
    review_status = fields.CharField(max_length=20, default=ReviewStatus.PENDING.value, description="审核状态")
    reviewer_id = fields.IntField(null=True, description="审核人ID")
    reviewer_name = fields.CharField(max_length=100, null=True, description="审核人姓名")
    review_time = fields.DatetimeField(null=True, description="审核时间")
    review_remarks = fields.TextField(null=True, description="审核备注")

    # 来源订单的业务员 / 部门快照：建变更单时带过来并落库
    salesman_id = fields.IntField(null=True, description="业务员ID（来源销售订单）")
    salesman_name = fields.CharField(max_length=100, null=True, description="业务员姓名快照")
    department_id = fields.IntField(null=True, description="部门ID（来源销售订单）")
    department_name = fields.CharField(max_length=100, null=True, description="部门名称快照")

    before_total_quantity = fields.DecimalField(max_digits=14, decimal_places=4, default=0)
    after_total_quantity = fields.DecimalField(max_digits=14, decimal_places=4, default=0)
    before_total_amount = fields.DecimalField(max_digits=16, decimal_places=4, default=0)
    after_total_amount = fields.DecimalField(max_digits=16, decimal_places=4, default=0)
    delta_amount = fields.DecimalField(max_digits=16, decimal_places=4, default=0)

    applied_at = fields.DatetimeField(null=True, description="生效时间")
    applied_by = fields.IntField(null=True, description="生效操作人")
    header_changes = fields.JSONField(null=True, description="表头变更 JSON patch")

    attachments = fields.JSONField(null=True, description="附件")
    notes = fields.TextField(null=True, description="备注")
    is_active = fields.BooleanField(default=True)
    deleted_at = fields.DatetimeField(null=True)

    items: fields.ReverseRelation["SalesOrderChangeItem"]

    class Meta:
        table = "apps_kuaizhizao_sales_order_change_orders"
        indexes = [
            ("tenant_id",),
            ("change_code",),
            ("source_order_id",),
            ("status",),
        ]


class SalesOrderChangeItem(DocumentLinePartnerMaterialSnapshotMixin, BaseModel):
    tenant_id = fields.IntField(description="租户ID")
    change_order: fields.ForeignKeyRelation[SalesOrderChangeOrder] = fields.ForeignKeyField(
        "models.SalesOrderChangeOrder", related_name="items", description="变更单"
    )
    line_no = fields.IntField(default=1, description="行号")
    source_item_id = fields.IntField(null=True, description="原订单行ID")

    change_type = fields.CharField(max_length=30, description="变更类型")
    material_id = fields.IntField(null=True)
    material_code = fields.CharField(max_length=50, null=True)
    material_name = fields.CharField(max_length=200, null=True)
    material_spec = fields.CharField(max_length=200, null=True)
    material_unit = fields.CharField(max_length=20, null=True)
    tax_rate = fields.DecimalField(max_digits=6, decimal_places=2, default=0, null=True, description="税率（%）")

    before_quantity = fields.DecimalField(max_digits=14, decimal_places=4, null=True)
    after_quantity = fields.DecimalField(max_digits=14, decimal_places=4, null=True)
    # 副数量变更前后（与采购变更行对称）：原订单行启用了双计量时才有值；
    # after_aux_unit 供新增行生效时落到订单行（原有行的副单位不变，沿用订单行）
    before_aux_quantity = fields.DecimalField(max_digits=18, decimal_places=4, null=True)
    after_aux_quantity = fields.DecimalField(max_digits=18, decimal_places=4, null=True)
    after_aux_unit = fields.CharField(max_length=20, null=True, description="变更后副单位（新增行用）")
    # 新增行的赠品标记与变体属性：生效时落到新订单行；改行沿用原订单行的值，这里留空
    after_is_gift = fields.BooleanField(null=True, description="新增行是否赠品")
    after_variant_attributes = fields.JSONField(null=True, description="新增行属性（配置件专用）")
    before_unit_price = fields.DecimalField(max_digits=12, decimal_places=4, null=True)
    after_unit_price = fields.DecimalField(max_digits=12, decimal_places=4, null=True)
    before_delivery_date = fields.DateField(null=True)
    after_delivery_date = fields.DateField(null=True)
    before_amount = fields.DecimalField(max_digits=16, decimal_places=4, null=True)
    after_amount = fields.DecimalField(max_digits=16, decimal_places=4, null=True)
    delta_amount = fields.DecimalField(max_digits=16, decimal_places=4, default=0)

    notes = fields.TextField(null=True)

    class Meta:
        table = "apps_kuaizhizao_sales_order_change_items"
        indexes = [("tenant_id",), ("change_order_id",), ("source_item_id",)]

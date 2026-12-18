"""采购变更单模型"""

from tortoise import fields
from core.models.base import BaseModel
from apps.kuaizhizao.models.mixins.document_line_partner_material import (
    DocumentLinePartnerMaterialSnapshotMixin,
)
from apps.kuaizhizao.constants import DocumentStatus, ReviewStatus


class PurchaseOrderChangeOrder(BaseModel):
    tenant_id = fields.IntField(description="租户ID")
    change_code = fields.CharField(max_length=50, db_index=True, description="变更单编码")  # 租户内未删除唯一，见迁移 462

    source_order_id = fields.IntField(description="原采购订单ID")
    source_order_code = fields.CharField(max_length=50, description="原采购订单编码")
    change_version = fields.IntField(default=1, description="同原单第N次变更")

    supplier_id = fields.IntField(description="供应商ID")
    supplier_name = fields.CharField(max_length=200, description="供应商名称")

    department_id = fields.IntField(null=True, description="部门ID")
    department_name = fields.CharField(max_length=100, null=True, description="部门名称")

    change_reason = fields.TextField(description="变更原因")
    change_category = fields.CharField(max_length=30, default="MIXED", description="变更类别")
    change_date = fields.DateField(null=True, description="变更申请日期")
    effective_date = fields.DateField(null=True, description="计划生效日期")

    status = fields.CharField(max_length=20, default=DocumentStatus.DRAFT.value, description="状态")
    review_status = fields.CharField(max_length=20, default=ReviewStatus.PENDING.value, description="审核状态")
    reviewer_id = fields.IntField(null=True)
    reviewer_name = fields.CharField(max_length=100, null=True)
    review_time = fields.DatetimeField(null=True)
    review_remarks = fields.TextField(null=True)

    before_total_quantity = fields.DecimalField(max_digits=14, decimal_places=4, default=0)
    after_total_quantity = fields.DecimalField(max_digits=14, decimal_places=4, default=0)
    before_total_amount = fields.DecimalField(max_digits=16, decimal_places=4, default=0)
    after_total_amount = fields.DecimalField(max_digits=16, decimal_places=4, default=0)
    delta_amount = fields.DecimalField(max_digits=16, decimal_places=4, default=0)

    applied_at = fields.DatetimeField(null=True)
    applied_by = fields.IntField(null=True)
    header_changes = fields.JSONField(null=True)

    attachments = fields.JSONField(null=True)
    notes = fields.TextField(null=True)
    is_active = fields.BooleanField(default=True)
    deleted_at = fields.DatetimeField(null=True)

    items: fields.ReverseRelation["PurchaseOrderChangeItem"]

    class Meta:
        table = "apps_kuaizhizao_purchase_order_change_orders"
        indexes = [
            ("tenant_id",),
            ("change_code",),
            ("source_order_id",),
            ("status",),
        ]


class PurchaseOrderChangeItem(DocumentLinePartnerMaterialSnapshotMixin, BaseModel):
    tenant_id = fields.IntField(description="租户ID")
    change_order: fields.ForeignKeyRelation[PurchaseOrderChangeOrder] = fields.ForeignKeyField(
        "models.PurchaseOrderChangeOrder", related_name="items", description="变更单"
    )
    line_no = fields.IntField(default=1)
    source_item_id = fields.IntField(null=True)

    change_type = fields.CharField(max_length=30)
    material_id = fields.IntField(null=True)
    material_code = fields.CharField(max_length=50, null=True)
    material_name = fields.CharField(max_length=200, null=True)
    material_spec = fields.CharField(max_length=200, null=True)
    material_unit = fields.CharField(max_length=20, null=True)

    before_quantity = fields.DecimalField(max_digits=14, decimal_places=4, null=True)
    after_quantity = fields.DecimalField(max_digits=14, decimal_places=4, null=True)
    before_aux_quantity = fields.DecimalField(max_digits=18, decimal_places=4, null=True)
    after_aux_quantity = fields.DecimalField(max_digits=18, decimal_places=4, null=True)
    after_aux_unit = fields.CharField(max_length=20, null=True, description="变更后副单位（新增行用）")
    after_unit_conversion_rate = fields.DecimalField(
        max_digits=18, decimal_places=8, null=True, description="变更后行换算率（新增行用）"
    )
    before_tax_rate = fields.DecimalField(
        max_digits=8, decimal_places=4, null=True, description="变更前行税率（%）"
    )
    after_tax_rate = fields.DecimalField(
        max_digits=8, decimal_places=4, null=True, description="变更后行税率（%），生效时写回订单行"
    )
    before_unit_price = fields.DecimalField(max_digits=12, decimal_places=4, null=True)
    after_unit_price = fields.DecimalField(max_digits=12, decimal_places=4, null=True)
    before_delivery_date = fields.DateField(null=True)
    after_delivery_date = fields.DateField(null=True)
    before_amount = fields.DecimalField(max_digits=16, decimal_places=4, null=True)
    after_amount = fields.DecimalField(max_digits=16, decimal_places=4, null=True)
    before_excl_amount = fields.DecimalField(
        max_digits=16, decimal_places=4, null=True, description="变更前不含税金额"
    )
    before_tax_amount = fields.DecimalField(
        max_digits=16, decimal_places=4, null=True, description="变更前税额"
    )
    before_incl_amount = fields.DecimalField(
        max_digits=16, decimal_places=4, null=True, description="变更前价税合计"
    )
    after_excl_amount = fields.DecimalField(
        max_digits=16, decimal_places=4, null=True, description="变更后不含税金额"
    )
    after_tax_amount = fields.DecimalField(
        max_digits=16, decimal_places=4, null=True, description="变更后税额"
    )
    after_incl_amount = fields.DecimalField(
        max_digits=16, decimal_places=4, null=True, description="变更后价税合计"
    )
    delta_amount = fields.DecimalField(max_digits=16, decimal_places=4, default=0)
    after_quality_requirements = fields.TextField(null=True, description="变更后质量要求（新增行用）")
    after_inspection_required = fields.BooleanField(null=True, description="变更后是否检验（新增行用）")

    notes = fields.TextField(null=True)
    attachments = fields.JSONField(null=True, description="行附件列表（新增行生效时落到订单行）")

    class Meta:
        table = "apps_kuaizhizao_purchase_order_change_items"
        indexes = [("tenant_id",), ("change_order_id",), ("source_item_id",)]

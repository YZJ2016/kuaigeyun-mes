"""订单评审单明细"""

from tortoise import fields
from core.models.base import BaseModel
from apps.kuaizhizao.models.mixins.document_line_partner_material import (
    DocumentLinePartnerMaterialSnapshotMixin,
)
from apps.kuaizhizao.models.mixins.document_line_dual_quantity import (
    DocumentLineDualQuantityMixin,
)


class SalesReviewItem(
    DocumentLinePartnerMaterialSnapshotMixin,
    DocumentLineDualQuantityMixin,
    BaseModel,
):
    """订单评审明细行"""

    tenant_id = fields.IntField(description="租户ID")
    sales_review_id = fields.IntField(description="订单评审单ID")
    line_no = fields.IntField(default=1, description="行号")

    material_id = fields.IntField(null=True, description="物料ID")
    material_code = fields.CharField(max_length=50, description="物料编码")
    material_name = fields.CharField(max_length=200, description="物料名称")
    material_spec = fields.CharField(max_length=200, null=True, description="规格")
    material_unit = fields.CharField(max_length=20, null=True, description="单位")

    quantity = fields.DecimalField(max_digits=14, decimal_places=4, description="数量")
    unit_price = fields.DecimalField(max_digits=14, decimal_places=4, default=0, description="单价")
    tax_rate = fields.DecimalField(max_digits=6, decimal_places=2, default=0, description="税率（%）")
    amount = fields.DecimalField(max_digits=16, decimal_places=4, default=0, description="金额")
    delivery_date = fields.DateField(null=True, description="行交期")
    tech_requirements = fields.TextField(null=True, description="技术要求")
    notes = fields.TextField(null=True, description="备注")
    # 赠品标记 / 赠品参考单价 / 变体属性：报价 → 评审 → 订单沿途带到订单行（赠品行单价与金额为 0）
    is_gift = fields.BooleanField(default=False, description="赠品标记")
    gift_ref_unit_price = fields.DecimalField(
        max_digits=14, decimal_places=4, null=True, description="赠品参考单价（勾选赠品前的单价）"
    )
    variant_attributes = fields.JSONField(null=True, description="变体属性（配置件）")
    # 行附件：报价行的附件随评审行带到订单行（此前评审行没有这列，报价 → 评审 → 订单这条路行附件丢失）
    attachments = fields.JSONField(null=True, description="行附件列表")

    class Meta:
        table = "apps_kuaizhizao_sales_review_items"
        table_description = "快格轻制造 - 订单评审明细"
        indexes = [
            ("tenant_id", "sales_review_id"),
        ]

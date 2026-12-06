"""
收货通知单明细模型

记录收货通知单中每个物料的详细信息。

Author: RiverEdge Team
Date: 2026-02-22
"""

from tortoise import fields
from core.models.base import BaseModel
from apps.kuaizhizao.models.mixins.document_line_partner_material import (
    DocumentLinePartnerMaterialSnapshotMixin,
)
from apps.kuaizhizao.models.mixins.document_line_dual_quantity import (
    DocumentLineDualQuantityMixin,
)


class ReceiptNoticeItem(
    DocumentLineDualQuantityMixin,
    DocumentLinePartnerMaterialSnapshotMixin,
    BaseModel,
):
    """
    收货通知单明细

    用于记录收货通知单中每个物料的详细信息
    """
    tenant_id = fields.IntField(description="租户ID")
    notice_id = fields.IntField(description="通知单ID")

    line_no = fields.IntField(default=1, description="行号")

    material_id = fields.IntField(description="物料ID")
    material_code = fields.CharField(max_length=50, description="物料编码")
    material_name = fields.CharField(max_length=200, description="物料名称")
    material_spec = fields.CharField(max_length=200, null=True, description="物料规格")
    material_unit = fields.CharField(max_length=20, description="物料单位")

    notice_quantity = fields.DecimalField(max_digits=12, decimal_places=4, description="通知数量")
    # 单价固定未税口径；含税录入价承接采购订单行，转采购入库时原样带给入库行
    unit_price = fields.DecimalField(max_digits=12, decimal_places=4, default=0, description="未税单价")
    display_unit_price = fields.DecimalField(
        max_digits=12,
        decimal_places=4,
        null=True,
        description="含税录入单价（承接采购订单行；为空表示行单价即录入价）",
    )
    tax_rate = fields.DecimalField(
        max_digits=8, decimal_places=4, null=True, description="行税率（%），转采购入库时带给入库行"
    )
    total_amount = fields.DecimalField(max_digits=14, decimal_places=4, default=0, description="金额")
    inspection_required = fields.BooleanField(null=True, description="是否检验（承接采购订单行）")
    quality_requirements = fields.TextField(null=True, description="质量要求（承接采购订单行）")
    # 行要求到货日：同一张订单各行交期不同时，行上才是真源（表头计划收货日期是单据级默认值）
    required_date = fields.DateField(null=True, description="要求到货日期（承接采购订单行）")

    purchase_order_item_id = fields.IntField(null=True, description="采购订单明细ID（关联）")

    warehouse_id = fields.IntField(null=True, description="行入库仓库ID")
    warehouse_name = fields.CharField(max_length=100, null=True, description="行入库仓库名称")

    notes = fields.TextField(null=True, description="备注")
    attachments = fields.JSONField(null=True, description="行附件列表")

    class Meta:
        table = "apps_kuaizhizao_receipt_notice_items"
        table_description = "快格轻制造 - 收货通知单明细"
        indexes = [
            ("tenant_id", "notice_id"),
            ("material_id",),
            ("purchase_order_item_id",),
            ("warehouse_id",),
        ]

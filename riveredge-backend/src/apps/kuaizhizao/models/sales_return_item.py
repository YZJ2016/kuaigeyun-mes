"""
销售退货单明细模型

提供销售退货单明细数据模型定义。

Author: Auto (AI Assistant)
Date: 2026-01-17
"""

from tortoise import fields
from core.models.base import BaseModel
from apps.kuaizhizao.models.mixins.document_line_partner_material import (
    DocumentLinePartnerMaterialSnapshotMixin,
)
from apps.kuaizhizao.models.mixins.document_line_dual_quantity import (
    DocumentLineDualQuantityMixin,
)


class SalesReturnItem(
    DocumentLinePartnerMaterialSnapshotMixin,
    DocumentLineDualQuantityMixin,
    BaseModel,
):
    """
    销售退货单明细

    用于记录销售退货单中每个物料的详细信息
    """
    tenant_id = fields.IntField(description="租户ID")
    return_id = fields.IntField(description="退货单ID")
    line_no = fields.IntField(null=True, description="行号")
    
    # 关联原销售出库单明细 / 销售订单行（跨单取单按行占用）
    sales_delivery_item_id = fields.IntField(null=True, description="销售出库单明细ID")
    sales_order_item_id = fields.IntField(null=True, description="销售订单明细ID")
    
    material_id = fields.IntField(description="物料ID")
    material_code = fields.CharField(max_length=50, description="物料编码")
    material_name = fields.CharField(max_length=200, description="物料名称")
    material_spec = fields.CharField(max_length=200, null=True, description="物料规格")
    material_unit = fields.CharField(max_length=20, description="物料单位")

    # 退货数量和价格
    return_quantity = fields.DecimalField(max_digits=12, decimal_places=4, description="退货数量")
    unit_price = fields.DecimalField(max_digits=12, decimal_places=4, description="单价")
    tax_rate = fields.DecimalField(max_digits=6, decimal_places=2, default=0, description="税率（%），来源销售出库行")
    total_amount = fields.DecimalField(max_digits=14, decimal_places=4, description="金额")
    # 赠品退回：建单时从来源出库行 / 订单行带入并落行；赠品行金额为 0，不生成红字应收
    is_gift = fields.BooleanField(default=False, description="是否赠品（来源销售出库行 / 订单行）")
    # 属性（配置件专用）：随来源出库行带到退货行
    variant_attributes = fields.JSONField(null=True, description="属性（配置件专用，来源出库行 / 订单行）")

    # 仓库信息（行退货入库仓，真源在明细；表头仓只作新建行的默认值）
    warehouse_id = fields.IntField(null=True, description="行退货仓库ID")
    warehouse_name = fields.CharField(max_length=100, null=True, description="行退货仓库名称")

    # 库位信息
    location_id = fields.IntField(null=True, description="库位ID")
    location_code = fields.CharField(max_length=50, null=True, description="库位编码")

    # 批次信息（批号和序列号选择功能增强）
    batch_number = fields.CharField(max_length=50, null=True, description="批次号")
    expiry_date = fields.DateField(null=True, description="到期日期")
    
    # 序列号信息（批号和序列号选择功能增强）
    serial_numbers = fields.JSONField(null=True, description="序列号列表（JSON格式，存储多个序列号）")

    # 状态
    status = fields.CharField(max_length=20, default="待退货", description="退货状态")
    return_time = fields.DatetimeField(null=True, description="实际退货时间")

    notes = fields.TextField(null=True, description="备注")

    class Meta:
        table = "apps_kuaizhizao_sales_return_items"
        table_description = "快格轻制造 - 销售退货单明细"
        indexes = [
            ("tenant_id", "return_id"),
            ("sales_delivery_item_id",),  # 关联销售出库单明细索引
            ("sales_order_item_id",),
            ("material_id",),
            ("location_id",),
            ("batch_number",),
        ]

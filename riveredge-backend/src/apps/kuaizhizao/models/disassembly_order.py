"""
拆卸单数据模型模块

定义拆卸单数据模型，支持成品按 BOM 拆卸为组件的库存流程管理。
拆卸：消耗成品库存，增加组件库存。

Author: Luigi Lu
Date: 2026-02-26
"""

from tortoise import fields
from core.models.base import BaseModel
from apps.kuaizhizao.models.mixins.document_line_dual_quantity import (
    DocumentLineDualQuantityMixin,
)


class DisassemblyOrder(BaseModel):
    """
    拆卸单模型

    用于管理拆卸流程：成品按 BOM 拆卸为原材料/半成品。

    Attributes:
        id: 主键ID
        uuid: 业务ID
        tenant_id: 组织ID
        code: 拆卸单号
        warehouse_id: 仓库ID
        warehouse_name: 仓库名称
        disassembly_date: 拆卸日期
        status: 状态（draft/in_progress/completed/cancelled）
        product_material_id: 成品物料ID
        product_material_code: 成品物料编码
        product_material_name: 成品物料名称
        total_quantity: 拆卸数量（成品数量）
        total_items: 组件产出数
        remarks: 备注
        executed_by/executed_at: 执行信息
    """

    class Meta:
        table = "apps_kuaizhizao_disassembly_orders"
        table_description = "快格轻制造 - 拆卸单"
        indexes = [
            ("tenant_id",),
            ("warehouse_id",),
            ("disassembly_date",),
            ("status",),
            ("created_at",),
        ]

    id = fields.IntField(pk=True, description="主键ID")
    code = fields.CharField(max_length=50, db_index=True, description="拆卸单号")  # 租户内未删除唯一，见迁移 462

    warehouse_id = fields.IntField(description="仓库ID")
    warehouse_name = fields.CharField(max_length=200, description="仓库名称")

    # 经办部门（id + 名称快照）：没传时取制单人所在部门
    department_id = fields.IntField(null=True, description="部门ID")
    department_name = fields.CharField(max_length=100, null=True, description="部门名称快照")

    disassembly_date = fields.DatetimeField(description="拆卸日期")
    status = fields.CharField(max_length=20, default="draft", description="状态（draft/in_progress/completed/cancelled）")

    product_material_id = fields.IntField(description="成品物料ID")
    product_material_code = fields.CharField(max_length=50, description="成品物料编码")
    product_material_name = fields.CharField(max_length=200, description="成品物料名称")
    product_batch_number = fields.CharField(
        max_length=100, null=True, description="成品出库批号（批号管理物料拆卸扣减必填）"
    )

    total_quantity = fields.DecimalField(max_digits=14, decimal_places=4, default=0, description="拆卸数量（成品数量）")
    total_items = fields.IntField(default=0, description="组件产出数")

    remarks = fields.TextField(null=True, description="备注")
    attachments = fields.JSONField(null=True, description="附件列表")

    executed_by = fields.IntField(null=True, description="执行人ID")
    executed_by_name = fields.CharField(max_length=100, null=True, description="执行人姓名")
    executed_at = fields.DatetimeField(null=True, description="执行时间")

    deleted_at = fields.DatetimeField(null=True, description="删除时间（软删除）")

    def __str__(self):
        return f"{self.code} - {self.product_material_name}"


class DisassemblyOrderItem(DocumentLineDualQuantityMixin, BaseModel):
    """
    拆卸单明细模型

    记录拆卸单中每个组件的产出数量。

    Attributes:
        disassembly_order_id: 拆卸单ID
        line_no: 行号
        material_id: 组件物料ID
        material_code: 组件物料编码
        material_name: 组件物料名称
        material_spec: 组件物料规格
        material_unit: 组件物料单位（数量所用单位，过账按它换算库存单位）
        quantity: 产出数量
        unit_price: 单价
        amount: 金额
        warehouse_id / location_id / location_code: 组件入库仓与库位（执行时按它加账）
        batch_number: 组件入库批号
        production_date / expiry_date: 组件入库批号的生产日期 / 有效期快照
        status: 状态（pending/produced）
    """

    class Meta:
        table = "apps_kuaizhizao_disassembly_order_items"
        table_description = "快格轻制造 - 拆卸单明细"
        indexes = [
            ("tenant_id",),
            ("disassembly_order_id",),
            ("material_id",),
            ("status",),
        ]

    id = fields.IntField(pk=True, description="主键ID")
    disassembly_order_id = fields.IntField(description="拆卸单ID")

    line_no = fields.IntField(default=1, description="行号")
    material_id = fields.IntField(description="组件物料ID")
    material_code = fields.CharField(max_length=50, description="组件物料编码")
    material_name = fields.CharField(max_length=200, description="组件物料名称")
    material_spec = fields.CharField(max_length=500, null=True, description="组件物料规格")
    material_unit = fields.CharField(max_length=20, null=True, description="组件物料单位")

    quantity = fields.DecimalField(max_digits=14, decimal_places=4, description="产出数量")
    unit_price = fields.DecimalField(max_digits=14, decimal_places=4, default=0, description="单价")
    amount = fields.DecimalField(max_digits=14, decimal_places=4, default=0, description="金额")
    batch_number = fields.CharField(
        max_length=100, null=True, description="组件入库批号（可选；空则按规则自动生成）"
    )
    # 组件入库批号的生产日期 / 有效期快照
    production_date = fields.DateField(null=True, description="生产日期")
    expiry_date = fields.DateField(null=True, description="有效期")

    # 组件入库仓与库位（执行拆卸时按行加账；没给时取单头仓）
    warehouse_id = fields.IntField(null=True, description="仓库ID")
    warehouse_name = fields.CharField(max_length=200, null=True, description="仓库名称")
    location_id = fields.IntField(null=True, description="库位ID")
    location_code = fields.CharField(max_length=50, null=True, description="库位编码")

    status = fields.CharField(max_length=20, default="pending", description="状态（pending/produced）")
    remarks = fields.TextField(null=True, description="备注")

    deleted_at = fields.DatetimeField(null=True, description="删除时间（软删除）")

    def __str__(self):
        return f"{self.material_code} - {self.material_name} ({self.quantity})"

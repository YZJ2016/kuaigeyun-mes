"""
材质档案模型。

材质为物料 texture 显示名的唯一真源：物料通过 texture_id 引用档案，
texture 文本列为显示名快照（改名时按 texture_id 级联更新）。
历史自由文本材质（texture 有值但 texture_id 为空）不自动合并、不静默丢失。
"""

from tortoise import fields

from core.models.base import BaseModel


class MaterialTexture(BaseModel):
    """材质主数据（编码 + 显示名）。"""

    class Meta:
        table = "apps_master_data_material_textures"
        table_description = "基础数据 - 材质档案"
        indexes = [
            ("tenant_id",),
            ("code",),
            ("is_active",),
            ("sort_order",),
        ]
        unique_together = [("tenant_id", "code")]

    id = fields.IntField(pk=True, description="材质ID")
    code = fields.CharField(max_length=50, description="材质编码（组织内唯一）")
    name = fields.CharField(max_length=100, description="材质名称（物料上显示的文本）")
    is_active = fields.BooleanField(default=True, description="是否启用")
    sort_order = fields.IntField(default=0, description="排序")
    description = fields.CharField(max_length=500, null=True, description="备注")
    deleted_at = fields.DatetimeField(null=True, description="软删除时间")

    def __str__(self) -> str:
        return f"{self.code} - {self.name}"

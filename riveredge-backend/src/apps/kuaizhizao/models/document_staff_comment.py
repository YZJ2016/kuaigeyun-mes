"""单据内部员工评论。按单据类型与单据 id 存放，不绑死某一张业务表。"""

from tortoise import fields

from core.models.base import BaseModel


class DocumentStaffComment(BaseModel):
    id = fields.IntField(pk=True)
    document_type = fields.CharField(max_length=64, description="单据类型，如 sales_order")
    document_id = fields.IntField(description="单据 id")
    body = fields.TextField(description="评论正文")

    class Meta:
        table = "apps_kuaizhizao_document_staff_comments"
        table_description = "快格轻制造 - 单据员工评论"
        indexes = [
            ("tenant_id", "document_type", "document_id"),
        ]

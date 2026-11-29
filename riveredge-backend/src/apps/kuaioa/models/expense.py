"""费用报销单模型。"""

from tortoise import fields

from core.models.base import BaseModel


class KuaioaExpenseRequest(BaseModel):
    tenant_id = fields.IntField(description="租户ID")
    request_code = fields.CharField(max_length=50, description="报销单号")
    title = fields.CharField(max_length=200, description="标题")
    company_name = fields.CharField(max_length=200, description="公司名称")
    expense_type = fields.CharField(max_length=50, description="费用类型")
    payee = fields.CharField(max_length=100, description="收款人")
    total_amount = fields.DecimalField(
        max_digits=20, decimal_places=6, default=0, description="总金额"
    )
    lines = fields.JSONField(default=list, description="报销明细")
    attachment_uuids = fields.JSONField(default=list, description="费用凭证 file UUID 列表")
    status = fields.CharField(max_length=30, default="draft", description="状态")
    applicant_id = fields.IntField(null=True, description="申请人")
    applicant_name = fields.CharField(max_length=100, null=True, description="申请人姓名")
    department_name = fields.CharField(max_length=100, null=True, description="申请部门")
    notes = fields.TextField(null=True, description="备注")
    submitted_at = fields.DatetimeField(null=True, description="提交时间")
    deleted_at = fields.DatetimeField(null=True)

    class Meta:
        table = "apps_kuaioa_expense_requests"
        table_description = "轻办公 - 费用报销单"
        unique_together = (("tenant_id", "request_code"),)
        indexes = [
            ("tenant_id", "status"),
            ("tenant_id", "applicant_id"),
        ]

    class PydanticMeta:
        exclude = ["deleted_at"]

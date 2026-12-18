"""
其他费用收入/支出单据模型。

独立于收款单/付款单：不产生应收应付，不走核销，确认过账仅写入银行流水。
"""

from tortoise import fields
from core.models.base import BaseModel


class OtherIncome(BaseModel):
    """其他费用收入单"""

    class Meta:
        table = "apps_kuaicaiwu_other_incomes"
        table_description = "管理会计 - 其他费用收入单"
        indexes = [
            ("tenant_id", "income_code"),
            ("tenant_id", "status"),
        ]

    id = fields.IntField(pk=True, description="主键ID")
    income_code = fields.CharField(max_length=50, description="收入单号")
    business_date = fields.DateField(description="业务日期")
    counterparty_kind = fields.CharField(
        max_length=20, default="none",
        description="往来对象类型 none/customer/supplier/employee/other",
    )
    counterparty_id = fields.IntField(null=True, description="往来对象ID")
    counterparty_name = fields.CharField(max_length=200, null=True, description="往来对象名称")
    total_amount = fields.DecimalField(max_digits=16, decimal_places=4, default=0, description="收入总额")
    payment_method = fields.CharField(max_length=50, description="收款方式 (银行转账/现金等)")
    bank_account_id = fields.IntField(null=True, description="入账账户ID")
    bank_account = fields.CharField(max_length=100, null=True, description="入账账户")
    status = fields.CharField(
        max_length=20, default="Draft",
        description="状态 Draft/PendingReview/Approved/Rejected/Confirmed/Cancelled",
    )
    review_status = fields.CharField(
        max_length=20, default="草稿",
        description="审核状态镜像列（草稿/待审核/已审核/已驳回/已取消），由服务层随 status 同步",
    )
    reviewer_id = fields.IntField(null=True, description="审核人ID")
    reviewer_name = fields.CharField(max_length=100, null=True, description="审核人姓名")
    review_time = fields.DatetimeField(null=True, description="审核时间")
    review_remarks = fields.TextField(null=True, description="审核备注")
    department_id = fields.IntField(null=True, description="部门ID")
    department_name = fields.CharField(max_length=200, null=True, description="部门名称")
    project_id = fields.IntField(null=True, description="项目ID")
    project_name = fields.CharField(max_length=200, null=True, description="项目名称")
    notes = fields.TextField(null=True, description="备注")
    attachments = fields.JSONField(null=True, description="附件列表")
    revenue_recognition = fields.CharField(
        max_length=32,
        default="on_shipment",
        description="立账策略（应收确认时点，单据真源）",
    )
    deleted_at = fields.DatetimeField(null=True, description="删除时间")

    def __str__(self):
        return f"OtherIncome: {self.income_code} ({self.total_amount})"


class OtherIncomeLine(BaseModel):
    """其他费用收入单明细行"""

    class Meta:
        table = "apps_kuaicaiwu_other_income_lines"
        table_description = "管理会计 - 其他费用收入单明细"
        indexes = [("tenant_id", "other_income_id")]

    id = fields.IntField(pk=True, description="主键ID")
    other_income_id = fields.IntField(description="其他费用收入单ID")
    line_no = fields.IntField(default=1, description="行号")
    category_code = fields.CharField(max_length=50, description="收入类别编码")
    category_name = fields.CharField(max_length=200, description="收入类别名称")
    amount = fields.DecimalField(max_digits=16, decimal_places=4, description="金额")
    description = fields.TextField(null=True, description="说明")
    gl_account_code = fields.CharField(max_length=20, null=True, description="会计科目编码")

    def __str__(self):
        return f"OtherIncomeLine: {self.other_income_id}#{self.line_no}"


class OtherExpense(BaseModel):
    """其他费用支出单"""

    class Meta:
        table = "apps_kuaicaiwu_other_expenses"
        table_description = "管理会计 - 其他费用支出单"
        indexes = [
            ("tenant_id", "expense_code"),
            ("tenant_id", "status"),
        ]

    id = fields.IntField(pk=True, description="主键ID")
    expense_code = fields.CharField(max_length=50, description="支出单号")
    business_date = fields.DateField(description="业务日期")
    counterparty_kind = fields.CharField(
        max_length=20, default="none",
        description="往来对象类型 none/customer/supplier/employee/other",
    )
    counterparty_id = fields.IntField(null=True, description="往来对象ID")
    counterparty_name = fields.CharField(max_length=200, null=True, description="往来对象名称")
    counterparty_account_name = fields.CharField(max_length=200, null=True, description="对方收款户名")
    counterparty_bank_name = fields.CharField(max_length=200, null=True, description="对方收款开户行")
    counterparty_bank_account = fields.CharField(max_length=64, null=True, description="对方收款账号")
    source_type = fields.CharField(max_length=50, null=True, description="来源单据类型")
    source_id = fields.IntField(null=True, description="来源单据ID")
    source_code = fields.CharField(max_length=50, null=True, description="来源单据号")
    total_amount = fields.DecimalField(max_digits=16, decimal_places=4, default=0, description="支出总额")
    payment_method = fields.CharField(max_length=50, description="付款方式 (银行转账/现金等)")
    bank_account_id = fields.IntField(null=True, description="出账账户ID")
    bank_account = fields.CharField(max_length=100, null=True, description="出账账户")
    status = fields.CharField(
        max_length=20, default="Draft",
        description="业务状态 Draft/Confirmed/Cancelled（审核见 review_status）",
    )
    review_status = fields.CharField(
        max_length=20, default="草稿",
        description="审核状态：草稿/SUBMITTED/待审核/已审核/已驳回",
    )
    reviewer_id = fields.IntField(null=True, description="审核人ID")
    reviewer_name = fields.CharField(max_length=100, null=True, description="审核人姓名")
    review_time = fields.DatetimeField(null=True, description="审核时间")
    review_remarks = fields.TextField(null=True, description="审核备注")
    department_id = fields.IntField(null=True, description="部门ID")
    department_name = fields.CharField(max_length=200, null=True, description="部门名称")
    project_id = fields.IntField(null=True, description="项目ID")
    project_name = fields.CharField(max_length=200, null=True, description="项目名称")
    notes = fields.TextField(null=True, description="备注")
    attachments = fields.JSONField(null=True, description="附件列表")
    # 往来类型=供应商时关联的采购入库单快照 [{id, code}]
    related_purchase_receipts = fields.JSONField(
        null=True, description="关联采购入库单 [{id, code}]"
    )
    payable_recognition = fields.CharField(
        max_length=32,
        default="on_receipt",
        description="立账策略（应付确认时点，单据真源）",
    )
    print_count = fields.IntField(default=0, description="打印按钮成功点击次数")
    deleted_at = fields.DatetimeField(null=True, description="删除时间")

    def __str__(self):
        return f"OtherExpense: {self.expense_code} ({self.total_amount})"


class OtherExpenseLine(BaseModel):
    """其他费用支出单明细行"""

    class Meta:
        table = "apps_kuaicaiwu_other_expense_lines"
        table_description = "管理会计 - 其他费用支出单明细"
        indexes = [("tenant_id", "other_expense_id")]

    id = fields.IntField(pk=True, description="主键ID")
    other_expense_id = fields.IntField(description="其他费用支出单ID")
    line_no = fields.IntField(default=1, description="行号")
    category_code = fields.CharField(max_length=50, description="支出类别编码")
    category_name = fields.CharField(max_length=200, description="支出类别名称")
    amount = fields.DecimalField(max_digits=16, decimal_places=4, description="金额")
    description = fields.TextField(null=True, description="说明")
    gl_account_code = fields.CharField(max_length=20, null=True, description="会计科目编码")
    # 收付方式为「员工垫付」时必填
    payee_id = fields.IntField(null=True, description="领款人用户ID")
    payee_name = fields.CharField(max_length=100, null=True, description="领款人姓名快照")

    def __str__(self):
        return f"OtherExpenseLine: {self.other_expense_id}#{self.line_no}"

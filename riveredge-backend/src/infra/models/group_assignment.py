"""集团分配关系模型。

只记录跨组织分配关系，不复制业务对象；物料、客户、供应商、系统账户和员工的
复制/认领逻辑由各业务切片实现。
"""

from enum import Enum

from tortoise import fields

from infra.models.base import BaseModel


class GroupAssignmentStatus(str, Enum):
    """集团分配关系状态。"""

    ACTIVE = "active"
    RELEASED = "released"
    CANCELLED = "cancelled"


class GroupAssignmentRelation(BaseModel):
    """通用集团分配关系。

    每行同时引用来源组织与目标组织，天然跨越两个业务租户，因此不能按当前
    租户过滤；平台级 opt-out 只适用于本关系表本身。业务对象仍必须走各自
    租户隔离，分配资格由 GroupAssignmentService 显式校验。
    """

    id = fields.IntField(pk=True, description="分配关系 ID（主键）")
    object_type = fields.CharField(max_length=50, description="分配对象类型")
    source_tenant_id = fields.IntField(description="来源集团组织 ID")
    source_record_id = fields.IntField(description="来源记录 ID")
    source_record_uuid = fields.CharField(max_length=36, description="来源记录 UUID")
    source_record_code = fields.CharField(max_length=100, description="来源记录业务编码")
    target_tenant_id = fields.IntField(description="目标子公司组织 ID")
    target_record_id = fields.IntField(description="目标记录 ID")
    target_record_uuid = fields.CharField(max_length=36, description="目标记录 UUID")
    status = fields.CharEnumField(
        enum_type=GroupAssignmentStatus,
        default=GroupAssignmentStatus.ACTIVE,
        description="分配状态（active/released/cancelled）",
    )
    locked_fields = fields.JSONField(default=list, description="集团锁定字段清单")

    class Meta:
        table = "infra_group_assignment_relations"
        # 一行显式横跨 source/target 两个组织，不能按单一当前租户裁剪；
        # 仅限本关系表退出强制隔离，业务记录仍不得借此绕过租户隔离。
        tenant_isolation = "platform"
        unique_together = [
            ("object_type", "source_tenant_id", "source_record_id", "target_tenant_id")
        ]
        indexes = [
            ("object_type", "source_tenant_id"),
            ("object_type", "target_tenant_id"),
            ("status",),
            ("target_tenant_id", "object_type", "target_record_id"),
        ]

    def __str__(self) -> str:
        return (
            f"<GroupAssignmentRelation(id={self.id}, object_type={self.object_type}, "
            f"source={self.source_tenant_id}:{self.source_record_id}, "
            f"target={self.target_tenant_id}:{self.target_record_id}, status={self.status})>"
        )

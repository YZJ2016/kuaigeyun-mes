"""集团分配关系读写服务。

本服务只维护通用关系底座与资格门禁，不复制业务记录。业务对象复制、同码认领、
字段同步和批量逐目标事务由后续切片在各自领域服务实现。
"""

from typing import Iterable, Optional

from tortoise.backends.base.client import BaseDBAsyncClient
from tortoise.transactions import in_transaction

from core.utils.model_audit import load_audit_fields_for_create, load_audit_fields_for_update
from infra.exceptions.exceptions import AuthorizationError, ConflictError, ValidationError
from infra.models.group_assignment import GroupAssignmentRelation, GroupAssignmentStatus
from infra.models.tenant import GroupControlPolicy, Tenant, TenantOrganizationType


class GroupAssignmentService:
    """集团分配关系底座服务。"""

    @staticmethod
    async def _load_tenant(
        tenant_id: int,
        *,
        using_db: Optional[BaseDBAsyncClient] = None,
        lock_row: bool = False,
    ) -> Optional[Tenant]:
        query = Tenant.filter(id=tenant_id)
        if using_db is not None:
            query = query.using_db(using_db)
        if lock_row:
            query = query.select_for_update()
        return await query.first()

    async def assert_controlling_group(
        self,
        source_tenant_id: int,
        *,
        using_db: Optional[BaseDBAsyncClient] = None,
        lock_row: bool = False,
    ) -> Tenant:
        """要求当前组织本身就是管控型集团。"""
        source = await self._load_tenant(
            source_tenant_id,
            using_db=using_db,
            lock_row=lock_row,
        )
        if not source:
            raise AuthorizationError("当前组织不存在，不能执行集团分配")
        if (
            source.is_subtenant
            or source.organization_type != TenantOrganizationType.GROUP
            or source.group_control_policy != GroupControlPolicy.CONTROLLING
        ):
            raise AuthorizationError("仅管控型集团可执行集团分配")
        return source

    async def assert_controlling_group_target(
        self,
        source_tenant_id: int,
        target_tenant_id: int,
        *,
        using_db: Optional[BaseDBAsyncClient] = None,
        lock_rows: bool = False,
    ) -> tuple[Tenant, Tenant]:
        """要求来源为管控型集团，且目标是其直属子公司。"""
        if int(source_tenant_id) == int(target_tenant_id):
            raise AuthorizationError("集团分配目标不能是来源组织自身")
        source = await self.assert_controlling_group(
            source_tenant_id,
            using_db=using_db,
            lock_row=lock_rows,
        )
        target = await self._load_tenant(
            target_tenant_id,
            using_db=using_db,
            lock_row=lock_rows,
        )
        if not target:
            raise AuthorizationError("分配目标组织不存在")
        if (
            not target.is_subtenant
            or target.organization_type != TenantOrganizationType.SUBSIDIARY
            or target.parent_tenant_id != source.id
        ):
            raise AuthorizationError("分配目标必须是当前管控集团的直属子公司")
        return source, target

    @staticmethod
    def _normalize_locked_fields(locked_fields: Optional[Iterable[str]]) -> list[str]:
        normalized: list[str] = []
        seen: set[str] = set()
        for item in locked_fields or []:
            field = str(item or "").strip()
            if not field:
                raise ValidationError("锁定字段名不能为空")
            if field not in seen:
                seen.add(field)
                normalized.append(field)
        return normalized

    async def create_assignment(
        self,
        *,
        source_tenant_id: int,
        target_tenant_id: int,
        object_type: str,
        source_record_id: int,
        source_record_uuid: str,
        source_record_code: str,
        target_record_id: int,
        target_record_uuid: str,
        locked_fields: Optional[Iterable[str]] = None,
        current_user_id: int,
    ) -> GroupAssignmentRelation:
        """创建或重试写入一条分配关系。

        唯一键是对象类型、来源记录与目标组织。重试或重新分配复用同一行，避免重复
        关系；目标记录本身由业务方在同一目标级事务中创建或认领。
        """
        normalized_object_type = str(object_type or "").strip()
        if not normalized_object_type:
            raise ValidationError("分配对象类型不能为空")
        normalized_source_uuid = str(source_record_uuid or "").strip()
        normalized_source_code = str(source_record_code or "").strip()
        normalized_target_uuid = str(target_record_uuid or "").strip()
        if not normalized_source_uuid or not normalized_source_code or not normalized_target_uuid:
            raise ValidationError("分配关系必须包含来源 UUID、来源编码与目标 UUID")
        normalized_locked_fields = self._normalize_locked_fields(locked_fields)

        async with in_transaction() as conn:
            await self.assert_controlling_group_target(
                source_tenant_id,
                target_tenant_id,
                using_db=conn,
                lock_rows=True,
            )
            relation = await GroupAssignmentRelation.filter(
                object_type=normalized_object_type,
                source_tenant_id=source_tenant_id,
                source_record_id=source_record_id,
                target_tenant_id=target_tenant_id,
            ).using_db(conn).select_for_update().first()

            values = {
                "object_type": normalized_object_type,
                "source_tenant_id": source_tenant_id,
                "source_record_id": source_record_id,
                "source_record_uuid": normalized_source_uuid,
                "source_record_code": normalized_source_code,
                "target_tenant_id": target_tenant_id,
                "target_record_id": target_record_id,
                "target_record_uuid": normalized_target_uuid,
                "status": GroupAssignmentStatus.ACTIVE,
                "locked_fields": normalized_locked_fields,
            }
            if relation:
                audit = await load_audit_fields_for_update(source_tenant_id, current_user_id)
                for field, value in {**values, **audit}.items():
                    setattr(relation, field, value)
                await relation.save(
                    using_db=conn,
                    update_fields=[*values.keys(), *audit.keys()],
                )
                return relation

            audit = await load_audit_fields_for_create(source_tenant_id, current_user_id)
            return await GroupAssignmentRelation.create(
                using_db=conn,
                tenant_id=None,
                **values,
                **audit,
            )

    async def list_assignments(
        self,
        *,
        source_tenant_id: int,
        target_tenant_id: Optional[int] = None,
        object_type: Optional[str] = None,
        status: Optional[GroupAssignmentStatus] = None,
    ) -> list[GroupAssignmentRelation]:
        """按来源集团读取关系；读取服务同样先验证集团资格。"""
        await self.assert_controlling_group(source_tenant_id)
        query = GroupAssignmentRelation.filter(source_tenant_id=source_tenant_id)
        if target_tenant_id is not None:
            await self.assert_controlling_group_target(source_tenant_id, target_tenant_id)
            query = query.filter(target_tenant_id=target_tenant_id)
        if object_type:
            query = query.filter(object_type=object_type.strip())
        if status is not None:
            query = query.filter(status=status)
        return await query.order_by("id").all()

    async def _finish_assignment(
        self,
        *,
        assignment_id: int,
        source_tenant_id: int,
        target_tenant_id: int,
        finish_status: GroupAssignmentStatus,
        current_user_id: int,
    ) -> GroupAssignmentRelation:
        if finish_status not in (GroupAssignmentStatus.RELEASED, GroupAssignmentStatus.CANCELLED):
            raise ValidationError("解除分配状态必须为 released 或 cancelled")

        async with in_transaction() as conn:
            relation = await GroupAssignmentRelation.filter(id=assignment_id).using_db(
                conn
            ).select_for_update().first()
            if not relation:
                raise ValidationError("集团分配关系不存在")
            if (
                relation.source_tenant_id != source_tenant_id
                or relation.target_tenant_id != target_tenant_id
            ):
                raise AuthorizationError("无权操作其他集团的分配关系")
            await self.assert_controlling_group_target(
                source_tenant_id,
                target_tenant_id,
                using_db=conn,
                lock_rows=True,
            )
            if relation.status == finish_status:
                return relation
            if relation.status != GroupAssignmentStatus.ACTIVE:
                raise ConflictError("该分配关系已解除，不能重复执行另一类解除动作")

            audit = await load_audit_fields_for_update(source_tenant_id, current_user_id)
            relation.status = finish_status
            for field, value in audit.items():
                setattr(relation, field, value)
            await relation.save(
                using_db=conn,
                update_fields=["status", *audit.keys()],
            )
            return relation

    async def release_assignment(
        self,
        *,
        assignment_id: int,
        source_tenant_id: int,
        target_tenant_id: int,
        current_user_id: int,
    ) -> GroupAssignmentRelation:
        """脱离集团管控：保留目标记录与关系历史，仅解除生效管控。"""
        return await self._finish_assignment(
            assignment_id=assignment_id,
            source_tenant_id=source_tenant_id,
            target_tenant_id=target_tenant_id,
            finish_status=GroupAssignmentStatus.RELEASED,
            current_user_id=current_user_id,
        )

    async def cancel_assignment(
        self,
        *,
        assignment_id: int,
        source_tenant_id: int,
        target_tenant_id: int,
        current_user_id: int,
    ) -> GroupAssignmentRelation:
        """取消分配：保留目标记录与关系历史，仅解除生效管控。"""
        return await self._finish_assignment(
            assignment_id=assignment_id,
            source_tenant_id=source_tenant_id,
            target_tenant_id=target_tenant_id,
            finish_status=GroupAssignmentStatus.CANCELLED,
            current_user_id=current_user_id,
        )

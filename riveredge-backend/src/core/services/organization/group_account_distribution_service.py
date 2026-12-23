"""集团系统账号与 OA 员工下发服务。

负责业务对象复制、同码认领、固定字段同步与逐目标独立事务；通用分配关系
与集团资格门禁复用 infra 层 GroupAssignmentService。
"""
from __future__ import annotations

from typing import Any, Iterable, Literal

from loguru import logger
from tortoise.backends.base.client import BaseDBAsyncClient
from tortoise.transactions import in_transaction

from apps.kuaioa.models.employee import KuaioaEmployeeProfile
from core.domain.security.password_policy import (
    generate_temporary_password,
    password_policy_from_security,
)
from core.models.site_setting import SiteSetting
from core.services.organization.group_assignment_field_locks import (
    ASSIGNMENT_OBJECT_TYPE_EMPLOYEE,
    ASSIGNMENT_OBJECT_TYPE_SYSTEM_ACCOUNT,
    ASSIGNMENT_STATUS_ACTIVE,
    EMPLOYEE_IDENTITY_FIELDS,
    EMPLOYEE_LOCKED_FIELDS,
    SYSTEM_ACCOUNT_IDENTITY_FIELDS,
    SYSTEM_ACCOUNT_LOCKED_FIELDS,
    normalize_locked_value,
)
from core.utils.model_audit import load_audit_fields_for_create, load_audit_fields_for_update
from core.utils.timezone_utils import resolve_business_datetime
from infra.domain.tenant_context import with_tenant
from infra.exceptions.exceptions import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from infra.models.group_assignment import GroupAssignmentRelation, GroupAssignmentStatus
from infra.models.tenant import Tenant, TenantOrganizationType
from infra.models.user import User
from infra.services.group_assignment_service import GroupAssignmentService
from infra.services.tenant_service import TenantService

SYSTEM_ACCOUNT_COPY_FIELDS: tuple[str, ...] = SYSTEM_ACCOUNT_LOCKED_FIELDS
EMPLOYEE_COPY_FIELDS: tuple[str, ...] = (
    "employee_code",
    "full_name",
    "phone",
    "workshop_name",
    "production_line_name",
    "employment_type",
    "pay_method",
    "hourly_rate",
    "hire_date",
    "hire_introducer",
    "leave_date",
    "bank_account",
    "bank_name",
    "bank_branch",
    "living_allowance",
    "post_wage",
    "social_insurance",
    "housing_fund",
    "rent_utility",
    "welfare_dragon_boat",
    "welfare_mid_autumn",
    "welfare_spring_festival",
    "department_name",
    "status",
    "notes",
)


class GroupAccountDistributionService:
    """集团账号/员工下发领域服务。"""

    def __init__(self) -> None:
        self.relations = GroupAssignmentService()

    @staticmethod
    def _result(
        *,
        object_type: str,
        action_status: str,
        source: User | KuaioaEmployeeProfile | None = None,
        target_tenant: Tenant | None = None,
        target: User | KuaioaEmployeeProfile | None = None,
        relation: GroupAssignmentRelation | None = None,
        message: str | None = None,
        target_tenant_id: int | None = None,
    ) -> dict[str, Any]:
        code = None
        if source is not None:
            code = source.username if isinstance(source, User) else source.employee_code
        return {
            "object_type": object_type,
            "source_record_id": getattr(source, "id", None),
            "source_record_uuid": getattr(source, "uuid", None),
            "source_record_code": code,
            "target_tenant_id": getattr(target_tenant, "id", target_tenant_id),
            "target_tenant_name": getattr(target_tenant, "name", None),
            "target_record_id": getattr(target, "id", getattr(relation, "target_record_id", None)),
            "target_record_uuid": getattr(target, "uuid", getattr(relation, "target_record_uuid", None)),
            "assignment_id": getattr(relation, "id", None),
            "assignment_status": getattr(relation, "status", None),
            "action_status": action_status,
            "message": message,
        }

    @staticmethod
    def _batch_response(results: list[dict[str, Any]]) -> dict[str, Any]:
        skipped = sum(1 for item in results if item["action_status"] == "skipped")
        failed = sum(1 for item in results if item["action_status"] == "failed")
        return {
            "total_count": len(results),
            "success_count": len(results) - skipped - failed,
            "failure_count": failed,
            "skipped_count": skipped,
            "results": results,
        }

    @staticmethod
    def _error_message(exc: Exception) -> str:
        if isinstance(exc, (AuthorizationError, ValidationError, ConflictError, NotFoundError)):
            return str(exc)
        logger.exception("集团分配目标处理失败: {}", exc)
        return "目标处理失败，请稍后重试或检查目标组织数据"

    async def _ensure_targets(
        self,
        source_tenant_id: int,
        target_tenant_ids: Iterable[int],
    ) -> tuple[Tenant, dict[int, Tenant]]:
        source = await self.relations.assert_controlling_group(source_tenant_id)
        targets: dict[int, Tenant] = {}
        for target_tenant_id in target_tenant_ids:
            _, target = await self.relations.assert_controlling_group_target(
                source_tenant_id,
                target_tenant_id,
            )
            targets[int(target_tenant_id)] = target
        return source, targets

    async def _load_target_rows(
        self,
        source_tenant_id: int,
        target_tenant_ids: Iterable[int],
    ) -> dict[int, Tenant]:
        """读取分配候选目标；是否本集团直属子公司在每个目标事务内单独拒绝。"""
        await self.relations.assert_controlling_group(source_tenant_id)
        ids = [int(item) for item in target_tenant_ids]
        rows = await Tenant.filter(id__in=ids).all() if ids else []
        return {row.id: row for row in rows}

    async def list_available_targets(self, *, source_tenant_id: int) -> list[dict[str, Any]]:
        source = await self.relations.assert_controlling_group(source_tenant_id)
        rows = await Tenant.filter(
            parent_tenant_id=source.id,
            is_subtenant=True,
            organization_type=TenantOrganizationType.SUBSIDIARY,
        ).order_by("id").all()
        return [
            {
                "tenant_id": row.id,
                "tenant_uuid": row.uuid,
                "tenant_code": getattr(row, "code", None),
                "tenant_name": row.name,
                "organization_type": row.organization_type,
            }
            for row in rows
        ]

    async def _load_source_user(
        self,
        source_tenant_id: int,
        source_record_uuid: str,
    ) -> User:
        async with with_tenant(source_tenant_id, reason="集团分配读取来源系统账户"):
            row = await User.filter(
                tenant_id=source_tenant_id,
                uuid=source_record_uuid,
                deleted_at__isnull=True,
            ).first()
        if row is None:
            raise NotFoundError("来源系统账户不存在")
        return row

    async def _load_source_employee(
        self,
        source_tenant_id: int,
        source_record_id: int,
    ) -> KuaioaEmployeeProfile:
        async with with_tenant(source_tenant_id, reason="集团分配读取来源员工"):
            row = await KuaioaEmployeeProfile.filter(
                tenant_id=source_tenant_id,
                id=source_record_id,
                deleted_at__isnull=True,
            ).first()
        if row is None:
            raise NotFoundError("来源员工不存在")
        return row

    @staticmethod
    async def _load_target_user(
        target_tenant_id: int,
        *,
        user_id: int | None = None,
        username: str | None = None,
        using_db: BaseDBAsyncClient | None = None,
        lock_row: bool = False,
    ) -> User | None:
        async with with_tenant(target_tenant_id, reason="集团分配访问目标系统账户"):
            query = User.filter(tenant_id=target_tenant_id, deleted_at__isnull=True)
            if user_id is not None:
                query = query.filter(id=user_id)
            if username is not None:
                query = query.filter(username=username)
            if using_db is not None:
                query = query.using_db(using_db)
            if lock_row:
                query = query.select_for_update()
            return await query.first()

    @staticmethod
    async def _load_target_employee(
        target_tenant_id: int,
        *,
        employee_id: int | None = None,
        employee_code: str | None = None,
        using_db: BaseDBAsyncClient | None = None,
        lock_row: bool = False,
    ) -> KuaioaEmployeeProfile | None:
        async with with_tenant(target_tenant_id, reason="集团分配访问目标员工"):
            query = KuaioaEmployeeProfile.filter(
                tenant_id=target_tenant_id,
                deleted_at__isnull=True,
            )
            if employee_id is not None:
                query = query.filter(id=employee_id)
            if employee_code is not None:
                query = query.filter(employee_code=employee_code)
            if using_db is not None:
                query = query.using_db(using_db)
            if lock_row:
                query = query.select_for_update()
            return await query.first()

    @staticmethod
    def _identity_conflicts(
        source: Any,
        target: Any,
        fields: Iterable[str],
    ) -> list[str]:
        conflicts: list[str] = []
        for field in fields:
            source_value = normalize_locked_value(getattr(source, field, None))
            target_value = normalize_locked_value(getattr(target, field, None))
            if target_value != "" and source_value != target_value:
                conflicts.append(field)
        return conflicts

    @staticmethod
    async def _blocking_target_assignment(
        *,
        object_type: str,
        target_tenant_id: int,
        target_record_id: int,
        source_tenant_id: int,
        source_record_id: int,
        using_db: BaseDBAsyncClient,
    ) -> GroupAssignmentRelation | None:
        row = await GroupAssignmentRelation.filter(
            object_type=object_type,
            target_tenant_id=target_tenant_id,
            target_record_id=target_record_id,
            status=ASSIGNMENT_STATUS_ACTIVE,
        ).using_db(using_db).first()
        if row is None:
            return None
        if row.source_tenant_id == source_tenant_id and row.source_record_id == source_record_id:
            return None
        return row

    @staticmethod
    def _copy_fields(source: Any, target: Any, fields: Iterable[str]) -> list[str]:
        changed: list[str] = []
        for field in fields:
            new_value = getattr(source, field, None)
            if getattr(target, field, None) != new_value:
                setattr(target, field, new_value)
                changed.append(field)
        return changed

    async def _save_target_user(
        self,
        *,
        source_tenant_id: int,
        target: User,
        changed: list[str],
        current_user_id: int,
        using_db: BaseDBAsyncClient,
    ) -> None:
        if not changed:
            return
        audit = await load_audit_fields_for_update(source_tenant_id, current_user_id)
        for field, value in audit.items():
            setattr(target, field, value)
        async with with_tenant(target.tenant_id, reason="集团分配写入目标系统账户"):
            await target.save(using_db=using_db, update_fields=[*changed, *audit.keys()])

    async def _save_target_employee(
        self,
        *,
        source_tenant_id: int,
        target: KuaioaEmployeeProfile,
        changed: list[str],
        current_user_id: int,
        using_db: BaseDBAsyncClient,
    ) -> None:
        if not changed:
            return
        audit = await load_audit_fields_for_update(source_tenant_id, current_user_id)
        for field, value in audit.items():
            setattr(target, field, value)
        async with with_tenant(target.tenant_id, reason="集团分配写入目标员工"):
            await target.save(using_db=using_db, update_fields=[*changed, *audit.keys()])

    @staticmethod
    async def _target_password_policy(
        target_tenant_id: int,
        *,
        using_db: BaseDBAsyncClient,
    ):
        """只读目标组织密码策略；不在集团下发事务中创建或迁移站点设置。"""
        async with with_tenant(target_tenant_id, reason="集团分配读取目标密码策略"):
            row = await SiteSetting.filter(
                tenant_id=target_tenant_id,
                deleted_at__isnull=True,
            ).using_db(using_db).order_by("id").first()
        security = (row.settings or {}).get("security") if row else None
        return password_policy_from_security(security)

    async def _create_target_user(
        self,
        *,
        source_tenant_id: int,
        target_tenant_id: int,
        source: User,
        current_user_id: int,
        using_db: BaseDBAsyncClient,
    ) -> User:
        if source.is_active:
            await TenantService().assert_shared_user_quota_capacity(
                target_tenant_id,
                increment=1,
                using_db=using_db,
            )
        audit = await load_audit_fields_for_create(source_tenant_id, current_user_id)
        # 临时明文只用于生成一次性哈希，随后立即丢弃；不返回、不记录、不复制源哈希。
        password_policy = await self._target_password_policy(
            target_tenant_id,
            using_db=using_db,
        )
        temporary_password = generate_temporary_password(
            password_policy,
            user_context={
                "username": source.username,
                "full_name": source.full_name,
                "phone": source.phone,
                "employee_code": source.employee_number,
            },
        )
        payload = {
            "tenant_id": target_tenant_id,
            "username": source.username,
            "email": source.email,
            "full_name": source.full_name,
            "phone": source.phone,
            "employee_number": source.employee_number,
            "is_active": bool(source.is_active),
            "password_hash": User.hash_password(temporary_password),
            "password_changed_at": resolve_business_datetime(),
            "must_change_password": True,
            "is_infra_admin": False,
            "is_tenant_admin": False,
            "is_login_default": False,
            "source": "group_assignment",
            "department_id": None,
            "position_id": None,
        }
        async with with_tenant(target_tenant_id, reason="集团分配创建目标系统账户"):
            return await User.create(using_db=using_db, **payload, **audit)

    async def _create_target_employee(
        self,
        *,
        source_tenant_id: int,
        target_tenant_id: int,
        source: KuaioaEmployeeProfile,
        current_user_id: int,
        using_db: BaseDBAsyncClient,
    ) -> KuaioaEmployeeProfile:
        audit = await load_audit_fields_for_create(source_tenant_id, current_user_id)
        payload = {field: getattr(source, field, None) for field in EMPLOYEE_COPY_FIELDS}
        payload.update(
            {
                "tenant_id": target_tenant_id,
                "user_id": None,
                "hire_recipient_user_id": None,
                "hire_recipient_user_name": None,
                "leave_recipient_user_id": None,
                "leave_recipient_user_name": None,
                "id_card_file_uuid": None,
                "labor_contract_file_uuid": None,
                "medical_report_file_uuid": None,
                "education_cert_file_uuid": None,
                "disability_cert_file_uuid": None,
            }
        )
        async with with_tenant(target_tenant_id, reason="集团分配创建目标员工"):
            return await KuaioaEmployeeProfile.create(using_db=using_db, **payload, **audit)

    async def _assign_system_account_to_target(
        self,
        *,
        source_tenant_id: int,
        source: User,
        target_tenant: Tenant,
        same_code_strategy: Literal["claim", "skip"],
        current_user_id: int,
    ) -> dict[str, Any]:
        object_type = ASSIGNMENT_OBJECT_TYPE_SYSTEM_ACCOUNT
        try:
            async with in_transaction() as conn:
                await self.relations.assert_controlling_group_target(
                    source_tenant_id,
                    target_tenant.id,
                    using_db=conn,
                    lock_rows=True,
                )
                relation = await GroupAssignmentRelation.filter(
                    object_type=object_type,
                    source_tenant_id=source_tenant_id,
                    source_record_id=source.id,
                    target_tenant_id=target_tenant.id,
                ).using_db(conn).select_for_update().first()

                target: User | None = None
                outcome = "assigned"
                if relation and relation.status == ASSIGNMENT_STATUS_ACTIVE:
                    target = await self._load_target_user(
                        target_tenant.id,
                        user_id=relation.target_record_id,
                        using_db=conn,
                        lock_row=True,
                    )
                    if target is None:
                        raise ConflictError("有效分配关系指向的目标系统账户不存在")
                    return self._result(
                        object_type=object_type,
                        action_status="already_assigned",
                        source=source,
                        target_tenant=target_tenant,
                        target=target,
                        relation=relation,
                        message="该系统账户已分配到目标子公司",
                    )

                if relation and relation.status != ASSIGNMENT_STATUS_ACTIVE:
                    target = await self._load_target_user(
                        target_tenant.id,
                        user_id=relation.target_record_id,
                        using_db=conn,
                        lock_row=True,
                    )
                    if target is not None:
                        if target.username != source.username:
                            raise ConflictError("历史目标系统账户编码已变化，不能自动重新分配")
                        outcome = "reassigned"

                if target is None:
                    target = await self._load_target_user(
                        target_tenant.id,
                        username=source.username,
                        using_db=conn,
                        lock_row=True,
                    )
                    if target is not None:
                        if same_code_strategy == "skip":
                            return self._result(
                                object_type=object_type,
                                action_status="skipped",
                                source=source,
                                target_tenant=target_tenant,
                                target=target,
                                message="目标子公司已存在相同用户名，按策略跳过",
                            )
                        conflicts = self._identity_conflicts(
                            source,
                            target,
                            SYSTEM_ACCOUNT_IDENTITY_FIELDS,
                        )
                        if conflicts:
                            raise ConflictError(
                                "目标子公司相同用户名可能属于不同人员，身份字段不一致："
                                + ",".join(conflicts)
                            )
                        blocking = await self._blocking_target_assignment(
                            object_type=object_type,
                            target_tenant_id=target_tenant.id,
                            target_record_id=target.id,
                            source_tenant_id=source_tenant_id,
                            source_record_id=source.id,
                            using_db=conn,
                        )
                        if blocking is not None:
                            raise ConflictError("目标系统账户已被其他来源记录有效管控，不能认领")
                        outcome = "claimed"
                    else:
                        target = await self._create_target_user(
                            source_tenant_id=source_tenant_id,
                            target_tenant_id=target_tenant.id,
                            source=source,
                            current_user_id=current_user_id,
                            using_db=conn,
                        )

                if outcome in ("claimed", "reassigned"):
                    changed = self._copy_fields(source, target, SYSTEM_ACCOUNT_LOCKED_FIELDS)
                    await self._save_target_user(
                        source_tenant_id=source_tenant_id,
                        target=target,
                        changed=changed,
                        current_user_id=current_user_id,
                        using_db=conn,
                    )

                relation = await self.relations.create_assignment(
                    source_tenant_id=source_tenant_id,
                    target_tenant_id=target_tenant.id,
                    object_type=object_type,
                    source_record_id=source.id,
                    source_record_uuid=source.uuid,
                    source_record_code=source.username,
                    target_record_id=target.id,
                    target_record_uuid=target.uuid,
                    locked_fields=SYSTEM_ACCOUNT_LOCKED_FIELDS,
                    current_user_id=current_user_id,
                )
                return self._result(
                    object_type=object_type,
                    action_status=outcome,
                    source=source,
                    target_tenant=target_tenant,
                    target=target,
                    relation=relation,
                    message="分配成功",
                )
        except Exception as exc:  # noqa: BLE001 - 单目标失败不能影响其他目标
            return self._result(
                object_type=object_type,
                action_status="failed",
                source=source,
                target_tenant=target_tenant,
                message=self._error_message(exc),
            )

    async def assign_system_accounts(
        self,
        *,
        source_tenant_id: int,
        source_record_uuids: list[str],
        target_tenant_ids: list[int],
        same_code_strategy: Literal["claim", "skip"],
        current_user_id: int,
    ) -> dict[str, Any]:
        targets = await self._load_target_rows(source_tenant_id, target_tenant_ids)
        results: list[dict[str, Any]] = []
        for source_uuid in source_record_uuids:
            try:
                source = await self._load_source_user(source_tenant_id, source_uuid)
            except Exception as exc:  # noqa: BLE001
                for target_tenant_id in target_tenant_ids:
                    results.append(
                        self._result(
                            object_type=ASSIGNMENT_OBJECT_TYPE_SYSTEM_ACCOUNT,
                            action_status="failed",
                            target_tenant=targets.get(target_tenant_id),
                            target_tenant_id=target_tenant_id,
                            message=self._error_message(exc),
                        )
                    )
                continue
            for target_tenant_id in target_tenant_ids:
                target_tenant = targets.get(target_tenant_id)
                if target_tenant is None:
                    results.append(
                        self._result(
                            object_type=ASSIGNMENT_OBJECT_TYPE_SYSTEM_ACCOUNT,
                            action_status="failed",
                            source=source,
                            target_tenant_id=target_tenant_id,
                            message="分配目标组织不存在",
                        )
                    )
                    continue
                results.append(
                    await self._assign_system_account_to_target(
                        source_tenant_id=source_tenant_id,
                        source=source,
                        target_tenant=target_tenant,
                        same_code_strategy=same_code_strategy,
                        current_user_id=current_user_id,
                    )
                )
        return self._batch_response(results)

    async def _assign_employee_to_target(
        self,
        *,
        source_tenant_id: int,
        source: KuaioaEmployeeProfile,
        target_tenant: Tenant,
        same_code_strategy: Literal["claim", "skip"],
        current_user_id: int,
    ) -> dict[str, Any]:
        object_type = ASSIGNMENT_OBJECT_TYPE_EMPLOYEE
        try:
            async with in_transaction() as conn:
                await self.relations.assert_controlling_group_target(
                    source_tenant_id,
                    target_tenant.id,
                    using_db=conn,
                    lock_rows=True,
                )
                relation = await GroupAssignmentRelation.filter(
                    object_type=object_type,
                    source_tenant_id=source_tenant_id,
                    source_record_id=source.id,
                    target_tenant_id=target_tenant.id,
                ).using_db(conn).select_for_update().first()

                target: KuaioaEmployeeProfile | None = None
                outcome = "assigned"
                if relation and relation.status == ASSIGNMENT_STATUS_ACTIVE:
                    target = await self._load_target_employee(
                        target_tenant.id,
                        employee_id=relation.target_record_id,
                        using_db=conn,
                        lock_row=True,
                    )
                    if target is None:
                        raise ConflictError("有效分配关系指向的目标员工不存在")
                    return self._result(
                        object_type=object_type,
                        action_status="already_assigned",
                        source=source,
                        target_tenant=target_tenant,
                        target=target,
                        relation=relation,
                        message="该员工已分配到目标子公司",
                    )

                if relation and relation.status != ASSIGNMENT_STATUS_ACTIVE:
                    target = await self._load_target_employee(
                        target_tenant.id,
                        employee_id=relation.target_record_id,
                        using_db=conn,
                        lock_row=True,
                    )
                    if target is not None:
                        if target.employee_code != source.employee_code:
                            raise ConflictError("历史目标员工编码已变化，不能自动重新分配")
                        outcome = "reassigned"

                if target is None:
                    target = await self._load_target_employee(
                        target_tenant.id,
                        employee_code=source.employee_code,
                        using_db=conn,
                        lock_row=True,
                    )
                    if target is not None:
                        if same_code_strategy == "skip":
                            return self._result(
                                object_type=object_type,
                                action_status="skipped",
                                source=source,
                                target_tenant=target_tenant,
                                target=target,
                                message="目标子公司已存在相同员工编号，按策略跳过",
                            )
                        conflicts = self._identity_conflicts(
                            source,
                            target,
                            EMPLOYEE_IDENTITY_FIELDS,
                        )
                        if conflicts:
                            raise ConflictError(
                                "目标子公司相同员工编号可能属于不同人员，身份字段不一致："
                                + ",".join(conflicts)
                            )
                        blocking = await self._blocking_target_assignment(
                            object_type=object_type,
                            target_tenant_id=target_tenant.id,
                            target_record_id=target.id,
                            source_tenant_id=source_tenant_id,
                            source_record_id=source.id,
                            using_db=conn,
                        )
                        if blocking is not None:
                            raise ConflictError("目标员工已被其他来源记录有效管控，不能认领")
                        outcome = "claimed"
                    else:
                        target = await self._create_target_employee(
                            source_tenant_id=source_tenant_id,
                            target_tenant_id=target_tenant.id,
                            source=source,
                            current_user_id=current_user_id,
                            using_db=conn,
                        )

                if outcome in ("claimed", "reassigned"):
                    changed = self._copy_fields(source, target, EMPLOYEE_LOCKED_FIELDS)
                    await self._save_target_employee(
                        source_tenant_id=source_tenant_id,
                        target=target,
                        changed=changed,
                        current_user_id=current_user_id,
                        using_db=conn,
                    )

                relation = await self.relations.create_assignment(
                    source_tenant_id=source_tenant_id,
                    target_tenant_id=target_tenant.id,
                    object_type=object_type,
                    source_record_id=source.id,
                    source_record_uuid=source.uuid,
                    source_record_code=source.employee_code,
                    target_record_id=target.id,
                    target_record_uuid=target.uuid,
                    locked_fields=EMPLOYEE_LOCKED_FIELDS,
                    current_user_id=current_user_id,
                )
                return self._result(
                    object_type=object_type,
                    action_status=outcome,
                    source=source,
                    target_tenant=target_tenant,
                    target=target,
                    relation=relation,
                    message="分配成功",
                )
        except Exception as exc:  # noqa: BLE001 - 单目标失败不能影响其他目标
            return self._result(
                object_type=object_type,
                action_status="failed",
                source=source,
                target_tenant=target_tenant,
                message=self._error_message(exc),
            )

    async def assign_employees(
        self,
        *,
        source_tenant_id: int,
        source_record_ids: list[int],
        target_tenant_ids: list[int],
        same_code_strategy: Literal["claim", "skip"],
        current_user_id: int,
    ) -> dict[str, Any]:
        targets = await self._load_target_rows(source_tenant_id, target_tenant_ids)
        results: list[dict[str, Any]] = []
        for source_record_id in source_record_ids:
            try:
                source = await self._load_source_employee(source_tenant_id, source_record_id)
            except Exception as exc:  # noqa: BLE001
                for target_tenant_id in target_tenant_ids:
                    results.append(
                        self._result(
                            object_type=ASSIGNMENT_OBJECT_TYPE_EMPLOYEE,
                            action_status="failed",
                            target_tenant=targets.get(target_tenant_id),
                            target_tenant_id=target_tenant_id,
                            message=self._error_message(exc),
                        )
                    )
                continue
            for target_tenant_id in target_tenant_ids:
                target_tenant = targets.get(target_tenant_id)
                if target_tenant is None:
                    results.append(
                        self._result(
                            object_type=ASSIGNMENT_OBJECT_TYPE_EMPLOYEE,
                            action_status="failed",
                            source=source,
                            target_tenant_id=target_tenant_id,
                            message="分配目标组织不存在",
                        )
                    )
                    continue
                results.append(
                    await self._assign_employee_to_target(
                        source_tenant_id=source_tenant_id,
                        source=source,
                        target_tenant=target_tenant,
                        same_code_strategy=same_code_strategy,
                        current_user_id=current_user_id,
                    )
                )
        return self._batch_response(results)

    async def _relations_for_source(
        self,
        *,
        object_type: str,
        source_tenant_id: int,
        source_record_id: int,
        target_tenant_ids: list[int] | None,
        active_only: bool = False,
    ) -> list[GroupAssignmentRelation]:
        query = GroupAssignmentRelation.filter(
            object_type=object_type,
            source_tenant_id=source_tenant_id,
            source_record_id=source_record_id,
        )
        if target_tenant_ids:
            query = query.filter(target_tenant_id__in=target_tenant_ids)
        if active_only:
            query = query.filter(status=ASSIGNMENT_STATUS_ACTIVE)
        return await query.order_by("id").all()

    @staticmethod
    async def _tenant_names(rows: Iterable[GroupAssignmentRelation]) -> dict[int, str]:
        ids = sorted({row.target_tenant_id for row in rows} | {row.source_tenant_id for row in rows})
        if not ids:
            return {}
        tenants = await Tenant.filter(id__in=ids).all()
        return {tenant.id: tenant.name for tenant in tenants}

    async def _sync_system_account_relation(
        self,
        *,
        source_tenant_id: int,
        source: User,
        relation: GroupAssignmentRelation,
        tenant_names: dict[int, str],
        current_user_id: int,
    ) -> dict[str, Any]:
        object_type = ASSIGNMENT_OBJECT_TYPE_SYSTEM_ACCOUNT
        target_tenant_id = relation.target_tenant_id
        try:
            async with in_transaction() as conn:
                locked_relation = await GroupAssignmentRelation.filter(id=relation.id).using_db(
                    conn
                ).select_for_update().first()
                if locked_relation is None or locked_relation.status != ASSIGNMENT_STATUS_ACTIVE:
                    raise ConflictError("分配关系不是有效状态，不能同步")
                target = await self._load_target_user(
                    target_tenant_id,
                    user_id=locked_relation.target_record_id,
                    using_db=conn,
                    lock_row=True,
                )
                if target is None:
                    raise NotFoundError("目标系统账户不存在或已删除")
                changed = self._copy_fields(source, target, SYSTEM_ACCOUNT_LOCKED_FIELDS)
                await self._save_target_user(
                    source_tenant_id=source_tenant_id,
                    target=target,
                    changed=changed,
                    current_user_id=current_user_id,
                    using_db=conn,
                )

                relation_changed: list[str] = []
                if locked_relation.source_record_code != source.username:
                    locked_relation.source_record_code = source.username
                    relation_changed.append("source_record_code")
                if list(locked_relation.locked_fields or []) != list(SYSTEM_ACCOUNT_LOCKED_FIELDS):
                    locked_relation.locked_fields = list(SYSTEM_ACCOUNT_LOCKED_FIELDS)
                    relation_changed.append("locked_fields")
                if relation_changed:
                    audit = await load_audit_fields_for_update(source_tenant_id, current_user_id)
                    for field, value in audit.items():
                        setattr(locked_relation, field, value)
                    await locked_relation.save(
                        using_db=conn,
                        update_fields=[*relation_changed, *audit.keys()],
                    )
                return self._result(
                    object_type=object_type,
                    action_status="synced",
                    source=source,
                    target=target,
                    relation=locked_relation,
                    target_tenant_id=target_tenant_id,
                    message="同步成功" if changed else "锁定字段已一致",
                )
        except Exception as exc:  # noqa: BLE001
            return self._result(
                object_type=object_type,
                action_status="failed",
                source=source,
                relation=relation,
                target_tenant_id=target_tenant_id,
                message=self._error_message(exc),
            )

    async def _sync_employee_relation(
        self,
        *,
        source_tenant_id: int,
        source: KuaioaEmployeeProfile,
        relation: GroupAssignmentRelation,
        tenant_names: dict[int, str],
        current_user_id: int,
    ) -> dict[str, Any]:
        object_type = ASSIGNMENT_OBJECT_TYPE_EMPLOYEE
        target_tenant_id = relation.target_tenant_id
        try:
            async with in_transaction() as conn:
                locked_relation = await GroupAssignmentRelation.filter(id=relation.id).using_db(
                    conn
                ).select_for_update().first()
                if locked_relation is None or locked_relation.status != ASSIGNMENT_STATUS_ACTIVE:
                    raise ConflictError("分配关系不是有效状态，不能同步")
                target = await self._load_target_employee(
                    target_tenant_id,
                    employee_id=locked_relation.target_record_id,
                    using_db=conn,
                    lock_row=True,
                )
                if target is None:
                    raise NotFoundError("目标员工不存在或已删除")
                changed = self._copy_fields(source, target, EMPLOYEE_LOCKED_FIELDS)
                await self._save_target_employee(
                    source_tenant_id=source_tenant_id,
                    target=target,
                    changed=changed,
                    current_user_id=current_user_id,
                    using_db=conn,
                )

                relation_changed: list[str] = []
                if locked_relation.source_record_code != source.employee_code:
                    locked_relation.source_record_code = source.employee_code
                    relation_changed.append("source_record_code")
                if list(locked_relation.locked_fields or []) != list(EMPLOYEE_LOCKED_FIELDS):
                    locked_relation.locked_fields = list(EMPLOYEE_LOCKED_FIELDS)
                    relation_changed.append("locked_fields")
                if relation_changed:
                    audit = await load_audit_fields_for_update(source_tenant_id, current_user_id)
                    for field, value in audit.items():
                        setattr(locked_relation, field, value)
                    await locked_relation.save(
                        using_db=conn,
                        update_fields=[*relation_changed, *audit.keys()],
                    )
                return self._result(
                    object_type=object_type,
                    action_status="synced",
                    source=source,
                    target=target,
                    relation=locked_relation,
                    target_tenant_id=target_tenant_id,
                    message="同步成功" if changed else "锁定字段已一致",
                )
        except Exception as exc:  # noqa: BLE001
            return self._result(
                object_type=object_type,
                action_status="failed",
                source=source,
                relation=relation,
                target_tenant_id=target_tenant_id,
                message=self._error_message(exc),
            )

    async def sync_system_accounts(
        self,
        *,
        source_tenant_id: int,
        source_record_uuids: list[str],
        target_tenant_ids: list[int] | None,
        current_user_id: int,
    ) -> dict[str, Any]:
        if target_tenant_ids:
            await self._ensure_targets(source_tenant_id, target_tenant_ids)
        else:
            await self.relations.assert_controlling_group(source_tenant_id)
        results: list[dict[str, Any]] = []
        for source_uuid in source_record_uuids:
            try:
                source = await self._load_source_user(source_tenant_id, source_uuid)
            except Exception as exc:  # noqa: BLE001
                results.append(
                    self._result(
                        object_type=ASSIGNMENT_OBJECT_TYPE_SYSTEM_ACCOUNT,
                        action_status="failed",
                        message=self._error_message(exc),
                    )
                )
                continue
            rows = await self._relations_for_source(
                object_type=ASSIGNMENT_OBJECT_TYPE_SYSTEM_ACCOUNT,
                source_tenant_id=source_tenant_id,
                source_record_id=source.id,
                target_tenant_ids=target_tenant_ids,
                active_only=True,
            )
            if not rows:
                results.append(
                    self._result(
                        object_type=ASSIGNMENT_OBJECT_TYPE_SYSTEM_ACCOUNT,
                        action_status="failed",
                        source=source,
                        message="没有可同步的有效分配关系",
                    )
                )
                continue
            names = await self._tenant_names(rows)
            for relation in rows:
                item = await self._sync_system_account_relation(
                    source_tenant_id=source_tenant_id,
                    source=source,
                    relation=relation,
                    tenant_names=names,
                    current_user_id=current_user_id,
                )
                item["target_tenant_name"] = names.get(relation.target_tenant_id)
                results.append(item)
        return self._batch_response(results)

    async def sync_employees(
        self,
        *,
        source_tenant_id: int,
        source_record_ids: list[int],
        target_tenant_ids: list[int] | None,
        current_user_id: int,
    ) -> dict[str, Any]:
        if target_tenant_ids:
            await self._ensure_targets(source_tenant_id, target_tenant_ids)
        else:
            await self.relations.assert_controlling_group(source_tenant_id)
        results: list[dict[str, Any]] = []
        for source_record_id in source_record_ids:
            try:
                source = await self._load_source_employee(source_tenant_id, source_record_id)
            except Exception as exc:  # noqa: BLE001
                results.append(
                    self._result(
                        object_type=ASSIGNMENT_OBJECT_TYPE_EMPLOYEE,
                        action_status="failed",
                        message=self._error_message(exc),
                    )
                )
                continue
            rows = await self._relations_for_source(
                object_type=ASSIGNMENT_OBJECT_TYPE_EMPLOYEE,
                source_tenant_id=source_tenant_id,
                source_record_id=source.id,
                target_tenant_ids=target_tenant_ids,
                active_only=True,
            )
            if not rows:
                results.append(
                    self._result(
                        object_type=ASSIGNMENT_OBJECT_TYPE_EMPLOYEE,
                        action_status="failed",
                        source=source,
                        message="没有可同步的有效分配关系",
                    )
                )
                continue
            names = await self._tenant_names(rows)
            for relation in rows:
                item = await self._sync_employee_relation(
                    source_tenant_id=source_tenant_id,
                    source=source,
                    relation=relation,
                    tenant_names=names,
                    current_user_id=current_user_id,
                )
                item["target_tenant_name"] = names.get(relation.target_tenant_id)
                results.append(item)
        return self._batch_response(results)

    async def _finish_assignments(
        self,
        *,
        object_type: str,
        source_tenant_id: int,
        source_records: list[Any],
        target_tenant_ids: list[int] | None,
        finish_status: GroupAssignmentStatus,
        current_user_id: int,
    ) -> dict[str, Any]:
        if target_tenant_ids:
            await self._ensure_targets(source_tenant_id, target_tenant_ids)
        else:
            await self.relations.assert_controlling_group(source_tenant_id)

        action = "released" if finish_status == GroupAssignmentStatus.RELEASED else "cancelled"
        already_action = f"already_{action}"
        results: list[dict[str, Any]] = []
        for source in source_records:
            if isinstance(source, Exception):
                results.append(
                    self._result(
                        object_type=object_type,
                        action_status="failed",
                        message=self._error_message(source),
                    )
                )
                continue
            rows = await self._relations_for_source(
                object_type=object_type,
                source_tenant_id=source_tenant_id,
                source_record_id=source.id,
                target_tenant_ids=target_tenant_ids,
                active_only=False,
            )
            if not rows:
                results.append(
                    self._result(
                        object_type=object_type,
                        action_status="failed",
                        source=source,
                        message="分配关系不存在",
                    )
                )
                continue
            names = await self._tenant_names(rows)
            for relation in rows:
                try:
                    if relation.status == finish_status:
                        finished = relation
                        item_action = already_action
                        message = "分配关系已处于目标状态"
                    elif relation.status != ASSIGNMENT_STATUS_ACTIVE:
                        raise ConflictError("分配关系已解除，不能重复执行另一类解除动作")
                    else:
                        if finish_status == GroupAssignmentStatus.RELEASED:
                            finished = await self.relations.release_assignment(
                                assignment_id=relation.id,
                                source_tenant_id=source_tenant_id,
                                target_tenant_id=relation.target_tenant_id,
                                current_user_id=current_user_id,
                            )
                        else:
                            finished = await self.relations.cancel_assignment(
                                assignment_id=relation.id,
                                source_tenant_id=source_tenant_id,
                                target_tenant_id=relation.target_tenant_id,
                                current_user_id=current_user_id,
                            )
                        item_action = action
                        message = "解除成功，目标本地记录保留"
                    item = self._result(
                        object_type=object_type,
                        action_status=item_action,
                        source=source,
                        relation=finished,
                        target_tenant_id=relation.target_tenant_id,
                        message=message,
                    )
                    item["target_tenant_name"] = names.get(relation.target_tenant_id)
                    results.append(item)
                except Exception as exc:  # noqa: BLE001
                    item = self._result(
                        object_type=object_type,
                        action_status="failed",
                        source=source,
                        relation=relation,
                        target_tenant_id=relation.target_tenant_id,
                        message=self._error_message(exc),
                    )
                    item["target_tenant_name"] = names.get(relation.target_tenant_id)
                    results.append(item)
        return self._batch_response(results)

    async def finish_system_accounts(
        self,
        *,
        source_tenant_id: int,
        source_record_uuids: list[str],
        target_tenant_ids: list[int] | None,
        finish_status: GroupAssignmentStatus,
        current_user_id: int,
    ) -> dict[str, Any]:
        records: list[Any] = []
        for source_uuid in source_record_uuids:
            try:
                records.append(await self._load_source_user(source_tenant_id, source_uuid))
            except Exception as exc:  # noqa: BLE001
                records.append(exc)
        return await self._finish_assignments(
            object_type=ASSIGNMENT_OBJECT_TYPE_SYSTEM_ACCOUNT,
            source_tenant_id=source_tenant_id,
            source_records=records,
            target_tenant_ids=target_tenant_ids,
            finish_status=finish_status,
            current_user_id=current_user_id,
        )

    async def finish_employees(
        self,
        *,
        source_tenant_id: int,
        source_record_ids: list[int],
        target_tenant_ids: list[int] | None,
        finish_status: GroupAssignmentStatus,
        current_user_id: int,
    ) -> dict[str, Any]:
        records: list[Any] = []
        for source_record_id in source_record_ids:
            try:
                records.append(await self._load_source_employee(source_tenant_id, source_record_id))
            except Exception as exc:  # noqa: BLE001
                records.append(exc)
        return await self._finish_assignments(
            object_type=ASSIGNMENT_OBJECT_TYPE_EMPLOYEE,
            source_tenant_id=source_tenant_id,
            source_records=records,
            target_tenant_ids=target_tenant_ids,
            finish_status=finish_status,
            current_user_id=current_user_id,
        )

    async def list_assignments_for_record(
        self,
        *,
        object_type: str,
        source_tenant_id: int,
        source_record_id: int,
    ) -> list[dict[str, Any]]:
        await self.relations.assert_controlling_group(source_tenant_id)
        rows = await GroupAssignmentRelation.filter(
            object_type=object_type,
            source_tenant_id=source_tenant_id,
            source_record_id=source_record_id,
        ).order_by("id").all()
        names = await self._tenant_names(rows)
        return [
            {
                "assignment_id": row.id,
                "object_type": row.object_type,
                "source_tenant_id": row.source_tenant_id,
                "source_tenant_name": names.get(row.source_tenant_id),
                "target_tenant_id": row.target_tenant_id,
                "target_tenant_name": names.get(row.target_tenant_id),
                "source_record_id": row.source_record_id,
                "source_record_uuid": row.source_record_uuid,
                "source_record_code": row.source_record_code,
                "target_record_id": row.target_record_id,
                "target_record_uuid": row.target_record_uuid,
                "status": row.status,
                "locked_fields": list(row.locked_fields or []),
                "created_at": row.created_at,
                "updated_at": row.updated_at,
            }
            for row in rows
        ]

    async def list_system_account_assignments(
        self,
        *,
        source_tenant_id: int,
        source_record_uuid: str,
    ) -> list[dict[str, Any]]:
        source = await self._load_source_user(source_tenant_id, source_record_uuid)
        return await self.list_assignments_for_record(
            object_type=ASSIGNMENT_OBJECT_TYPE_SYSTEM_ACCOUNT,
            source_tenant_id=source_tenant_id,
            source_record_id=source.id,
        )

    async def list_employee_assignments(
        self,
        *,
        source_tenant_id: int,
        source_record_id: int,
    ) -> list[dict[str, Any]]:
        source = await self._load_source_employee(source_tenant_id, source_record_id)
        return await self.list_assignments_for_record(
            object_type=ASSIGNMENT_OBJECT_TYPE_EMPLOYEE,
            source_tenant_id=source_tenant_id,
            source_record_id=source.id,
        )

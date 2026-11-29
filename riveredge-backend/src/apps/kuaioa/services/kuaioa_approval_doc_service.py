"""轻办公审批单据通用服务。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Optional, Type

from tortoise.models import Model

from apps.kuaioa.services.approval_helper import (
    assert_kuaioa_manual_approval_action,
    cancel_approval,
    enrich_rows_with_approval,
    enrich_with_approval,
    is_audit_required,
    start_approval,
)
from apps.common.audit_actor import apply_create_audit
from apps.kuaioa.services.kuaioa_list_core import (
    build_keyword_q,
    generate_daily_code,
    model_to_dict,
    touch_updated,
)
from core.utils.timezone_utils import coerce_business_datetime_to_utc, resolve_business_datetime
from infra.exceptions.exceptions import BusinessLogicError, NotFoundError
from infra.models.user import User


@dataclass(frozen=True)
class KuaioaApprovalDocConfig:
    model: Type[Model]
    code_field: str
    code_prefix: str
    entity_type: str
    audit_node_key: str
    title_prefix: str
    keyword_fields: tuple[str, ...]
    not_found_message: str = "单据不存在"


class KuaioaApprovalDocService:
    def __init__(self, config: KuaioaApprovalDocConfig) -> None:
        self.config = config

    async def list_rows(
        self,
        tenant_id: int,
        *,
        keyword: Optional[str] = None,
        status: Optional[str] = None,
        applicant_id: Optional[int] = None,
    ) -> list[dict[str, Any]]:
        q = self.config.model.filter(tenant_id=tenant_id, deleted_at__isnull=True)
        if status:
            q = q.filter(status=status)
        if applicant_id is not None:
            q = q.filter(applicant_id=applicant_id)
        if keyword:
            q = q.filter(build_keyword_q(keyword, *self.config.keyword_fields))
        rows = await q.order_by("-created_at", "-id")
        items = [model_to_dict(row) for row in rows]
        return await enrich_rows_with_approval(items, tenant_id, self.config.entity_type)

    async def get_row(self, tenant_id: int, row_id: int) -> dict[str, Any]:
        row = await self.config.model.get_or_none(
            id=row_id, tenant_id=tenant_id, deleted_at__isnull=True
        )
        if not row:
            raise NotFoundError(self.config.not_found_message)
        item = model_to_dict(row)
        return await enrich_with_approval(
            item,
            tenant_id,
            self.config.entity_type,
            node_key=self.config.audit_node_key,
        )

    async def create_row(
        self,
        tenant_id: int,
        payload: dict[str, Any],
        user: User,
        *,
        title_field: str = "title",
    ) -> dict[str, Any]:
        data = dict(payload)
        code = await generate_daily_code(
            self.config.model,
            tenant_id,
            self.config.code_prefix,
            code_field=self.config.code_field,
        )
        data[self.config.code_field] = code
        data["tenant_id"] = tenant_id
        applicant_id = data.get("applicant_id")
        if applicant_id:
            data["applicant_id"] = int(applicant_id)
            if not data.get("applicant_name"):
                picked = await User.get_or_none(id=int(applicant_id))
                data["applicant_name"] = (
                    getattr(picked, "name", None) or getattr(picked, "username", None) if picked else None
                )
        else:
            data["applicant_id"] = user.id
            data["applicant_name"] = getattr(user, "name", None) or getattr(user, "username", None)
        data["status"] = "draft"
        apply_create_audit(data, user)
        if title_field in data and isinstance(data[title_field], str):
            data[title_field] = data[title_field].strip()
        row = await self.config.model.create(**data)
        return model_to_dict(row)

    async def update_row(
        self,
        tenant_id: int,
        row_id: int,
        payload: dict[str, Any],
        user_id: int,
        *,
        editable_statuses: frozenset[str] = frozenset({"draft", "rejected"}),
    ) -> dict[str, Any]:
        row = await self.config.model.get_or_none(
            id=row_id, tenant_id=tenant_id, deleted_at__isnull=True
        )
        if not row:
            raise NotFoundError(self.config.not_found_message)
        if row.status not in editable_statuses:
            raise BusinessLogicError("当前状态不可编辑")
        for key, value in payload.items():
            if key in {"id", "tenant_id", "uuid", self.config.code_field, "status", "applicant_id"}:
                continue
            if hasattr(row, key):
                setattr(row, key, value)
        await touch_updated(row, user_id)
        await row.save()
        return model_to_dict(row)

    async def delete_row(
        self,
        tenant_id: int,
        row_id: int,
        user_id: int,
        *,
        deletable_statuses: frozenset[str] = frozenset({"draft", "cancelled"}),
    ) -> None:
        row = await self.config.model.get_or_none(
            id=row_id, tenant_id=tenant_id, deleted_at__isnull=True
        )
        if not row:
            raise NotFoundError(self.config.not_found_message)
        if row.status not in deletable_statuses:
            raise BusinessLogicError("仅草稿或已撤销状态可删除")
        row.deleted_at = resolve_business_datetime()
        await touch_updated(row, user_id)
        await row.save()

    async def submit_row(
        self,
        tenant_id: int,
        row_id: int,
        user_id: int,
        *,
        title_getter: Callable[[Model], str],
        content_getter: Callable[[Model], str],
    ) -> dict[str, Any]:
        row = await self.config.model.get_or_none(
            id=row_id, tenant_id=tenant_id, deleted_at__isnull=True
        )
        if not row:
            raise NotFoundError(self.config.not_found_message)
        if row.status not in {"draft", "rejected"}:
            raise BusinessLogicError("当前状态不可提交")
        row.status = "pending"
        row.submitted_at = resolve_business_datetime()
        await touch_updated(row, user_id)
        await row.save()
        approval_instance = None
        if await is_audit_required(tenant_id, self.config.audit_node_key):
            approval_instance = await start_approval(
                tenant_id,
                node_key=self.config.audit_node_key,
                entity_type=self.config.entity_type,
                entity_id=int(row.id),
                entity_uuid=str(row.uuid),
                title=f"{self.config.title_prefix}: {title_getter(row)}",
                content=content_getter(row),
                submitter_id=user_id,
            )
        else:
            row.status = "approved"
            await touch_updated(row, user_id)
            await row.save()
        from core.services.approval.audit_flow_guard import approval_instance_finished_on_submit

        if approval_instance and approval_instance_finished_on_submit(approval_instance):
            await apply_approval_decision(
                self.config.model,
                tenant_id,
                row_id,
                True,
                user_id,
                audit_node_key=self.config.audit_node_key,
                entity_type=self.config.entity_type,
                doc_label=self.config.title_prefix,
                is_auto_approve=True,
            )
            return await self.get_row(tenant_id, row_id)
        return await self.get_row(tenant_id, row_id)

    async def revoke_row(self, tenant_id: int, row_id: int, user_id: int) -> dict[str, Any]:
        row = await self.config.model.get_or_none(
            id=row_id, tenant_id=tenant_id, deleted_at__isnull=True
        )
        if not row:
            raise NotFoundError(self.config.not_found_message)
        if row.status != "pending":
            raise BusinessLogicError("仅待审批状态可撤销")
        await cancel_approval(
            tenant_id,
            entity_type=self.config.entity_type,
            entity_id=int(row.id),
            operator_id=user_id,
        )
        row.status = "cancelled"
        await touch_updated(row, user_id)
        await row.save()
        return model_to_dict(row)

    async def unapprove_row(self, tenant_id: int, row_id: int, user_id: int) -> dict[str, Any]:
        """已通过（含 auto_pass）反审：流程可重开则落回待审，否则取消后落草稿。"""
        row = await self.config.model.get_or_none(
            id=row_id, tenant_id=tenant_id, deleted_at__isnull=True
        )
        if not row:
            raise NotFoundError(self.config.not_found_message)
        if row.status != "approved":
            raise BusinessLogicError("仅已通过状态可反审")
        from core.services.approval.audit_transition import (
            resolve_revoke_to_draft_landing_phase,
        )
        from core.services.approval.uni_audit_service import UniAuditService

        audit_required = await is_audit_required(tenant_id, self.config.audit_node_key)

        async def flow_unapprove(reopened: bool = False) -> dict[str, Any]:
            landing = resolve_revoke_to_draft_landing_phase(
                manual_audit_enabled=audit_required,
                flow_reopened=reopened,
            )
            row.status = "pending" if landing == "pending" else "draft"
            await touch_updated(row, user_id)
            await row.save()
            return model_to_dict(row)

        result = await UniAuditService.revoke_with_flow_fallback(
            tenant_id=tenant_id,
            entity_type=self.config.entity_type,
            entity_id=int(row.id),
            operator_id=user_id,
            flow_revoke=flow_unapprove,
        )
        return result if isinstance(result, dict) else model_to_dict(row)


async def apply_approval_decision(
    model: Type[Model],
    tenant_id: int,
    row_id: int,
    approved: bool,
    user_id: int,
    *,
    audit_node_key: Optional[str] = None,
    entity_type: Optional[str] = None,
    doc_label: Optional[str] = None,
    is_auto_approve: bool = False,
) -> None:
    row = await model.get_or_none(id=row_id, tenant_id=tenant_id, deleted_at__isnull=True)
    if not row:
        return
    if audit_node_key and entity_type and doc_label:
        await assert_kuaioa_manual_approval_action(
            tenant_id,
            audit_node_key=audit_node_key,
            entity_type=entity_type,
            entity_id=row_id,
            doc_label=doc_label,
            verb="审核" if approved else "驳回",
            is_auto_approve=is_auto_approve,
        )
    row.status = "approved" if approved else "rejected"
    await touch_updated(row, user_id)
    await row.save()


def parse_business_datetime(value: Optional[str | datetime]) -> Any:
    """
    轻办公表单墙钟字符串 / datetime → ORM 写入用 UTC aware。

    真源：先解析为 datetime，再 ``coerce_business_datetime_to_utc``。
    禁止把 str 直接交给 coerce（会触发 ``'str' object has no attribute 'tzinfo'``）。
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        return coerce_business_datetime_to_utc(value)
    text = str(value).strip()
    if not text:
        return None
    normalized = text.replace("Z", "+00:00")
    parsed: Optional[datetime] = None
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                parsed = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
    if parsed is None:
        raise BusinessLogicError(f"无效的业务时间: {text}")
    return coerce_business_datetime_to_utc(parsed)

"""费用报销单服务。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Optional

from apps.kuaioa.models.expense import KuaioaExpenseRequest
from apps.kuaioa.schemas.expense import ExpenseRequestCreate, ExpenseRequestUpdate
from apps.kuaioa.services.kuaioa_approval_doc_service import (
    KuaioaApprovalDocConfig,
    KuaioaApprovalDocService,
    apply_approval_decision,
)
from infra.exceptions.exceptions import BusinessLogicError, NotFoundError
from infra.models.user import User

_CONFIG = KuaioaApprovalDocConfig(
    model=KuaioaExpenseRequest,
    code_field="request_code",
    code_prefix="ER",
    entity_type="kuaioa_expense",
    audit_node_key="kuaioa_expense",
    title_prefix="费用报销",
    keyword_fields=("request_code", "title", "company_name", "payee", "applicant_name"),
    not_found_message="费用报销单不存在",
)
_SVC = KuaioaApprovalDocService(_CONFIG)


def _normalize_lines(raw: Any) -> tuple[list[dict[str, Any]], Decimal]:
    """归一化报销明细并服务端重算总金额；明细以服务端为准。"""
    if raw is None:
        return [], Decimal("0")
    if not isinstance(raw, list):
        raise BusinessLogicError("报销明细格式不正确")
    lines: list[dict[str, Any]] = []
    total = Decimal("0")
    for item in raw:
        if not isinstance(item, dict):
            raise BusinessLogicError("报销明细格式不正确")
        content = str(item.get("content") or "").strip()
        if not content:
            raise BusinessLogicError("报销明细的报销内容不能为空")
        try:
            amount = Decimal(str(item.get("amount") or "0"))
        except Exception as exc:
            raise BusinessLogicError("报销明细金额格式不正确") from exc
        if amount < 0:
            raise BusinessLogicError("报销明细金额不能为负")
        department_name = str(item.get("department_name") or "").strip() or None
        lines.append(
            {
                "department_name": department_name,
                "content": content,
                "amount": format(amount.normalize(), "f"),
            }
        )
        total += amount
    return lines, total


def _normalize_attachment_uuids(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    return [str(item).strip() for item in raw if str(item or "").strip()]


def _payload_from_create(data: ExpenseRequestCreate) -> dict[str, Any]:
    lines, total = _normalize_lines([line.model_dump() for line in data.lines])
    return {
        "title": data.title,
        "company_name": data.company_name,
        "expense_type": data.expense_type,
        "payee": data.payee,
        "lines": lines,
        "total_amount": total,
        "attachment_uuids": _normalize_attachment_uuids(data.attachment_uuids),
        "department_name": data.department_name,
        "notes": data.notes,
    }


def _payload_from_update(data: ExpenseRequestUpdate) -> dict[str, Any]:
    payload = data.model_dump(exclude_unset=True)
    if "lines" in payload:
        lines, total = _normalize_lines(payload.get("lines"))
        payload["lines"] = lines
        payload["total_amount"] = total
    if "attachment_uuids" in payload:
        payload["attachment_uuids"] = _normalize_attachment_uuids(payload.get("attachment_uuids"))
    return payload


class ExpenseRequestService:
    async def list_requests(
        self, tenant_id: int, *, keyword: Optional[str] = None, status: Optional[str] = None
    ) -> list[dict[str, Any]]:
        return await _SVC.list_rows(tenant_id, keyword=keyword, status=status)

    async def get_request(self, tenant_id: int, request_id: int) -> dict[str, Any]:
        return await _SVC.get_row(tenant_id, request_id)

    async def create_request(
        self, tenant_id: int, data: ExpenseRequestCreate, user: User
    ) -> dict[str, Any]:
        return await _SVC.create_row(tenant_id, _payload_from_create(data), user)

    async def update_request(
        self, tenant_id: int, request_id: int, data: ExpenseRequestUpdate, user: User
    ) -> dict[str, Any]:
        return await _SVC.update_row(tenant_id, request_id, _payload_from_update(data), user.id)

    async def delete_request(self, tenant_id: int, request_id: int, user: User) -> None:
        await _SVC.delete_row(tenant_id, request_id, user.id)

    async def submit_request(self, tenant_id: int, request_id: int, user_id: int) -> dict[str, Any]:
        row = await KuaioaExpenseRequest.get_or_none(
            id=request_id, tenant_id=tenant_id, deleted_at__isnull=True
        )
        if not row:
            raise NotFoundError(_CONFIG.not_found_message)
        if not isinstance(row.lines, list) or not row.lines:
            raise BusinessLogicError("请至少添加一条报销明细")
        return await _SVC.submit_row(
            tenant_id,
            request_id,
            user_id,
            title_getter=lambda r: r.title,
            content_getter=lambda r: f"{r.company_name} {r.expense_type} {r.total_amount}",
        )

    async def revoke_request(self, tenant_id: int, request_id: int, user_id: int) -> dict[str, Any]:
        row = await KuaioaExpenseRequest.get_or_none(
            id=request_id, tenant_id=tenant_id, deleted_at__isnull=True
        )
        if not row:
            raise NotFoundError(_CONFIG.not_found_message)
        if row.status == "approved":
            return await _SVC.unapprove_row(tenant_id, request_id, user_id)
        return await _SVC.revoke_row(tenant_id, request_id, user_id)


async def apply_expense_request_decision(
    tenant_id: int, request_id: int, approved: bool, user_id: int
) -> None:
    await apply_approval_decision(
        KuaioaExpenseRequest,
        tenant_id,
        request_id,
        approved,
        user_id,
        audit_node_key=_CONFIG.audit_node_key,
        entity_type=_CONFIG.entity_type,
        doc_label=_CONFIG.title_prefix,
    )

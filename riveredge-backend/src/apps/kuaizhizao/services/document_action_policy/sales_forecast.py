"""销售预测业务态 capabilities（唯一真源，与 service 门禁一致）。"""

from __future__ import annotations

from typing import Any, Optional

from infra.exceptions.exceptions import BusinessLogicError

from apps.kuaizhizao.constants import (
    DocumentStatus,
    LEGACY_AUDITED_VALUES,
    LEGACY_PENDING_VALUES,
    ReviewStatus,
    is_draft_status,
    is_pending_review_status,
    is_submitted_status,
    normalize_status,
)
from apps.kuaizhizao.services.document_action_policy.types import (
    ActionCapability,
    CAPABILITY_REASON_MESSAGES,
    SalesForecastCapabilities,
)


def _cap(allowed: bool, reason: Optional[str] = None) -> ActionCapability:
    return ActionCapability(allowed=allowed, reason=reason if not allowed else None)


def _norm_status(value: Any) -> str:
    return str(value or "").strip()


def _normalize_review_status(review_status: Any) -> str:
    from apps.kuaizhizao.constants import REVIEW_STATUS_ALIASES

    raw = _norm_status(review_status)
    if not raw:
        return ""
    return REVIEW_STATUS_ALIASES.get(raw, raw.upper())


def _is_review_approved(review_status: Any) -> bool:
    return _normalize_review_status(review_status) == ReviewStatus.APPROVED.value


def _is_review_pending(review_status: Any) -> bool:
    rs = _normalize_review_status(review_status)
    return rs in LEGACY_PENDING_VALUES or rs == ReviewStatus.PENDING.value or rs == ""


def _is_rejected_status(status: Any) -> bool:
    raw = _norm_status(status)
    normalized = normalize_status(raw)
    return normalized == DocumentStatus.REJECTED.value or raw in ("已驳回", "REJECTED", "审核驳回")


def _is_cancelled_status(status: Any) -> bool:
    raw = _norm_status(status)
    normalized = normalize_status(raw)
    return normalized == DocumentStatus.CANCELLED.value or raw in ("已取消", "CANCELLED")


def _is_completed_status(status: Any) -> bool:
    raw = _norm_status(status)
    normalized = normalize_status(raw)
    return normalized == DocumentStatus.COMPLETED.value or raw in ("已完成", "COMPLETED")


def _is_audited_status(status: Any) -> bool:
    raw = _norm_status(status)
    normalized = normalize_status(raw)
    return normalized in (DocumentStatus.AUDITED.value, DocumentStatus.CONFIRMED.value) or raw in LEGACY_AUDITED_VALUES


def forecast_header_push_block_reason(forecast: Any, *, has_items: bool = True) -> Optional[str]:
    """表头不允许任何执行下推时返回原因码。"""
    status = getattr(forecast, "status", None)
    review_status = getattr(forecast, "review_status", None)
    if is_draft_status(status or "") or is_pending_review_status(status or ""):
        return "sales_forecast.push.not_approved"
    if _is_rejected_status(status):
        return "sales_forecast.push.rejected"
    if _is_cancelled_status(status):
        return "sales_forecast.push.cancelled"
    if _is_completed_status(status):
        return "sales_forecast.push.completed"
    if not _is_review_approved(review_status) or not _is_audited_status(status):
        return "sales_forecast.push.not_approved"
    if not has_items:
        return "sales_forecast.push.no_items"
    return None


def derive_sales_forecast_capabilities(
    forecast: Any,
    *,
    pushed_to_computation: bool = False,
    has_downstream: bool = False,
    has_items: bool = True,
    review_submitted: Optional[bool] = None,
    has_direct_downstream: bool = False,
    has_any_remaining: Optional[bool] = None,
    has_make_remaining: Optional[bool] = None,
    has_buy_remaining: Optional[bool] = None,
    procurement_mode: Optional[str] = None,
    require_purchase_requisition: bool = False,
) -> SalesForecastCapabilities:
    status = getattr(forecast, "status", None)
    review_status = getattr(forecast, "review_status", None)

    from apps.kuaizhizao.services.document_action_policy.review_submission_gate import (
        allows_delete_unsubmitted,
        allows_submit_unsubmitted,
        allows_approve_submitted_pending,
    )

    submitted = is_submitted_status(str(status or ""))
    update_allowed = (
        (is_draft_status(status or "") and not submitted)
        or _is_rejected_status(status)
    )
    update_cap = _cap(
        update_allowed,
        (
            "sales_forecast.update.submitted"
            if submitted or is_pending_review_status(status or "")
            else "sales_forecast.update.not_allowed"
        )
        if not update_allowed
        else None,
    )

    delete_allowed = (not submitted) and allows_delete_unsubmitted(
        status, review_status, review_submitted=review_submitted
    )
    delete_cap = _cap(
        delete_allowed,
        (
            "sales_forecast.delete.submitted"
            if submitted
            else "sales_forecast.delete.not_allowed"
        )
        if not delete_allowed
        else None,
    )

    submit_allowed = (not submitted) and allows_submit_unsubmitted(
        status, review_status, review_submitted=review_submitted
    )
    submit_cap = _cap(
        submit_allowed,
        "sales_forecast.submit.not_draft" if not submit_allowed else None,
    )

    withdraw_allowed = submitted or allows_approve_submitted_pending(
        status, review_status, review_submitted=review_submitted
    )
    withdraw_cap = _cap(
        withdraw_allowed,
        "sales_forecast.withdraw_submit.not_pending" if not withdraw_allowed else None,
    )

    approve_allowed = allows_approve_submitted_pending(
        status, review_status, review_submitted=review_submitted
    )
    approve_cap = _cap(
        approve_allowed,
        "sales_forecast.approve.not_pending" if not approve_allowed else None,
    )
    reject_cap = approve_cap

    revoke_allowed = False
    revoke_reason = "sales_forecast.revoke_approval.not_audited"
    if not _is_audited_status(status):
        revoke_reason = "sales_forecast.revoke_approval.not_audited"
    elif not _is_review_approved(review_status):
        revoke_reason = "sales_forecast.revoke_approval.not_approved"
    elif has_downstream:
        revoke_reason = "sales_forecast.revoke_approval.has_downstream"
    else:
        revoke_allowed = True
        revoke_reason = None
    revoke_cap = _cap(revoke_allowed, revoke_reason)

    print_cap = _cap(True)

    header_block = forecast_header_push_block_reason(forecast, has_items=has_items)
    header_ok = header_block is None

    def _direct_cap(
        *,
        allowed_when_remaining: Optional[bool],
        no_remaining_reason: str,
        extra_block: Optional[str] = None,
    ) -> ActionCapability:
        if not header_ok:
            return _cap(False, header_block)
        if pushed_to_computation:
            return _cap(False, "sales_forecast.push_work_order.computation_pushed")
        if extra_block:
            return _cap(False, extra_block)
        if allowed_when_remaining is False:
            return _cap(False, no_remaining_reason)
        if allowed_when_remaining is None:
            return _cap(False, no_remaining_reason)
        return _cap(True)

    computation_allowed = False
    computation_reason = header_block or "sales_forecast.push.not_approved"
    if header_ok:
        if pushed_to_computation:
            computation_reason = "sales_forecast.push.already_pushed"
        elif has_direct_downstream:
            computation_reason = "sales_forecast.push_computation.direct_downstream"
        elif has_any_remaining is False:
            computation_reason = "sales_forecast.push_sales_order.no_remaining"
        else:
            computation_allowed = True
            computation_reason = None

    purchase_extra = None
    if procurement_mode == "purchase_order":
        purchase_extra = "sales_forecast.push_purchase_requisition.mode_locked_order"
    order_extra = None
    if require_purchase_requisition:
        order_extra = "sales_forecast.push_purchase_order.require_requisition"
    elif procurement_mode == "purchase_requisition":
        order_extra = "sales_forecast.push_purchase_order.mode_locked_requisition"

    return SalesForecastCapabilities(
        update=update_cap,
        delete=delete_cap,
        submit=submit_cap,
        withdraw_submit=withdraw_cap,
        approve=approve_cap,
        reject=reject_cap,
        revoke_approval=revoke_cap,
        print=print_cap,
        push_computation=_cap(computation_allowed, computation_reason if not computation_allowed else None),
        push_work_order=_direct_cap(
            allowed_when_remaining=has_make_remaining,
            no_remaining_reason="sales_forecast.push_work_order.no_remaining",
        ),
        push_purchase_requisition=_direct_cap(
            allowed_when_remaining=has_buy_remaining,
            no_remaining_reason="sales_forecast.push_purchase_requisition.no_buy_items",
            extra_block=purchase_extra,
        ),
        push_purchase_order=_direct_cap(
            allowed_when_remaining=has_buy_remaining,
            no_remaining_reason="sales_forecast.push_purchase_order.no_buy_items",
            extra_block=order_extra,
        ),
        push_sales_order=_direct_cap(
            allowed_when_remaining=has_any_remaining,
            no_remaining_reason="sales_forecast.push_sales_order.no_remaining",
        ),
    )


def assert_sales_forecast_capability(
    forecast: Any,
    action: str,
    *,
    pushed_to_computation: bool = False,
    has_downstream: bool = False,
    has_items: bool = True,
    has_direct_downstream: bool = False,
    has_any_remaining: Optional[bool] = None,
    has_make_remaining: Optional[bool] = None,
    has_buy_remaining: Optional[bool] = None,
    procurement_mode: Optional[str] = None,
    require_purchase_requisition: bool = False,
) -> None:
    caps = derive_sales_forecast_capabilities(
        forecast,
        pushed_to_computation=pushed_to_computation,
        has_downstream=has_downstream,
        has_items=has_items,
        has_direct_downstream=has_direct_downstream,
        has_any_remaining=has_any_remaining,
        has_make_remaining=has_make_remaining,
        has_buy_remaining=has_buy_remaining,
        procurement_mode=procurement_mode,
        require_purchase_requisition=require_purchase_requisition,
    )
    cap_map = {
        "update": caps.update,
        "delete": caps.delete,
        "submit": caps.submit,
        "withdraw_submit": caps.withdraw_submit,
        "approve": caps.approve,
        "reject": caps.reject,
        "revoke_approval": caps.revoke_approval,
        "print": caps.print,
        "push_computation": caps.push_computation,
        "push_work_order": caps.push_work_order,
        "push_purchase_requisition": caps.push_purchase_requisition,
        "push_purchase_order": caps.push_purchase_order,
        "push_sales_order": caps.push_sales_order,
    }
    cap = cap_map.get(action)
    if cap is None:
        raise ValueError(f"Unknown sales forecast capability action: {action}")
    if not cap.allowed:
        msg = CAPABILITY_REASON_MESSAGES.get(cap.reason or "", cap.reason or "操作不允许")
        raise BusinessLogicError(msg)

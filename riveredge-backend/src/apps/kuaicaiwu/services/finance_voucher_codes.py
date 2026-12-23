"""
快财务收付款单据编码分配。

禁止再使用 Receipt/Payment.filter().count()+1 拼号：多租户全局唯一、软删、并发都会撞号。
真源：编码规则 RECEIPT_CODE / PAYMENT_CODE（及退款规则），经 CodeGenerationService 占号。
"""

from __future__ import annotations

from typing import Optional

from apps.common.base_service import AppBaseService
from core.services.business.code_generation_service import CodeGenerationService
from core.services.business.code_rule_service import CodeRuleService
from core.services.default.default_values_service import DefaultValuesService
from core.utils.timezone_utils import today_site_str
from infra.exceptions.exceptions import BusinessLogicError

_RECEIPT_PAGE = "kuaicaiwu-finance-receipt"
_PAYMENT_PAGE = "kuaicaiwu-finance-payment"
_RECEIPT_REFUND_PAGE = "kuaicaiwu-finance-receipt-refund"
_PAYMENT_REFUND_PAGE = "kuaicaiwu-finance-payment-refund"
_OTHER_INCOME_PAGE = "kuaicaiwu-finance-other-income"
_OTHER_EXPENSE_PAGE = "kuaicaiwu-finance-other-expense"
_OTHER_EXPENSE_APPLICATION_PAGE = "kuaicaiwu-finance-other-expense-application"
_FUND_TRANSFER_PAGE = "kuaicaiwu-finance-fund-transfer"

RECEIPT_RULE = "RECEIPT_CODE"
PAYMENT_RULE = "PAYMENT_CODE"
RECEIPT_REFUND_RULE = "RECEIPT_REFUND_CODE"
PAYMENT_REFUND_RULE = "PAYMENT_REFUND_CODE"
OTHER_INCOME_RULE = "OTHER_INCOME_CODE"
OTHER_EXPENSE_RULE = "OTHER_EXPENSE_CODE"
OTHER_EXPENSE_APPLICATION_RULE = "OTHER_EXPENSE_APPLICATION_CODE"
FUND_TRANSFER_RULE = "FUND_TRANSFER_CODE"


async def _ensure_rule(tenant_id: int, rule_code: str, page_code: str) -> None:
    rule, _ = await CodeRuleService.resolve_rule_by_code(
        tenant_id, rule_code, active_only=True
    )
    if rule:
        return
    await DefaultValuesService.restore_preset_for_page(tenant_id, page_code)


async def allocate_receipt_code(tenant_id: int) -> str:
    """普通收款单号（SK + YYYYMMDD + 序号）。"""
    await _ensure_rule(tenant_id, RECEIPT_RULE, _RECEIPT_PAGE)
    today = today_site_str()
    return await AppBaseService().generate_code(
        tenant_id, RECEIPT_RULE, prefix=f"SK{today}"
    )


async def allocate_receipt_refund_code(tenant_id: int) -> str:
    """收款退款单号（TK + YYYYMMDD + 序号）。"""
    await _ensure_rule(tenant_id, RECEIPT_REFUND_RULE, _RECEIPT_REFUND_PAGE)
    today = today_site_str()
    return await AppBaseService().generate_code(
        tenant_id, RECEIPT_REFUND_RULE, prefix=f"TK{today}"
    )


async def allocate_payment_code(
    tenant_id: int, expected_code: Optional[str] = None
) -> str:
    """普通付款单号（PK + YYYYMMDD + 序号）。

    expected_code 为新建页按 PAYMENT_CODE 预览的单号：服务端先核对当前可用号，
    再占号并核对占到的号；任一不一致即拒绝，不信任客户端号码、不静默换号。
    """
    await _ensure_rule(tenant_id, PAYMENT_RULE, _PAYMENT_PAGE)
    today = today_site_str()
    context = {"prefix": f"PK{today}"}
    expected = (expected_code or "").strip()
    if expected:
        available = await CodeGenerationService.test_generate_code(
            tenant_id=tenant_id, rule_code=PAYMENT_RULE, context=context
        )
        if available != expected:
            raise BusinessLogicError(
                f"预览的付款单号 {expected} 已不可用，请刷新单号后重新保存"
            )
    code = await CodeGenerationService.generate_code(
        tenant_id=tenant_id, rule_code=PAYMENT_RULE, context=context
    )
    if expected and code != expected:
        raise BusinessLogicError(
            f"预览的付款单号 {expected} 已被占用，请刷新单号后重新保存"
        )
    return code


async def allocate_payment_refund_code(tenant_id: int) -> str:
    """付款退款单号（TP + YYYYMMDD + 序号）。"""
    await _ensure_rule(tenant_id, PAYMENT_REFUND_RULE, _PAYMENT_REFUND_PAGE)
    today = today_site_str()
    return await AppBaseService().generate_code(
        tenant_id, PAYMENT_REFUND_RULE, prefix=f"TP{today}"
    )


async def allocate_other_income_code(tenant_id: int) -> str:
    """其他费用收入单号（QS + YYYYMMDD + 序号）。"""
    await _ensure_rule(tenant_id, OTHER_INCOME_RULE, _OTHER_INCOME_PAGE)
    today = today_site_str()
    return await AppBaseService().generate_code(
        tenant_id, OTHER_INCOME_RULE, prefix=f"QS{today}"
    )


async def allocate_other_expense_code(tenant_id: int) -> str:
    """其他费用支出单号（QZ + YYYYMMDD + 序号）。"""
    await _ensure_rule(tenant_id, OTHER_EXPENSE_RULE, _OTHER_EXPENSE_PAGE)
    today = today_site_str()
    return await AppBaseService().generate_code(
        tenant_id, OTHER_EXPENSE_RULE, prefix=f"QZ{today}"
    )


async def allocate_other_expense_application_code(tenant_id: int) -> str:
    """其他费用支出申请单号（QZSQ + YYYYMMDD + 序号）。"""
    await _ensure_rule(tenant_id, OTHER_EXPENSE_APPLICATION_RULE, _OTHER_EXPENSE_APPLICATION_PAGE)
    today = today_site_str()
    return await AppBaseService().generate_code(
        tenant_id, OTHER_EXPENSE_APPLICATION_RULE, prefix=f"QZSQ{today}"
    )


async def allocate_fund_transfer_code(tenant_id: int) -> str:
    """资金调拨单号（ZD + YYYYMMDD + 序号）。"""
    await _ensure_rule(tenant_id, FUND_TRANSFER_RULE, _FUND_TRANSFER_PAGE)
    today = today_site_str()
    return await AppBaseService().generate_code(
        tenant_id, FUND_TRANSFER_RULE, prefix=f"ZD{today}"
    )

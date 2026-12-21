"""
付款申请下推付款单
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Dict, List, Optional

from tortoise.transactions import in_transaction

from apps.common.audit_actor import apply_create_audit
from apps.kuaicaiwu.models.payment import Payment
from apps.kuaicaiwu.services.payment_pull_service import PaymentPullService
from apps.kuaicaiwu.constants.payment_method import (
    assert_payment_voucher_payee_fields,
    hides_supplier_payee_account,
    is_employee_advance_payment_method,
)
from apps.kuaizhizao.models.payment_application import PaymentApplication, PaymentApplicationLine
from apps.kuaizhizao.schemas.payment_application import PushPaymentApplicationToPaymentRequest
from apps.kuaizhizao.services.document_action_policy.payment_application import (
    assert_payment_application_capability,
)
from apps.kuaizhizao.services.payment_application_service import PaymentApplicationService
from core.utils.timezone_utils import resolve_business_datetime, to_site_date
from infra.exceptions.exceptions import NotFoundError, BusinessLogicError, ValidationError
from infra.models.user import User


class PaymentApplicationPushService:
    def __init__(self) -> None:
        self._app_svc = PaymentApplicationService()
        self._payment_pull = PaymentPullService()

    async def push_to_payment(
        self,
        tenant_id: int,
        application_id: int,
        data: PushPaymentApplicationToPaymentRequest,
        current_user: User,
    ) -> dict:
        app = await PaymentApplication.get_or_none(
            tenant_id=tenant_id, id=application_id, deleted_at__isnull=True
        )
        if not app:
            raise NotFoundError(f"付款申请单不存在: {application_id}")
        assert_payment_application_capability(app, "push_payment")

        line_query = PaymentApplicationLine.filter(
            tenant_id=tenant_id, application_id=application_id
        ).order_by("line_no")
        if data.line_ids:
            line_query = line_query.filter(id__in=data.line_ids)
        lines = await line_query.all()
        if not lines:
            raise ValidationError("无可用申请行")

        pay_lines: List[tuple[PaymentApplicationLine, Decimal]] = []
        prepay_lines: List[tuple[PaymentApplicationLine, Decimal]] = []
        for line in lines:
            open_amt = Decimal(str(line.request_amount or 0)) - Decimal(str(line.paid_amount or 0))
            if open_amt <= 0:
                continue
            if str(line.line_kind) == "prepayment" or not line.payable_id:
                prepay_lines.append((line, open_amt))
            else:
                pay_lines.append((line, open_amt))

        if prepay_lines and pay_lines:
            raise BusinessLogicError("预付行与货款行请分开下推付款单")
        if not prepay_lines and not pay_lines:
            raise BusinessLogicError("所选行已无待付款金额")

        settlement_type = "prepayment" if prepay_lines else "normal"
        total = sum(amt for _, amt in (prepay_lines or pay_lines))

        from apps.kuaicaiwu.services.finance_voucher_codes import allocate_payment_code
        from apps.kuaicaiwu.services.bank_account_service import BankAccountService

        payment_method = (
            data.payment_method
            or getattr(app, "payment_method", None)
            or "银行转账"
        )
        bank_account_id = data.bank_account_id or getattr(app, "bank_account_id", None)
        await BankAccountService().validate_voucher_account(
            tenant_id,
            payment_method=payment_method,
            bank_account_id=bank_account_id,
        )

        # 对方收款账户 / 垫付人随申请带入（与付款单新建同一套校验）；付款日没选时取申请的期望付款日
        hide_payee = hides_supplier_payee_account(payment_method)
        advance_payee_id = None
        advance_payee_name = None
        if is_employee_advance_payment_method(payment_method):
            advance_payee_id = app.advance_payee_id
            advance_payee_name = app.advance_payee_name
        assert_payment_voucher_payee_fields(
            payment_method=payment_method,
            advance_payee_id=advance_payee_id,
            advance_payee_name=advance_payee_name,
            settlement_type=settlement_type,
        )

        pay_date = (
            data.payment_date
            or app.expected_payment_date
            or to_site_date(resolve_business_datetime())
        )
        code = await allocate_payment_code(tenant_id)
        notes = (data.notes or "").strip() or f"由付款申请 {app.application_code} 下推"

        async with in_transaction():
            payload = {
                "tenant_id": tenant_id,
                "payment_code": code,
                "supplier_id": app.supplier_id,
                "supplier_name": app.supplier_name,
                "total_amount": total,
                "settled_amount": Decimal("0"),
                "unsettled_amount": total,
                "payment_date": pay_date,
                "payment_method": payment_method,
                "bank_account_id": bank_account_id,
                "counterparty_account_name": None if hide_payee else app.supplier_account_name,
                "counterparty_bank_name": None if hide_payee else app.supplier_bank_name,
                "counterparty_bank_account": None if hide_payee else app.supplier_bank_account,
                "advance_payee_id": advance_payee_id,
                "advance_payee_name": advance_payee_name,
                "settlement_type": settlement_type,
                "status": "Draft",
                "notes": notes,
                "require_payment_voucher": bool(getattr(app, "require_payment_voucher", False)),
            }
            apply_create_audit(payload, current_user)
            payment = await Payment.create(**payload)

            from apps.kuaizhizao.services.document_relation_new_service import DocumentRelationNewService
            from apps.kuaizhizao.schemas.document_relation import DocumentRelationCreate

            rel_svc = DocumentRelationNewService()
            await rel_svc.create_relation(
                tenant_id=tenant_id,
                relation_data=DocumentRelationCreate(
                    source_type="payment_application",
                    source_id=application_id,
                    source_code=app.application_code,
                    target_type="payment",
                    target_id=int(payment.id),
                    target_code=payment.payment_code,
                    relation_type="source",
                    relation_mode="push",
                    relation_desc="付款申请下推付款单",
                ),
                created_by=current_user.id,
            )

            # 关联按「来源单 → 本付款单」登记一次；同一应付 / 采购订单的多条申请行只影响各行付款分配
            line_payments: List[tuple[int, Decimal]] = []
            if settlement_type == "normal":
                linked_payable_ids: set[int] = set()
                for line, amt in pay_lines:
                    line_payments.append((int(line.id), amt))
                    payable_id = int(line.payable_id)
                    if payable_id in linked_payable_ids:
                        continue
                    linked_payable_ids.add(payable_id)
                    await self._payment_pull.create_pull_relation(
                        tenant_id=tenant_id,
                        source_type="payable",
                        source_id=payable_id,
                        source_code=str(line.payable_code or ""),
                        payment_id=int(payment.id),
                        payment_code=str(payment.payment_code),
                        created_by=current_user.id,
                    )
            else:
                linked_order_ids: set[int] = set()
                for line, amt in prepay_lines:
                    line_payments.append((int(line.id), amt))
                    if line.source_type != "purchase_order" or not line.source_id:
                        continue
                    order_id = int(line.source_id)
                    if order_id in linked_order_ids:
                        continue
                    linked_order_ids.add(order_id)
                    await rel_svc.create_relation(
                        tenant_id=tenant_id,
                        relation_data=DocumentRelationCreate(
                            source_type="purchase_order",
                            source_id=order_id,
                            source_code=str(line.source_code or ""),
                            target_type="payment",
                            target_id=int(payment.id),
                            target_code=payment.payment_code,
                            relation_type="source",
                            relation_mode="push",
                            relation_desc="预付付款申请关联订单",
                        ),
                        created_by=current_user.id,
                    )

        # 已付回写在付款单确认时执行（见 payment_application_payment_hooks）

        return {
            "application_id": application_id,
            "application_code": app.application_code,
            "payment_id": payment.id,
            "payment_code": payment.payment_code,
            "total_amount": float(total),
            "settlement_type": settlement_type,
        }

    @staticmethod
    def _allocate_payment_amount_to_lines(
        lines: List[PaymentApplicationLine],
        pay_total: Decimal,
        *,
        settlement_type: str,
    ) -> List[tuple[int, Decimal]]:
        """按付款金额 FIFO 分摊到申请行。"""
        remaining = Decimal(str(pay_total or 0))
        if remaining <= 0:
            return []
        is_prepay = str(settlement_type or "") == "prepayment"
        line_payments: List[tuple[int, Decimal]] = []
        for line in lines:
            if remaining <= 0:
                break
            if is_prepay:
                if str(line.line_kind) != "prepayment":
                    continue
            elif not line.payable_id:
                continue
            available = Decimal(str(line.request_amount or 0)) - Decimal(
                str(line.paid_amount or 0)
            )
            if available <= 0:
                continue
            take = min(available, remaining)
            line_payments.append((int(line.id), take))
            remaining -= take
        return line_payments

    async def _resolve_application_ids_for_payment(
        self, tenant_id: int, payment_id: int
    ) -> List[int]:
        """付款单关联的全部付款申请（合并付款可对应多张申请）。"""
        from apps.kuaizhizao.models.document_relation import DocumentRelation

        rels = await DocumentRelation.filter(
            tenant_id=tenant_id,
            source_type="payment_application",
            target_type="payment",
            target_id=payment_id,
        ).all()
        app_ids: List[int] = []
        for rel in rels:
            if rel.source_id and int(rel.source_id) not in app_ids:
                app_ids.append(int(rel.source_id))
        return app_ids

    async def _pull_amounts_by_application(
        self, tenant_id: int, payment_id: int
    ) -> Dict[int, Decimal]:
        """取加载明细里每张付款申请的本次付款金额（合并付款逐张回写依据）。"""
        from apps.kuaicaiwu.models.payment_pull_line import PaymentPullLine

        rows = await PaymentPullLine.filter(
            tenant_id=tenant_id,
            payment_id=payment_id,
            source_type="payment_application",
            deleted_at__isnull=True,
        ).all()
        amounts: Dict[int, Decimal] = {}
        for row in rows:
            app_id = int(row.source_id or 0)
            if app_id <= 0:
                continue
            amounts[app_id] = amounts.get(app_id, Decimal("0")) + Decimal(
                str(row.amount or 0)
            )
        return amounts

    async def apply_payment_confirmed(
        self,
        tenant_id: int,
        payment_id: int,
        operator_id: int,
    ) -> None:
        from apps.kuaizhizao.models.document_relation import DocumentRelation

        app_ids = await self._resolve_application_ids_for_payment(tenant_id, payment_id)
        if not app_ids:
            return
        payment = await Payment.get_or_none(tenant_id=tenant_id, id=payment_id)
        if not payment:
            return
        pull_amounts = await self._pull_amounts_by_application(tenant_id, payment_id)
        for app_id in app_ids:
            # 有加载明细时按该申请的明细金额回写；下推创建（无明细）用整单金额
            if pull_amounts:
                remaining = pull_amounts.get(app_id, Decimal("0"))
            else:
                remaining = Decimal(str(payment.total_amount or 0))
            if remaining <= 0:
                continue
            lines = await PaymentApplicationLine.filter(
                tenant_id=tenant_id, application_id=app_id
            ).all()
            line_payments: List[tuple[int, Decimal]] = []
            if str(payment.settlement_type) == "prepayment":
                for line in lines:
                    if remaining <= 0:
                        break
                    if str(line.line_kind) != "prepayment":
                        continue
                    open_amt = Decimal(str(line.request_amount or 0)) - Decimal(
                        str(line.paid_amount or 0)
                    )
                    if open_amt > 0:
                        amt = min(open_amt, remaining)
                        line_payments.append((int(line.id), amt))
                        remaining -= amt
            else:
                # 下推创建登记 payable→payment 关联；取单创建的付款单按核销记录识别应付行
                pushed_payable_ids = set(
                    await DocumentRelation.filter(
                        tenant_id=tenant_id,
                        source_type="payable",
                        target_type="payment",
                        target_id=payment_id,
                    ).values_list("source_id", flat=True)
                )
                if not pushed_payable_ids:
                    from apps.kuaicaiwu.models.settlement import SettlementRecord

                    pushed_payable_ids = set(
                        await SettlementRecord.filter(
                            tenant_id=tenant_id,
                            credit_doc_type="Payment",
                            credit_doc_id=payment_id,
                            debit_doc_type="Payable",
                            is_active=True,
                        ).values_list("debit_doc_id", flat=True)
                    )
                for line in lines:
                    if remaining <= 0:
                        break
                    if (
                        not line.payable_id
                        or int(line.payable_id) not in pushed_payable_ids
                    ):
                        continue
                    open_amt = Decimal(str(line.request_amount or 0)) - Decimal(
                        str(line.paid_amount or 0)
                    )
                    if open_amt > 0:
                        amt = min(open_amt, remaining)
                        line_payments.append((int(line.id), amt))
                        remaining -= amt
            if line_payments:
                await self._app_svc.record_line_paid(tenant_id, app_id, line_payments)

    async def apply_payment_unconfirmed(
        self,
        tenant_id: int,
        payment_id: int,
        operator_id: int,
    ) -> None:
        """付款单撤回确认/作废/删除前：按剩余已确认付款单重算申请已付。"""
        app_ids = await self._resolve_application_ids_for_payment(tenant_id, payment_id)
        for app_id in app_ids:
            # 当前单仍为 Confirmed，重算时必须排除，否则冲不掉
            await self._app_svc.repair_paid_from_confirmed_payments(
                tenant_id,
                app_id,
                exclude_payment_ids={int(payment_id)},
            )

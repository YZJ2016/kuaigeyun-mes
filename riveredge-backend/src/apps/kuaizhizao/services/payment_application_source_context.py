"""付款申请来源上下文：按申请行解析来源采购入库单 / 采购订单 / 应付单。

币种、汇率、采购员、付款账户、付款条件随来源带入时共用这一处解析，
建单时调用一次，各来源只批量查一轮。

解析口径（与迁移 1132 的存量回填一致）：
- 申请行 source_type 是采购订单：source_id 即订单 id；
- 申请行带应付单：应付来源是采购订单 → 订单；是「订单里程碑」→ 里程碑所属订单（应付的 source_id 是里程碑 id）；
  是采购入库 → 入库单及其所属订单；
- 申请行 source_type 是采购入库：source_id 即入库单。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Dict, List, Optional, Sequence, Tuple

from apps.kuaicaiwu.constants.finance_source_types import (
    PAYABLE_SOURCE_ORDER_MILESTONE,
    PAYABLE_SOURCE_PARTNER_STATEMENT,
    PAYABLE_SOURCE_PURCHASE_INVOICE,
    PAYABLE_SOURCE_PURCHASE_RECEIPT,
)
from apps.kuaicaiwu.models.partner_statement import PartnerStatement
from apps.kuaicaiwu.models.payable import Payable
from apps.kuaicaiwu.models.purchase_invoice import PurchaseInvoice
from apps.kuaizhizao.models.purchase_order import PurchaseOrder
from apps.kuaizhizao.models.purchase_order_milestone import PurchaseOrderMilestone
from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt
from infra.exceptions.exceptions import BusinessLogicError

MIXED_SOURCE_CURRENCY_MESSAGE = "所选来源单据的币种或汇率不一致，无法合并为一张付款申请，请分开转单"


def _normalized_source_type(value: Any) -> str:
    return str(value or "").strip().lower().replace("-", "_")


def is_purchase_order_source_type(value: Any) -> bool:
    """来源类型指采购订单本身（source_id 即订单 id）；「订单里程碑」的 source_id 是里程碑 id，不算。"""
    return _normalized_source_type(value) in ("purchase_order", "purchaseorder")


def is_purchase_receipt_source_type(value: Any) -> bool:
    if str(value or "").strip() == PAYABLE_SOURCE_PURCHASE_RECEIPT:
        return True
    return _normalized_source_type(value) in ("purchase_receipt", "purchasereceipt")


def _is_order_milestone_source_type(value: Any) -> bool:
    return str(value or "").strip() == PAYABLE_SOURCE_ORDER_MILESTONE


def _line_value(item: Any, key: str) -> Any:
    if isinstance(item, dict):
        return item.get(key)
    return getattr(item, key, None)


def _positive_int(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


@dataclass
class PaymentApplicationSourceContext:
    """一张付款申请的全部来源：入库单在前（离申请更近），订单在后；各自按 id 正序去重。"""

    receipts: List[PurchaseReceipt] = field(default_factory=list)
    orders: List[PurchaseOrder] = field(default_factory=list)
    statements: List[PartnerStatement] = field(default_factory=list)
    invoices: List[PurchaseInvoice] = field(default_factory=list)
    payables: Dict[int, Payable] = field(default_factory=dict)

    def currency_and_rate(self) -> Optional[Tuple[str, Decimal]]:
        """币种与汇率：来源入库单优先，其次来源订单；同一层内不一致直接报错，没有来源返回 None。"""
        for rows in (self.receipts, self.orders):
            pairs = set()
            for row in rows:
                currency = str(getattr(row, "currency", None) or "").strip().upper()
                if not currency:
                    continue
                pairs.add((currency, Decimal(str(getattr(row, "exchange_rate", None) or 0))))
            if len(pairs) > 1:
                raise BusinessLogicError(MIXED_SOURCE_CURRENCY_MESSAGE)
            if pairs:
                return next(iter(pairs))
        return None

    def first_buyer(self) -> Optional[Tuple[int, Optional[str]]]:
        """采购员（id + 姓名快照）：取第一个登记了采购员的来源。"""
        for rows in (self.receipts, self.orders):
            for row in rows:
                buyer_id = _positive_int(getattr(row, "buyer_id", None))
                if buyer_id is None:
                    continue
                return buyer_id, str(getattr(row, "buyer_name", None) or "").strip() or None
        return None

    def first_department(self) -> Optional[Dict[str, Any]]:
        """申请部门：取第一个登记了部门的来源。"""
        for rows in (self.receipts, self.orders, self.statements, self.invoices):
            for row in rows:
                department_id = _positive_int(getattr(row, "department_id", None))
                department_name = str(getattr(row, "department_name", None) or "").strip()
                if department_id is None or not department_name:
                    continue
                return {"department_id": department_id, "department_name": department_name}
        return None

    def prepayment_bank_account_id(self) -> Optional[int]:
        """来源订单登记的预付款账户：全部来源订单指向同一个账户才有值。"""
        account_ids = {
            account_id
            for account_id in (
                _positive_int(getattr(order, "prepayment_bank_account_id", None)) for order in self.orders
            )
            if account_id is not None
        }
        return next(iter(account_ids)) if len(account_ids) == 1 else None

    def first_payment_terms(self) -> Optional[str]:
        """来源应付单落库的付款条件（按应付单 id 正序取第一条非空）。"""
        for payable in sorted(self.payables.values(), key=lambda row: int(row.id)):
            text = str(getattr(payable, "payment_terms", None) or "").strip()
            if text:
                return text
        return None


async def load_payment_application_source_context(
    tenant_id: int, items: Sequence[Any]
) -> PaymentApplicationSourceContext:
    """按申请行批量解析来源；items 元素是 PaymentApplicationLineCreate 或等价 dict。"""
    context = PaymentApplicationSourceContext()
    order_ids: set[int] = set()
    receipt_ids: set[int] = set()
    statement_ids: set[int] = set()
    invoice_ids: set[int] = set()
    payable_ids: set[int] = set()
    for item in items:
        source_id = _positive_int(_line_value(item, "source_id"))
        source_type = _line_value(item, "source_type")
        if source_id is not None:
            if is_purchase_order_source_type(source_type):
                order_ids.add(source_id)
            elif is_purchase_receipt_source_type(source_type):
                receipt_ids.add(source_id)
        payable_id = _positive_int(_line_value(item, "payable_id"))
        if payable_id is not None:
            payable_ids.add(payable_id)

    if payable_ids:
        payables = await Payable.filter(
            tenant_id=tenant_id, id__in=sorted(payable_ids), deleted_at__isnull=True
        )
        context.payables = {int(row.id): row for row in payables}
        milestone_ids: set[int] = set()
        for payable in payables:
            source_id = _positive_int(getattr(payable, "source_id", None))
            if source_id is None:
                continue
            source_type = getattr(payable, "source_type", None)
            if is_purchase_order_source_type(source_type):
                order_ids.add(source_id)
            elif _is_order_milestone_source_type(source_type):
                milestone_ids.add(source_id)
            elif is_purchase_receipt_source_type(source_type):
                receipt_ids.add(source_id)
            elif str(source_type or "").strip() == PAYABLE_SOURCE_PARTNER_STATEMENT:
                statement_ids.add(source_id)
            elif str(source_type or "").strip() == PAYABLE_SOURCE_PURCHASE_INVOICE:
                invoice_ids.add(source_id)
        if milestone_ids:
            # 里程碑模型没有软删列，不按 deleted_at 过滤
            milestones = await PurchaseOrderMilestone.filter(
                tenant_id=tenant_id, id__in=sorted(milestone_ids)
            )
            order_ids.update(
                source_id
                for source_id in (
                    _positive_int(getattr(row, "purchase_order_id", None)) for row in milestones
                )
                if source_id is not None
            )

    if receipt_ids:
        receipts = await PurchaseReceipt.filter(
            tenant_id=tenant_id, id__in=sorted(receipt_ids), deleted_at__isnull=True
        )
        context.receipts = sorted(receipts, key=lambda row: int(row.id))
        order_ids.update(
            source_id
            for source_id in (
                _positive_int(getattr(row, "purchase_order_id", None)) for row in receipts
            )
            if source_id is not None
        )

    if order_ids:
        orders = await PurchaseOrder.filter(
            tenant_id=tenant_id, id__in=sorted(order_ids), deleted_at__isnull=True
        )
        context.orders = sorted(orders, key=lambda row: int(row.id))

    if statement_ids:
        statements = await PartnerStatement.filter(
            tenant_id=tenant_id, id__in=sorted(statement_ids), deleted_at__isnull=True
        )
        context.statements = sorted(statements, key=lambda row: int(row.id))

    if invoice_ids:
        invoices = await PurchaseInvoice.filter(
            tenant_id=tenant_id, id__in=sorted(invoice_ids), deleted_at__isnull=True
        )
        context.invoices = sorted(invoices, key=lambda row: int(row.id))
    return context

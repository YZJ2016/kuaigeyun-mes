"""付款申请行：从来源单据明细带出品名/规格/数量快照。"""

from __future__ import annotations

from decimal import Decimal
from typing import List, Optional

from apps.kuaicaiwu.models.payable import Payable
from apps.kuaicaiwu.services.purchase_settlement import (
    normalize_po_tax_rate_to_percent,
    purchase_order_item_settlement_gross,
    resolve_purchase_line_tax_rate_percent,
)
from apps.kuaizhizao.models.purchase_order import PurchaseOrder
from apps.kuaizhizao.models.sales_order import SalesOrder
from apps.kuaizhizao.services.payment_application_po_header import (
    resolve_tax_rate_percent_from_purchase_order,
)
from apps.kuaizhizao.schemas.payment_application import PaymentApplicationLineCreate
from apps.kuaizhizao.utils.document_amount_write import allocate_amount_by_weights


def allocate_by_weights(total: Decimal, weights: List[Decimal]) -> List[Decimal]:
    """按权重分摊金额；末行吃尾差，保证合计等于 total。"""
    return allocate_amount_by_weights(total, weights)


async def lines_from_purchase_receipt_items(
    *,
    tenant_id: int,
    receipt_id: int,
    receipt_code: str,
    payable: Payable,
    request_amount: Decimal,
    line_kind: str = "goods",
    source_type: str = "purchase_receipt",
) -> List[PaymentApplicationLineCreate]:
    from apps.kuaizhizao.models.purchase_receipt_item import PurchaseReceiptItem

    items = (
        await PurchaseReceiptItem.filter(
            tenant_id=tenant_id,
            receipt_id=receipt_id,
            deleted_at__isnull=True,
        )
        .order_by("id")
        .all()
    )

    if not items:
        return [
            PaymentApplicationLineCreate(
                source_type=source_type,
                source_id=receipt_id,
                source_code=receipt_code,
                payable_id=int(payable.id),
                payable_code=payable.payable_code,
                line_kind=line_kind,
                request_amount=request_amount,
            )
        ]
    amount_weights = [Decimal(str(it.total_amount or 0)) for it in items]
    if sum(amount_weights) <= 0:
        amount_weights = [Decimal(str(it.receipt_quantity or 0)) for it in items]
    amounts = allocate_by_weights(request_amount, amount_weights)
    lines: List[PaymentApplicationLineCreate] = []
    for it, amt in zip(items, amounts):
        if amt <= 0:
            continue
        # 入库行税率只认入库行自己的（建单时已承接订单行 / 通知行），不再回查采购订单行；
        # 旧行没税率按列默认 0 记快照，不阻断请款
        tax_pct = normalize_po_tax_rate_to_percent(getattr(it, "tax_rate", None))
        lines.append(
            PaymentApplicationLineCreate(
                source_type=source_type,
                source_id=receipt_id,
                source_code=receipt_code,
                payable_id=int(payable.id),
                payable_code=payable.payable_code,
                line_kind=line_kind,
                request_amount=amt,
                material_name=it.material_name,
                material_spec=it.material_spec,
                quantity=it.receipt_quantity,
                material_unit=it.material_unit,
                source_line_id=int(it.id),
                tax_rate=tax_pct,
            )
        )
    if not lines:
        return [
            PaymentApplicationLineCreate(
                source_type=source_type,
                source_id=receipt_id,
                source_code=receipt_code,
                payable_id=int(payable.id),
                payable_code=payable.payable_code,
                line_kind=line_kind,
                request_amount=request_amount,
            )
        ]
    return lines


async def lines_from_purchase_order_items(
    *,
    tenant_id: int,
    order: PurchaseOrder,
    request_amount: Decimal,
    line_kind: str = "prepayment",
) -> List[PaymentApplicationLineCreate]:
    from apps.kuaizhizao.models.purchase_order import PurchaseOrderItem

    order_tax = await resolve_tax_rate_percent_from_purchase_order(tenant_id, order)

    items = (
        await PurchaseOrderItem.filter(tenant_id=tenant_id, order_id=int(order.id))
        .order_by("id")
        .all()
    )
    if not items:
        return [
            PaymentApplicationLineCreate(
                source_type="purchase_order",
                source_id=int(order.id),
                source_code=order.order_code,
                line_kind=line_kind,
                request_amount=request_amount,
                tax_rate=order_tax,
            )
        ]
    # 行权重用该行自己的价税合计（spec 378）：整单取单时每行恰等于行价税合计，
    # 税率不同的行不再按未税金额分摊整单价税。
    from infra.services.business_config_service import BusinessConfigService

    amount_places = await BusinessConfigService().get_amount_decimal_places(tenant_id)
    amount_weights = [
        purchase_order_item_settlement_gross(order, it, amount_places=amount_places)
        for it in items
    ]
    if sum(amount_weights) <= 0:
        amount_weights = [Decimal(str(it.ordered_quantity or 0)) for it in items]
    amounts = allocate_by_weights(request_amount, amount_weights)
    lines: List[PaymentApplicationLineCreate] = []
    for it, amt in zip(items, amounts):
        if amt <= 0:
            continue
        tax_pct = resolve_purchase_line_tax_rate_percent(
            line_tax_rate=getattr(it, "tax_rate", None),
            header_tax_rate=getattr(order, "tax_rate", None),
        )
        lines.append(
            PaymentApplicationLineCreate(
                source_type="purchase_order",
                source_id=int(order.id),
                source_code=order.order_code,
                line_kind=line_kind,
                request_amount=amt,
                material_name=it.material_name,
                material_spec=it.material_spec,
                quantity=it.ordered_quantity,
                material_unit=it.unit,
                source_line_id=int(it.id),
                tax_rate=tax_pct,
            )
        )
    if not lines:
        return [
            PaymentApplicationLineCreate(
                source_type="purchase_order",
                source_id=int(order.id),
                source_code=order.order_code,
                line_kind=line_kind,
                request_amount=request_amount,
                tax_rate=order_tax,
            )
        ]
    return lines


async def lines_from_sales_order_items(
    *,
    tenant_id: int,
    order: SalesOrder,
    request_amount: Decimal,
    line_kind: str = "prepayment",
) -> List[PaymentApplicationLineCreate]:
    """按销售订单行权分摊预收金额（与采购订单预付款行规则对齐）。"""
    if line_kind == "prepayment":
        from apps.kuaizhizao.models.sales_order_item import SalesOrderItem

        items = (
            await SalesOrderItem.filter(tenant_id=tenant_id, sales_order_id=int(order.id))
            .order_by("id")
            .all()
        )
        if not items:
            return [
                PaymentApplicationLineCreate(
                    source_type="sales_order",
                    source_id=int(order.id),
                    source_code=order.order_code,
                    line_kind=line_kind,
                    request_amount=request_amount,
                )
            ]
        amount_weights = [Decimal(str(it.total_amount or 0)) for it in items]
        if sum(amount_weights) <= 0:
            amount_weights = [Decimal(str(it.order_quantity or 0)) for it in items]
        amounts = allocate_by_weights(request_amount, amount_weights)
        lines: List[PaymentApplicationLineCreate] = []
        for it, amt in zip(items, amounts):
            if amt <= 0:
                continue
            tax_pct = normalize_po_tax_rate_to_percent(getattr(it, "tax_rate", None))
            lines.append(
                PaymentApplicationLineCreate(
                    source_type="sales_order",
                    source_id=int(order.id),
                    source_code=order.order_code,
                    line_kind=line_kind,
                    request_amount=amt,
                    material_name=it.material_name,
                    material_spec=it.material_spec,
                    quantity=it.order_quantity,
                    material_unit=it.material_unit,
                    source_line_id=int(it.id),
                    tax_rate=tax_pct,
                )
            )
        if not lines:
            return [
                PaymentApplicationLineCreate(
                    source_type="sales_order",
                    source_id=int(order.id),
                    source_code=order.order_code,
                    line_kind=line_kind,
                    request_amount=request_amount,
                )
            ]
        return lines

    return [
        PaymentApplicationLineCreate(
            source_type="sales_order",
            source_id=int(order.id),
            source_code=order.order_code,
            line_kind=line_kind,
            request_amount=request_amount,
        )
    ]


async def lines_from_partner_statement_items(
    *,
    tenant_id: int,
    statement_id: int,
    statement_code: str,
    payable: Payable,
    request_amount: Decimal,
    line_kind: str = "goods",
    source_type: str = "document_reconciliation",
) -> List[PaymentApplicationLineCreate]:
    """往来对账立账的应付：按对账单物料行展开申请行（品名/规格/数量/税率快照）。"""
    from apps.kuaicaiwu.models.partner_statement_line import PartnerStatementLine

    def _fallback() -> List[PaymentApplicationLineCreate]:
        return [
            PaymentApplicationLineCreate(
                source_type=source_type,
                source_id=statement_id,
                source_code=statement_code,
                payable_id=int(payable.id),
                payable_code=payable.payable_code,
                line_kind=line_kind,
                request_amount=request_amount,
            )
        ]

    items = (
        await PartnerStatementLine.filter(
            tenant_id=tenant_id,
            statement_id=statement_id,
            line_kind="material",
            deleted_at__isnull=True,
        )
        .order_by("id")
        .all()
    )
    if not items:
        return _fallback()
    amount_weights = [Decimal(str(it.statement_amount or 0)) for it in items]
    if sum(amount_weights) <= 0:
        amount_weights = [Decimal(str(it.quantity or 0)) for it in items]
    amounts = allocate_by_weights(request_amount, amount_weights)
    lines: List[PaymentApplicationLineCreate] = []
    for it, amt in zip(items, amounts):
        if amt <= 0:
            continue
        # 对账单行税率已按百分比保存
        tax_pct = normalize_po_tax_rate_to_percent(getattr(it, "tax_rate", None))
        lines.append(
            PaymentApplicationLineCreate(
                source_type=source_type,
                source_id=statement_id,
                source_code=str(it.doc_code or statement_code),
                payable_id=int(payable.id),
                payable_code=payable.payable_code,
                line_kind=line_kind,
                request_amount=amt,
                material_name=it.material_name,
                material_spec=it.material_spec,
                quantity=it.quantity,
                material_unit=it.unit,
                source_line_id=int(it.id),
                tax_rate=tax_pct,
            )
        )
    if not lines:
        return _fallback()
    return lines


async def lines_from_purchase_invoice_items(
    *,
    tenant_id: int,
    invoice_id: int,
    invoice_code: str,
    payable: Payable,
    request_amount: Decimal,
    line_kind: str = "goods",
    source_type: str = "payable",
) -> List[PaymentApplicationLineCreate]:
    """采购收票立账的应付：按发票行展开申请行（品名/规格/数量/税率快照）。"""
    from apps.kuaicaiwu.models.purchase_invoice_item import PurchaseInvoiceItem

    def _fallback() -> List[PaymentApplicationLineCreate]:
        return [
            PaymentApplicationLineCreate(
                source_type=source_type,
                source_id=invoice_id,
                source_code=invoice_code,
                payable_id=int(payable.id),
                payable_code=payable.payable_code,
                line_kind=line_kind,
                request_amount=request_amount,
            )
        ]

    items = (
        await PurchaseInvoiceItem.filter(
            tenant_id=tenant_id,
            purchase_invoice_id=invoice_id,
            deleted_at__isnull=True,
        )
        .order_by("id")
        .all()
    )
    if not items:
        return _fallback()
    # 权重用行价税合计（金额+税额），与请款金额口径一致
    amount_weights = [
        Decimal(str(it.amount or 0)) + Decimal(str(it.tax_amount or 0)) for it in items
    ]
    if sum(amount_weights) <= 0:
        amount_weights = [Decimal(str(it.quantity or 0)) for it in items]
    amounts = allocate_by_weights(request_amount, amount_weights)
    lines: List[PaymentApplicationLineCreate] = []
    for it, amt in zip(items, amounts):
        if amt <= 0:
            continue
        # 发票行税率为小数（0.13），统一按百分比快照
        tax_pct = normalize_po_tax_rate_to_percent(getattr(it, "tax_rate", None))
        lines.append(
            PaymentApplicationLineCreate(
                source_type=source_type,
                source_id=invoice_id,
                source_code=invoice_code,
                payable_id=int(payable.id),
                payable_code=payable.payable_code,
                line_kind=line_kind,
                request_amount=amt,
                material_name=it.item_name,
                material_spec=it.spec_model,
                quantity=it.quantity,
                material_unit=it.unit,
                source_line_id=int(it.id),
                tax_rate=tax_pct,
            )
        )
    if not lines:
        return _fallback()
    return lines


async def lines_for_payable(
    *,
    tenant_id: int,
    payable: Payable,
    request_amount: Decimal,
    source_type: str,
    source_id: Optional[int] = None,
    source_code: Optional[str] = None,
    line_kind: str = "goods",
) -> List[PaymentApplicationLineCreate]:
    """按应付来源展开申请明细：采购入库 / 往来对账单 / 采购收票取来源物料行，否则单行。"""
    from apps.kuaicaiwu.constants.finance_source_types import (
        PAYABLE_SOURCE_PARTNER_STATEMENT,
        PAYABLE_SOURCE_PURCHASE_INVOICE,
        PAYABLE_SOURCE_PURCHASE_RECEIPT,
    )

    raw_src_type = str(payable.source_type or "").strip()
    src_type = raw_src_type.lower().replace("-", "_")
    src_id = int(payable.source_id or 0)
    if (
        raw_src_type == PAYABLE_SOURCE_PURCHASE_RECEIPT
        or src_type in ("purchase_receipt", "purchasereceipt")
    ) and src_id > 0:
        from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt

        receipt = await PurchaseReceipt.get_or_none(
            tenant_id=tenant_id, id=src_id, deleted_at__isnull=True
        )
        code = (
            (receipt.receipt_code if receipt else None)
            or source_code
            or payable.source_code
            or str(src_id)
        )
        # 展开入库明细时来源类型固定为采购入库，便于表单展示
        display_source = (
            source_type
            if source_type in ("purchase_receipt", "document_reconciliation")
            else "purchase_receipt"
        )
        return await lines_from_purchase_receipt_items(
            tenant_id=tenant_id,
            receipt_id=src_id,
            receipt_code=str(code),
            payable=payable,
            request_amount=request_amount,
            line_kind=line_kind,
            source_type=display_source,
        )
    if raw_src_type == PAYABLE_SOURCE_PARTNER_STATEMENT and src_id > 0:
        from apps.kuaicaiwu.models.partner_statement import PartnerStatement

        statement = await PartnerStatement.get_or_none(
            tenant_id=tenant_id, id=src_id, deleted_at__isnull=True
        )
        code = (
            (statement.statement_code if statement else None)
            or source_code
            or payable.source_code
            or str(src_id)
        )
        display_source = (
            source_type
            if source_type in ("document_reconciliation", "partner_statement")
            else "document_reconciliation"
        )
        return await lines_from_partner_statement_items(
            tenant_id=tenant_id,
            statement_id=src_id,
            statement_code=str(code),
            payable=payable,
            request_amount=request_amount,
            line_kind=line_kind,
            source_type=display_source,
        )
    if raw_src_type == PAYABLE_SOURCE_PURCHASE_INVOICE and src_id > 0:
        from apps.kuaicaiwu.models.purchase_invoice import PurchaseInvoice

        invoice = await PurchaseInvoice.get_or_none(
            tenant_id=tenant_id, id=src_id, deleted_at__isnull=True
        )
        code = (
            (invoice.invoice_code if invoice else None)
            or source_code
            or payable.source_code
            or str(src_id)
        )
        return await lines_from_purchase_invoice_items(
            tenant_id=tenant_id,
            invoice_id=src_id,
            invoice_code=str(code),
            payable=payable,
            request_amount=request_amount,
            line_kind=line_kind,
            source_type=source_type,
        )
    return [
        PaymentApplicationLineCreate(
            source_type=source_type,
            source_id=source_id if source_id is not None else int(payable.id),
            source_code=source_code or payable.payable_code,
            payable_id=int(payable.id),
            payable_code=payable.payable_code,
            line_kind=line_kind,
            request_amount=request_amount,
        )
    ]


async def fill_lines_source_materials(tenant_id: int, lines: List[Any]) -> None:
    """行上没有品名时，按来源单据已保存物料行就地回填品名/规格/数量/单位（不落库）。

    解析口径与收/付款加载明细快照一致：有应付单沿应付来源，采购订单行按订单行，
    其余按行 source_type 对应的来源单据。两处都没有则保持为空。
    """
    from typing import Any as _Any, Dict as _Dict, Tuple as _Tuple

    from apps.kuaicaiwu.constants.finance_source_types import (
        PAYABLE_SOURCE_PARTNER_STATEMENT,
        PAYABLE_SOURCE_PURCHASE_RECEIPT,
    )
    from apps.kuaicaiwu.services.pull_line_material_snapshot import (
        payable_doc_snapshot,
        payable_source_snapshot,
        purchase_order_line_snapshot,
    )

    def _get(row: _Any, key: str) -> _Any:
        if isinstance(row, dict):
            return row.get(key)
        return getattr(row, key, None)

    def _set(row: _Any, key: str, value: _Any) -> None:
        if value is None:
            return
        if isinstance(row, dict):
            if row.get(key) in (None, ""):
                row[key] = value
        else:
            current = getattr(row, key, None)
            if current is None or (isinstance(current, str) and not current.strip()):
                setattr(row, key, value)

    missing = [
        row
        for row in lines
        if not str(_get(row, "material_name") or "").strip()
    ]
    if not missing:
        return

    cache: _Dict[_Tuple[str, int, int], _Dict[str, _Any]] = {}

    async def _snapshot(row: _Any) -> _Dict[str, _Any]:
        payable_id = int(_get(row, "payable_id") or 0)
        src_type = str(_get(row, "source_type") or "").strip()
        src_id = int(_get(row, "source_id") or 0)
        src_line_id = int(_get(row, "source_line_id") or 0)
        if payable_id > 0:
            key = ("payable", payable_id, 0)
            if key not in cache:
                cache[key] = await payable_doc_snapshot(tenant_id, payable_id)
            return cache[key]
        if src_type in ("purchase_order", "purchaseOrder") and src_id > 0:
            key = ("purchase_order", src_id, src_line_id)
            if key not in cache:
                cache[key] = await purchase_order_line_snapshot(
                    tenant_id, src_id, src_line_id or None
                )
            return cache[key]
        if src_type == "purchase_receipt" and src_id > 0:
            key = ("purchase_receipt", src_id, 0)
            if key not in cache:
                cache[key] = await payable_source_snapshot(
                    tenant_id, PAYABLE_SOURCE_PURCHASE_RECEIPT, src_id
                )
            return cache[key]
        if src_type in ("document_reconciliation", "partner_statement") and src_id > 0:
            key = ("partner_statement", src_id, 0)
            if key not in cache:
                cache[key] = await payable_source_snapshot(
                    tenant_id, PAYABLE_SOURCE_PARTNER_STATEMENT, src_id
                )
            return cache[key]
        return {}

    for row in missing:
        snap = await _snapshot(row)
        if not snap:
            continue
        _set(row, "material_name", snap.get("material_name"))
        _set(row, "material_spec", snap.get("material_spec"))
        _set(row, "quantity", snap.get("quantity"))
        _set(row, "material_unit", snap.get("material_unit"))

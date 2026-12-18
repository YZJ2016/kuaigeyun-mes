"""收/付款加载明细的来源物料快照解析。

一张来源单仍是一行收/付款加载明细；快照取来源单据已保存的物料行
（多物料行时取首行，按行号/主键排序）。来源行没有物料时四格为空。
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from apps.kuaicaiwu.constants.finance_source_types import (
    PAYABLE_SOURCE_PARTNER_STATEMENT,
    PAYABLE_SOURCE_PURCHASE_INVOICE,
    PAYABLE_SOURCE_PURCHASE_RECEIPT,
    PAYABLE_SOURCE_PURCHASE_RETURN,
    RECEIVABLE_SOURCE_PARTNER_STATEMENT,
    RECEIVABLE_SOURCE_SALES_DELIVERY,
    RECEIVABLE_SOURCE_SALES_INVOICE,
    RECEIVABLE_SOURCE_SALES_RETURN,
)

_SNAPSHOT_KEYS = ("material_name", "material_spec", "quantity", "material_unit")


def _snap(
    *,
    material_name: Any = None,
    material_spec: Any = None,
    quantity: Any = None,
    material_unit: Any = None,
) -> Dict[str, Any]:
    return {
        "material_name": material_name,
        "material_spec": material_spec,
        "quantity": quantity,
        "material_unit": material_unit,
    }


async def _statement_line_snapshot(
    tenant_id: int, statement_id: int
) -> Dict[str, Any]:
    from apps.kuaicaiwu.models.partner_statement_line import PartnerStatementLine

    line = (
        await PartnerStatementLine.filter(
            tenant_id=tenant_id,
            statement_id=statement_id,
            line_kind="material",
        )
        .order_by("id")
        .first()
    )
    if not line or not line.material_name:
        return _snap()
    return _snap(
        material_name=line.material_name,
        material_spec=line.material_spec,
        quantity=line.quantity,
        material_unit=line.unit,
    )


async def _purchase_receipt_snapshot(
    tenant_id: int, receipt_id: int
) -> Dict[str, Any]:
    from apps.kuaizhizao.models.purchase_receipt_item import PurchaseReceiptItem

    item = (
        await PurchaseReceiptItem.filter(
            tenant_id=tenant_id, receipt_id=receipt_id, deleted_at__isnull=True
        )
        .order_by("id")
        .first()
    )
    if not item:
        return _snap()
    return _snap(
        material_name=item.material_name,
        material_spec=item.material_spec,
        quantity=item.receipt_quantity,
        material_unit=item.material_unit,
    )


async def _purchase_invoice_snapshot(
    tenant_id: int, invoice_id: int
) -> Dict[str, Any]:
    from apps.kuaicaiwu.models.purchase_invoice_item import PurchaseInvoiceItem

    item = (
        await PurchaseInvoiceItem.filter(
            tenant_id=tenant_id,
            purchase_invoice_id=invoice_id,
            deleted_at__isnull=True,
        )
        .order_by("id")
        .first()
    )
    if not item:
        return _snap()
    return _snap(
        material_name=item.item_name,
        material_spec=item.spec_model,
        quantity=item.quantity,
        material_unit=item.unit,
    )


async def _purchase_return_snapshot(
    tenant_id: int, return_id: int
) -> Dict[str, Any]:
    from apps.kuaizhizao.models.purchase_return_item import PurchaseReturnItem

    item = (
        await PurchaseReturnItem.filter(
            tenant_id=tenant_id, return_id=return_id, deleted_at__isnull=True
        )
        .order_by("id")
        .first()
    )
    if not item:
        return _snap()
    return _snap(
        material_name=item.material_name,
        material_spec=item.material_spec,
        quantity=item.return_quantity,
        material_unit=item.material_unit,
    )


async def _sales_delivery_snapshot(
    tenant_id: int, delivery_id: int
) -> Dict[str, Any]:
    from apps.kuaizhizao.models.sales_delivery_item import SalesDeliveryItem

    item = (
        await SalesDeliveryItem.filter(
            tenant_id=tenant_id, delivery_id=delivery_id, deleted_at__isnull=True
        )
        .order_by("id")
        .first()
    )
    if not item:
        return _snap()
    return _snap(
        material_name=item.material_name,
        material_spec=item.material_spec,
        quantity=item.delivery_quantity,
        material_unit=item.material_unit,
    )


async def _sales_return_snapshot(tenant_id: int, return_id: int) -> Dict[str, Any]:
    from apps.kuaizhizao.models.sales_return_item import SalesReturnItem

    item = (
        await SalesReturnItem.filter(
            tenant_id=tenant_id, return_id=return_id, deleted_at__isnull=True
        )
        .order_by("id")
        .first()
    )
    if not item:
        return _snap()
    return _snap(
        material_name=item.material_name,
        material_spec=item.material_spec,
        quantity=item.return_quantity,
        material_unit=item.material_unit,
    )


async def _sales_invoice_snapshot(
    tenant_id: int, invoice_id: int
) -> Dict[str, Any]:
    from apps.kuaicaiwu.models.invoice import InvoiceItem

    item = (
        await InvoiceItem.filter(
            tenant_id=tenant_id, invoice_id=invoice_id, deleted_at__isnull=True
        )
        .order_by("id")
        .first()
    )
    if not item:
        return _snap()
    return _snap(
        material_name=item.item_name,
        material_spec=item.spec_model,
        quantity=item.quantity,
        material_unit=item.unit,
    )


async def payable_source_snapshot(
    tenant_id: int, source_type: str, source_id: int
) -> Dict[str, Any]:
    """按应付来源单据类型取首条已保存物料行快照；无物料行返回空。"""
    st = str(source_type or "").strip()
    if st == PAYABLE_SOURCE_PARTNER_STATEMENT:
        return await _statement_line_snapshot(tenant_id, source_id)
    if st == PAYABLE_SOURCE_PURCHASE_RECEIPT:
        return await _purchase_receipt_snapshot(tenant_id, source_id)
    if st == PAYABLE_SOURCE_PURCHASE_INVOICE:
        return await _purchase_invoice_snapshot(tenant_id, source_id)
    if st == PAYABLE_SOURCE_PURCHASE_RETURN:
        return await _purchase_return_snapshot(tenant_id, source_id)
    return _snap()


async def receivable_source_snapshot(
    tenant_id: int, source_type: str, source_id: int
) -> Dict[str, Any]:
    """按应收来源单据类型取首条已保存物料行快照；无物料行返回空。"""
    st = str(source_type or "").strip()
    if st == RECEIVABLE_SOURCE_PARTNER_STATEMENT:
        return await _statement_line_snapshot(tenant_id, source_id)
    if st == RECEIVABLE_SOURCE_SALES_DELIVERY:
        return await _sales_delivery_snapshot(tenant_id, source_id)
    if st == RECEIVABLE_SOURCE_SALES_INVOICE:
        return await _sales_invoice_snapshot(tenant_id, source_id)
    if st == RECEIVABLE_SOURCE_SALES_RETURN:
        return await _sales_return_snapshot(tenant_id, source_id)
    return _snap()


async def payable_doc_snapshot(
    tenant_id: int, payable_id: int
) -> Dict[str, Any]:
    """应付单自身的物料快照（沿其来源单据已保存行解析）。"""
    from apps.kuaicaiwu.models.payable import Payable

    payable = await Payable.get_or_none(
        tenant_id=tenant_id, id=payable_id, deleted_at__isnull=True
    )
    if not payable:
        return _snap()
    return await payable_source_snapshot(
        tenant_id, str(payable.source_type or ""), int(payable.source_id or 0)
    )


async def receivable_doc_snapshot(
    tenant_id: int, receivable_id: int
) -> Dict[str, Any]:
    """应收单自身的物料快照（沿其来源单据已保存行解析）。"""
    from apps.kuaicaiwu.models.receivable import Receivable

    receivable = await Receivable.get_or_none(
        tenant_id=tenant_id, id=receivable_id, deleted_at__isnull=True
    )
    if not receivable:
        return _snap()
    return await receivable_source_snapshot(
        tenant_id, str(receivable.source_type or ""), int(receivable.source_id or 0)
    )


async def payment_application_snapshot(
    tenant_id: int, application_id: int
) -> Dict[str, Any]:
    """付款申请行已保存的物料快照（取首条带物料的行）。"""
    from apps.kuaizhizao.models.payment_application import PaymentApplicationLine

    line = (
        await PaymentApplicationLine.filter(
            tenant_id=tenant_id, application_id=application_id
        )
        .order_by("line_no", "id")
        .first()
    )
    if not line or not line.material_name:
        return _snap()
    return _snap(
        material_name=line.material_name,
        material_spec=line.material_spec,
        quantity=line.quantity,
        material_unit=line.material_unit,
    )


async def purchase_order_line_snapshot(
    tenant_id: int, order_id: int, source_line_id: Optional[int]
) -> Dict[str, Any]:
    """采购订单拉单行物料快照；source_line_id 命中对应订单行，否则取首行。"""
    from apps.kuaizhizao.models.purchase_order import PurchaseOrderItem

    query = PurchaseOrderItem.filter(tenant_id=tenant_id, order_id=order_id)
    if source_line_id:
        item = await query.filter(id=int(source_line_id)).first()
        if not item:
            item = await PurchaseOrderItem.filter(
                tenant_id=tenant_id, order_id=order_id
            ).order_by("line_no", "id").first()
    else:
        item = await query.order_by("line_no", "id").first()
    if not item:
        return _snap()
    return _snap(
        material_name=item.material_name,
        material_spec=item.material_spec,
        quantity=item.ordered_quantity,
        material_unit=item.unit,
    )


async def sales_order_line_snapshot(
    tenant_id: int, order_id: int, source_line_id: Optional[int]
) -> Dict[str, Any]:
    """销售订单拉单行物料快照；source_line_id 命中对应订单行，否则取首行。"""
    from apps.kuaizhizao.models.sales_order_item import SalesOrderItem

    query = SalesOrderItem.filter(
        tenant_id=tenant_id, sales_order_id=order_id, deleted_at__isnull=True
    )
    if source_line_id:
        item = await query.filter(id=int(source_line_id)).first()
        if not item:
            item = await SalesOrderItem.filter(
                tenant_id=tenant_id, sales_order_id=order_id, deleted_at__isnull=True
            ).order_by("line_no", "id").first()
    else:
        item = await query.order_by("line_no", "id").first()
    if not item:
        return _snap()
    return _snap(
        material_name=item.material_name,
        material_spec=item.material_spec,
        quantity=item.order_quantity,
        material_unit=item.material_unit,
    )


async def payment_pull_line_snapshot(
    tenant_id: int,
    source_type: str,
    source_id: int,
    source_line_id: Optional[int] = None,
) -> Dict[str, Any]:
    """付款单加载明细行物料快照（payable|payment_application|purchase_order）。"""
    st = str(source_type or "").strip()
    if st == "payable":
        return await payable_doc_snapshot(tenant_id, source_id)
    if st == "payment_application":
        return await payment_application_snapshot(tenant_id, source_id)
    if st == "purchase_order":
        return await purchase_order_line_snapshot(tenant_id, source_id, source_line_id)
    return _snap()


async def receipt_pull_line_snapshot(
    tenant_id: int,
    source_type: str,
    source_id: int,
    source_line_id: Optional[int] = None,
) -> Dict[str, Any]:
    """收款单加载明细行物料快照（receivable|sales_order）。"""
    st = str(source_type or "").strip()
    if st == "receivable":
        return await receivable_doc_snapshot(tenant_id, source_id)
    if st == "sales_order":
        return await sales_order_line_snapshot(tenant_id, source_id, source_line_id)
    return _snap()

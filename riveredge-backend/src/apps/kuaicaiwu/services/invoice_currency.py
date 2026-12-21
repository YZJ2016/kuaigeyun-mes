"""发票币种：请求值优先，否则唯一源单币种，否则 CNY。不读组织本位币。"""

from __future__ import annotations

from typing import Any, Iterable, Optional, Sequence

from apps.kuaicaiwu.constants.finance_source_types import (
    PAYABLE_SOURCE_OUTSOURCE_ORDER_RECEIPT,
    PAYABLE_SOURCE_OUTSOURCE_RECEIPT,
    PAYABLE_SOURCE_PURCHASE_RECEIPT,
    RECEIVABLE_SOURCE_SALES_DELIVERY,
)

DEFAULT_INVOICE_CURRENCY = "CNY"


def normalize_invoice_currency(value: Any) -> Optional[str]:
    text = str(value or "").strip().upper()
    return text or None


def unique_invoice_currency(values: Iterable[Any]) -> Optional[str]:
    codes = {normalize_invoice_currency(v) for v in values}
    codes.discard(None)
    if len(codes) == 1:
        return next(iter(codes))
    return None


def resolve_invoice_currency(
    request_currency: Any,
    source_currencies: Iterable[Any],
) -> str:
    requested = normalize_invoice_currency(request_currency)
    if requested:
        return requested
    return unique_invoice_currency(source_currencies) or DEFAULT_INVOICE_CURRENCY


def _positive_ids(*groups: Optional[Sequence[Any] | Any]) -> list[int]:
    ids: list[int] = []
    seen: set[int] = set()
    for group in groups:
        if group is None:
            continue
        values = group if isinstance(group, (list, tuple, set)) else [group]
        for raw in values:
            try:
                value = int(raw)
            except (TypeError, ValueError):
                continue
            if value > 0 and value not in seen:
                seen.add(value)
                ids.append(value)
    return ids


def _item_source_pairs(detail_items: Optional[Sequence[Any]]) -> list[tuple[str, int]]:
    pairs: list[tuple[str, int]] = []
    for item in detail_items or []:
        if isinstance(item, dict):
            source_type = str(item.get("source_doc_type") or "").strip()
            source_id = item.get("source_doc_id")
        else:
            source_type = str(getattr(item, "source_doc_type", None) or "").strip()
            source_id = getattr(item, "source_doc_id", None)
        ids = _positive_ids(source_id)
        if source_type and ids:
            pairs.append((source_type, ids[0]))
    return pairs


async def _purchase_order_currencies(tenant_id: int, ids: Sequence[int]) -> list[str]:
    if not ids:
        return []
    from apps.kuaizhizao.models.purchase_order import PurchaseOrder

    rows = await PurchaseOrder.filter(
        tenant_id=tenant_id, id__in=list(ids), deleted_at__isnull=True
    ).all()
    return [getattr(row, "currency", None) for row in rows]


async def _purchase_receipt_currencies(tenant_id: int, ids: Sequence[int]) -> list[str]:
    if not ids:
        return []
    from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt

    rows = await PurchaseReceipt.filter(
        tenant_id=tenant_id, id__in=list(ids), deleted_at__isnull=True
    ).all()
    return [getattr(row, "currency", None) for row in rows]


async def _outsource_order_receipt_currencies(tenant_id: int, ids: Sequence[int]) -> list[str]:
    if not ids:
        return []
    from apps.kuaizhizao.models.outsource_order import OutsourceOrder
    from apps.kuaizhizao.models.outsource_order_receipt import OutsourceOrderReceipt

    receipts = await OutsourceOrderReceipt.filter(
        tenant_id=tenant_id, id__in=list(ids), deleted_at__isnull=True
    ).all()
    order_ids = _positive_ids([getattr(row, "outsource_order_id", None) for row in receipts])
    if not order_ids:
        return []
    orders = await OutsourceOrder.filter(
        tenant_id=tenant_id, id__in=order_ids, deleted_at__isnull=True
    ).all()
    return [getattr(row, "currency", None) for row in orders]


async def _outsource_material_receipt_currencies(tenant_id: int, ids: Sequence[int]) -> list[str]:
    if not ids:
        return []
    from apps.kuaizhizao.models.outsource_work_order import (
        OutsourceMaterialReceipt,
        OutsourceWorkOrder,
    )

    receipts = await OutsourceMaterialReceipt.filter(
        tenant_id=tenant_id, id__in=list(ids), deleted_at__isnull=True
    ).all()
    work_order_ids = _positive_ids(
        [getattr(row, "outsource_work_order_id", None) for row in receipts]
    )
    if not work_order_ids:
        return []
    orders = await OutsourceWorkOrder.filter(
        tenant_id=tenant_id, id__in=work_order_ids, deleted_at__isnull=True
    ).all()
    return [getattr(row, "currency", None) for row in orders]


async def _payable_source_currencies(tenant_id: int, payable_ids: Sequence[int]) -> list[str]:
    if not payable_ids:
        return []
    from apps.kuaicaiwu.models.payable import Payable

    rows = await Payable.filter(
        tenant_id=tenant_id, id__in=list(payable_ids), deleted_at__isnull=True
    ).all()
    currencies: list[str] = []
    receipt_ids: list[int] = []
    outsource_receipt_ids: list[int] = []
    outsource_order_receipt_ids: list[int] = []
    for row in rows:
        source_type = str(getattr(row, "source_type", None) or "").strip()
        source_id = getattr(row, "source_id", None)
        ids = _positive_ids(source_id)
        if not ids:
            continue
        if source_type in (PAYABLE_SOURCE_PURCHASE_RECEIPT, "purchase_receipt", "PurchaseReceipt"):
            receipt_ids.extend(ids)
        elif source_type == PAYABLE_SOURCE_OUTSOURCE_RECEIPT:
            outsource_receipt_ids.extend(ids)
        elif source_type == PAYABLE_SOURCE_OUTSOURCE_ORDER_RECEIPT:
            outsource_order_receipt_ids.extend(ids)
    currencies.extend(await _purchase_receipt_currencies(tenant_id, receipt_ids))
    currencies.extend(await _outsource_material_receipt_currencies(tenant_id, outsource_receipt_ids))
    currencies.extend(
        await _outsource_order_receipt_currencies(tenant_id, outsource_order_receipt_ids)
    )
    return currencies


async def collect_purchase_invoice_source_currencies(
    tenant_id: int,
    *,
    source_type: Optional[str] = None,
    source_id: Optional[int] = None,
    source_ids: Optional[Sequence[int]] = None,
    purchase_order_id: Optional[int] = None,
    payable_id: Optional[int] = None,
    detail_items: Optional[Sequence[Any]] = None,
) -> list[str]:
    currencies: list[str] = []
    st = str(source_type or "").strip()
    ids = _positive_ids(source_ids, source_id)
    if st == "purchase_order":
        currencies.extend(await _purchase_order_currencies(tenant_id, ids))
    elif st == "purchase_receipt":
        currencies.extend(await _purchase_receipt_currencies(tenant_id, ids))
    elif st == "payable":
        currencies.extend(await _payable_source_currencies(tenant_id, ids))
    elif st == "outsource_order_receipt":
        currencies.extend(await _outsource_order_receipt_currencies(tenant_id, ids))
    currencies.extend(await _purchase_order_currencies(tenant_id, _positive_ids(purchase_order_id)))
    currencies.extend(await _payable_source_currencies(tenant_id, _positive_ids(payable_id)))
    item_receipt_ids: list[int] = []
    item_order_ids: list[int] = []
    item_outsource_ids: list[int] = []
    for item_type, item_id in _item_source_pairs(detail_items):
        if item_type == "purchase_receipt":
            item_receipt_ids.append(item_id)
        elif item_type == "purchase_order":
            item_order_ids.append(item_id)
        elif item_type == "outsource_order_receipt":
            item_outsource_ids.append(item_id)
    currencies.extend(await _purchase_receipt_currencies(tenant_id, item_receipt_ids))
    currencies.extend(await _purchase_order_currencies(tenant_id, item_order_ids))
    currencies.extend(await _outsource_order_receipt_currencies(tenant_id, item_outsource_ids))
    return currencies


async def resolve_purchase_invoice_currency(
    tenant_id: int,
    *,
    request_currency: Any = None,
    source_type: Optional[str] = None,
    source_id: Optional[int] = None,
    source_ids: Optional[Sequence[int]] = None,
    purchase_order_id: Optional[int] = None,
    payable_id: Optional[int] = None,
    detail_items: Optional[Sequence[Any]] = None,
) -> str:
    requested = normalize_invoice_currency(request_currency)
    if requested:
        return requested
    sources = await collect_purchase_invoice_source_currencies(
        tenant_id,
        source_type=source_type,
        source_id=source_id,
        source_ids=source_ids,
        purchase_order_id=purchase_order_id,
        payable_id=payable_id,
        detail_items=detail_items,
    )
    return unique_invoice_currency(sources) or DEFAULT_INVOICE_CURRENCY


async def _sales_order_currencies(tenant_id: int, ids: Sequence[int]) -> list[str]:
    if not ids:
        return []
    from apps.kuaizhizao.models.sales_order import SalesOrder

    rows = await SalesOrder.filter(
        tenant_id=tenant_id, id__in=list(ids), deleted_at__isnull=True
    ).all()
    return [getattr(row, "currency_code", None) for row in rows]


async def _sales_delivery_currencies(tenant_id: int, ids: Sequence[int]) -> list[str]:
    if not ids:
        return []
    from apps.kuaizhizao.models.sales_delivery import SalesDelivery

    rows = await SalesDelivery.filter(
        tenant_id=tenant_id, id__in=list(ids), deleted_at__isnull=True
    ).all()
    return [getattr(row, "currency_code", None) for row in rows]


async def _receivable_source_currencies(tenant_id: int, receivable_ids: Sequence[int]) -> list[str]:
    if not receivable_ids:
        return []
    from apps.kuaicaiwu.models.receivable import Receivable

    rows = await Receivable.filter(
        tenant_id=tenant_id, id__in=list(receivable_ids), deleted_at__isnull=True
    ).all()
    delivery_ids: list[int] = []
    for row in rows:
        source_type = str(getattr(row, "source_type", None) or "").strip()
        ids = _positive_ids(getattr(row, "source_id", None))
        if source_type in (RECEIVABLE_SOURCE_SALES_DELIVERY, "sales_delivery", "SalesDelivery"):
            delivery_ids.extend(ids)
    return await _sales_delivery_currencies(tenant_id, delivery_ids)


async def collect_sales_invoice_source_currencies(
    tenant_id: int,
    *,
    source_type: Optional[str] = None,
    source_id: Optional[int] = None,
    source_ids: Optional[Sequence[int]] = None,
    receivable_id: Optional[int] = None,
    sales_order_id: Optional[int] = None,
    detail_items: Optional[Sequence[Any]] = None,
) -> list[str]:
    currencies: list[str] = []
    st = str(source_type or "").strip()
    ids = _positive_ids(source_ids, source_id)
    if st == "sales_order":
        currencies.extend(await _sales_order_currencies(tenant_id, ids))
    elif st == "sales_delivery":
        currencies.extend(await _sales_delivery_currencies(tenant_id, ids))
    elif st == "receivable":
        currencies.extend(await _receivable_source_currencies(tenant_id, ids))
    currencies.extend(await _sales_order_currencies(tenant_id, _positive_ids(sales_order_id)))
    currencies.extend(await _receivable_source_currencies(tenant_id, _positive_ids(receivable_id)))
    item_delivery_ids: list[int] = []
    item_order_ids: list[int] = []
    for item_type, item_id in _item_source_pairs(detail_items):
        if item_type == "sales_delivery":
            item_delivery_ids.append(item_id)
        elif item_type == "sales_order":
            item_order_ids.append(item_id)
    currencies.extend(await _sales_delivery_currencies(tenant_id, item_delivery_ids))
    currencies.extend(await _sales_order_currencies(tenant_id, item_order_ids))
    return currencies


async def resolve_sales_invoice_currency(
    tenant_id: int,
    *,
    request_currency: Any = None,
    source_type: Optional[str] = None,
    source_id: Optional[int] = None,
    source_ids: Optional[Sequence[int]] = None,
    receivable_id: Optional[int] = None,
    sales_order_id: Optional[int] = None,
    detail_items: Optional[Sequence[Any]] = None,
) -> str:
    requested = normalize_invoice_currency(request_currency)
    if requested:
        return requested
    sources = await collect_sales_invoice_source_currencies(
        tenant_id,
        source_type=source_type,
        source_id=source_id,
        source_ids=source_ids,
        receivable_id=receivable_id,
        sales_order_id=sales_order_id,
        detail_items=detail_items,
    )
    return unique_invoice_currency(sources) or DEFAULT_INVOICE_CURRENCY


async def attach_purchase_invoice_preview_currency(
    tenant_id: int,
    preview: dict,
    *,
    source_type: str,
    source_ids: Sequence[int],
) -> dict:
    preview["currency"] = await resolve_purchase_invoice_currency(
        tenant_id,
        source_type=source_type,
        source_ids=source_ids,
        purchase_order_id=preview.get("purchase_order_id"),
        payable_id=preview.get("payable_id"),
        detail_items=preview.get("detail_lines") or preview.get("items"),
    )
    return preview


async def attach_sales_invoice_preview_currency(
    tenant_id: int,
    preview: dict,
    *,
    source_type: str,
    source_ids: Sequence[int],
) -> dict:
    preview["currency"] = await resolve_sales_invoice_currency(
        tenant_id,
        source_type=source_type,
        source_ids=source_ids,
        receivable_id=preview.get("receivable_id"),
        sales_order_id=preview.get("sales_order_id"),
        detail_items=preview.get("detail_lines") or preview.get("items"),
    )
    return preview

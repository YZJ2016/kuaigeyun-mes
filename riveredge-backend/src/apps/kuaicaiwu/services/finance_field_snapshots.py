"""核销、对账、月结定价在保存时复制来源单据上已经落库的字段。

读列表和详情只用这些副本。来源行没有税额列，或列是空的，副本保持空。
这里不按单价和税率再算一套税额。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from apps.kuaicaiwu.constants.finance_source_types import (
    PAYABLE_SOURCE_PURCHASE_INVOICE,
    PAYABLE_SOURCE_PURCHASE_RECEIPT,
    PAYABLE_SOURCE_PURCHASE_RETURN,
    RECEIVABLE_SOURCE_SALES_DELIVERY,
    RECEIVABLE_SOURCE_SALES_INVOICE,
    RECEIVABLE_SOURCE_SALES_RETURN,
)
from apps.kuaizhizao.constants.price_type import VALID_PRICE_TYPES

OWNER_ROLE_SALESMAN = "salesman"
OWNER_ROLE_BUYER = "buyer"

_SALES_DELIVERY_SOURCE_TYPES = frozenset(
    {RECEIVABLE_SOURCE_SALES_DELIVERY, "sales_delivery", "SalesDelivery"}
)
_SALES_RETURN_SOURCE_TYPES = frozenset(
    {RECEIVABLE_SOURCE_SALES_RETURN, "sales_return", "SalesReturn"}
)
_SALES_INVOICE_SOURCE_TYPES = frozenset(
    {RECEIVABLE_SOURCE_SALES_INVOICE, "sales_invoice", "SalesInvoice"}
)
_PURCHASE_RECEIPT_SOURCE_TYPES = frozenset(
    {PAYABLE_SOURCE_PURCHASE_RECEIPT, "purchase_receipt", "PurchaseReceipt"}
)
_PURCHASE_RETURN_SOURCE_TYPES = frozenset(
    {PAYABLE_SOURCE_PURCHASE_RETURN, "purchase_return", "PurchaseReturn"}
)
_PURCHASE_INVOICE_SOURCE_TYPES = frozenset(
    {PAYABLE_SOURCE_PURCHASE_INVOICE, "purchase_invoice", "PurchaseInvoice"}
)

_STATEMENT_DOC_TYPE_ALIASES = {
    "销售出库": "sales_delivery",
    "采购入库": "purchase_receipt",
    "委外收货": "outsource_material_receipt",
    "工序委外收货": "outsource_order_receipt",
}

LineTaxKey = Tuple[str, int, int]


def normalize_statement_source_doc_type(doc_type: Any) -> str:
    raw = str(doc_type or "").strip()
    return _STATEMENT_DOC_TYPE_ALIASES.get(raw, raw.replace("-", "_").lower())


def _dec(value: Any) -> Optional[Decimal]:
    if value is None:
        return None
    return Decimal(str(value))


def _name(value: Any, limit: int) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    return text[:limit]


def json_decimal(value: Optional[Decimal]) -> Optional[float]:
    if value is None:
        return None
    return float(value)


def stored_price_type_for_apply(stored: Optional[str]) -> Optional[str]:
    """生效时只用录入时写下的价类。空值保持空，不改写成另一套含税或未税。"""
    text = (stored or "").strip()
    if text in VALID_PRICE_TYPES:
        return text
    return None


def require_stored_line_price_type(
    stored: Optional[str],
    *,
    line_id: Any,
    source_line_id: Any,
) -> str:
    """生效只用该行已保存的价类。空值直接失败，不改成含税或未税。"""
    from infra.exceptions.exceptions import BusinessLogicError

    price_type = stored_price_type_for_apply(stored)
    if price_type is None:
        raise BusinessLogicError(
            f"月结定价行 {line_id}（来源行 {source_line_id}）没有保存价格口径，不能生效"
        )
    return price_type


def sole_id(values: Sequence[Optional[int]]) -> Optional[int]:
    """每一项都是同一个非空 id 才返回它。空列表、混有空值或出现多个 id 都返回空。"""
    if not values:
        return None
    if any(value is None for value in values):
        return None
    unique = {int(value) for value in values}
    if len(unique) != 1:
        return None
    return next(iter(unique))


def sole_text(values: Sequence[Optional[str]]) -> Optional[str]:
    """非空文本只有一种时返回它。多种文本返回空。全部为空返回空。"""
    found: set[str] = set()
    for value in values:
        text = (value or "").strip()
        if text:
            found.add(text)
    if len(found) == 1:
        return next(iter(found))
    return None


@dataclass(frozen=True)
class PartySnapshot:
    source_exchange_rate: Optional[Decimal] = None
    department_id: Optional[int] = None
    department_name: Optional[str] = None
    owner_user_id: Optional[int] = None
    owner_user_name: Optional[str] = None
    owner_role: Optional[str] = None

    def as_kwargs(self) -> Dict[str, Any]:
        return asdict(self)


EMPTY_PARTY = PartySnapshot()


def party_snapshot_from_source(
    *,
    owner_role: Optional[str],
    exchange_rate: Any = None,
    department_id: Any = None,
    department_name: Any = None,
    owner_user_id: Any = None,
    owner_user_name: Any = None,
) -> PartySnapshot:
    """来源行不存在时调用方传空，这里不补默认汇率或人员。"""
    owner_id = int(owner_user_id) if owner_user_id is not None else None
    dept_id = int(department_id) if department_id is not None else None
    return PartySnapshot(
        source_exchange_rate=_dec(exchange_rate),
        department_id=dept_id,
        department_name=_name(department_name, 200),
        owner_user_id=owner_id,
        owner_user_name=_name(owner_user_name, 100),
        owner_role=owner_role if owner_id is not None else None,
    )


def party_snapshot_kwargs_from_record(record: Any) -> Dict[str, Any]:
    """冲回核销沿用原核销行上已经写下的副本，不再读来源单据。"""
    return PartySnapshot(
        source_exchange_rate=getattr(record, "source_exchange_rate", None),
        department_id=getattr(record, "department_id", None),
        department_name=getattr(record, "department_name", None),
        owner_user_id=getattr(record, "owner_user_id", None),
        owner_user_name=getattr(record, "owner_user_name", None),
        owner_role=getattr(record, "owner_role", None),
    ).as_kwargs()


@dataclass(frozen=True)
class OutboundBelonging:
    contract_id: Optional[int]
    contract_code: Optional[str]
    department_id: Optional[int]
    department_name: Optional[str]
    owner_user_id: Optional[int]
    owner_user_name: Optional[str]


@dataclass(frozen=True)
class ReceiptParty:
    department_id: Optional[int]
    department_name: Optional[str]
    owner_user_id: Optional[int]
    owner_user_name: Optional[str]


@dataclass(frozen=True)
class StatementHeaderSnapshot:
    department_id: Optional[int] = None
    department_name: Optional[str] = None
    owner_user_id: Optional[int] = None
    owner_user_name: Optional[str] = None
    owner_role: Optional[str] = None
    contract_id: Optional[int] = None
    contract_code: Optional[str] = None

    def as_kwargs(self) -> Dict[str, Any]:
        return asdict(self)


def resolve_statement_header_snapshot(
    *,
    partner_type: str,
    outbounds: Sequence[OutboundBelonging],
    receipts: Sequence[ReceiptParty],
) -> StatementHeaderSnapshot:
    """合同只在每张来源出库单都挂着同一份合同时写入。部门和归属人同样要求全部一致。"""
    contract_id = sole_id([row.contract_id for row in outbounds]) if outbounds else None
    contract_code = (
        sole_text([row.contract_code for row in outbounds]) if contract_id is not None else None
    )
    if partner_type == "Customer":
        party_ids = [row.department_id for row in outbounds]
        party_names = [row.department_name for row in outbounds]
        owner_ids = [row.owner_user_id for row in outbounds]
        owner_names = [row.owner_user_name for row in outbounds]
        role = OWNER_ROLE_SALESMAN
        has_party = bool(outbounds)
    else:
        party_ids = [row.department_id for row in receipts]
        party_names = [row.department_name for row in receipts]
        owner_ids = [row.owner_user_id for row in receipts]
        owner_names = [row.owner_user_name for row in receipts]
        role = OWNER_ROLE_BUYER
        has_party = bool(receipts)
    department_id = sole_id(party_ids) if has_party else None
    owner_user_id = sole_id(owner_ids) if has_party else None
    return StatementHeaderSnapshot(
        department_id=department_id,
        department_name=sole_text(party_names) if department_id is not None else None,
        owner_user_id=owner_user_id,
        owner_user_name=sole_text(owner_names) if owner_user_id is not None else None,
        owner_role=role if owner_user_id is not None else None,
        contract_id=contract_id,
        contract_code=contract_code,
    )


@dataclass(frozen=True)
class LineTaxSnapshot:
    tax_rate: Optional[Decimal] = None
    untaxed_amount: Optional[Decimal] = None
    tax_amount: Optional[Decimal] = None


EMPTY_LINE_TAX = LineTaxSnapshot()


def line_tax_from_stored_columns(
    *,
    tax_rate: Any = None,
    untaxed_amount: Any = None,
    tax_amount: Any = None,
) -> LineTaxSnapshot:
    """只复制来源行上已有的列。某一列没有值就留空，不用金额去反推税额。"""
    return LineTaxSnapshot(
        tax_rate=_dec(tax_rate) if tax_rate is not None else None,
        untaxed_amount=_dec(untaxed_amount) if untaxed_amount is not None else None,
        tax_amount=_dec(tax_amount) if tax_amount is not None else None,
    )


def statement_line_source_key(line: Mapping[str, Any]) -> LineTaxKey:
    doc_type = line.get("source_doc_type") or line.get("doc_type")
    doc_id = line.get("source_doc_id")
    if doc_id is None:
        doc_id = line.get("doc_id") or 0
    line_id = line.get("source_line_id") or 0
    return (
        normalize_statement_source_doc_type(doc_type),
        int(doc_id or 0),
        int(line_id or 0),
    )


def stamp_statement_lines_tax(
    lines: List[Dict[str, Any]],
    tax_map: Mapping[LineTaxKey, LineTaxSnapshot],
) -> None:
    for line in lines:
        snap = tax_map.get(statement_line_source_key(line), EMPTY_LINE_TAX)
        line["tax_rate"] = json_decimal(snap.tax_rate)
        line["untaxed_amount"] = json_decimal(snap.untaxed_amount)
        line["tax_amount"] = json_decimal(snap.tax_amount)
        line["amount_excluding_tax"] = line["untaxed_amount"]


def overlay_statement_line_tax(
    lines: Sequence[Mapping[str, Any]],
    stored: Mapping[LineTaxKey, LineTaxSnapshot],
) -> List[Dict[str, Any]]:
    """详情行上的税率、未税和税额改读对账行自己的列，盖住预览时算出的税额。"""
    out: List[Dict[str, Any]] = []
    for line in lines:
        row = dict(line)
        snap = stored.get(statement_line_source_key(row), EMPTY_LINE_TAX)
        row["tax_rate"] = json_decimal(snap.tax_rate)
        row["untaxed_amount"] = json_decimal(snap.untaxed_amount)
        row["tax_amount"] = json_decimal(snap.tax_amount)
        row["amount_excluding_tax"] = row["untaxed_amount"]
        out.append(row)
    return out


_HIERARCHY_KEYS = ("tree_level", "parent_doc_id", "parent_doc_code")


def _stored_value(row: Any, key: str) -> Any:
    if isinstance(row, Mapping):
        return row.get(key)
    return getattr(row, key, None)


def _json_number(value: Any) -> Optional[float]:
    if value is None:
        return None
    return float(value)


def _iso_date(value: Any) -> Optional[str]:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    text = str(value).strip()
    return text[:10] if text else None


def build_partner_statement_detail_lines(rows: Sequence[Any]) -> List[Dict[str, Any]]:
    """详情只读对账行已保存的列，以及行快照里已经写下的展示字段。

    不查询来源单据，不重算税额。未税金额或税额为空则保持空。
    价税合计没有单独列，只保留行快照里已经写下的 amount_including_tax。
    tree_level、parent_doc_id、parent_doc_code 同样只在行快照里有该键时带回。
    """
    ordered = sorted(
        rows,
        key=lambda row: (
            _stored_value(row, "sort_index")
            if isinstance(_stored_value(row, "sort_index"), int)
            else 0,
            _stored_value(row, "id") if isinstance(_stored_value(row, "id"), int) else 0,
        ),
    )
    out: List[Dict[str, Any]] = []
    for row in ordered:
        snapshot = _stored_value(row, "line_snapshot")
        line: Dict[str, Any] = dict(snapshot) if isinstance(snapshot, dict) else {}
        for key in _HIERARCHY_KEYS:
            if not isinstance(snapshot, dict) or key not in snapshot:
                line.pop(key, None)
        if not isinstance(snapshot, dict) or "amount_including_tax" not in snapshot:
            line.pop("amount_including_tax", None)
        line["id"] = _stored_value(row, "id")
        line["line_kind"] = _stored_value(row, "line_kind")
        line["source_doc_type"] = _stored_value(row, "source_doc_type")
        line["source_doc_id"] = _stored_value(row, "source_doc_id")
        line["source_line_id"] = _stored_value(row, "source_line_id")
        line["doc_code"] = _stored_value(row, "doc_code")
        line["date"] = _iso_date(_stored_value(row, "doc_date"))
        line["doc_type"] = _stored_value(row, "doc_type_label")
        line["material_id"] = _stored_value(row, "material_id")
        line["material_code"] = _stored_value(row, "material_code")
        line["material_name"] = _stored_value(row, "material_name")
        line["material_spec"] = _stored_value(row, "material_spec")
        line["unit"] = _stored_value(row, "unit")
        line["quantity"] = _json_number(_stored_value(row, "quantity"))
        line["amount_basis"] = _stored_value(row, "amount_basis")
        tax = line_tax_from_stored_columns(
            tax_rate=_stored_value(row, "tax_rate"),
            untaxed_amount=_stored_value(row, "untaxed_amount"),
            tax_amount=_stored_value(row, "tax_amount"),
        )
        line["tax_rate"] = json_decimal(tax.tax_rate)
        line["untaxed_amount"] = json_decimal(tax.untaxed_amount)
        line["tax_amount"] = json_decimal(tax.tax_amount)
        line["amount_excluding_tax"] = line["untaxed_amount"]
        for key in (
            "doc_amount",
            "prior_stated_amount",
            "statement_amount",
            "remaining_amount",
            "invoice_occupied_amount",
            "invoiceable_amount",
            "debit",
            "credit",
        ):
            line[key] = _json_number(_stored_value(row, key))
        line["is_read_only"] = _stored_value(row, "is_read_only")
        line["reconciliation_complete"] = _stored_value(row, "reconciliation_complete")
        out.append(line)
    return out


def _positive_ids(lines: Iterable[Mapping[str, Any]], doc_type: str, *, line_level: bool) -> List[int]:
    found: List[int] = []
    seen: set[int] = set()
    for line in lines:
        if normalize_statement_source_doc_type(line.get("source_doc_type") or line.get("doc_type")) != doc_type:
            continue
        line_id = int(line.get("source_line_id") or 0)
        if line_level and line_id <= 0:
            continue
        if not line_level and line_id != 0:
            continue
        doc_id = line.get("source_doc_id")
        if doc_id is None:
            doc_id = line.get("doc_id")
        doc_id_int = int(doc_id or 0)
        if doc_id_int <= 0 or doc_id_int in seen:
            continue
        seen.add(doc_id_int)
        found.append(doc_id_int)
    return found


def _line_ids(lines: Iterable[Mapping[str, Any]], doc_type: str) -> List[Tuple[int, int]]:
    found: List[Tuple[int, int]] = []
    seen: set[Tuple[int, int]] = set()
    for line in lines:
        if normalize_statement_source_doc_type(line.get("source_doc_type") or line.get("doc_type")) != doc_type:
            continue
        line_id = int(line.get("source_line_id") or 0)
        if line_id <= 0:
            continue
        doc_id = line.get("source_doc_id")
        if doc_id is None:
            doc_id = line.get("doc_id")
        key = (int(doc_id or 0), line_id)
        if key[0] <= 0 or key in seen:
            continue
        seen.add(key)
        found.append(key)
    return found


async def load_settlement_party_snapshot(
    tenant_id: int,
    *,
    debit_doc_type: str,
    debit_doc_id: int,
) -> Dict[str, Any]:
    """核销保存时从应收或应付的来源单据复制汇率、部门和归属人。来源单据没了就留空。"""
    if debit_doc_type == "Receivable":
        from apps.kuaicaiwu.models.receivable import Receivable

        receivable = await Receivable.get_or_none(
            tenant_id=tenant_id, id=debit_doc_id, deleted_at__isnull=True
        )
        if receivable is None:
            return EMPTY_PARTY.as_kwargs()
        snap = await _load_receivable_source_party(
            tenant_id, str(receivable.source_type or ""), int(receivable.source_id)
        )
        return snap.as_kwargs()
    if debit_doc_type == "Payable":
        from apps.kuaicaiwu.models.payable import Payable

        payable = await Payable.get_or_none(
            tenant_id=tenant_id, id=debit_doc_id, deleted_at__isnull=True
        )
        if payable is None:
            return EMPTY_PARTY.as_kwargs()
        snap = await _load_payable_source_party(
            tenant_id, str(payable.source_type or ""), int(payable.source_id)
        )
        return snap.as_kwargs()
    return EMPTY_PARTY.as_kwargs()


async def _load_receivable_source_party(
    tenant_id: int, source_type: str, source_id: int
) -> PartySnapshot:
    if source_id <= 0:
        return EMPTY_PARTY
    source_type = source_type.strip()
    if source_type in _SALES_DELIVERY_SOURCE_TYPES:
        from apps.kuaizhizao.models.sales_delivery import SalesDelivery

        row = await SalesDelivery.get_or_none(
            tenant_id=tenant_id, id=source_id, deleted_at__isnull=True
        )
        if row is None:
            return EMPTY_PARTY
        return party_snapshot_from_source(
            owner_role=OWNER_ROLE_SALESMAN,
            exchange_rate=row.exchange_rate,
            department_id=row.department_id,
            department_name=row.department_name,
            owner_user_id=row.salesman_id,
            owner_user_name=row.salesman_name,
        )
    if source_type in _SALES_RETURN_SOURCE_TYPES:
        from apps.kuaizhizao.models.sales_return import SalesReturn

        row = await SalesReturn.get_or_none(
            tenant_id=tenant_id, id=source_id, deleted_at__isnull=True
        )
        if row is None:
            return EMPTY_PARTY
        return party_snapshot_from_source(
            owner_role=OWNER_ROLE_SALESMAN,
            exchange_rate=row.exchange_rate,
            department_id=row.department_id,
            department_name=row.department_name,
            owner_user_id=row.salesman_id,
            owner_user_name=row.salesman_name,
        )
    if source_type in _SALES_INVOICE_SOURCE_TYPES:
        from apps.kuaicaiwu.models.invoice import Invoice

        row = await Invoice.get_or_none(
            tenant_id=tenant_id, id=source_id, deleted_at__isnull=True
        )
        if row is None:
            return EMPTY_PARTY
        return party_snapshot_from_source(
            owner_role=OWNER_ROLE_SALESMAN,
            department_id=row.department_id,
            department_name=row.department_name,
        )
    return EMPTY_PARTY


async def _load_payable_source_party(
    tenant_id: int, source_type: str, source_id: int
) -> PartySnapshot:
    if source_id <= 0:
        return EMPTY_PARTY
    source_type = source_type.strip()
    if source_type in _PURCHASE_RECEIPT_SOURCE_TYPES:
        from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt

        row = await PurchaseReceipt.get_or_none(
            tenant_id=tenant_id, id=source_id, deleted_at__isnull=True
        )
        if row is None:
            return EMPTY_PARTY
        return party_snapshot_from_source(
            owner_role=OWNER_ROLE_BUYER,
            exchange_rate=row.exchange_rate,
            department_id=row.department_id,
            department_name=row.department_name,
            owner_user_id=row.buyer_id,
            owner_user_name=row.buyer_name,
        )
    if source_type in _PURCHASE_RETURN_SOURCE_TYPES:
        from apps.kuaizhizao.models.purchase_return import PurchaseReturn

        row = await PurchaseReturn.get_or_none(
            tenant_id=tenant_id, id=source_id, deleted_at__isnull=True
        )
        if row is None:
            return EMPTY_PARTY
        return party_snapshot_from_source(
            owner_role=OWNER_ROLE_BUYER,
            exchange_rate=row.exchange_rate,
            department_id=row.department_id,
            department_name=row.department_name,
            owner_user_id=row.buyer_id,
            owner_user_name=row.buyer_name,
        )
    if source_type in _PURCHASE_INVOICE_SOURCE_TYPES:
        from apps.kuaicaiwu.models.purchase_invoice import PurchaseInvoice

        row = await PurchaseInvoice.get_or_none(
            tenant_id=tenant_id, id=source_id, deleted_at__isnull=True
        )
        if row is None:
            return EMPTY_PARTY
        return party_snapshot_from_source(
            owner_role=OWNER_ROLE_BUYER,
            department_id=row.department_id,
            department_name=row.department_name,
        )
    return EMPTY_PARTY


async def load_statement_header_snapshot(
    tenant_id: int,
    partner_type: str,
    lines: Sequence[Mapping[str, Any]],
) -> StatementHeaderSnapshot:
    delivery_ids = _positive_ids(lines, "sales_delivery", line_level=False)
    delivery_ids.extend(
        doc_id for doc_id, _line_id in _line_ids(lines, "sales_delivery") if doc_id not in delivery_ids
    )
    # 出库单按单据去重，物料行和单据行都算同一张出库单。
    seen_delivery: set[int] = set()
    unique_delivery_ids: List[int] = []
    for doc_id in delivery_ids:
        if doc_id in seen_delivery:
            continue
        seen_delivery.add(doc_id)
        unique_delivery_ids.append(doc_id)

    receipt_ids_header = _positive_ids(lines, "purchase_receipt", line_level=False)
    receipt_ids_header.extend(
        doc_id
        for doc_id, _line_id in _line_ids(lines, "purchase_receipt")
        if doc_id not in receipt_ids_header
    )
    seen_receipt: set[int] = set()
    unique_receipt_ids: List[int] = []
    for doc_id in receipt_ids_header:
        if doc_id in seen_receipt:
            continue
        seen_receipt.add(doc_id)
        unique_receipt_ids.append(doc_id)

    outbounds = await _load_outbound_belongings(tenant_id, unique_delivery_ids)
    receipts = await _load_receipt_parties(tenant_id, unique_receipt_ids)
    return resolve_statement_header_snapshot(
        partner_type=partner_type,
        outbounds=outbounds,
        receipts=receipts,
    )


async def _load_outbound_belongings(
    tenant_id: int, delivery_ids: Sequence[int]
) -> List[OutboundBelonging]:
    if not delivery_ids:
        return []
    from apps.kuaizhizao.models.sales_delivery import SalesDelivery
    from apps.kuaizhizao.models.sales_order import SalesOrder

    deliveries = await SalesDelivery.filter(
        tenant_id=tenant_id, id__in=list(delivery_ids), deleted_at__isnull=True
    )
    delivery_by_id = {int(row.id): row for row in deliveries}
    order_ids = [
        int(row.sales_order_id)
        for row in deliveries
        if getattr(row, "sales_order_id", None)
    ]
    orders = []
    if order_ids:
        orders = await SalesOrder.filter(
            tenant_id=tenant_id, id__in=order_ids, deleted_at__isnull=True
        )
    order_by_id = {int(row.id): row for row in orders}
    belongings: List[OutboundBelonging] = []
    for delivery_id in delivery_ids:
        delivery = delivery_by_id.get(int(delivery_id))
        if delivery is None:
            belongings.append(
                OutboundBelonging(None, None, None, None, None, None)
            )
            continue
        order = order_by_id.get(int(delivery.sales_order_id or 0))
        if order is None:
            belongings.append(
                OutboundBelonging(
                    None,
                    None,
                    delivery.department_id,
                    delivery.department_name,
                    delivery.salesman_id,
                    delivery.salesman_name,
                )
            )
            continue
        belongings.append(
            OutboundBelonging(
                order.contract_id,
                order.contract_code,
                delivery.department_id,
                delivery.department_name,
                delivery.salesman_id,
                delivery.salesman_name,
            )
        )
    return belongings


async def _load_receipt_parties(
    tenant_id: int, receipt_ids: Sequence[int]
) -> List[ReceiptParty]:
    if not receipt_ids:
        return []
    from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt

    rows = await PurchaseReceipt.filter(
        tenant_id=tenant_id, id__in=list(receipt_ids), deleted_at__isnull=True
    )
    by_id = {int(row.id): row for row in rows}
    parties: List[ReceiptParty] = []
    for receipt_id in receipt_ids:
        row = by_id.get(int(receipt_id))
        if row is None:
            parties.append(ReceiptParty(None, None, None, None))
            continue
        parties.append(
            ReceiptParty(
                row.department_id,
                row.department_name,
                row.buyer_id,
                row.buyer_name,
            )
        )
    return parties


async def load_statement_line_tax_map(
    tenant_id: int,
    lines: Sequence[Mapping[str, Any]],
) -> Dict[LineTaxKey, LineTaxSnapshot]:
    """刷新对账行时不回查销售出库或采购入库。没有已保存行的税率、未税金额、税额保持空。"""
    del tenant_id, lines
    return {}


async def copy_statement_line_tax_from_stored_source(
    tenant_id: int,
    lines: Sequence[Mapping[str, Any]],
) -> Dict[LineTaxKey, LineTaxSnapshot]:
    """生成对账单时复制来源行或来源单据上已经保存的税率、未税金额、税额。不重算。"""
    result: Dict[LineTaxKey, LineTaxSnapshot] = {}
    await _fill_sales_delivery_line_tax(tenant_id, lines, result)
    await _fill_sales_delivery_header_tax(tenant_id, lines, result)
    await _fill_purchase_receipt_line_tax(tenant_id, lines, result)
    await _fill_purchase_receipt_header_tax(tenant_id, lines, result)
    return result


async def _fill_sales_delivery_line_tax(
    tenant_id: int,
    lines: Sequence[Mapping[str, Any]],
    result: Dict[LineTaxKey, LineTaxSnapshot],
) -> None:
    pairs = _line_ids(lines, "sales_delivery")
    if not pairs:
        return
    from apps.kuaizhizao.models.sales_delivery import SalesDelivery
    from apps.kuaizhizao.models.sales_delivery_item import SalesDeliveryItem

    line_ids = [line_id for _doc_id, line_id in pairs]
    items = await SalesDeliveryItem.filter(
        tenant_id=tenant_id, id__in=line_ids, deleted_at__isnull=True
    )
    delivery_ids = {int(item.delivery_id) for item in items}
    deliveries = []
    if delivery_ids:
        deliveries = await SalesDelivery.filter(
            tenant_id=tenant_id, id__in=list(delivery_ids), deleted_at__isnull=True
        )
    delivery_by_id = {int(row.id): row for row in deliveries}
    live_delivery_ids = set(delivery_by_id)
    by_pair = {
        (int(item.delivery_id), int(item.id)): item
        for item in items
        if int(item.delivery_id) in live_delivery_ids
    }
    from apps.kuaizhizao.utils.sales_header_amount_split import split_stored_line_amount
    from infra.services.business_config_service import BusinessConfigService

    amount_places = await BusinessConfigService().get_amount_decimal_places(tenant_id)
    for doc_id, line_id in pairs:
        item = by_pair.get((doc_id, line_id))
        if item is None:
            continue
        delivery = delivery_by_id.get(doc_id)
        price_type = getattr(delivery, "price_type", None) if delivery else None
        if item.tax_rate is None:
            excl = Decimal(str(item.total_amount or 0)) if price_type == "tax_exclusive" else None
            tax = None
        else:
            excl, tax, _incl = split_stored_line_amount(
                item.total_amount,
                item.tax_rate,
                price_type,
                amount_places,
                stored="by_price_type",
            )
        result[("sales_delivery", doc_id, line_id)] = line_tax_from_stored_columns(
            tax_rate=item.tax_rate,
            untaxed_amount=excl,
            tax_amount=tax,
        )


async def _fill_sales_delivery_header_tax(
    tenant_id: int,
    lines: Sequence[Mapping[str, Any]],
    result: Dict[LineTaxKey, LineTaxSnapshot],
) -> None:
    doc_ids = _positive_ids(lines, "sales_delivery", line_level=False)
    if not doc_ids:
        return
    from apps.kuaizhizao.models.sales_delivery import SalesDelivery

    rows = await SalesDelivery.filter(
        tenant_id=tenant_id, id__in=doc_ids, deleted_at__isnull=True
    )
    by_id = {int(row.id): row for row in rows}
    for doc_id in doc_ids:
        row = by_id.get(doc_id)
        if row is None:
            continue
        result[("sales_delivery", doc_id, 0)] = line_tax_from_stored_columns(
            untaxed_amount=row.untaxed_amount,
            tax_amount=row.tax_amount,
        )


async def _fill_purchase_receipt_line_tax(
    tenant_id: int,
    lines: Sequence[Mapping[str, Any]],
    result: Dict[LineTaxKey, LineTaxSnapshot],
) -> None:
    pairs = _line_ids(lines, "purchase_receipt")
    if not pairs:
        return
    from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt
    from apps.kuaizhizao.models.purchase_receipt_item import PurchaseReceiptItem

    line_ids = [line_id for _doc_id, line_id in pairs]
    items = await PurchaseReceiptItem.filter(
        tenant_id=tenant_id, id__in=line_ids, deleted_at__isnull=True
    )
    receipt_ids = {int(item.receipt_id) for item in items}
    receipts = []
    if receipt_ids:
        receipts = await PurchaseReceipt.filter(
            tenant_id=tenant_id, id__in=list(receipt_ids), deleted_at__isnull=True
        )
    live_receipt_ids = {int(row.id) for row in receipts}
    by_pair = {
        (int(item.receipt_id), int(item.id)): item
        for item in items
        if int(item.receipt_id) in live_receipt_ids
    }
    for doc_id, line_id in pairs:
        item = by_pair.get((doc_id, line_id))
        if item is None:
            continue
        result[("purchase_receipt", doc_id, line_id)] = line_tax_from_stored_columns(
            tax_rate=item.tax_rate,
            untaxed_amount=item.total_amount,
            tax_amount=item.tax_amount,
        )


async def _fill_purchase_receipt_header_tax(
    tenant_id: int,
    lines: Sequence[Mapping[str, Any]],
    result: Dict[LineTaxKey, LineTaxSnapshot],
) -> None:
    doc_ids = _positive_ids(lines, "purchase_receipt", line_level=False)
    if not doc_ids:
        return
    from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt

    rows = await PurchaseReceipt.filter(
        tenant_id=tenant_id, id__in=doc_ids, deleted_at__isnull=True
    )
    by_id = {int(row.id): row for row in rows}
    for doc_id in doc_ids:
        row = by_id.get(doc_id)
        if row is None:
            continue
        result[("purchase_receipt", doc_id, 0)] = line_tax_from_stored_columns(
            tax_rate=row.tax_rate,
            untaxed_amount=row.total_amount,
            tax_amount=row.tax_amount,
        )

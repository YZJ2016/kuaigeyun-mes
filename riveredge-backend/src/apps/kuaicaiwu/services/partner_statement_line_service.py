"""往来对账单物料行：展开、持久化、读取。"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, TYPE_CHECKING

from apps.kuaicaiwu.config.finance_settlement_contract import (
    PARTNER_STATEMENT_EXPANDABLE_DOC_TYPES,
    PARTNER_STATEMENT_LINE_KIND_FINANCE,
    PARTNER_STATEMENT_LINE_KIND_MATERIAL,
)
from apps.kuaicaiwu.models.partner_statement import PartnerStatement
from apps.kuaicaiwu.models.partner_statement_line import PartnerStatementLine
from apps.kuaizhizao.services.finance_settlement_source_query import active_stored_amount

if TYPE_CHECKING:
    from apps.kuaicaiwu.services.partner_statement_service import PartnerStatementService

_MONEY = Decimal("0.01")
_QTY = Decimal("0.0001")


def _q_money(value: Any) -> Decimal:
    return Decimal(str(value or 0)).quantize(_MONEY, rounding=ROUND_HALF_UP)


def _stored_money(line: Dict[str, Any], key: str) -> Optional[Decimal]:
    """行上显式写下的空金额保持空。缺这个键时仍按 0 量化，和原来未传该字段一致。"""
    if key in line and line.get(key) is None:
        return None
    return _q_money(line.get(key))


def _material_line_basis_amount(
    item: Dict[str, Any],
    amount_basis: str,
) -> tuple[Optional[Decimal], Dict[str, Optional[float]]]:
    """物料行金额与单据头同一口径；税价字段缺哪侧就保留哪侧为空，不把缺失当零。"""
    parts: Dict[str, Optional[float]] = {}
    if item.get("amount_excluding_tax") is not None:
        parts["amount_excluding_tax"] = float(_q_money(item.get("amount_excluding_tax")))
    if item.get("tax_amount") is not None:
        parts["tax_amount"] = float(_q_money(item.get("tax_amount")))
    if item.get("amount_including_tax") is not None:
        parts["amount_including_tax"] = float(_q_money(item.get("amount_including_tax")))
    if item.get("amount_excluding_tax") is None or item.get("amount_including_tax") is None:
        amount = item.get("amount")
        if amount is None:
            return None, parts
        return _q_money(amount), parts
    excl = _q_money(item.get("amount_excluding_tax"))
    incl = _q_money(item.get("amount_including_tax"))
    active = active_stored_amount(
        excl,
        incl,
        tax_inclusive=amount_basis != "tax_exclusive",
    )
    if incl <= 0:
        incl = excl
        parts["amount_including_tax"] = float(incl)
    return active, parts


def _normalize_source_doc_type(doc_type: Any) -> str:
    mapping = {
        "销售出库": "sales_delivery",
        "采购入库": "purchase_receipt",
        "委外收货": "outsource_material_receipt",
        "工序委外收货": "outsource_order_receipt",
    }
    raw = str(doc_type or "").strip()
    return mapping.get(raw, raw.replace("-", "_").lower())


class PartnerStatementLineService:
    async def expand_preview_lines_to_material_lines(
        self,
        tenant_id: int,
        preview_lines: List[Dict[str, Any]],
        statement_svc: "PartnerStatementService",
        amount_basis: str = "tax_inclusive",
    ) -> List[Dict[str, Any]]:
        """将预览单据行展开为物料行；财务类单据保持单行。改已保存明细时只读对账行快照。"""
        return await self._expand_preview_lines_with_detail_loader(
            tenant_id,
            preview_lines,
            statement_svc.get_statement_line_detail,
            amount_basis,
        )

    async def expand_preview_lines_from_source_documents(
        self,
        tenant_id: int,
        preview_lines: List[Dict[str, Any]],
        statement_svc: "PartnerStatementService",
        amount_basis: str = "tax_inclusive",
    ) -> List[Dict[str, Any]]:
        """生成、预览和刷新对账单时读取来源单据已保存价格，写入对账行快照。"""
        return await self._expand_preview_lines_with_detail_loader(
            tenant_id,
            preview_lines,
            statement_svc.load_source_document_lines_for_expand,
            amount_basis,
        )

    async def _expand_preview_lines_with_detail_loader(
        self,
        tenant_id: int,
        preview_lines: List[Dict[str, Any]],
        detail_loader,
        amount_basis: str = "tax_inclusive",
    ) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for ln in preview_lines:
            kind = str(ln.get("line_kind") or "").strip()
            if kind in (
                PARTNER_STATEMENT_LINE_KIND_MATERIAL,
                PARTNER_STATEMENT_LINE_KIND_FINANCE,
            ):
                row = dict(ln)
                if kind == PARTNER_STATEMENT_LINE_KIND_MATERIAL:
                    if not row.get("source_doc_type"):
                        row["source_doc_type"] = _normalize_source_doc_type(
                            ln.get("doc_type") or ln.get("doc_type_label")
                        )
                    if row.get("source_doc_id") is None:
                        row["source_doc_id"] = int(ln.get("doc_id") or 0)
                out.append(row)
                continue

            doc_type = str(ln.get("doc_type") or "").strip()
            if doc_type not in PARTNER_STATEMENT_EXPANDABLE_DOC_TYPES:
                row = dict(ln)
                row["line_kind"] = PARTNER_STATEMENT_LINE_KIND_FINANCE
                row["source_doc_type"] = _normalize_source_doc_type(doc_type)
                row["source_doc_id"] = int(ln.get("doc_id") or 0)
                row["source_line_id"] = 0
                out.append(row)
                continue

            doc_id = ln.get("doc_id")
            if doc_id is None:
                continue
            try:
                detail = await detail_loader(tenant_id, doc_type, int(doc_id))
            except Exception:
                row = dict(ln)
                row["line_kind"] = PARTNER_STATEMENT_LINE_KIND_MATERIAL
                row["source_line_id"] = 0
                out.append(row)
                continue

            items = list(detail.get("items") or [])
            if not items:
                row = dict(ln)
                row["line_kind"] = PARTNER_STATEMENT_LINE_KIND_MATERIAL
                row["source_line_id"] = 0
                out.append(row)
                continue

            norm_type = _normalize_source_doc_type(doc_type)
            is_credit = _q_money(ln.get("credit") or 0) > _q_money(ln.get("debit") or 0)
            header_only = {
                "statement_amount",
                "doc_amount",
                "prior_stated_amount",
                "remaining_amount",
                "amount_excluding_tax",
                "tax_amount",
                "amount_including_tax",
                "debit",
                "credit",
            }

            for idx, it in enumerate(items):
                line_amount, tax_parts = _material_line_basis_amount(it, amount_basis)
                amount_value = None if line_amount is None else float(line_amount)
                row = {
                    **{k: v for k, v in ln.items() if k not in header_only},
                    "line_kind": PARTNER_STATEMENT_LINE_KIND_MATERIAL,
                    "source_doc_type": norm_type,
                    "source_doc_id": int(doc_id),
                    "source_line_id": int(it.get("source_line_id") or it.get("id") or idx + 1),
                    "material_code": it.get("material_code"),
                    "material_name": it.get("material_name"),
                    "material_spec": it.get("material_spec"),
                    "unit": it.get("unit"),
                    "quantity": it.get("quantity"),
                    "unit_price": it.get("unit_price"),
                    "display_unit_price": it.get("display_unit_price"),
                    "unit_price_incl": it.get("unit_price_incl"),
                    "unit_price_excl": it.get("unit_price_excl"),
                    "price_type": it.get("price_type"),
                    "purchase_order_code": it.get("purchase_order_code") or detail.get("purchase_order_code"),
                    "customer_order_no": it.get("customer_order_no") or detail.get("customer_order_no"),
                    "order_code": it.get("order_code") or detail.get("order_code"),
                    "doc_amount": amount_value,
                    "prior_stated_amount": 0.0,
                    "statement_amount": amount_value,
                    "remaining_amount": amount_value,
                    "debit": 0.0 if is_credit else amount_value,
                    "credit": amount_value if is_credit else 0.0,
                    "doc_type_label": doc_type,
                    **tax_parts,
                }
                row["invoiceable_amount"] = amount_value
                out.append(row)
        return out

    async def replace_statement_lines(
        self,
        tenant_id: int,
        statement: PartnerStatement,
        lines: List[Dict[str, Any]],
        *,
        amount_basis: str,
        is_read_only: bool = False,
        tax_map: Optional[Dict[tuple, Any]] = None,
    ) -> None:
        from apps.kuaicaiwu.services.finance_field_snapshots import (
            EMPTY_LINE_TAX,
            load_statement_line_tax_map,
            normalize_statement_source_doc_type,
            statement_line_source_key,
        )

        existing_rows = await PartnerStatementLine.filter(
            tenant_id=tenant_id,
            statement_id=statement.id,
        ).all()
        preserved_tax = {
            statement_line_source_key(
                {
                    "source_doc_type": row.source_doc_type,
                    "source_doc_id": row.source_doc_id,
                    "source_line_id": row.source_line_id,
                }
            ): row
            for row in existing_rows
        }
        if tax_map is None:
            tax_map = await load_statement_line_tax_map(tenant_id, lines)
        await PartnerStatementLine.filter(
            tenant_id=tenant_id,
            statement_id=statement.id,
        ).delete()

        sort_index = 0
        seen_src_keys: set[tuple[str, int, int]] = set()
        for ln in lines:
            sort_index += 1
            doc_date_raw = ln.get("date") or ln.get("sort_date")
            doc_date: Optional[date] = None
            if doc_date_raw:
                if isinstance(doc_date_raw, date):
                    doc_date = doc_date_raw
                else:
                    doc_date = date.fromisoformat(str(doc_date_raw)[:10])

            stmt_amt = _stored_money(ln, "statement_amount")
            inv_occ = _q_money(ln.get("invoice_occupied_amount") or 0)
            if "invoiceable_amount" in ln and ln.get("invoiceable_amount") is None:
                invoiceable = None
            elif ln.get("invoiceable_amount") is not None:
                invoiceable = _q_money(ln.get("invoiceable_amount"))
            elif stmt_amt is None:
                invoiceable = None
            else:
                invoiceable = max(stmt_amt - inv_occ, Decimal("0"))
            src_doc_type = str(
                ln.get("source_doc_type") or _normalize_source_doc_type(ln.get("doc_type"))
            )
            src_doc_id = int(ln.get("source_doc_id") or ln.get("doc_id") or 0)
            src_line_id = int(ln.get("source_line_id") or 0)
            tax_key = (
                normalize_statement_source_doc_type(src_doc_type),
                src_doc_id,
                src_line_id,
            )
            src_key = tax_key
            while src_key in seen_src_keys:
                src_line_id = -(sort_index) if src_line_id == 0 else src_line_id + 1000000
                src_key = (src_doc_type, src_doc_id, src_line_id)
            seen_src_keys.add(src_key)
            preserved = preserved_tax.get(tax_key)
            fresh_tax = tax_map.get(tax_key, EMPTY_LINE_TAX)
            if preserved is not None:
                line_tax_rate = preserved.tax_rate
                line_untaxed_amount = preserved.untaxed_amount
                line_tax_amount = preserved.tax_amount
            else:
                line_tax_rate = fresh_tax.tax_rate
                line_untaxed_amount = fresh_tax.untaxed_amount
                line_tax_amount = fresh_tax.tax_amount

            await PartnerStatementLine.create(
                tenant_id=tenant_id,
                statement_id=statement.id,
                line_kind=str(ln.get("line_kind") or PARTNER_STATEMENT_LINE_KIND_MATERIAL),
                source_doc_type=src_doc_type,
                source_doc_id=src_doc_id,
                source_line_id=src_line_id,
                doc_code=str(ln.get("doc_code") or ""),
                doc_date=doc_date,
                material_id=ln.get("material_id"),
                material_code=ln.get("material_code"),
                material_name=ln.get("material_name"),
                material_spec=ln.get("material_spec"),
                unit=ln.get("unit"),
                quantity=ln.get("quantity"),
                amount_basis=amount_basis,
                tax_rate=line_tax_rate,
                untaxed_amount=line_untaxed_amount,
                tax_amount=line_tax_amount,
                doc_amount=_stored_money(ln, "doc_amount"),
                prior_stated_amount=_q_money(ln.get("prior_stated_amount")),
                statement_amount=stmt_amt,
                remaining_amount=_stored_money(ln, "remaining_amount"),
                invoice_occupied_amount=inv_occ,
                invoiceable_amount=invoiceable,
                debit=_stored_money(ln, "debit"),
                credit=_stored_money(ln, "credit"),
                doc_type_label=str(ln.get("doc_type") or ln.get("doc_type_label") or ""),
                is_read_only=is_read_only,
                reconciliation_complete=bool(ln.get("reconciliation_complete")),
                sort_index=sort_index,
                line_snapshot=ln,
            )

    async def stored_tax_rows(self, tenant_id: int, statement_id: int):
        return await PartnerStatementLine.filter(
            tenant_id=tenant_id,
            statement_id=statement_id,
            deleted_at__isnull=True,
        ).order_by("sort_index", "id").all()

    async def list_line_dicts(self, tenant_id: int, statement_id: int) -> List[Dict[str, Any]]:
        rows = await PartnerStatementLine.filter(
            tenant_id=tenant_id,
            statement_id=statement_id,
            deleted_at__isnull=True,
        ).order_by("sort_index", "id").all()
        out: List[Dict[str, Any]] = []
        for r in rows:
            out.append({
                "id": r.id,
                "line_kind": r.line_kind,
                "source_doc_type": r.source_doc_type,
                "source_doc_id": r.source_doc_id,
                "source_line_id": r.source_line_id,
                "doc_code": r.doc_code,
                "doc_date": r.doc_date.isoformat() if r.doc_date else None,
                "material_code": r.material_code,
                "material_name": r.material_name,
                "material_spec": r.material_spec,
                "unit": r.unit,
                "quantity": float(r.quantity) if r.quantity is not None else None,
                "tax_rate": float(r.tax_rate) if r.tax_rate is not None else None,
                "untaxed_amount": float(r.untaxed_amount) if r.untaxed_amount is not None else None,
                "tax_amount": float(r.tax_amount) if r.tax_amount is not None else None,
                "amount_excluding_tax": (
                    float(r.untaxed_amount) if r.untaxed_amount is not None else None
                ),
                "doc_amount": float(r.doc_amount) if r.doc_amount is not None else None,
                "prior_stated_amount": float(r.prior_stated_amount),
                "statement_amount": float(r.statement_amount) if r.statement_amount is not None else None,
                "remaining_amount": float(r.remaining_amount) if r.remaining_amount is not None else None,
                "invoice_occupied_amount": float(r.invoice_occupied_amount),
                "invoiceable_amount": (
                    float(r.invoiceable_amount) if r.invoiceable_amount is not None else None
                ),
                "debit": float(r.debit) if r.debit is not None else None,
                "credit": float(r.credit) if r.credit is not None else None,
                "doc_type": r.doc_type_label,
                "is_read_only": r.is_read_only,
                "reconciliation_complete": bool(r.reconciliation_complete),
            })
        return out
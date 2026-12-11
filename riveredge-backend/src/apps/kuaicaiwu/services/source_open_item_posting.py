"""来源单据生成供应商应付：到期日、创建、关联、会计事件在这里完成。"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Optional

from apps.kuaicaiwu.schemas.finance import PayableCreate
from apps.kuaicaiwu.services.finance_due_date import resolve_partner_due_date
from apps.kuaicaiwu.services.finance_integration_hooks import (
    link_finance_document_relation,
    record_finance_accounting_event,
)
from apps.kuaicaiwu.services.finance_service import PayableService
from core.utils.timezone_utils import resolve_business_datetime, to_site_date


async def post_supplier_payable(
    *,
    tenant_id: int,
    created_by: int,
    source_type: str,
    source_id: int,
    source_code: str,
    supplier_id: int,
    supplier_name: Optional[str],
    total_amount: Decimal,
    notes: str,
    status: str = "未付款",
    remaining_amount: Optional[Decimal] = None,
    business_date: Optional[date] = None,
    submit_review: bool = True,
    relation_source_type: Optional[str] = None,
    relation_desc: Optional[str] = None,
    event_type: Optional[str] = None,
    event_source_doc_type: Optional[str] = None,
    event_amount: Optional[Decimal] = None,
) -> object:
    """创建应付。传入 relation_desc 时同时写单据关联和会计事件。"""
    biz_date = business_date or to_site_date(resolve_business_datetime())
    due_date = await resolve_partner_due_date(
        tenant_id, "supplier", int(supplier_id), biz_date
    )
    money = Decimal(str(total_amount))
    payable = await PayableService().create_payable(
        tenant_id=tenant_id,
        payable_data=PayableCreate(
            source_type=source_type,
            source_id=source_id,
            source_code=source_code,
            supplier_id=supplier_id,
            supplier_name=supplier_name,
            total_amount=money,
            paid_amount=Decimal("0"),
            remaining_amount=money if remaining_amount is None else Decimal(str(remaining_amount)),
            due_date=due_date,
            business_date=biz_date,
            status=status,
            notes=notes,
        ),
        created_by=created_by,
        submit_review=submit_review,
    )
    if relation_desc:
        await link_finance_document_relation(
            tenant_id=tenant_id,
            source_type=relation_source_type or source_type,
            source_id=source_id,
            source_code=source_code,
            target_type="payable",
            target_id=payable.id,
            target_code=getattr(payable, "payable_code", None),
            relation_desc=relation_desc,
            created_by=created_by,
        )
        await record_finance_accounting_event(
            tenant_id=tenant_id,
            event_type=event_type or "SOURCE_TO_PAYABLE",
            business_type="payable",
            source_doc_type=event_source_doc_type or relation_source_type or source_type,
            source_doc_id=source_id,
            source_doc_code=source_code,
            target_doc_type="Payable",
            target_doc_id=payable.id,
            target_doc_code=payable.payable_code,
            amount=money if event_amount is None else event_amount,
            operator_id=created_by,
            notes=notes,
        )
    return payable

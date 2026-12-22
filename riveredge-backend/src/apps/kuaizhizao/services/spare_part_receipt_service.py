"""备件入库单业务服务。"""

from __future__ import annotations

from typing import List, Optional

from tortoise.transactions import in_transaction

from apps.common.audit_actor import apply_create_audit, apply_update_audit
from apps.kuaizhizao.models.spare_part import SparePart, SparePartReceipt, SparePartReceiptLine
from apps.kuaizhizao.schemas.spare_part_receipt import (
    SparePartReceiptCreate,
    SparePartReceiptLineInput,
    SparePartReceiptUpdate,
)
from apps.kuaizhizao.services.spare_part_service import SparePartService
from core.services.business.code_generation_service import CodeGenerationService
from core.utils.timezone_utils import resolve_business_datetime
from infra.exceptions.exceptions import NotFoundError, ValidationError
from infra.models.user import User

SPARE_PART_RECEIPT_SORTABLE_FIELDS = frozenset({
    "receipt_no", "receipt_date", "supplier_name", "reference_no", "created_at", "updated_at",
})


async def _generate_receipt_no(tenant_id: int) -> str:
    return await CodeGenerationService.generate_code(
        tenant_id=tenant_id,
        rule_code="spare_part_receipt_code",
    )


class SparePartReceiptService:
    async def _load_lines(self, tenant_id: int, receipt_id: int) -> List[SparePartReceiptLine]:
        return await SparePartReceiptLine.filter(
            tenant_id=tenant_id,
            receipt_id=receipt_id,
            deleted_at__isnull=True,
        ).order_by("line_no")

    async def _replace_lines(
        self,
        tenant_id: int,
        receipt_id: int,
        lines: List[SparePartReceiptLineInput],
        current_user: Optional[User] = None,
    ) -> List[SparePartReceiptLine]:
        existing = await SparePartReceiptLine.filter(
            tenant_id=tenant_id,
            receipt_id=receipt_id,
            deleted_at__isnull=True,
        )
        for row in existing:
            row.deleted_at = resolve_business_datetime()
            apply_update_audit(row, current_user)
            await row.save()

        created_rows: List[SparePartReceiptLine] = []
        for idx, line in enumerate(lines, start=1):
            part = await SparePart.filter(
                tenant_id=tenant_id,
                id=line.spare_part_id,
                deleted_at__isnull=True,
            ).first()
            if not part:
                raise NotFoundError(f"备件不存在: {line.spare_part_id}")
            payload = dict(
                tenant_id=tenant_id,
                receipt_id=receipt_id,
                line_no=idx,
                spare_part_id=part.id,
                spare_part_uuid=part.uuid,
                part_no=part.part_no,
                part_name=part.part_name,
                quantity=line.quantity,
                warehouse_location=line.warehouse_location or "默认库位",
                unit=part.unit,
                remark=line.remark,
            )
            apply_create_audit(payload, current_user)
            created_rows.append(await SparePartReceiptLine.create(**payload))
        return created_rows

    async def _apply_stock(
        self,
        tenant_id: int,
        receipt_id: int,
        lines: List[SparePartReceiptLine] | List[SparePartReceiptLineInput],
        *,
        reversal: bool,
        operator_id: Optional[int],
        operator_name: Optional[str],
    ) -> None:
        service = SparePartService()
        for line in lines:
            quantity = abs(int(line.quantity))
            await service.adjust_stock(
                tenant_id=tenant_id,
                spare_part_id=int(line.spare_part_id),
                quantity=-quantity if reversal else quantity,
                operation_type="入库冲销" if reversal else "入库",
                warehouse_location=line.warehouse_location or "默认库位",
                rel_type="spare_part_receipt",
                rel_id=receipt_id,
                operator_id=operator_id,
                operator_name=operator_name,
                remark=getattr(line, "remark", None),
            )

    async def create(
        self,
        tenant_id: int,
        data: SparePartReceiptCreate,
        *,
        operator_id: Optional[int] = None,
        operator_name: Optional[str] = None,
        current_user: Optional[User] = None,
    ) -> SparePartReceipt:
        if not data.lines:
            raise ValidationError("入库明细不能为空")
        receipt_no = await _generate_receipt_no(tenant_id)
        async with in_transaction():
            payload = dict(
                tenant_id=tenant_id,
                receipt_no=receipt_no,
                receipt_date=data.receipt_date or resolve_business_datetime().date(),
                supplier_name=data.supplier_name,
                reference_no=data.reference_no,
                remark=data.remark,
            )
            apply_create_audit(payload, current_user)
            header = await SparePartReceipt.create(**payload)
            lines = await self._replace_lines(tenant_id, header.id, data.lines, current_user)
            await self._apply_stock(
                tenant_id,
                header.id,
                lines,
                reversal=False,
                operator_id=operator_id,
                operator_name=operator_name,
            )
        return header

    async def get(self, tenant_id: int, row_id: int) -> SparePartReceipt:
        row = await SparePartReceipt.filter(
            tenant_id=tenant_id,
            id=row_id,
            deleted_at__isnull=True,
        ).first()
        if not row:
            raise NotFoundError(f"备件入库单不存在: {row_id}")
        return row

    async def list(
        self,
        tenant_id: int,
        skip: int,
        limit: int,
        keyword: Optional[str] = None,
        search: Optional[str] = None,
        order_by: Optional[str] = None,
        receipt_start_date: Optional[str] = None,
        receipt_end_date: Optional[str] = None,
        created_start_date: Optional[str] = None,
        created_end_date: Optional[str] = None,
        updated_start_date: Optional[str] = None,
        updated_end_date: Optional[str] = None,
    ) -> tuple[List[SparePartReceipt], int]:
        from apps.kuaizhizao.services.equipment_list_core import (
            apply_equipment_created_date_range,
            apply_equipment_document_date_range,
            apply_equipment_keyword_filter,
            apply_equipment_updated_date_range,
            pick_search_keyword,
            resolve_equipment_list_order_by,
        )

        qs = SparePartReceipt.filter(tenant_id=tenant_id, deleted_at__isnull=True)
        qs = apply_equipment_keyword_filter(
            qs,
            pick_search_keyword(keyword, search),
            ["receipt_no", "supplier_name", "reference_no", "remark"],
        )
        qs = apply_equipment_document_date_range(
            qs,
            date_field="receipt_date",
            start_date=receipt_start_date,
            end_date=receipt_end_date,
        )
        qs = apply_equipment_created_date_range(
            qs,
            start_date=created_start_date,
            end_date=created_end_date,
        )
        qs = apply_equipment_updated_date_range(
            qs,
            start_date=updated_start_date,
            end_date=updated_end_date,
        )
        total = await qs.count()
        order_clause = resolve_equipment_list_order_by(
            order_by,
            SPARE_PART_RECEIPT_SORTABLE_FIELDS,
            "-created_at",
        )
        rows = await qs.order_by(order_clause).offset(skip).limit(limit)
        return rows, total

    async def update(
        self,
        tenant_id: int,
        row_id: int,
        data: SparePartReceiptUpdate,
        *,
        operator_id: Optional[int] = None,
        operator_name: Optional[str] = None,
        current_user: Optional[User] = None,
    ) -> SparePartReceipt:
        row = await self.get(tenant_id, row_id)
        payload = data.model_dump(exclude_unset=True)
        lines = payload.pop("lines", None)
        async with in_transaction():
            if lines is not None:
                if not lines:
                    raise ValidationError("入库明细不能为空")
                old_lines = await self._load_lines(tenant_id, row.id)
                await self._apply_stock(
                    tenant_id,
                    row.id,
                    old_lines,
                    reversal=True,
                    operator_id=operator_id,
                    operator_name=operator_name,
                )
            for key, value in payload.items():
                setattr(row, key, value)
            apply_update_audit(row, current_user)
            await row.save()
            if lines is not None:
                new_lines = await self._replace_lines(tenant_id, row.id, lines, current_user)
                await self._apply_stock(
                    tenant_id,
                    row.id,
                    new_lines,
                    reversal=False,
                    operator_id=operator_id,
                    operator_name=operator_name,
                )
        return row

    async def delete(
        self,
        tenant_id: int,
        row_id: int,
        *,
        operator_id: Optional[int] = None,
        operator_name: Optional[str] = None,
        current_user: Optional[User] = None,
    ) -> None:
        row = await self.get(tenant_id, row_id)
        lines = await self._load_lines(tenant_id, row.id)
        async with in_transaction():
            await self._apply_stock(
                tenant_id,
                row.id,
                lines,
                reversal=True,
                operator_id=operator_id,
                operator_name=operator_name,
            )
            row.deleted_at = resolve_business_datetime()
            apply_update_audit(row, current_user)
            await row.save()

"""工序委外：产品级发料与确认后开工。

工序委外只是把产品交给委外方加工：发料不展开 BOM 子件、不选仓库 / 库位 / 批号、不扣库存，
发料单行记产品本身（warehouse_id 为空是产品级发料行的判别口径），已发数量按产品数量累加。
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Optional, Tuple

from tortoise.transactions import in_transaction

from apps.kuaizhizao.models.outsource_order import OutsourceOrder
from apps.kuaizhizao.models.outsource_work_order import (
    OutsourceMaterialIssue,
    OutsourceMaterialIssueItem,
)
from apps.kuaizhizao.models.work_order import WorkOrder
from apps.kuaizhizao.models.work_order_operation import WorkOrderOperation
from apps.kuaizhizao.schemas.outsource_work_order import (
    OutsourceMaterialIssueBatchCreate,
    OutsourceMaterialIssueBatchResponse,
    OutsourceMaterialIssuePreviewResponse,
)
from apps.kuaizhizao.services.document_action_policy.outsource_order import assert_outsource_order_push_issue
# 产品级发料行口径见 outsource_issue_lines.is_product_issue_line：记产品本身且不选仓库
from apps.kuaizhizao.services.outsource_material_issue_service import (
    OutsourceMaterialIssueService,
    derive_issue_totals,
    issue_header_compat_fields,
    supplier_snapshot_fields,
)
from apps.kuaizhizao.services.outsource_order_batch_quantity import (
    compute_issued_batch_quantity,
    resolve_outsource_suggested_issue_batch_quantity,
)
from core.utils.timezone_utils import resolve_business_datetime
from infra.exceptions.exceptions import BusinessLogicError, NotFoundError, ValidationError


class OutsourceOrderIssueBridge:
    async def _load_order_and_work_order(
        self,
        tenant_id: int,
        outsource_order_id: int,
    ) -> Tuple[OutsourceOrder, WorkOrder]:
        oo = await OutsourceOrder.filter(
            tenant_id=tenant_id,
            id=outsource_order_id,
            deleted_at__isnull=True,
        ).first()
        if not oo:
            raise NotFoundError(f"工序委外单不存在: {outsource_order_id}")
        assert_outsource_order_push_issue(oo)
        work_order = await WorkOrder.filter(
            tenant_id=tenant_id,
            id=int(oo.work_order_id),
            deleted_at__isnull=True,
        ).first()
        if not work_order or not work_order.product_id:
            raise BusinessLogicError("工单或产品不存在，无法生成发料预览")
        return oo, work_order

    async def _resolve_quantities(
        self,
        tenant_id: int,
        oo: OutsourceOrder,
        work_order: WorkOrder,
    ) -> Tuple[Decimal, Decimal, Decimal]:
        """(委外数量, 已发数量, 待发数量)：已发 = 历史子件折算 + 产品级发料合计。"""
        out_qty = Decimal(str(oo.outsource_quantity or 0))
        if out_qty <= 0:
            raise ValidationError("委外数量无效")
        issued_batch = await compute_issued_batch_quantity(
            tenant_id, oo, work_order=work_order
        )
        pending_batch = max(Decimal("0"), out_qty - issued_batch)
        return out_qty, issued_batch, pending_batch

    async def get_issue_preview(
        self,
        tenant_id: int,
        outsource_order_id: int,
    ) -> OutsourceMaterialIssuePreviewResponse:
        oo, work_order = await self._load_order_and_work_order(tenant_id, outsource_order_id)
        out_qty, issued_batch, pending_batch = await self._resolve_quantities(
            tenant_id, oo, work_order
        )
        suggested_batch = await resolve_outsource_suggested_issue_batch_quantity(
            tenant_id,
            oo,
            work_order=work_order,
            issued_batch=issued_batch,
        )
        return OutsourceMaterialIssuePreviewResponse(
            outsource_order_id=int(oo.id),
            outsource_order_code=str(oo.code or ""),
            product_name=str(work_order.product_name or ""),
            supplier_code=str(oo.supplier_code or "") or None,
            supplier_name=str(oo.supplier_name or "") or None,
            planned_start_date=oo.planned_start_date,
            planned_end_date=oo.planned_end_date,
            quantity=out_qty,
            issued_batch_quantity=issued_batch,
            pending_batch_quantity=pending_batch,
            suggested_batch_quantity=suggested_batch,
            lines=[],
            message=None,
            allow_manual_lines=False,
        )

    async def create_issues_batch(
        self,
        tenant_id: int,
        outsource_order_id: int,
        batch: OutsourceMaterialIssueBatchCreate,
        created_by: int,
    ) -> OutsourceMaterialIssueBatchResponse:
        oo, work_order = await self._load_order_and_work_order(tenant_id, outsource_order_id)

        if batch.lines:
            raise ValidationError("工序委外发料只填本次产品数量，不再发物料明细")
        qty = Decimal(str(batch.quantity or 0))
        if qty <= 0:
            raise ValidationError("请填写本次发料数量")

        # 发料与开工同一事务：失败则已发数量与开工状态都不变
        async with in_transaction():
            locked_oo = await OutsourceOrder.filter(
                tenant_id=tenant_id,
                id=int(outsource_order_id),
                deleted_at__isnull=True,
            ).select_for_update().first()
            if not locked_oo:
                raise NotFoundError(f"工序委外单不存在: {outsource_order_id}")
            assert_outsource_order_push_issue(locked_oo)

            _, _, pending_batch = await self._resolve_quantities(tenant_id, locked_oo, work_order)
            if qty > pending_batch:
                raise ValidationError(
                    f"本次发料数量({qty})超过待发数量({pending_batch})"
                )

            issue = await self._create_product_issue_doc(
                tenant_id,
                locked_oo,
                work_order,
                quantity=qty,
                batch=batch,
                created_by=created_by,
            )
            await self._apply_execution_start(tenant_id, locked_oo, updated_by=created_by)

        issue_svc = OutsourceMaterialIssueService()
        saved_rows = await OutsourceMaterialIssueItem.filter(
            tenant_id=tenant_id, issue_id=int(issue.id), deleted_at__isnull=True
        ).order_by("line_no", "id").all()
        response = issue_svc._response_for(issue, saved_rows)
        return OutsourceMaterialIssueBatchResponse(created_count=1, issues=[response])

    async def _create_product_issue_doc(
        self,
        tenant_id: int,
        oo: OutsourceOrder,
        work_order: WorkOrder,
        *,
        quantity: Decimal,
        batch: OutsourceMaterialIssueBatchCreate,
        created_by: int,
    ) -> OutsourceMaterialIssue:
        """写下一张产品级发料单：单行记产品本身，无仓库 / 库位 / 批号，不扣库存。"""
        issue_svc = OutsourceMaterialIssueService()
        user_info = await issue_svc.get_user_info(created_by)

        from apps.master_data.models.material import Material

        product = await Material.filter(
            tenant_id=tenant_id, id=int(work_order.product_id), deleted_at__isnull=True
        ).first()
        unit = str(getattr(product, "base_unit", None) or "个") if product else "个"

        code = str(batch.code or "").strip()[:50] or None
        if code:
            existing = await OutsourceMaterialIssue.filter(
                tenant_id=tenant_id, code=code, deleted_at__isnull=True
            ).first()
            if existing:
                raise ValidationError(f"委外发料单编码 {code} 已存在")
        else:
            code = await issue_svc._next_issue_code(tenant_id)

        now = resolve_business_datetime(batch.issued_at)
        issued_by = (
            int(batch.issued_by)
            if getattr(batch, "issued_by", None) and int(batch.issued_by) > 0
            else created_by
        )
        issued_by_name = (
            str(getattr(batch, "issued_by_name", None) or "").strip() or user_info["name"]
        )
        department = {"department_id": None, "department_name": None}
        if batch.department_id:
            from apps.kuaizhizao.utils.document_staff_snapshot import snapshot_department_field

            department = await snapshot_department_field(batch.department_id)

        line = OutsourceMaterialIssueItem(
            tenant_id=tenant_id,
            line_no=1,
            material_id=int(work_order.product_id),
            material_code=str(work_order.product_code or "").strip(),
            material_name=str(work_order.product_name or "").strip(),
            material_spec=str(getattr(work_order, "product_spec", None) or "") or None,
            material_model=None,
            material_unit=unit,
            quantity=quantity,
            warehouse_id=None,
            warehouse_name=None,
        )
        totals = derive_issue_totals([line])
        issue = await OutsourceMaterialIssue.create(
            tenant_id=tenant_id,
            uuid=str(uuid.uuid4()),
            code=code,
            outsource_order_id=int(oo.id),
            outsource_order_code=str(oo.code or ""),
            **issue_header_compat_fields(line),
            quantity=totals["quantity"],
            **supplier_snapshot_fields(oo),
            department_id=department["department_id"],
            department_name=department["department_name"],
            status="completed",
            issued_at=now,
            issued_by=issued_by,
            issued_by_name=issued_by_name,
            remarks=batch.remarks,
            attachments=batch.attachments,
            created_by=created_by,
            created_by_name=user_info["name"],
        )
        line.issue_id = int(issue.id)
        await line.save()
        return issue

    async def auto_issue_pending(
        self,
        tenant_id: int,
        outsource_order_id: int,
        created_by: int,
    ) -> OutsourceMaterialIssueBatchResponse:
        """一键发完剩余待发数量（产品口径），并开工。"""
        preview = await self.get_issue_preview(tenant_id, outsource_order_id)
        pending = Decimal(str(preview.pending_batch_quantity or 0))
        if pending <= 0:
            raise BusinessLogicError("没有待发数量，无法工序发料")
        oo = await OutsourceOrder.filter(
            tenant_id=tenant_id,
            id=outsource_order_id,
            deleted_at__isnull=True,
        ).first()
        if not oo:
            raise NotFoundError(f"工序委外单不存在: {outsource_order_id}")
        batch = OutsourceMaterialIssueBatchCreate(
            outsource_order_id=int(oo.id),
            outsource_order_code=str(oo.code or ""),
            quantity=pending,
        )
        return await self.create_issues_batch(tenant_id, outsource_order_id, batch, created_by)

    async def _apply_execution_start(
        self,
        tenant_id: int,
        oo: OutsourceOrder,
        *,
        updated_by: int,
    ) -> None:
        now = resolve_business_datetime()
        if str(oo.status or "").strip() == "released":
            oo.status = "in_progress"
            if not oo.actual_start_date:
                oo.actual_start_date = now
        elif not oo.actual_start_date:
            oo.actual_start_date = now
        oo.updated_by = updated_by
        await oo.save()

        op = await WorkOrderOperation.filter(
            tenant_id=tenant_id,
            id=int(oo.work_order_operation_id),
            deleted_at__isnull=True,
        ).first()
        if not op:
            return
        if not op.actual_start_date:
            op.actual_start_date = now
        st = str(op.status or "").strip().lower()
        if st in ("pending", "assigned", "", "待开始", "已派工"):
            op.status = "in_progress"
        await op.save()

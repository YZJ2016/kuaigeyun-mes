"""
委外退料业务服务模块

供应商退回未使用的委外发料原料，增加库存。
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional

from tortoise import Tortoise
from tortoise.queryset import Q
from tortoise.transactions import in_transaction

from apps.common.base_service import AppBaseService
from apps.kuaizhizao.models.outsource_work_order import (
    OutsourceMaterialIssue,
    OutsourceMaterialReturn,
    OutsourceWorkOrder,
)
from apps.kuaizhizao.schemas.outsource_work_order import (
    OutsourceMaterialReturnCreate,
    OutsourceMaterialReturnPreviewLine,
    OutsourceMaterialReturnPreviewResponse,
    OutsourceMaterialReturnResponse,
)
from apps.kuaizhizao.services.outsource_issue_lines import (
    load_lines_by_issue_ids,
    sum_lines_by_material,
)
from infra.exceptions.exceptions import NotFoundError, ValidationError
from loguru import logger
from core.utils.timezone_utils import resolve_business_datetime, today_site_str


class OutsourceMaterialReturnService(AppBaseService[OutsourceMaterialReturn]):
    def __init__(self):
        super().__init__(OutsourceMaterialReturn)

    async def _sum_returns_by_issue(
        self,
        tenant_id: int,
        issue_ids: List[int],
    ) -> Dict[int, Dict[int, Decimal]]:
        """各发料单里各物料的已退数量 {发料单ID: {物料ID: 已退数量}}。

        发料单是多行单据，退料单按「发料单 + 物料」挂：同一发料单里同物料的多行（多批号）合并算可退量。
        """
        if not issue_ids:
            return {}
        rows = await OutsourceMaterialReturn.filter(
            tenant_id=tenant_id,
            outsource_material_issue_id__in=issue_ids,
            deleted_at__isnull=True,
            status="completed",
        ).values("outsource_material_issue_id", "material_id", "quantity")
        totals: Dict[int, Dict[int, Decimal]] = {}
        for row in rows:
            iid = int(row["outsource_material_issue_id"] or 0)
            if iid <= 0:
                continue
            mid = int(row["material_id"] or 0)
            by_material = totals.setdefault(iid, {})
            by_material[mid] = by_material.get(mid, Decimal("0")) + Decimal(str(row["quantity"] or 0))
        return totals

    async def get_return_preview(
        self,
        tenant_id: int,
        outsource_work_order_id: int,
    ) -> OutsourceMaterialReturnPreviewResponse:
        owo = await OutsourceWorkOrder.filter(
            tenant_id=tenant_id,
            id=outsource_work_order_id,
            deleted_at__isnull=True,
        ).first()
        if not owo:
            raise NotFoundError(f"委外工单ID {outsource_work_order_id} 不存在")

        from apps.kuaizhizao.services.document_action_policy.outsource_work_order import (
            assert_outsource_work_order_capability,
        )

        assert_outsource_work_order_capability(owo, "push_outsource_material_return")

        issues = await OutsourceMaterialIssue.filter(
            tenant_id=tenant_id,
            outsource_work_order_id=outsource_work_order_id,
            deleted_at__isnull=True,
            status="completed",
        ).order_by("-created_at").all()

        # 已发数量读发料明细行，按「发料单 + 物料」汇总
        lines_by_issue = await load_lines_by_issue_ids(
            tenant_id, [int(issue.id) for issue in issues]
        )
        returned_by_issue = await self._sum_returns_by_issue(
            tenant_id, [int(i.id) for i in issues if i.id]
        )

        lines: List[OutsourceMaterialReturnPreviewLine] = []
        for issue in issues:
            issue_lines = lines_by_issue.get(int(issue.id), [])
            returned_by_material = returned_by_issue.get(int(issue.id), {})
            for mid, issued in sum_lines_by_material(issue_lines).items():
                returned = returned_by_material.get(mid, Decimal("0"))
                returnable = max(Decimal("0"), issued - returned)
                if returnable <= 0:
                    continue
                first = next(row for row in issue_lines if int(row.material_id) == mid)
                lines.append(
                    OutsourceMaterialReturnPreviewLine(
                        issue_id=int(issue.id),
                        issue_code=issue.code,
                        material_id=mid,
                        material_code=first.material_code,
                        material_name=first.material_name,
                        unit=first.material_unit,
                        issued_quantity=issued,
                        returned_quantity=returned,
                        returnable_quantity=returnable,
                    )
                )

        message = None
        if not lines:
            message = "该委外工单暂无可退料的发料明细"

        return OutsourceMaterialReturnPreviewResponse(
            outsource_work_order_id=owo.id,
            outsource_work_order_code=owo.code,
            lines=lines,
            message=message,
        )

    async def _validate_return_quantity(
        self,
        tenant_id: int,
        return_data: OutsourceMaterialReturnCreate,
    ) -> None:
        if return_data.outsource_material_issue_id:
            issue = await OutsourceMaterialIssue.filter(
                tenant_id=tenant_id,
                id=return_data.outsource_material_issue_id,
                outsource_work_order_id=return_data.outsource_work_order_id,
                deleted_at__isnull=True,
                status="completed",
            ).first()
            if not issue:
                raise NotFoundError(f"委外发料单ID {return_data.outsource_material_issue_id} 不存在")
            # 该物料在这张发料单里各行的发料合计
            issue_lines = (await load_lines_by_issue_ids(tenant_id, [int(issue.id)])).get(
                int(issue.id), []
            )
            issued = Decimal("0")
            for row in issue_lines:
                if int(row.material_id) == int(return_data.material_id):
                    issued += Decimal(str(row.quantity or 0))
            if not issue_lines or issued <= 0:
                raise ValidationError("退料物料与发料单物料不一致")
            returned_map = await self._sum_returns_by_issue(tenant_id, [int(issue.id)])
            returned = returned_map.get(int(issue.id), {}).get(int(return_data.material_id), Decimal("0"))
            returnable = issued - returned
            if return_data.quantity > returnable:
                raise ValidationError(f"退料数量不能超过可退数量 {returnable}")
            return

        preview = await self.get_return_preview(tenant_id, return_data.outsource_work_order_id)
        total_returnable = sum(
            (line.returnable_quantity for line in preview.lines if int(line.material_id) == int(return_data.material_id)),
            Decimal("0"),
        )
        if total_returnable <= 0:
            raise ValidationError("该物料在该委外工单下无可退数量")
        if return_data.quantity > total_returnable:
            raise ValidationError(f"退料数量不能超过可退数量 {total_returnable}")

    async def create_material_return(
        self,
        tenant_id: int,
        return_data: OutsourceMaterialReturnCreate,
        created_by: int,
    ) -> OutsourceMaterialReturnResponse:
        async with in_transaction():
            conn = Tortoise.get_connection("default")
            await conn.execute_query("SET LOCAL lock_timeout = '8000'")
            owo = await OutsourceWorkOrder.filter(
                tenant_id=tenant_id,
                id=return_data.outsource_work_order_id,
                deleted_at__isnull=True,
            ).select_for_update().first()
            if not owo:
                raise NotFoundError(f"委外工单ID {return_data.outsource_work_order_id} 不存在")

            from apps.kuaizhizao.services.document_action_policy.outsource_work_order import (
                assert_outsource_work_order_capability,
            )

            assert_outsource_work_order_capability(owo, "push_outsource_material_return")

            if return_data.quantity <= 0:
                raise ValidationError("退料数量必须大于 0")

            await self._validate_return_quantity(tenant_id, return_data)

            code = return_data.code
            if not code:
                today = today_site_str()
                existing_codes = await OutsourceMaterialReturn.filter(
                    tenant_id=tenant_id,
                    code__startswith=f"OMR-{today}",
                    deleted_at__isnull=True,
                ).order_by("-code").limit(1).values_list("code", flat=True)
                if existing_codes:
                    last_code = existing_codes[0]
                    last_seq = int(last_code.split("-")[-1]) if last_code.split("-")[-1].isdigit() else 0
                    seq = last_seq + 1
                else:
                    seq = 1
                code = f"OMR-{today}-{seq:04d}"
            else:
                existing = await OutsourceMaterialReturn.filter(
                    tenant_id=tenant_id,
                    code=code,
                    deleted_at__isnull=True,
                ).first()
                if existing:
                    raise ValidationError(f"委外退料单编码 {code} 已存在")

            user_info = await self.get_user_info(created_by)
            resolved_returned_at = resolve_business_datetime(getattr(return_data, "returned_at", None))
            resolved_returned_by = (
                int(return_data.returned_by)
                if getattr(return_data, "returned_by", None) and int(return_data.returned_by) > 0
                else created_by
            )
            resolved_returned_by_name = (
                str(getattr(return_data, "returned_by_name", None) or "").strip() or user_info["name"]
            )
            material_return = await OutsourceMaterialReturn.create(
                tenant_id=tenant_id,
                uuid=str(uuid.uuid4()),
                code=code,
                outsource_work_order_id=return_data.outsource_work_order_id,
                outsource_work_order_code=return_data.outsource_work_order_code,
                outsource_material_issue_id=return_data.outsource_material_issue_id,
                material_id=return_data.material_id,
                material_code=return_data.material_code,
                material_name=return_data.material_name,
                quantity=return_data.quantity,
                unit=return_data.unit,
                warehouse_id=return_data.warehouse_id,
                warehouse_name=return_data.warehouse_name,
                location_id=return_data.location_id,
                batch_number=return_data.batch_number,
                status="completed",
                returned_at=resolved_returned_at,
                returned_by=resolved_returned_by,
                returned_by_name=resolved_returned_by_name,
                remarks=return_data.remarks,
                attachments=return_data.attachments,
                created_by=created_by,
                created_by_name=user_info["name"],
            )

            owo.issued_quantity = max(
                Decimal("0"),
                (owo.issued_quantity or Decimal("0")) - return_data.quantity,
            )
            await owo.save()

            from apps.kuaizhizao.services.inventory_service import InventoryService

            await InventoryService.increase_stock(
                tenant_id=tenant_id,
                material_id=return_data.material_id,
                quantity=return_data.quantity,
                warehouse_id=return_data.warehouse_id,
                batch_no=return_data.batch_number,
                source_type="outsource_material_return",
                source_doc_id=material_return.id,
                source_doc_code=code,
                movement_type="other_inbound",
                to_warehouse_id=return_data.warehouse_id,
                operator_id=created_by,
                operator_name=user_info["name"],
            )

            logger.info(f"创建委外退料单成功: {code}")
            await material_return.refresh_from_db()
            return OutsourceMaterialReturnResponse.model_validate(material_return)

    async def list_material_returns(
        self,
        tenant_id: int,
        skip: int = 0,
        limit: int = 100,
        outsource_work_order_id: Optional[int] = None,
        status: Optional[str] = None,
        status_in: Optional[str] = None,
        keyword: Optional[str] = None,
    ) -> List[OutsourceMaterialReturnResponse]:
        query = Q(tenant_id=tenant_id, deleted_at__isnull=True)
        if outsource_work_order_id:
            query &= Q(outsource_work_order_id=outsource_work_order_id)
        from core.utils.list_query_csv import resolve_single_or_in

        status_values = resolve_single_or_in(status, status_in)
        if len(status_values) == 1:
            query &= Q(status=status_values[0])
        elif len(status_values) > 1:
            query &= Q(status__in=status_values)
        if keyword:
            query &= Q(code__icontains=keyword) | Q(material_name__icontains=keyword)

        rows = await OutsourceMaterialReturn.filter(query).order_by("-created_at").offset(skip).limit(limit).all()
        from apps.kuaizhizao.services.document_action_policy.enricher import enrich_inbound_hub_list_capabilities
        from apps.kuaizhizao.services.outsource_material_receipt_service import (
            enrich_outsource_docs_with_supplier,
        )
        responses = [OutsourceMaterialReturnResponse.model_validate(row) for row in rows]
        item_counts = {int(r.id): 1 for r in rows}
        item_previews = {
            int(r.id): [{"material_name": getattr(r, "material_name", None)}]
            for r in rows
            if str(getattr(r, "material_name", "") or "").strip()
        }
        responses = enrich_inbound_hub_list_capabilities(
            rows,
            responses,
            "outsource_material_return",
            item_counts=item_counts,
            item_previews=item_previews,
            quantity_units={
                int(r.id): (str(getattr(r, "unit", None) or "").strip() or None)
                for r in rows
            },
        )
        from apps.kuaizhizao.services.document_lifecycle_service import get_production_return_lifecycle

        for row, resp in zip(rows, responses):
            resp.lifecycle = get_production_return_lifecycle(row, milestones=[])
        return await enrich_outsource_docs_with_supplier(tenant_id, rows, responses)

    async def get_material_return(
        self,
        tenant_id: int,
        return_id: int,
    ) -> OutsourceMaterialReturnResponse:
        row = await OutsourceMaterialReturn.filter(
            tenant_id=tenant_id,
            id=return_id,
            deleted_at__isnull=True,
        ).first()
        if not row:
            raise NotFoundError(f"委外退料单ID {return_id} 不存在")
        from apps.kuaizhizao.services.document_lifecycle_service import get_production_return_lifecycle

        resp = OutsourceMaterialReturnResponse.model_validate(row)
        resp.lifecycle = get_production_return_lifecycle(row)
        return resp

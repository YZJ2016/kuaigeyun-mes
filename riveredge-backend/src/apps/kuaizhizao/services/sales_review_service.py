"""
订单评审服务：CRUD、下达/撤回、部门意见、驳回、下推销售订单。
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional

from loguru import logger
from tortoise.expressions import Q
from tortoise.transactions import in_transaction

from apps.common.audit_actor import (
    apply_create_audit,
    apply_update_audit,
    operator_name_from_user,
)
from apps.common.base_service import AppBaseService
from apps.kuaizhizao.models.sales_review import SalesReview
from apps.kuaizhizao.models.sales_review_dept_opinion import SalesReviewDeptOpinion
from apps.kuaizhizao.models.sales_review_item import SalesReviewItem
from apps.kuaizhizao.schemas.sales_review import (
    SALES_REVIEW_DEPT_CODES,
    SalesReviewCreate,
    SalesReviewDeptPlanItem,
    SalesReviewDeptOpinionResponse,
    SalesReviewDeptOpinionSubmit,
    SalesReviewItemCreate,
    SalesReviewItemResponse,
    SalesReviewListEnvelope,
    SalesReviewListItem,
    SalesReviewListLinePreview,
    SalesReviewPushPreview,
    SalesReviewPushResult,
    SalesReviewResponse,
    SalesReviewUpdate,
)
from core.utils.timezone_utils import resolve_business_datetime, to_site_date
from apps.kuaizhizao.services.kuaizhizao_data_scope import (
    SALES_REVIEW_SCOPE_RESOURCE,
    apply_kuaizhizao_list_scope,
    assert_kuaizhizao_row_visible,
)
from apps.kuaizhizao.utils.document_line_material_snapshot import (
    partner_snapshot_fields_from_source_line,
    snapshot_kwargs_for_orm,
)
from apps.kuaizhizao.utils.document_staff_snapshot import resolve_department_snapshot
from apps.kuaizhizao.utils.material_dual_quantity_utils import (
    document_line_dual_quantity_for_push,
    document_line_dual_quantity_write_kwargs,
)
from apps.kuaizhizao.utils.sales_price_amount import stored_sales_line_amount
from infra.exceptions.exceptions import BusinessLogicError, NotFoundError, ValidationError
from infra.models.user import User

EDITABLE_STATUSES = frozenset({"draft", "rejected"})
SALES_REVIEW_SORTABLE_FIELDS = frozenset(
    {
        "id",
        "review_code",
        "customer_name",
        "project_name",
        "status",
        "review_date",
        "delivery_date",
        "created_at",
        "updated_at",
        "total_amount",
    }
)

# 评审紧急程度存 low / normal / high（早期另有 urgent）；订单优先级四档一一对应，normal 不必映射
_REVIEW_URGENCY_TO_ORDER_PRIORITY = {"low": "low", "high": "high", "urgent": "urgent"}


def order_priority_from_review_urgency(urgency: Optional[str]) -> str:
    """订单评审紧急程度 → 销售订单优先级（评审的「高」不能降成订单的「正常」）。"""
    key = str(urgency or "").strip().lower()
    return _REVIEW_URGENCY_TO_ORDER_PRIORITY.get(key, "normal")

def _audit_update_kwargs(user: User) -> Dict[str, Any]:
    """filter().update 用：写入 updated_by + updated_by_name。"""
    return {
        "updated_by": int(user.id),
        "updated_by_name": operator_name_from_user(user),
    }



class SalesReviewService(AppBaseService):
    @staticmethod
    def _dept_display_order(code: str) -> int:
        try:
            return SALES_REVIEW_DEPT_CODES.index(code)
        except ValueError:
            return len(SALES_REVIEW_DEPT_CODES) + 1

    async def _normalize_review_dept_plan(
        self,
        tenant_id: int,
        raw_plan: Optional[List[Any]],
        *,
        require_non_empty: bool,
    ) -> List[Dict[str, Any]]:
        if not raw_plan:
            if require_non_empty:
                raise ValidationError("须至少指定一个评审部门及评审人")
            return []
        seen: set[str] = set()
        normalized: List[Dict[str, Any]] = []
        for entry in raw_plan:
            if isinstance(entry, SalesReviewDeptPlanItem):
                code = (entry.dept_code or "").strip().lower()
                reviewer_id = int(entry.assigned_reviewer_id)
                reviewer_name = (entry.assigned_reviewer_name or "").strip() or None
            elif isinstance(entry, dict):
                code = str(entry.get("dept_code") or "").strip().lower()
                reviewer_id = int(entry.get("assigned_reviewer_id") or 0)
                reviewer_name = str(entry.get("assigned_reviewer_name") or "").strip() or None
            else:
                raise ValidationError("评审部门计划格式无效")
            if not code:
                raise ValidationError("评审部门不能为空")
            if code not in SALES_REVIEW_DEPT_CODES:
                raise ValidationError(f"未知评审部门: {code}")
            if code in seen:
                raise ValidationError(f"评审部门重复: {code}")
            seen.add(code)
            if reviewer_id <= 0:
                raise ValidationError(f"部门「{code}」须指定评审人")
            reviewer = await User.get_or_none(
                id=reviewer_id, tenant_id=tenant_id, deleted_at__isnull=True
            )
            if not reviewer:
                raise ValidationError(f"部门「{code}」指定评审人不存在")
            name = reviewer_name or await self.get_user_name(reviewer_id)
            normalized.append(
                {
                    "dept_code": code,
                    "assigned_reviewer_id": reviewer_id,
                    "assigned_reviewer_name": name,
                }
            )
        normalized.sort(key=lambda x: self._dept_display_order(x["dept_code"]))
        if require_non_empty and not normalized:
            raise ValidationError("须至少指定一个评审部门及评审人")
        return normalized

    def _parse_stored_dept_plan(self, raw: Any) -> List[SalesReviewDeptPlanItem]:
        if not raw or not isinstance(raw, list):
            return []
        out: List[SalesReviewDeptPlanItem] = []
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            code = str(entry.get("dept_code") or "").strip().lower()
            rid = entry.get("assigned_reviewer_id")
            if not code or rid is None:
                continue
            out.append(
                SalesReviewDeptPlanItem(
                    dept_code=code,
                    assigned_reviewer_id=int(rid),
                    assigned_reviewer_name=entry.get("assigned_reviewer_name"),
                )
            )
        out.sort(key=lambda x: self._dept_display_order(x.dept_code))
        return out

    async def _generate_review_code(self, tenant_id: int, review_date: Optional[date]) -> str:
        from core.config.code_rule_pages import get_canonical_rule_code
        from core.services.business.code_generation_service import CodeGenerationService
        from core.utils.timezone_utils import to_api_isoformat

        rule_code = get_canonical_rule_code("kuaizhizao-sales-review")
        if not rule_code:
            raise ValidationError("合同评审页面未配置编码规则")
        context = {}
        if review_date:
            context["review_date"] = (
                to_api_isoformat(review_date)
                if hasattr(review_date, "isoformat")
                else str(review_date)
            )
        return await CodeGenerationService.generate_code(
            tenant_id=tenant_id,
            rule_code=rule_code,
            context=context or None,
        )

    async def _replace_items(
        self,
        tenant_id: int,
        review_id: int,
        items: List[SalesReviewItemCreate],
        *,
        created_by: Optional[int],
        header_delivery_date: Optional[date] = None,
        price_type: Optional[str] = None,
    ) -> tuple[Decimal, Decimal]:
        await SalesReviewItem.filter(tenant_id=tenant_id, sales_review_id=review_id).delete()

        # 物料行快照：规格/型号取物料主数据；客户料号/品名行上没带时按客户映射补全，下推带入的保留
        review = await SalesReview.get_or_none(id=review_id)
        from apps.kuaizhizao.utils.document_line_material_snapshot import (
            apply_snapshot_to_line_dict,
            resolve_line_material_snapshots,
        )

        snaps = await resolve_line_material_snapshots(
            tenant_id,
            partner_type="customer",
            partner_id=getattr(review, "customer_id", None) if review else None,
            material_ids=[int(it.material_id) for it in items if it.material_id],
        )

        total_qty = Decimal("0")
        total_amt = Decimal("0")
        split_lines: list[dict] = []
        for idx, it in enumerate(items, start=1):
            qty = Decimal(str(it.quantity or 0))
            price = Decimal(str(it.unit_price or 0))
            line_tax = Decimal(str(getattr(it, "tax_rate", 0) or 0))
            # 赠品行：单价归零、行金额为 0，正数单价转作参考价（与合同 / 销售订单行同规则）
            is_gift = bool(getattr(it, "is_gift", False))
            gift_ref = getattr(it, "gift_ref_unit_price", None)
            if is_gift:
                if gift_ref is None and price > 0:
                    gift_ref = price
                price = Decimal("0")
            # 行金额按表头价类落库（含税存价税合计、不含税存未税金额），下推订单口径一致
            amt = stored_sales_line_amount(
                qty, price, line_tax, price_type, is_gift=is_gift
            ).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
            total_qty += qty
            total_amt += amt
            split_lines.append({"total_amount": amt, "tax_rate": line_tax})
            line_snapshot = {
                "material_spec": it.material_spec,
                "material_model": getattr(it, "material_model", None),
                "partner_material_code": getattr(it, "partner_material_code", None),
                "partner_material_name": getattr(it, "partner_material_name", None),
            }
            mid = int(it.material_id or 0)
            if mid > 0 and mid in snaps:
                apply_snapshot_to_line_dict(line_snapshot, snaps[mid])
            await SalesReviewItem.create(
                tenant_id=tenant_id,
                sales_review_id=review_id,
                line_no=idx,
                material_id=it.material_id,
                material_code=it.material_code,
                material_name=it.material_name,
                material_spec=it.material_spec,
                **snapshot_kwargs_for_orm(line_snapshot),
                material_unit=it.material_unit,
                **document_line_dual_quantity_write_kwargs(it),
                quantity=qty,
                unit_price=price,
                tax_rate=line_tax,
                amount=amt,
                is_gift=is_gift,
                gift_ref_unit_price=gift_ref,
                variant_attributes=getattr(it, "variant_attributes", None),
                attachments=it.attachments,
                # 行交期：行没填时以表头交期作默认值并落在行上，下推销售订单只读行
                delivery_date=it.delivery_date or header_delivery_date,
                tech_requirements=it.tech_requirements,
                notes=it.notes,
                created_by=created_by,
            )
        # 未税金额 / 税额：这里是评审行的唯一写入点，落行后同步拆分到表头（折扣前）
        from apps.kuaizhizao.utils.sales_header_amount_split import header_amount_split

        await SalesReview.filter(id=review_id).update(
            **header_amount_split(split_lines, price_type=price_type)
        )
        return total_qty, total_amt

    async def _load_items(self, tenant_id: int, review_id: int) -> List[SalesReviewItemResponse]:
        rows = await SalesReviewItem.filter(
            tenant_id=tenant_id, sales_review_id=review_id
        ).order_by("line_no", "id")
        return [
            SalesReviewItemResponse(
                id=r.id,
                sales_review_id=r.sales_review_id,
                line_no=r.line_no,
                material_id=r.material_id,
                material_code=r.material_code,
                material_name=r.material_name,
                material_spec=r.material_spec,
                material_model=getattr(r, "material_model", None),
                partner_material_code=getattr(r, "partner_material_code", None),
                partner_material_name=getattr(r, "partner_material_name", None),
                material_unit=r.material_unit,
                **document_line_dual_quantity_write_kwargs(r),
                quantity=r.quantity,
                unit_price=r.unit_price,
                tax_rate=r.tax_rate,
                amount=r.amount,
                is_gift=bool(getattr(r, "is_gift", False)),
                gift_ref_unit_price=getattr(r, "gift_ref_unit_price", None),
                variant_attributes=getattr(r, "variant_attributes", None),
                attachments=getattr(r, "attachments", None),
                delivery_date=r.delivery_date,
                tech_requirements=r.tech_requirements,
                notes=r.notes,
            )
            for r in rows
        ]

    async def _load_dept_opinions(
        self, tenant_id: int, review_id: int, review_round: int
    ) -> List[SalesReviewDeptOpinionResponse]:
        if review_round <= 0:
            return []
        rows = await SalesReviewDeptOpinion.filter(
            tenant_id=tenant_id,
            sales_review_id=review_id,
            review_round=review_round,
        ).order_by("id")
        ordered = sorted(rows, key=lambda r: self._dept_display_order(str(r.dept_code or "")))
        return [
            SalesReviewDeptOpinionResponse(
                id=r.id,
                sales_review_id=r.sales_review_id,
                review_round=r.review_round,
                dept_code=r.dept_code,
                result=r.result,
                opinion=r.opinion,
                assigned_reviewer_id=r.assigned_reviewer_id,
                assigned_reviewer_name=r.assigned_reviewer_name,
                reviewed_by=r.reviewed_by,
                reviewed_by_name=r.reviewed_by_name,
                reviewed_at=r.reviewed_at,
            )
            for r in ordered
        ]

    def _to_response(
        self,
        row: SalesReview,
        items: List[SalesReviewItemResponse],
        opinions: List[SalesReviewDeptOpinionResponse],
    ) -> SalesReviewResponse:
        return SalesReviewResponse(
            id=row.id,
            uuid=row.uuid or "",
            tenant_id=row.tenant_id,
            review_code=row.review_code,
            customer_id=row.customer_id,
            customer_code=row.customer_code,
            customer_name=row.customer_name,
            customer_contact=row.customer_contact,
            customer_phone=row.customer_phone,
            project_name=row.project_name,
            review_date=row.review_date,
            delivery_date=row.delivery_date,
            urgency=row.urgency or "normal",
            risk_level=row.risk_level or "medium",
            settlement_method=row.settlement_method,
            payment_cycle=row.payment_cycle,
            delivery_location=row.delivery_location,
            # 未税金额 / 税额：落明细时由行金额拆分汇总到表头
            untaxed_amount=getattr(row, "untaxed_amount", None),
            tax_amount=getattr(row, "tax_amount", None),
            transport_method=row.transport_method,
            material_desc=row.material_desc,
            spec_desc=row.spec_desc,
            process_desc=row.process_desc,
            packaging_req=row.packaging_req,
            production_notes=row.production_notes,
            sales_opinion=row.sales_opinion,
            final_conclusion=row.final_conclusion,
            remarks=row.remarks,
            attachments=row.attachments,
            quotation_id=row.quotation_id,
            quotation_code=row.quotation_code,
            customer_follow_up_id=row.customer_follow_up_id,
            salesman_id=row.salesman_id,
            salesman_name=row.salesman_name,
            department_id=row.department_id,
            department_name=row.department_name,
            price_type=row.price_type,
            currency_code=row.currency_code,
            exchange_rate=row.exchange_rate,
            status=row.status,
            review_round=row.review_round or 0,
            sales_order_id=row.sales_order_id,
            sales_order_code=row.sales_order_code,
            total_quantity=row.total_quantity or Decimal("0"),
            total_amount=row.total_amount or Decimal("0"),
            items=items,
            review_dept_plan=self._parse_stored_dept_plan(row.review_dept_plan),
            dept_opinions=opinions,
            created_at=row.created_at,
            updated_at=row.updated_at,
            created_by=row.created_by,
            updated_by=row.updated_by,
            created_by_name=row.created_by_name,
            updated_by_name=row.updated_by_name,
        )

    async def get(
        self,
        tenant_id: int,
        review_id: int,
        current_user: Optional[User] = None,
    ) -> SalesReviewResponse:
        row = await SalesReview.get_or_none(
            tenant_id=tenant_id, id=review_id, deleted_at__isnull=True
        )
        if not row:
            raise NotFoundError(f"合同评审单不存在: {review_id}")
        if current_user:
            await assert_kuaizhizao_row_visible(
                row,
                tenant_id=tenant_id,
                user=current_user,
                resource=SALES_REVIEW_SCOPE_RESOURCE,
            )
        items = await self._load_items(tenant_id, review_id)
        opinions = await self._load_dept_opinions(tenant_id, review_id, int(row.review_round or 0))
        return self._to_response(row, items, opinions)

    async def list_reviews(
        self,
        tenant_id: int,
        *,
        skip: int = 0,
        limit: int = 50,
        status: Optional[str] = None,
        status_in: Optional[str] = None,
        customer_id: Optional[int] = None,
        keyword: Optional[str] = None,
        order_by: Optional[str] = None,
        pullable_only: Optional[bool] = None,
        include_items: bool = False,
        current_user: Optional[User] = None,
    ) -> SalesReviewListEnvelope:
        qs = SalesReview.filter(tenant_id=tenant_id, deleted_at__isnull=True)
        qs = await apply_kuaizhizao_list_scope(
            qs,
            tenant_id=tenant_id,
            current_user=current_user,
            resource=SALES_REVIEW_SCOPE_RESOURCE,
        )
        from core.utils.list_query_csv import resolve_single_or_in

        status_values = resolve_single_or_in(status, status_in)
        if len(status_values) == 1:
            qs = qs.filter(status=status_values[0])
        elif len(status_values) > 1:
            qs = qs.filter(status__in=status_values)
        if customer_id:
            qs = qs.filter(customer_id=customer_id)
        if pullable_only:
            qs = qs.filter(status="passed", sales_order_id__isnull=True)
        if keyword:
            kw = keyword.strip()
            if kw:
                qs = qs.filter(
                    Q(review_code__icontains=kw)
                    | Q(customer_name__icontains=kw)
                    | Q(project_name__icontains=kw)
                )
        total = await qs.count()
        sort = "-id"
        if order_by:
            field = order_by.lstrip("-")
            if field in SALES_REVIEW_SORTABLE_FIELDS:
                sort = order_by
        rows = await qs.order_by(sort).offset(skip).limit(limit)
        items_by_review: Dict[int, List[SalesReviewListLinePreview]] = {}
        if include_items and rows:
            review_ids = [int(r.id) for r in rows if r.id is not None]
            if review_ids:
                all_lines = (
                    await SalesReviewItem.filter(
                        tenant_id=tenant_id, sales_review_id__in=review_ids
                    )
                    .order_by("sales_review_id", "line_no", "id")
                    .all()
                )
                for line in all_lines:
                    rid = int(line.sales_review_id)
                    items_by_review.setdefault(rid, []).append(
                        SalesReviewListLinePreview(
                            material_name=str(line.material_name or ""),
                            material_code=line.material_code,
                            line_no=line.line_no,
                        )
                    )
        items = [
            SalesReviewListItem(
                id=r.id,
                review_code=r.review_code,
                customer_id=r.customer_id,
                customer_name=r.customer_name,
                project_name=r.project_name,
                status=r.status,
                review_round=r.review_round or 0,
                urgency=r.urgency or "normal",
                risk_level=r.risk_level or "medium",
                delivery_date=r.delivery_date,
                review_date=r.review_date,
                total_quantity=r.total_quantity or Decimal("0"),
                total_amount=r.total_amount or Decimal("0"),
                currency_code=r.currency_code,
                salesman_name=r.salesman_name,
                department_id=r.department_id,
                department_name=r.department_name,
                sales_order_code=r.sales_order_code,
                created_at=r.created_at,
                updated_at=r.updated_at,
                created_by=r.created_by,
                created_by_name=r.created_by_name,
                updated_by=r.updated_by,
                updated_by_name=r.updated_by_name,
                items=items_by_review.get(int(r.id)) if include_items else None,
            )
            for r in rows
        ]
        return SalesReviewListEnvelope(items=items, total=total, skip=skip, limit=limit)

    async def create(
        self, tenant_id: int, data: SalesReviewCreate, current_user: User
    ) -> SalesReviewResponse:
        code = (data.review_code or "").strip()
        if not code:
            code = await self._generate_review_code(tenant_id, data.review_date)
        exists = await SalesReview.filter(
            tenant_id=tenant_id, review_code=code, deleted_at__isnull=True
        ).exists()
        if exists:
            raise BusinessLogicError(f"评审单号已存在: {code}")

        salesman_id = data.salesman_id or current_user.id
        salesman_name = data.salesman_name or await self.get_user_name(salesman_id)
        # 发起部门：传了用部门主数据的名称快照，没传取发起人所在部门、再取业务员所在部门
        department = await resolve_department_snapshot(
            department_id=(
                data.department_id
                if "department_id" in (getattr(data, "model_fields_set", set()) or set())
                else None
            ),
            staff_user_id=current_user.id,
            fallback_user_id=salesman_id,
        )
        dept_plan = await self._normalize_review_dept_plan(
            tenant_id, data.review_dept_plan, require_non_empty=False
        )

        async with in_transaction():
            create_payload: Dict[str, Any] = dict(
                tenant_id=tenant_id,
                review_code=code,
                customer_id=data.customer_id,
                customer_code=data.customer_code,
                customer_name=data.customer_name,
                customer_contact=data.customer_contact,
                customer_phone=data.customer_phone,
                project_name=data.project_name,
                review_date=data.review_date,
                delivery_date=data.delivery_date,
                urgency=data.urgency or "normal",
                risk_level=data.risk_level or "medium",
                settlement_method=data.settlement_method,
                payment_cycle=data.payment_cycle,
                delivery_location=data.delivery_location,
                transport_method=data.transport_method,
                material_desc=data.material_desc,
                spec_desc=data.spec_desc,
                process_desc=data.process_desc,
                packaging_req=data.packaging_req,
                production_notes=data.production_notes,
                sales_opinion=data.sales_opinion,
                final_conclusion=data.final_conclusion,
                remarks=data.remarks,
                attachments=data.attachments,
                quotation_id=data.quotation_id,
                quotation_code=data.quotation_code,
                customer_follow_up_id=data.customer_follow_up_id,
                salesman_id=salesman_id,
                salesman_name=salesman_name,
                department_id=department["department_id"],
                department_name=department["department_name"],
                price_type=data.price_type,
                currency_code=(data.currency_code or "").strip() or None,
                exchange_rate=Decimal(str(data.exchange_rate)),
                status="draft",
                review_round=0,
                review_dept_plan=dept_plan or None,
            )
            apply_create_audit(create_payload, current_user)
            row = await SalesReview.create(**create_payload)
            total_qty, total_amt = await self._replace_items(
                tenant_id,
                row.id,
                data.items,
                created_by=current_user.id,
                header_delivery_date=row.delivery_date,
                price_type=data.price_type,
            )
            await SalesReview.filter(id=row.id).update(
                total_quantity=total_qty, total_amount=total_amt
            )
            row.total_quantity = total_qty
            row.total_amount = total_amt

        await self._finalize_document_flow_after_create(
            tenant_id=tenant_id,
            review_data=data,
            sales_review_id=int(row.id),
            sales_review_code=code,
            project_name=data.project_name,
            created_by=current_user.id,
        )

        return await self.get(tenant_id, row.id)

    async def _finalize_document_flow_after_create(
        self,
        tenant_id: int,
        review_data: SalesReviewCreate,
        sales_review_id: int,
        sales_review_code: str,
        project_name: str,
        created_by: int,
    ) -> None:
        source_type = (getattr(review_data, "document_flow_source_type", None) or "").strip()
        source_id = getattr(review_data, "document_flow_source_id", None)
        if source_type != "quotation" or not source_id:
            return
        from apps.kuaizhizao.services.quotation_service import QuotationService

        await QuotationService().finalize_quotation_after_sales_review_created(
            tenant_id=tenant_id,
            quotation_id=int(source_id),
            sales_review_id=sales_review_id,
            sales_review_code=sales_review_code,
            project_name=project_name,
            created_by=created_by,
        )

    async def update(
        self, tenant_id: int, review_id: int, data: SalesReviewUpdate, current_user: User
    ) -> SalesReviewResponse:
        row = await SalesReview.get_or_none(
            tenant_id=tenant_id, id=review_id, deleted_at__isnull=True
        )
        if not row:
            raise NotFoundError(f"合同评审单不存在: {review_id}")
        await assert_kuaizhizao_row_visible(
            row,
            tenant_id=tenant_id,
            user=current_user,
            resource=SALES_REVIEW_SCOPE_RESOURCE,
        )
        if (row.status or "") not in EDITABLE_STATUSES:
            raise BusinessLogicError("仅草稿或已驳回状态可编辑业务资料与明细")

        payload = data.model_dump(exclude_unset=True)
        items = payload.pop("items", None)
        dept_plan_raw = payload.pop("review_dept_plan", None)
        price_type_changed = "price_type" in payload
        for k, v in payload.items():
            setattr(row, k, v)
        if dept_plan_raw is not None:
            row.review_dept_plan = (
                await self._normalize_review_dept_plan(
                    tenant_id, dept_plan_raw, require_non_empty=False
                )
                or None
            )
        apply_update_audit(row, current_user)
        async with in_transaction():
            if items is not None:
                item_models = [SalesReviewItemCreate(**it) for it in items]
                if not item_models:
                    raise BusinessLogicError("评审单必须至少包含一条明细")
                total_qty, total_amt = await self._replace_items(
                    tenant_id,
                    review_id,
                    item_models,
                    created_by=current_user.id,
                    header_delivery_date=row.delivery_date,
                    price_type=row.price_type,
                )
                row.total_quantity = total_qty
                row.total_amount = total_amt
            elif price_type_changed:
                # 只改价类、未重传明细：存量行金额按新价类重算，表头合计随之更新
                row.total_quantity, row.total_amount = await self._restate_item_amounts(
                    tenant_id, review_id, row.price_type
                )
            await row.save()
        return await self.get(tenant_id, review_id, current_user=current_user)

    async def _restate_item_amounts(
        self, tenant_id: int, review_id: int, price_type: str
    ) -> tuple[Decimal, Decimal]:
        """按价类重算存量行金额（数量、单价、税率不变），返回重算后的合计数量与金额。"""
        rows = await SalesReviewItem.filter(tenant_id=tenant_id, sales_review_id=review_id).all()
        total_qty = Decimal("0")
        total_amt = Decimal("0")
        split_rows: list[dict] = []
        for r in rows:
            qty = Decimal(str(r.quantity or 0))
            amt = stored_sales_line_amount(
                qty,
                r.unit_price,
                r.tax_rate or Decimal("0"),
                price_type,
                is_gift=bool(getattr(r, "is_gift", False)),
            ).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
            total_qty += qty
            total_amt += amt
            split_rows.append({"total_amount": amt, "tax_rate": r.tax_rate or Decimal("0")})
            if amt != (r.amount or Decimal("0")):
                await SalesReviewItem.filter(id=r.id).update(amount=amt)
        # 价类变了，表头未税金额 / 税额按新价类重新拆分
        from apps.kuaizhizao.utils.sales_header_amount_split import header_amount_split

        await SalesReview.filter(id=review_id).update(
            **header_amount_split(split_rows, price_type=price_type)
        )
        return total_qty, total_amt

    async def delete(self, tenant_id: int, review_id: int, current_user: User) -> None:
        row = await SalesReview.get_or_none(
            tenant_id=tenant_id, id=review_id, deleted_at__isnull=True
        )
        if not row:
            raise NotFoundError(f"合同评审单不存在: {review_id}")
        await assert_kuaizhizao_row_visible(
            row,
            tenant_id=tenant_id,
            user=current_user,
            resource=SALES_REVIEW_SCOPE_RESOURCE,
        )
        if (row.status or "") not in {"draft", "cancelled", "rejected"}:
            raise BusinessLogicError("仅草稿、已驳回或已作废状态可删除")
        now = resolve_business_datetime()
        await SalesReview.filter(id=review_id).update(
            deleted_at=now,
            status="cancelled",
            **_audit_update_kwargs(current_user),
        )
        if row.quotation_id:
            from apps.kuaizhizao.models.quotation import Quotation

            await Quotation.filter(
                tenant_id=tenant_id,
                id=row.quotation_id,
                sales_review_id=review_id,
                deleted_at__isnull=True,
            ).update(
                sales_review_id=None,
                sales_review_code=None,
                updated_by=current_user.id,
            )

    async def pull_from_quotation(
        self, tenant_id: int, quotation_id: int, current_user: User
    ) -> Dict[str, Any]:
        """订单评审域加载建单：从报价单创建订单评审。"""
        if quotation_id <= 0:
            raise ValidationError("报价单ID无效")
        from apps.kuaizhizao.services.quotation_service import QuotationService

        review, quotation = await QuotationService().convert_to_sales_review(
            tenant_id=tenant_id,
            quotation_id=quotation_id,
            created_by=current_user.id,
            selected_item_ids=None,
        )
        return {
            "success": True,
            "message": f"已从报价单创建合同评审 {review.review_code}",
            "source_type": "quotation",
            "source_id": quotation_id,
            "sales_review": review.model_dump() if hasattr(review, "model_dump") else review,
            "quotation": quotation.model_dump() if hasattr(quotation, "model_dump") else quotation,
        }

    async def _seed_dept_opinions(
        self,
        tenant_id: int,
        review_id: int,
        review_round: int,
        plan: List[Dict[str, Any]],
        created_by: int,
    ) -> None:
        for entry in plan:
            await SalesReviewDeptOpinion.create(
                tenant_id=tenant_id,
                sales_review_id=review_id,
                review_round=review_round,
                dept_code=entry["dept_code"],
                result="pending",
                assigned_reviewer_id=entry["assigned_reviewer_id"],
                assigned_reviewer_name=entry.get("assigned_reviewer_name"),
                created_by=created_by,
            )

    async def _dispatch_notify(
        self,
        tenant_id: int,
        *,
        action: str,
        row: SalesReview,
        extra: Optional[Dict[str, Any]] = None,
    ) -> None:
        from apps.kuaizhizao.services.kuaizhizao_business_notification import (
            DOC_SALES_REVIEW,
            dispatch_kuaizhizao_notification,
        )

        variables = {
            "review_code": row.review_code,
            "customer_name": row.customer_name,
            "project_name": row.project_name,
            "status": row.status,
            "review_round": row.review_round,
            **(extra or {}),
        }
        context = {
            "creator_id": row.created_by,
            "salesman_id": row.salesman_id,
            "document_id": row.id,
            "document_code": row.review_code,
        }
        await dispatch_kuaizhizao_notification(
            tenant_id,
            trigger_document=DOC_SALES_REVIEW,
            trigger_action=action,
            variables=variables,
            context=context,
        )

    async def issue(self, tenant_id: int, review_id: int, current_user: User) -> SalesReviewResponse:
        row = await SalesReview.get_or_none(
            tenant_id=tenant_id, id=review_id, deleted_at__isnull=True
        )
        if not row:
            raise NotFoundError(f"合同评审单不存在: {review_id}")
        if (row.status or "") not in EDITABLE_STATUSES:
            raise BusinessLogicError("仅草稿或已驳回状态可下达评审")
        items = await SalesReviewItem.filter(tenant_id=tenant_id, sales_review_id=review_id).count()
        if items <= 0:
            raise BusinessLogicError("无明细，无法下达评审")
        plan = await self._normalize_review_dept_plan(
            tenant_id, row.review_dept_plan, require_non_empty=True
        )

        new_round = int(row.review_round or 0) + 1
        async with in_transaction():
            await self._seed_dept_opinions(
                tenant_id, review_id, new_round, plan, current_user.id
            )
            await SalesReview.filter(id=review_id).update(
                status="reviewing",
                review_round=new_round,
                **_audit_update_kwargs(current_user),
            )
        row = await SalesReview.get(id=review_id)
        await self._dispatch_notify(tenant_id, action="issued", row=row)
        return await self.get(tenant_id, review_id)

    async def withdraw(
        self, tenant_id: int, review_id: int, current_user: User
    ) -> SalesReviewResponse:
        row = await SalesReview.get_or_none(
            tenant_id=tenant_id, id=review_id, deleted_at__isnull=True
        )
        if not row:
            raise NotFoundError(f"合同评审单不存在: {review_id}")
        if (row.status or "") != "reviewing":
            raise BusinessLogicError("仅评审中状态可撤回下达")
        round_no = int(row.review_round or 0)
        answered = await SalesReviewDeptOpinion.filter(
            tenant_id=tenant_id,
            sales_review_id=review_id,
            review_round=round_no,
            result__not="pending",
        ).count()
        if answered > 0:
            raise BusinessLogicError("本轮已有部门提交意见，无法撤回；请使用驳回或等待评审完成")
        async with in_transaction():
            await SalesReviewDeptOpinion.filter(
                tenant_id=tenant_id, sales_review_id=review_id, review_round=round_no
            ).delete()
            await SalesReview.filter(id=review_id).update(
                status="draft",
                review_round=max(0, round_no - 1),
                **_audit_update_kwargs(current_user),
            )
        return await self.get(tenant_id, review_id)

    async def _assert_dept_binding(
        self, tenant_id: int, dept_code: str, current_user: User
    ) -> None:
        from infra.services.business_config_service import BusinessConfigService

        cfg = await BusinessConfigService().get_business_config(tenant_id)
        sales = ((cfg.get("parameters") or {}).get("sales") or {})
        review_cfg = sales.get("sales_review") or {}
        bindings = review_cfg.get("dept_bindings") or {}
        if not isinstance(bindings, dict) or not bindings:
            return
        slot = bindings.get(dept_code) or {}
        role_codes = slot.get("role_codes") or []
        department_ids = slot.get("department_ids") or []
        if not role_codes and not department_ids:
            return

        matched = False
        if role_codes:
            from core.models.role import Role
            from core.models.user_role import UserRole

            role_ids = await Role.filter(
                tenant_id=tenant_id, code__in=list(role_codes), is_active=True
            ).values_list("id", flat=True)
            if role_ids:
                matched = await UserRole.filter(
                    user_id=current_user.id, role_id__in=list(role_ids)
                ).exists()
        if not matched and department_ids:
            from core.services.user.user_department_assignment_service import (
                UserDepartmentAssignmentService,
            )

            slot_ids = {int(x) for x in department_ids}
            member_ids = await UserDepartmentAssignmentService.list_membership_department_ids(
                tenant_id, int(current_user.id)
            )
            if slot_ids.intersection(member_ids):
                matched = True
        if not matched:
            raise BusinessLogicError(f"当前用户无权提交「{dept_code}」部门评审意见")

    async def submit_dept_opinion(
        self,
        tenant_id: int,
        review_id: int,
        dept_code: str,
        body: SalesReviewDeptOpinionSubmit,
        current_user: User,
    ) -> SalesReviewResponse:
        code = (dept_code or "").strip().lower()
        row = await SalesReview.get_or_none(
            tenant_id=tenant_id, id=review_id, deleted_at__isnull=True
        )
        if not row:
            raise NotFoundError(f"合同评审单不存在: {review_id}")
        if (row.status or "") != "reviewing":
            raise BusinessLogicError("仅评审中状态可提交部门意见")
        await self._assert_dept_binding(tenant_id, code, current_user)

        round_no = int(row.review_round or 0)
        opinion = await SalesReviewDeptOpinion.get_or_none(
            tenant_id=tenant_id,
            sales_review_id=review_id,
            review_round=round_no,
            dept_code=code,
        )
        if not opinion:
            raise BusinessLogicError("本轮部门意见槽位不存在，请重新下达")
        if code != (opinion.dept_code or "").strip().lower():
            raise ValidationError(f"未知部门槽位: {dept_code}")

        now = resolve_business_datetime()
        reviewer_id = int(body.reviewed_by) if body.reviewed_by else int(current_user.id)
        assigned_id = opinion.assigned_reviewer_id
        if assigned_id is not None and int(assigned_id) > 0:
            if reviewer_id != int(assigned_id):
                raise ValidationError("须由下达时指定的评审人提交该部门意见")
        reviewer = await User.get_or_none(
            id=reviewer_id, tenant_id=tenant_id, deleted_at__isnull=True
        )
        if not reviewer:
            raise ValidationError("所选评审人不存在或不属于当前租户")
        name = await self.get_user_name(reviewer_id)
        opinion.result = body.result
        opinion.opinion = body.opinion
        opinion.reviewed_by = reviewer_id
        opinion.reviewed_by_name = name
        opinion.reviewed_at = now
        apply_update_audit(opinion, current_user)
        await opinion.save()

        pending = await SalesReviewDeptOpinion.filter(
            tenant_id=tenant_id,
            sales_review_id=review_id,
            review_round=round_no,
            result="pending",
        ).count()
        fails = await SalesReviewDeptOpinion.filter(
            tenant_id=tenant_id,
            sales_review_id=review_id,
            review_round=round_no,
            result="fail",
        ).count()
        if pending == 0 and fails == 0:
            await SalesReview.filter(id=review_id).update(
                status="passed", **_audit_update_kwargs(current_user)
            )
            row = await SalesReview.get(id=review_id)
            await self._dispatch_notify(tenant_id, action="passed", row=row)

        return await self.get(tenant_id, review_id)

    async def reject(
        self,
        tenant_id: int,
        review_id: int,
        current_user: User,
        *,
        reason: Optional[str] = None,
    ) -> SalesReviewResponse:
        row = await SalesReview.get_or_none(
            tenant_id=tenant_id, id=review_id, deleted_at__isnull=True
        )
        if not row:
            raise NotFoundError(f"合同评审单不存在: {review_id}")
        if (row.status or "") != "reviewing":
            raise BusinessLogicError("仅评审中状态可驳回")
        note = (reason or "").strip()
        remarks = row.remarks or ""
        if note:
            remarks = (remarks + "\n" if remarks else "") + f"[驳回] {note}"
        await SalesReview.filter(id=review_id).update(
            status="rejected",
            remarks=remarks or None,
            **_audit_update_kwargs(current_user),
        )
        row = await SalesReview.get(id=review_id)
        await self._dispatch_notify(
            tenant_id, action="rejected", row=row, extra={"reject_reason": note}
        )
        return await self.get(tenant_id, review_id)

    async def list_sales_review_sales_order_pull_lines(
        self,
        tenant_id: int,
        *,
        skip: int = 0,
        limit: int = 20,
        keyword: Optional[str] = None,
        sales_review_id: Optional[int] = None,
        pullable_only: bool = True,
    ) -> Dict[str, Any]:
        """开口订单评审明细，供销售订单跨单取单（整单下推，按行展示物料）。"""
        from apps.kuaizhizao.models.sales_review import SalesReview

        q = SalesReview.filter(tenant_id=tenant_id, deleted_at__isnull=True)
        if sales_review_id is not None:
            q = q.filter(id=int(sales_review_id))
        reviews = await q.only(
            "id",
            "review_code",
            "status",
            "customer_name",
            "delivery_date",
            "sales_order_id",
            "sales_order_code",
        )
        if not reviews:
            return {"data": [], "total": 0}
        review_by_id = {int(r.id): r for r in reviews}
        review_ids = list(review_by_id.keys())
        items = await SalesReviewItem.filter(
            tenant_id=tenant_id, sales_review_id__in=review_ids
        ).order_by("sales_review_id", "line_no", "id")
        kw = (keyword or "").strip().lower()
        lines: List[Dict[str, Any]] = []
        for item in items:
            review = review_by_id.get(int(item.sales_review_id))
            if not review:
                continue
            can_push = (
                (review.status or "") == "passed"
                and not review.sales_order_id
            )
            qty = float(item.quantity or 0)
            if qty <= 0:
                continue
            remaining = qty if can_push else 0.0
            pushed = 0.0 if can_push else qty
            selectable = can_push and remaining > 0
            if pullable_only and not selectable:
                continue
            material_code = str(item.material_code or "").strip()
            material_name = str(item.material_name or "").strip()
            material_spec = str(item.material_spec or "").strip()
            if kw:
                haystack = " ".join([material_code, material_name, material_spec]).lower()
                if kw not in haystack:
                    continue
            delivery_date = (
                review.delivery_date.isoformat()
                if getattr(review, "delivery_date", None)
                else None
            )
            from apps.kuaizhizao.utils.pull_open_line_quantity import enrich_pull_line_from_source_item

            row: Dict[str, Any] = {
                "id": int(item.id),
                "sales_review_id": int(review.id),
                "review_code": review.review_code,
                "review_status": review.status,
                "document_date": delivery_date,
                "delivery_date": delivery_date,
                "customer_name": getattr(review, "customer_name", None),
                "material_id": item.material_id,
                "material_code": material_code,
                "material_name": material_name,
                "material_spec": material_spec or None,
                "unit": item.material_unit or "件",
                "can_push": can_push,
            }
            enrich_pull_line_from_source_item(
                row,
                item,
                suggested_primary=qty,
                pushed_primary=pushed,
                remaining_primary=remaining,
                already_pushed=not can_push,
                push_allowed=can_push,
            )
            lines.append(row)
        lines.sort(
            key=lambda r: (
                str(r.get("review_code") or ""),
                str(r.get("material_code") or ""),
                int(r.get("id") or 0),
            )
        )
        from apps.kuaizhizao.utils.inventory_helper import paginate_pull_lines_with_stock

        return await paginate_pull_lines_with_stock(tenant_id, lines, skip, limit)

    async def preview_push_to_sales_order(
        self, tenant_id: int, review_id: int
    ) -> SalesReviewPushPreview:
        row = await SalesReview.get_or_none(
            tenant_id=tenant_id, id=review_id, deleted_at__isnull=True
        )
        if not row:
            raise NotFoundError(f"合同评审单不存在: {review_id}")
        items = await self._load_items(tenant_id, review_id)
        can_push = (row.status or "") == "passed" and not row.sales_order_id and bool(items)
        reason = None
        if row.sales_order_id:
            reason = f"已下推销售订单 {row.sales_order_code or row.sales_order_id}"
        elif (row.status or "") != "passed":
            reason = "仅评审已通过状态可下推销售订单"
        elif not items:
            reason = "无明细，无法下推"
        return SalesReviewPushPreview(
            can_push=can_push,
            blocking_reason=reason,
            review_code=row.review_code,
            customer_name=row.customer_name,
            item_count=len(items),
            total_quantity=row.total_quantity or Decimal("0"),
            total_amount=row.total_amount or Decimal("0"),
            items=[it.model_dump() for it in items],
        )

    async def build_sales_order_create_from_sales_review(
        self, tenant_id: int, review_id: int
    ):
        """
        从订单评审构建 SalesOrderCreate（不写库）。
        返回 (review_row, 明细行, SalesOrderCreate)。
        """
        from apps.kuaizhizao.constants import DemandStatus, ReviewStatus
        from apps.kuaizhizao.schemas.sales_order import SalesOrderCreate, SalesOrderItemCreate

        preview = await self.preview_push_to_sales_order(tenant_id, review_id)
        if not preview.can_push:
            raise BusinessLogicError(preview.blocking_reason or "不可下推销售订单")

        row = await SalesReview.get(id=review_id)
        items = await SalesReviewItem.filter(
            tenant_id=tenant_id, sales_review_id=review_id
        ).order_by("line_no", "id")
        order_date = to_site_date(resolve_business_datetime())
        delivery_date = row.delivery_date or order_date

        header_discount = Decimal("0")
        quotation_id = getattr(row, "quotation_id", None)
        if quotation_id:
            from apps.kuaizhizao.models.quotation import Quotation

            quotation = await Quotation.get_or_none(
                tenant_id=tenant_id, id=int(quotation_id), deleted_at__isnull=True
            )
            if quotation:
                header_discount = Decimal(
                    str(getattr(quotation, "discount_amount", None) or 0)
                )
                if header_discount <= Decimal("0"):
                    from apps.kuaizhizao.models.quotation import QuotationItem

                    q_items = await QuotationItem.filter(
                        tenant_id=tenant_id, quotation_id=int(quotation.id)
                    )
                    goods = sum((it.total_amount or Decimal("0")) for it in q_items)
                    net = Decimal(str(getattr(quotation, "total_amount", None) or 0))
                    if goods > net + Decimal("0.004"):
                        header_discount = (goods - net).quantize(
                            Decimal("0.01"), rounding=ROUND_HALF_UP
                        )

        so_items = [
            SalesOrderItemCreate(
                line_no=it.line_no,
                material_id=it.material_id,
                material_code=it.material_code,
                material_name=it.material_name,
                material_spec=it.material_spec,
                material_unit=it.material_unit or "",
                **partner_snapshot_fields_from_source_line(it),
                **document_line_dual_quantity_for_push(
                    it, source_primary_qty=it.quantity, push_primary_qty=it.quantity
                ),
                required_quantity=it.quantity,
                # 行交期读评审行；评审单整单没填交期时用订单交期（建单必填的默认值）
                delivery_date=it.delivery_date or delivery_date,
                unit_price=it.unit_price,
                # 税率读评审行自己（评审行没填即 0），不再写死
                tax_rate=Decimal(str(getattr(it, "tax_rate", 0) or 0)),
                item_amount=it.amount,
                # 赠品标记 / 赠品参考单价 / 变体属性 / 行附件随评审行带到订单行
                # （此前评审行没有这些列，赠品行到订单变收费行、配置件属性与行附件丢失）
                is_gift=bool(getattr(it, "is_gift", False)),
                gift_ref_unit_price=getattr(it, "gift_ref_unit_price", None),
                variant_attributes=getattr(it, "variant_attributes", None),
                attachments=getattr(it, "attachments", None),
                notes=it.tech_requirements or it.notes,
            )
            for it in items
        ]
        so_create = SalesOrderCreate(
            order_date=order_date,
            delivery_date=delivery_date,
            customer_id=row.customer_id,
            customer_name=row.customer_name,
            customer_contact=row.customer_contact,
            customer_phone=(row.customer_phone or "")[:20] or None,
            total_quantity=row.total_quantity or Decimal("0"),
            discount_amount=header_discount,
            # 价类/币种/汇率读评审单表头（评审由报价带入或建单时填写）
            price_type=row.price_type,
            status=DemandStatus.DRAFT,
            review_status=ReviewStatus.PENDING,
            salesman_id=row.salesman_id,
            salesman_name=row.salesman_name,
            # 部门随评审带到订单
            department_id=getattr(row, "department_id", None),
            department_name=getattr(row, "department_name", None),
            shipping_address=row.delivery_location,
            shipping_method=row.transport_method,
            # 项目名称 / 优先级：评审的项目名称与紧急程度带到订单（订单优先级四档，与工单同一套取值）
            project_name=row.project_name,
            priority=order_priority_from_review_urgency(row.urgency),
            payment_terms=row.payment_cycle or row.settlement_method,
            currency_code=row.currency_code,
            exchange_rate=row.exchange_rate,
            notes=row.remarks or f"由合同评审 {row.review_code} 下推",
            attachments=row.attachments,
            items=so_items,
        )
        return row, items, so_create

    async def finalize_sales_review_after_sales_order_created(
        self,
        tenant_id: int,
        review_id: int,
        sales_order_id: int,
        sales_order_code: str,
        actor: User,
    ) -> None:
        """用户保存销售订单后回写订单评审、关联报价与单据关联。"""
        from apps.kuaizhizao.schemas.document_relation import DocumentRelationCreate
        from apps.kuaizhizao.services.document_relation_new_service import DocumentRelationNewService
        from apps.kuaizhizao.services.sales_order_service import SalesOrderService

        row = await SalesReview.get(id=review_id)
        so_svc = SalesOrderService()
        await so_svc.apply_push_default_mode_after_create(
            tenant_id=tenant_id,
            sales_order_id=int(sales_order_id),
            created_by=actor.id,
        )
        await SalesReview.filter(id=review_id).update(
            status="converted",
            sales_order_id=sales_order_id,
            sales_order_code=sales_order_code,
            **_audit_update_kwargs(actor),
        )
        if row.quotation_id:
            from apps.kuaizhizao.models.quotation import Quotation
            from apps.common.base_service import AppBaseService

            quotation = await Quotation.get_or_none(
                tenant_id=tenant_id, id=row.quotation_id, deleted_at__isnull=True
            )
            if quotation and not quotation.sales_order_id:
                prev_status = (quotation.status or "").strip() or "已发送"
                op_name = await AppBaseService().get_user_name(actor.id)
                await Quotation.filter(id=row.quotation_id).update(
                    status="已转订单",
                    sales_order_id=sales_order_id,
                    sales_order_code=sales_order_code,
                    updated_by=actor.id,
                )
                try:
                    from apps.kuaizhizao.services.quotation_service import QuotationService

                    await QuotationService()._log_quotation_state_transition(
                        tenant_id,
                        row.quotation_id,
                        prev_status,
                        "已转订单",
                        actor.id,
                        op_name,
                        "合同评审下推销售订单",
                    )
                except Exception as exc:
                    logger.warning(
                        "报价单状态流转日志写入失败 quotation_id={}: {}",
                        row.quotation_id,
                        exc,
                    )
        try:
            await DocumentRelationNewService().create_relation(
                tenant_id=tenant_id,
                relation_data=DocumentRelationCreate(
                    source_type="sales_review",
                    source_id=review_id,
                    source_code=row.review_code,
                    source_name=row.project_name or row.review_code,
                    target_type="sales_order",
                    target_id=sales_order_id,
                    target_code=sales_order_code,
                    target_name=sales_order_code,
                    relation_type="source",
                    relation_mode="push",
                    relation_desc="合同评审下推销售订单",
                ),
                created_by=actor.id,
            )
        except Exception as exc:
            logger.warning("订单评审下推关联写入失败 review_id={}: {}", review_id, exc)

    async def draft_sales_order_create_from_sales_review(
        self, tenant_id: int, review_id: int
    ) -> Dict[str, Any]:
        """供前端打开销售订单新建页：返回 create 载荷与 document_flow 元数据。"""
        row, _items, so_create = await self.build_sales_order_create_from_sales_review(
            tenant_id, review_id
        )
        payload = so_create.model_dump(by_alias=True, mode="json")
        return {
            "target_type": "sales_order",
            "source_type": "sales_review",
            "source_id": review_id,
            "source_code": row.review_code,
            "document_flow": {
                "documentFlowSourceType": "sales_review",
                "documentFlowSourceId": review_id,
            },
            "create_payload": payload,
        }

    async def push_to_sales_order(
        self, tenant_id: int, review_id: int, current_user: User
    ) -> SalesReviewPushResult:
        from apps.kuaizhizao.services.sales_order_service import SalesOrderService

        _row, _items, so_create = await self.build_sales_order_create_from_sales_review(
            tenant_id, review_id
        )
        so_svc = SalesOrderService()
        sales_order = await so_svc.create_sales_order(
            tenant_id=tenant_id,
            sales_order_data=so_create,
            created_by=current_user.id,
        )
        await self.finalize_sales_review_after_sales_order_created(
            tenant_id=tenant_id,
            review_id=review_id,
            sales_order_id=int(sales_order.id),
            sales_order_code=sales_order.order_code,
            actor=current_user,
        )

        return SalesReviewPushResult(
            success=True,
            message=f"已下推销售订单 {sales_order.order_code}",
            sales_order_id=sales_order.id,
            sales_order_code=sales_order.order_code,
        )

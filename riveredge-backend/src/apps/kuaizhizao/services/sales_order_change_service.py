"""销售变更单服务"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from tortoise.expressions import Q
from tortoise.transactions import in_transaction

from apps.common.base_service import AppBaseService
from apps.kuaizhizao.constants import (
    DocumentStatus,
    ReviewStatus,
    is_draft_status,
    is_submitted_status,
    normalize_status,
)
from apps.kuaizhizao.constants.order_change import OrderChangeApplyStatus, OrderChangeLineType
from apps.kuaizhizao.models.sales_order import SalesOrder
from apps.kuaizhizao.models.sales_order_item import SalesOrderItem
from apps.kuaizhizao.models.sales_order_change_order import SalesOrderChangeOrder, SalesOrderChangeItem
from apps.kuaizhizao.schemas.order_change import (
    ApproveChangeRequest,
    ChangeImpactPreviewResponse,
    OrderChangeItemCreate,
    OrderChangeItemResponse,
    OrderChangeListLinePreview,
    SalesOrderChangeCreate,
    SalesOrderChangeListResponse,
    SalesOrderChangeUpdate,
    SalesOrderChangeWithItemsResponse,
)
from apps.kuaizhizao.services.document_lifecycle_service import get_sales_order_change_lifecycle
from apps.kuaizhizao.services.document_action_policy.enricher import (
    enrich_sales_order_change_capabilities_on_response,
)
from apps.kuaizhizao.services.document_action_policy.sales_order_change import (
    assert_sales_order_change_capability,
    derive_sales_order_change_capabilities,
)
from apps.kuaizhizao.services.order_change.helpers import (
    infer_change_category,
    is_source_order_locked_for_direct_edit,
    item_has_change_content,
    line_amount,
    resolve_sales_line_change,
)
from apps.kuaizhizao.utils.document_line_material_snapshot import (
    apply_snapshot_to_line_dict,
    partner_snapshot_fields_from_source_line,
    resolve_line_material_snapshots,
    snapshot_kwargs_for_orm,
)
from apps.kuaizhizao.utils.document_staff_snapshot import staff_snapshot_kwargs
from apps.master_data.models.material import Material
from infra.exceptions.exceptions import BusinessLogicError, NotFoundError, ValidationError
from infra.models.user import User
from infra.services.business_config_service import BusinessConfigService
from apps.kuaizhizao.services.kuaizhizao_data_scope import (
    apply_sales_order_child_list_scope,
    assert_sales_order_child_row_visible,
)
from loguru import logger
from core.utils.timezone_utils import resolve_business_datetime, to_site_date

SALES_ORDER_CHANGE_HEADER_FIELDS = frozenset({"customer_order_no"})

SALES_ORDER_CHANGE_SORTABLE_FIELDS = frozenset({
    "change_code",
    "source_order_code",
    "change_version",
    "change_category",
    "customer_name",
    "delta_amount",
    "status",
    "review_status",
    "applied_at",
    "created_at",
    "updated_at",
})


class SalesOrderChangeService(AppBaseService[SalesOrderChangeOrder]):
    def __init__(self):
        super().__init__(SalesOrderChangeOrder)
        self.business_config_service = BusinessConfigService()

    @staticmethod
    def _sanitize_header_changes(raw: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if not raw:
            return None
        from apps.kuaizhizao.services.sales_order_service import _normalize_customer_order_no

        cleaned: Dict[str, Any] = {}
        for key, val in raw.items():
            if key not in SALES_ORDER_CHANGE_HEADER_FIELDS:
                raise ValidationError(f"不支持的表头变更字段：{key}")
            if key == "customer_order_no":
                cleaned[key] = _normalize_customer_order_no(val)
            else:
                cleaned[key] = val
        return cleaned or None

    @staticmethod
    async def _assert_change_visible_if_user(
        doc: SalesOrderChangeOrder,
        *,
        tenant_id: int,
        current_user: Optional[User],
    ) -> None:
        if not current_user:
            return
        await assert_sales_order_child_row_visible(
            doc,
            tenant_id=tenant_id,
            user=current_user,
            order_id_field="source_order_id",
        )

    async def _generate_code(self, tenant_id: int) -> str:
        return await self.generate_code(tenant_id, "SALES_ORDER_CHANGE_CODE", prefix="SOC")

    async def _has_change_content(self, tenant_id: int, doc: SalesOrderChangeOrder) -> bool:
        items = await SalesOrderChangeItem.filter(tenant_id=tenant_id, change_order_id=doc.id).all()
        if Decimal(str(doc.delta_amount or 0)) != 0:
            return True
        if doc.header_changes:
            return True
        return any(item_has_change_content(i) for i in items)

    async def _next_version(self, tenant_id: int, source_order_id: int) -> int:
        count = await SalesOrderChangeOrder.filter(
            tenant_id=tenant_id,
            source_order_id=source_order_id,
            deleted_at__isnull=True,
            status=OrderChangeApplyStatus.APPLIED.value,
        ).count()
        pending = await SalesOrderChangeOrder.filter(
            tenant_id=tenant_id,
            source_order_id=source_order_id,
            deleted_at__isnull=True,
            status__in=[DocumentStatus.DRAFT.value, DocumentStatus.PENDING_REVIEW.value, DocumentStatus.AUDITED.value],
        ).count()
        if pending:
            raise BusinessLogicError("该销售订单存在未完成的变更单，请先处理后再创建")
        return count + 1

    def _item_to_response(self, item: SalesOrderChangeItem) -> OrderChangeItemResponse:
        return OrderChangeItemResponse(
            id=item.id,
            change_order_id=item.change_order_id,
            line_no=item.line_no,
            source_item_id=item.source_item_id,
            change_type=item.change_type,
            material_id=item.material_id,
            material_code=item.material_code,
            material_name=item.material_name,
            material_spec=item.material_spec,
            material_unit=item.material_unit,
            **partner_snapshot_fields_from_source_line(item),
            before_quantity=item.before_quantity,
            after_quantity=item.after_quantity,
            before_aux_quantity=item.before_aux_quantity,
            after_aux_quantity=item.after_aux_quantity,
            after_aux_unit=item.after_aux_unit,
            after_is_gift=getattr(item, "after_is_gift", None),
            after_variant_attributes=getattr(item, "after_variant_attributes", None),
            before_unit_price=item.before_unit_price,
            after_unit_price=item.after_unit_price,
            tax_rate=item.tax_rate,
            before_delivery_date=item.before_delivery_date,
            after_delivery_date=item.after_delivery_date,
            before_amount=item.before_amount,
            after_amount=item.after_amount,
            delta_amount=item.delta_amount,
            notes=item.notes,
        )

    async def _to_detail(self, doc: SalesOrderChangeOrder) -> SalesOrderChangeWithItemsResponse:
        items = await SalesOrderChangeItem.filter(tenant_id=doc.tenant_id, change_order_id=doc.id).order_by("line_no")
        lifecycle = get_sales_order_change_lifecycle(doc.status, doc.review_status, doc.applied_at)
        has_content = await self._has_change_content(doc.tenant_id, doc)
        resp = SalesOrderChangeWithItemsResponse(
            id=doc.id,
            change_code=doc.change_code,
            source_order_id=doc.source_order_id,
            source_order_code=doc.source_order_code,
            change_version=doc.change_version,
            customer_id=doc.customer_id,
            customer_name=doc.customer_name,
            change_category=doc.change_category,
            change_reason=doc.change_reason,
            change_date=doc.change_date,
            effective_date=doc.effective_date,
            status=doc.status,
            review_status=doc.review_status,
            before_total_quantity=doc.before_total_quantity,
            after_total_quantity=doc.after_total_quantity,
            before_total_amount=doc.before_total_amount,
            after_total_amount=doc.after_total_amount,
            delta_amount=doc.delta_amount,
            applied_at=doc.applied_at,
            created_at=doc.created_at,
            created_by=doc.created_by,
            created_by_name=doc.created_by_name,
            updated_by=doc.updated_by,
            updated_by_name=doc.updated_by_name,
            header_changes=doc.header_changes,
            attachments=doc.attachments,
            notes=doc.notes,
            reviewer_name=doc.reviewer_name,
            review_time=doc.review_time,
            review_remarks=doc.review_remarks,
            lifecycle=lifecycle,
            salesman_id=getattr(doc, "salesman_id", None),
            salesman_name=getattr(doc, "salesman_name", None),
            department_id=getattr(doc, "department_id", None),
            department_name=getattr(doc, "department_name", None),
            items=[self._item_to_response(i) for i in items],
        )
        return enrich_sales_order_change_capabilities_on_response(
            doc, resp, has_change_content=has_content
        )

    async def _validate_source_order(self, tenant_id: int, order_id: int) -> SalesOrder:
        order = await SalesOrder.get_or_none(tenant_id=tenant_id, id=order_id, deleted_at__isnull=True)
        if not order:
            raise NotFoundError(f"销售订单不存在: {order_id}")
        if not is_source_order_locked_for_direct_edit(order.status, order.review_status):
            raise BusinessLogicError("仅已生效或执行中的销售订单可创建变更单")
        return order

    async def _build_items_from_payload(
        self,
        tenant_id: int,
        order: SalesOrder,
        items: List[OrderChangeItemCreate],
    ) -> tuple[list[dict], Decimal, Decimal, Decimal, Decimal, list[str]]:
        source_items = {
            int(i.id): i
            for i in await SalesOrderItem.filter(tenant_id=tenant_id, sales_order_id=order.id).all()
        }
        add_line_snapshots = await resolve_line_material_snapshots(
            tenant_id,
            partner_type="customer",
            partner_id=order.customer_id,
            material_ids=[
                int(p.material_id)
                for p in items
                if p.change_type == OrderChangeLineType.LINE_ADD.value and p.material_id
            ],
        )
        # 新增行的单位 / 编码以物料主数据为真源：行上带了用行的，没带取基础单位 / 主编码并落到变更行，
        # 生效时新订单行不再出现空单位
        add_line_materials: Dict[int, Material] = {}
        add_material_ids = sorted({
            int(p.material_id)
            for p in items
            if p.change_type == OrderChangeLineType.LINE_ADD.value and p.material_id
        })
        if add_material_ids:
            for material in await Material.filter(
                tenant_id=tenant_id, id__in=add_material_ids, deleted_at__isnull=True
            ):
                add_line_materials[int(material.id)] = material
        before_qty = Decimal("0")
        before_amt = Decimal("0")
        after_qty = Decimal("0")
        after_amt = Decimal("0")
        line_types: list[str] = []
        rows: list[dict] = []

        for idx, payload in enumerate(items, start=1):
            if payload.change_type == OrderChangeLineType.LINE_ADD.value:
                if not payload.material_id:
                    raise BusinessLogicError("新增行必须选择物料")
                if payload.tax_rate is None:
                    raise ValidationError("新增行必须填写税率")
                change_type, diff = resolve_sales_line_change(None, payload)
                # 新增行的赠品标记：赠品行金额为 0（与销售订单建单同口径）
                add_is_gift = bool(getattr(payload, "after_is_gift", False))
                b_amt = Decimal("0")
                a_amt = (
                    Decimal("0")
                    if add_is_gift
                    else line_amount(diff["after_quantity"], diff["after_unit_price"])
                )
                after_qty += diff["after_quantity"]
                after_amt += a_amt
                line_types.append(change_type)
                # 新增行没有原订单行可沿用：型号取物料主数据，客户料号按客户映射补全
                line_snapshot = {
                    "material_spec": payload.material_spec,
                    "material_model": getattr(payload, "material_model", None),
                    "partner_material_code": getattr(payload, "partner_material_code", None),
                    "partner_material_name": getattr(payload, "partner_material_name", None),
                }
                add_material_id = int(payload.material_id)
                add_material = add_line_materials.get(add_material_id)
                add_unit = str(getattr(payload, "material_unit", None) or "").strip()
                if not add_unit:
                    add_unit = str(getattr(add_material, "base_unit", "") or "").strip()
                if not add_unit:
                    raise ValidationError(
                        f"新增行物料 {payload.material_name or add_material_id} 没有计量单位，"
                        "请先在物料主数据里维护基础单位"
                    )
                add_code = str(payload.material_code or "").strip() or str(
                    getattr(add_material, "main_code", None) or getattr(add_material, "code", None) or ""
                ).strip()
                if add_material_id in add_line_snapshots:
                    apply_snapshot_to_line_dict(line_snapshot, add_line_snapshots[add_material_id])
                rows.append({
                    "line_no": payload.line_no or idx,
                    "source_item_id": None,
                    "change_type": change_type,
                    "material_id": payload.material_id,
                    "material_code": add_code,
                    "material_name": payload.material_name,
                    **snapshot_kwargs_for_orm(line_snapshot),
                    "material_unit": add_unit,
                    "tax_rate": payload.tax_rate,
                    "before_quantity": diff["before_quantity"],
                    "after_quantity": diff["after_quantity"],
                    "before_aux_quantity": None,
                    "after_aux_quantity": (
                        Decimal(str(payload.after_aux_quantity))
                        if getattr(payload, "after_aux_quantity", None) is not None
                        else None
                    ),
                        "after_aux_unit": (getattr(payload, "after_aux_unit", None) or "").strip() or None,
                    "after_is_gift": add_is_gift,
                    "after_variant_attributes": getattr(payload, "after_variant_attributes", None),
                    "before_unit_price": diff["before_unit_price"],
                    "after_unit_price": diff["after_unit_price"],
                    "before_delivery_date": diff["before_delivery_date"],
                    "after_delivery_date": diff["after_delivery_date"],
                    "before_amount": b_amt,
                    "after_amount": a_amt,
                    "delta_amount": a_amt - b_amt,
                    "notes": payload.notes,
                })
                continue

            src = source_items.get(int(payload.source_item_id)) if payload.source_item_id else None
            if not src:
                raise BusinessLogicError(f"变更行缺少有效原订单行: {payload.source_item_id}")

            change_type, diff = resolve_sales_line_change(src, payload)
            line_types.append(change_type)
            b_amt = line_amount(diff["before_quantity"], diff["before_unit_price"])
            a_amt = line_amount(diff["after_quantity"], diff["after_unit_price"])
            before_qty += diff["before_quantity"]
            after_qty += diff["after_quantity"]
            before_amt += b_amt
            after_amt += a_amt
            rows.append({
                "line_no": payload.line_no or idx,
                "source_item_id": src.id,
                "change_type": change_type,
                "material_id": src.material_id,
                "material_code": src.material_code,
                "material_name": src.material_name,
                "material_spec": src.material_spec,
                **partner_snapshot_fields_from_source_line(src),
                "material_unit": src.material_unit,
                # 税率：改单传了用传的，否则沿用原订单行的
                "tax_rate": payload.tax_rate if payload.tax_rate is not None else src.tax_rate,
                "before_quantity": diff["before_quantity"],
                "after_quantity": diff["after_quantity"],
                "before_aux_quantity": diff["before_aux_quantity"],
                "after_aux_quantity": diff["after_aux_quantity"],
                "before_unit_price": diff["before_unit_price"],
                "after_unit_price": diff["after_unit_price"],
                "before_delivery_date": diff["before_delivery_date"],
                "after_delivery_date": diff["after_delivery_date"],
                "before_amount": b_amt,
                "after_amount": a_amt,
                "delta_amount": a_amt - b_amt,
                "notes": payload.notes,
            })

        if not rows:
            raise BusinessLogicError("变更单至少包含一条有效变更行")
        return rows, before_qty, after_qty, before_amt, after_amt, line_types

    async def create_from_order(
        self,
        tenant_id: int,
        order_id: int,
        created_by: int,
        change_reason: str = "订单变更",
        change_code: Optional[str] = None,
    ) -> SalesOrderChangeWithItemsResponse:
        order = await self._validate_source_order(tenant_id, order_id)
        version = await self._next_version(tenant_id, order_id)
        requested_code = (change_code or "").strip()
        if requested_code:
            duplicate = await SalesOrderChangeOrder.filter(
                tenant_id=tenant_id,
                change_code=requested_code,
                deleted_at__isnull=True,
            ).first()
            if duplicate:
                raise ValidationError(f"销售变更单号已存在: {requested_code}")
        code = requested_code or await self._generate_code(tenant_id)
        source_items = await SalesOrderItem.filter(tenant_id=tenant_id, sales_order_id=order.id).all()

        before_qty = Decimal("0")
        before_amt = Decimal("0")
        rows: list[dict] = []
        for idx, src in enumerate(source_items, start=1):
            b_amt = line_amount(src.order_quantity, src.unit_price)
            before_qty += Decimal(str(src.order_quantity or 0))
            before_amt += b_amt
            rows.append({
                "line_no": idx,
                "source_item_id": src.id,
                "change_type": OrderChangeLineType.QUANTITY.value,
                "material_id": src.material_id,
                "material_code": src.material_code,
                "material_name": src.material_name,
                "material_spec": src.material_spec,
                **partner_snapshot_fields_from_source_line(src),
                "material_unit": src.material_unit,
                "tax_rate": src.tax_rate,
                "before_quantity": src.order_quantity,
                "after_quantity": src.order_quantity,
                "before_aux_quantity": getattr(src, "aux_quantity", None),
                "after_aux_quantity": getattr(src, "aux_quantity", None),
                "before_unit_price": src.unit_price,
                "after_unit_price": src.unit_price,
                "before_delivery_date": src.delivery_date,
                "after_delivery_date": src.delivery_date,
                "before_amount": b_amt,
                "after_amount": b_amt,
                "delta_amount": Decimal("0"),
                "notes": None,
            })

        async with in_transaction():
            user_info = await self.get_user_info(created_by)
            doc = await SalesOrderChangeOrder.create(
                tenant_id=tenant_id,
                change_code=code,
                source_order_id=order.id,
                source_order_code=order.order_code,
                change_version=version,
                customer_id=order.customer_id,
                customer_name=order.customer_name,
                # 业务员 / 部门随来源订单带到变更单并落库
                **staff_snapshot_kwargs(order),
                change_reason=change_reason,
                change_category="MIXED",
                change_date=to_site_date(resolve_business_datetime()),
                status=DocumentStatus.DRAFT.value,
                review_status=ReviewStatus.PENDING.value,
                before_total_quantity=before_qty,
                after_total_quantity=before_qty,
                before_total_amount=before_amt,
                after_total_amount=before_amt,
                delta_amount=Decimal("0"),
                created_by=created_by,
                created_by_name=user_info["name"],
                updated_by=created_by,
                updated_by_name=user_info["name"],
            )
            for row in rows:
                await SalesOrderChangeItem.create(tenant_id=tenant_id, change_order_id=doc.id, **row)
        return await self._to_detail(doc)

    async def create_change_order(
        self,
        tenant_id: int,
        data: SalesOrderChangeCreate,
        created_by: int,
        prefilled_code: Optional[str] = None,
        prefilled_version: Optional[int] = None,
        prefilled_order: Optional[SalesOrder] = None,
    ) -> SalesOrderChangeWithItemsResponse:
        order = prefilled_order or await self._validate_source_order(tenant_id, data.source_order_id)
        rows, b_qty, a_qty, b_amt, a_amt, line_types = await self._build_items_from_payload(tenant_id, order, data.items)
        requested_code = (data.change_code or prefilled_code or "").strip()
        if requested_code:
            duplicate = await SalesOrderChangeOrder.filter(
                tenant_id=tenant_id,
                change_code=requested_code,
                deleted_at__isnull=True,
            ).first()
            if duplicate:
                raise ValidationError(f"销售变更单号已存在: {requested_code}")

        async with in_transaction():
            user_info = await self.get_user_info(created_by)
            doc = await SalesOrderChangeOrder.create(
                tenant_id=tenant_id,
                change_code=requested_code or await self._generate_code(tenant_id),
                source_order_id=order.id,
                source_order_code=order.order_code,
                change_version=prefilled_version or await self._next_version(tenant_id, order.id),
                customer_id=order.customer_id,
                customer_name=order.customer_name,
                # 业务员 / 部门随来源订单带到变更单并落库
                **staff_snapshot_kwargs(order),
                change_reason=data.change_reason,
                change_category=data.change_category or infer_change_category(line_types),
                # 变更申请日期：传了用传的，否则取当天
                change_date=data.change_date or to_site_date(resolve_business_datetime()),
                effective_date=data.effective_date,
                status=DocumentStatus.DRAFT.value,
                review_status=ReviewStatus.PENDING.value,
                before_total_quantity=b_qty,
                after_total_quantity=a_qty,
                before_total_amount=b_amt,
                after_total_amount=a_amt,
                delta_amount=a_amt - b_amt,
                header_changes=self._sanitize_header_changes(data.header_changes),
                attachments=data.attachments,
                notes=data.notes,
                created_by=created_by,
                created_by_name=user_info["name"],
                updated_by=created_by,
                updated_by_name=user_info["name"],
            )
            for row in rows:
                await SalesOrderChangeItem.create(tenant_id=tenant_id, change_order_id=doc.id, **row)
        return await self._to_detail(doc)

    async def update_change_order(
        self,
        tenant_id: int,
        change_id: int,
        data: SalesOrderChangeUpdate,
        updated_by: int,
        approval_edit_context: Optional[Dict[str, Any]] = None,
        approval_edit_comment: Optional[str] = None,
        current_user: Optional[User] = None,
    ) -> SalesOrderChangeWithItemsResponse:
        doc = await SalesOrderChangeOrder.get_or_none(tenant_id=tenant_id, id=change_id, deleted_at__isnull=True)
        if not doc:
            raise NotFoundError(f"销售变更单不存在: {change_id}")
        await self._assert_change_visible_if_user(doc, tenant_id=tenant_id, current_user=current_user)
        assert_sales_order_change_capability(doc, "update")
        is_draft = is_draft_status(doc.status)
        is_pending = normalize_status(doc.status) == DocumentStatus.PENDING_REVIEW.value
        if not is_draft:
            if not (is_pending and approval_edit_context):
                if is_pending and not approval_edit_context:
                    from core.services.approval.approval_edit_guard import ApprovalEditGuard

                    edit_ctx = await ApprovalEditGuard.get_pending_edit_context(
                        tenant_id, "sales_order_change", change_id, updated_by
                    )
                    if not edit_ctx:
                        raise BusinessLogicError("单据审核中，仅已开启改单权限的当前审批人可修改")
                    approval_edit_context = edit_ctx
                else:
                    raise BusinessLogicError("仅草稿状态可编辑变更单")

        if approval_edit_context:
            from core.config.audit_editable_fields import is_field_editable

            node_editable = approval_edit_context.get("editable_fields")
            preview = data.model_dump(exclude_unset=True, exclude={"items"})
            for field in preview:
                if not is_field_editable("sales_order_change", field, node_editable):
                    raise ValidationError(f"字段「{field}」不允许在审核中修改")
            if data.items is not None and not is_field_editable("sales_order_change", "items", node_editable):
                raise ValidationError("字段「变更明细」不允许在审核中修改")

        order = await SalesOrder.get_or_none(tenant_id=tenant_id, id=doc.source_order_id)
        if not order:
            raise NotFoundError("原销售订单不存在")
        requested_code = (data.change_code or "").strip() if data.change_code is not None else None
        if requested_code is not None:
            if not requested_code:
                raise ValidationError("销售变更单号不能为空")
            if requested_code != doc.change_code:
                duplicate = await SalesOrderChangeOrder.filter(
                    tenant_id=tenant_id,
                    change_code=requested_code,
                    deleted_at__isnull=True,
                ).exclude(id=change_id).first()
                if duplicate:
                    raise ValidationError(f"销售变更单号已存在: {requested_code}")

        async with in_transaction():
            if requested_code is not None:
                doc.change_code = requested_code
            if data.items is not None:
                rows, b_qty, a_qty, b_amt, a_amt, line_types = await self._build_items_from_payload(
                    tenant_id, order, data.items
                )
                await SalesOrderChangeItem.filter(tenant_id=tenant_id, change_order_id=doc.id).delete()
                for row in rows:
                    await SalesOrderChangeItem.create(tenant_id=tenant_id, change_order_id=doc.id, **row)
                doc.before_total_quantity = b_qty
                doc.after_total_quantity = a_qty
                doc.before_total_amount = b_amt
                doc.after_total_amount = a_amt
                doc.delta_amount = a_amt - b_amt
                doc.change_category = data.change_category or infer_change_category(line_types)

            doc.change_reason = data.change_reason
            # 申请日期/计划生效日期：没传沿用原值，显式传 null 才清空
            if "effective_date" in data.model_fields_set:
                doc.effective_date = data.effective_date
            if "change_date" in data.model_fields_set:
                doc.change_date = data.change_date
            if "header_changes" in data.model_fields_set:
                doc.header_changes = self._sanitize_header_changes(data.header_changes)
            doc.attachments = data.attachments
            doc.notes = data.notes
            user_info = await self.get_user_info(updated_by)
            doc.updated_by = updated_by
            doc.updated_by_name = user_info["name"]
            await doc.save()
        if normalize_status(doc.status) == DocumentStatus.PENDING_REVIEW.value:
            audit_required = await self.business_config_service.check_audit_required(
                tenant_id, "sales_order_change"
            )
            if not audit_required:
                return await self.approve(
                    tenant_id,
                    change_id,
                    ApproveChangeRequest(approved=True, review_remarks="自动审核"),
                    updated_by,
                )
        return await self._to_detail(doc)

    async def _build_change_list_rows(
        self,
        tenant_id: int,
        docs: List[SalesOrderChangeOrder],
        lifecycle_stage: Optional[str] = None,
        lifecycle_stages: Optional[List[str]] = None,
        include_items: bool = False,
        viewer_id: Optional[int] = None,
    ) -> List[SalesOrderChangeListResponse]:
        change_ids = [d.id for d in docs]
        all_items = await SalesOrderChangeItem.filter(
            tenant_id=tenant_id, change_order_id__in=change_ids
        ).order_by("change_order_id", "line_no", "id").all() if change_ids else []
        items_by_change: Dict[int, List[SalesOrderChangeItem]] = {}
        for it in all_items:
            items_by_change.setdefault(it.change_order_id, []).append(it)

        result: List[SalesOrderChangeListResponse] = []
        for doc in docs:
            lifecycle = get_sales_order_change_lifecycle(doc.status, doc.review_status, doc.applied_at)
            allowed_stages = [s for s in (lifecycle_stages or []) if s]
            if not allowed_stages and lifecycle_stage:
                allowed_stages = [lifecycle_stage]
            if allowed_stages and lifecycle.get("current_stage_key") not in allowed_stages:
                continue
            doc_items = items_by_change.get(doc.id, [])
            has_content = (
                Decimal(str(doc.delta_amount or 0)) != 0
                or bool(doc.header_changes)
                or any(item_has_change_content(i) for i in doc_items)
            )
            row = SalesOrderChangeListResponse(
                id=doc.id,
                change_code=doc.change_code,
                source_order_id=doc.source_order_id,
                source_order_code=doc.source_order_code,
                change_version=doc.change_version,
                change_category=doc.change_category,
                change_reason=doc.change_reason,
                status=doc.status,
                review_status=doc.review_status,
                before_total_amount=doc.before_total_amount,
                after_total_amount=doc.after_total_amount,
                delta_amount=doc.delta_amount,
                applied_at=doc.applied_at,
                created_at=doc.created_at,
                created_by=doc.created_by,
                created_by_name=doc.created_by_name,
                updated_by=doc.updated_by,
                updated_by_name=doc.updated_by_name,
                lifecycle=lifecycle,
                customer_id=doc.customer_id,
                customer_name=doc.customer_name,
                salesman_id=getattr(doc, "salesman_id", None),
                salesman_name=getattr(doc, "salesman_name", None),
                department_id=getattr(doc, "department_id", None),
                department_name=getattr(doc, "department_name", None),
                partner_name=doc.customer_name,
                items=[
                    OrderChangeListLinePreview(
                        material_name=str(i.material_name or ""),
                        material_code=i.material_code,
                        line_no=i.line_no,
                        change_type=i.change_type,
                    )
                    for i in doc_items
                ]
                if include_items
                else None,
            )
            result.append(
                enrich_sales_order_change_capabilities_on_response(
                    doc, row, has_change_content=has_content
                )
            )
        from core.services.approval.audit_record_enricher import enrich_items

        return await enrich_items(
            tenant_id, "sales_order_change", result, viewer_id=viewer_id
        )

    async def list_change_orders(
        self,
        tenant_id: int,
        skip: int = 0,
        limit: int = 20,
        source_order_id: Optional[int] = None,
        status: Optional[str] = None,
        lifecycle_stage: Optional[str] = None,
        lifecycle_stage_in: Optional[str] = None,
        customer_id: Optional[int] = None,
        change_category: Optional[str] = None,
        keyword: Optional[str] = None,
        change_code: Optional[str] = None,
        source_order_code: Optional[str] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        order_by: Optional[str] = None,
        include_items: bool = False,
        current_user: Optional[User] = None,
    ) -> Tuple[List[SalesOrderChangeListResponse], int]:
        qs = SalesOrderChangeOrder.filter(tenant_id=tenant_id, deleted_at__isnull=True)
        qs = await apply_sales_order_child_list_scope(
            qs,
            tenant_id=tenant_id,
            current_user=current_user,
            order_id_field="source_order_id",
        )
        if source_order_id:
            qs = qs.filter(source_order_id=source_order_id)
        if status:
            qs = qs.filter(status=status)
        if customer_id is not None and int(customer_id) > 0:
            qs = qs.filter(customer_id=int(customer_id))
        if change_category and str(change_category).strip():
            qs = qs.filter(change_category=str(change_category).strip())
        if start_date:
            qs = qs.filter(created_at__gte=datetime.combine(start_date, datetime.min.time()))
        if end_date:
            qs = qs.filter(created_at__lte=datetime.combine(end_date, datetime.max.time()))
        if keyword and str(keyword).strip():
            kw = str(keyword).strip()
            qs = qs.filter(
                Q(change_code__icontains=kw)
                | Q(customer_name__icontains=kw)
                | Q(source_order_code__icontains=kw)
                | Q(change_reason__icontains=kw)
            )
        if change_code and str(change_code).strip():
            qs = qs.filter(change_code__icontains=change_code.strip())
        if source_order_code and str(source_order_code).strip():
            qs = qs.filter(source_order_code__icontains=source_order_code.strip())

        order_clause = order_by if order_by else "-created_at"
        from core.utils.list_query_csv import resolve_single_or_in

        lifecycle_values = resolve_single_or_in(lifecycle_stage, lifecycle_stage_in)
        viewer_id = (
            int(current_user.id)
            if current_user is not None and getattr(current_user, "id", None) is not None
            else None
        )

        if lifecycle_values:
            docs = await qs.order_by(order_clause, "-id").all()
            rows = await self._build_change_list_rows(
                tenant_id,
                docs,
                lifecycle_stages=lifecycle_values,
                include_items=include_items,
                viewer_id=viewer_id,
            )
            total = len(rows)
            return rows[skip : skip + limit], total

        total = await qs.count()
        docs = await qs.order_by(order_clause, "-id").offset(skip).limit(limit)
        rows = await self._build_change_list_rows(
            tenant_id, docs, include_items=include_items, viewer_id=viewer_id
        )
        return rows, total

    async def get_by_id(
        self,
        tenant_id: int,
        change_id: int,
        current_user: Optional[User] = None,
    ) -> SalesOrderChangeWithItemsResponse:
        doc = await SalesOrderChangeOrder.get_or_none(tenant_id=tenant_id, id=change_id, deleted_at__isnull=True)
        if not doc:
            raise NotFoundError(f"销售变更单不存在: {change_id}")
        if current_user:
            await self._assert_change_visible_if_user(doc, tenant_id=tenant_id, current_user=current_user)
        resp = await self._to_detail(doc)
        from core.services.approval.audit_record_enricher import enrich_record

        return await enrich_record(tenant_id, "sales_order_change", resp)

    async def list_by_order(
        self,
        tenant_id: int,
        order_id: int,
        current_user: Optional[User] = None,
    ) -> List[SalesOrderChangeListResponse]:
        rows, _total = await self.list_change_orders(
            tenant_id,
            skip=0,
            limit=100,
            source_order_id=order_id,
            current_user=current_user,
        )
        return rows

    async def delete_change_order(
        self,
        tenant_id: int,
        change_id: int,
        current_user: Optional[User] = None,
    ) -> None:
        doc = await SalesOrderChangeOrder.get_or_none(tenant_id=tenant_id, id=change_id, deleted_at__isnull=True)
        if not doc:
            raise NotFoundError(f"销售变更单不存在: {change_id}")
        if current_user:
            await self._assert_change_visible_if_user(doc, tenant_id=tenant_id, current_user=current_user)
        assert_sales_order_change_capability(doc, "delete")
        doc.deleted_at = resolve_business_datetime()
        await doc.save()

    async def submit(
        self,
        tenant_id: int,
        change_id: int,
        operator_id: int,
        current_user: Optional[User] = None,
    ) -> SalesOrderChangeWithItemsResponse:
        """内部一次进入审核。HTTP / uni-audit 的提交只调用 commit。"""
        doc = await SalesOrderChangeOrder.get_or_none(tenant_id=tenant_id, id=change_id, deleted_at__isnull=True)
        if not doc:
            raise NotFoundError(f"销售变更单不存在: {change_id}")
        await self._assert_change_visible_if_user(doc, tenant_id=tenant_id, current_user=current_user)
        has_content = await self._has_change_content(tenant_id, doc)
        assert_sales_order_change_capability(doc, "submit", has_change_content=has_content)
        return await self._enter_change_review(tenant_id, doc, operator_id)

    async def commit(
        self,
        tenant_id: int,
        change_id: int,
        operator_id: int,
        current_user: Optional[User] = None,
    ) -> SalesOrderChangeWithItemsResponse:
        """草稿或已驳回 → 已提交。不启动审批，不自动生效。"""
        doc = await SalesOrderChangeOrder.get_or_none(tenant_id=tenant_id, id=change_id, deleted_at__isnull=True)
        if not doc:
            raise NotFoundError(f"销售变更单不存在: {change_id}")
        await self._assert_change_visible_if_user(doc, tenant_id=tenant_id, current_user=current_user)
        if is_submitted_status(doc.status):
            return await self._to_detail(doc)
        has_content = await self._has_change_content(tenant_id, doc)
        assert_sales_order_change_capability(doc, "submit", has_change_content=has_content)
        user_info = await self.get_user_info(operator_id)
        doc.status = DocumentStatus.SUBMITTED.value
        doc.review_status = ReviewStatus.DRAFT.value
        doc.updated_by = operator_id
        doc.updated_by_name = user_info["name"]
        await doc.save()
        return await self._to_detail(doc)

    async def submit_for_review(
        self,
        tenant_id: int,
        change_id: int,
        operator_id: int,
        current_user: Optional[User] = None,
    ) -> SalesOrderChangeWithItemsResponse:
        """已提交 → 待审核，或免审已审核并生效。"""
        doc = await SalesOrderChangeOrder.get_or_none(tenant_id=tenant_id, id=change_id, deleted_at__isnull=True)
        if not doc:
            raise NotFoundError(f"销售变更单不存在: {change_id}")
        await self._assert_change_visible_if_user(doc, tenant_id=tenant_id, current_user=current_user)
        if not is_submitted_status(doc.status):
            raise BusinessLogicError("请先提交销售变更单，再提交审核")
        return await self._enter_change_review(tenant_id, doc, operator_id)

    @staticmethod
    async def _lock_change(tenant_id: int, change_id: int) -> SalesOrderChangeOrder:
        doc = await SalesOrderChangeOrder.filter(
            tenant_id=tenant_id, id=change_id, deleted_at__isnull=True
        ).select_for_update().first()
        if not doc:
            raise NotFoundError(f"销售变更单不存在: {change_id}")
        return doc

    async def _enter_change_review(
        self,
        tenant_id: int,
        doc: SalesOrderChangeOrder,
        operator_id: int,
    ) -> SalesOrderChangeWithItemsResponse:
        change_id = int(doc.id)
        audit_required = await self.business_config_service.check_audit_required(tenant_id, "sales_order_change")
        if audit_required:
            from core.services.approval.audit_flow_guard import (
                approval_instance_finished_on_submit,
                start_document_approval_or_raise,
            )

            instance = await start_document_approval_or_raise(
                tenant_id=tenant_id,
                user_id=operator_id,
                node_key="sales_order_change",
                entity_type="sales_order_change",
                entity_id=change_id,
                entity_uuid=str(doc.uuid),
                title=f"销售变更单审批: {doc.change_code}",
                content=f"原销售订单: {doc.source_order_code or '—'}",
                doc_label="销售变更单",
            )
            doc.status = DocumentStatus.PENDING_REVIEW.value
            doc.review_status = ReviewStatus.PENDING.value
            user_info = await self.get_user_info(operator_id)
            doc.updated_by = operator_id
            doc.updated_by_name = user_info["name"]
            await doc.save()
            if approval_instance_finished_on_submit(instance):
                return await self.approve(
                    tenant_id,
                    change_id,
                    ApproveChangeRequest(approved=True),
                    operator_id,
                )
            return await self._to_detail(doc)
        # 审核独立提交，后续生效失败时保留已审核状态。锁内核对读取后是否已流转。
        async with in_transaction():
            previous_status = doc.status
            doc = await self._lock_change(tenant_id, change_id)
            if doc.status != previous_status:
                raise BusinessLogicError("销售变更单状态已变更，请刷新后重试")
            doc.status = DocumentStatus.AUDITED.value
            doc.review_status = ReviewStatus.APPROVED.value
            user_info = await self.get_user_info(operator_id)
            doc.updated_by = operator_id
            doc.updated_by_name = user_info["name"]
            await doc.save()
        return await self.apply(tenant_id, change_id, operator_id)

    async def approve(
        self, tenant_id: int, change_id: int, body: ApproveChangeRequest, operator_id: int
    ) -> SalesOrderChangeWithItemsResponse:
        async with in_transaction():
            doc = await self._lock_change(tenant_id, change_id)
            assert_sales_order_change_capability(doc, "approve")
            audit_required = await self.business_config_service.check_audit_required(
                tenant_id, "sales_order_change"
            )
            from core.services.approval.audit_flow_guard import assert_pending_approval_instance

            await assert_pending_approval_instance(
                tenant_id=tenant_id,
                entity_type="sales_order_change",
                entity_id=change_id,
                audit_required=audit_required,
                doc_label="销售变更单",
                verb="审核" if body.approved else "驳回",
            )
            doc.reviewer_id = operator_id
            doc.reviewer_name = await self.get_user_name(operator_id)
            doc.review_time = resolve_business_datetime()
            doc.review_remarks = body.review_remarks
            if body.approved:
                doc.status = DocumentStatus.AUDITED.value
                doc.review_status = ReviewStatus.APPROVED.value
            else:
                doc.status = DocumentStatus.REJECTED.value
                doc.review_status = ReviewStatus.REJECTED.value
            user_info = await self.get_user_info(operator_id)
            doc.updated_by = operator_id
            doc.updated_by_name = user_info["name"]
            await doc.save()
        if body.approved:
            return await self.apply(tenant_id, change_id, operator_id)
        return await self._to_detail(doc)

    async def withdraw(
        self,
        tenant_id: int,
        change_id: int,
        operator_id: int,
        current_user: Optional[User] = None,
    ) -> SalesOrderChangeWithItemsResponse:
        """已提交撤销为草稿；待审核撤回为已提交。"""
        doc = await SalesOrderChangeOrder.get_or_none(tenant_id=tenant_id, id=change_id, deleted_at__isnull=True)
        if not doc:
            raise NotFoundError(f"销售变更单不存在: {change_id}")
        await self._assert_change_visible_if_user(doc, tenant_id=tenant_id, current_user=current_user)
        assert_sales_order_change_capability(doc, "withdraw_submit")
        if is_submitted_status(doc.status):
            doc.status = DocumentStatus.DRAFT.value
            doc.review_status = ReviewStatus.DRAFT.value
        else:
            try:
                from core.services.approval.approval_instance_service import ApprovalInstanceService

                await ApprovalInstanceService.cancel_approval(
                    tenant_id=tenant_id,
                    entity_type="sales_order_change",
                    entity_id=change_id,
                    operator_id=operator_id,
                )
            except Exception as e:
                logger.exception("取消销售变更单审批流程失败 change_id={}: {}", change_id, e)
                raise BusinessLogicError("撤回失败：无法取消审批流程，请重试") from e
            doc.status = DocumentStatus.SUBMITTED.value
            doc.review_status = ReviewStatus.DRAFT.value
        user_info = await self.get_user_info(operator_id)
        doc.updated_by = operator_id
        doc.updated_by_name = user_info["name"]
        await doc.save()
        return await self._to_detail(doc)

    async def revoke_sales_order_change_approval(
        self,
        tenant_id: int,
        change_id: int,
        operator_id: int,
    ) -> SalesOrderChangeWithItemsResponse:
        """撤销审核：一律回到草稿，须重新提交再审。已生效变更单不可撤销。"""
        from core.services.approval.audit_transition import resolve_revoke_to_draft_landing_phase
        from core.services.approval.uni_audit_service import UniAuditService

        doc = await SalesOrderChangeOrder.get_or_none(
            tenant_id=tenant_id, id=change_id, deleted_at__isnull=True
        )
        if not doc:
            raise NotFoundError(f"销售变更单不存在: {change_id}")
        assert_sales_order_change_capability(doc, "revoke_approval")

        audit_required = await self.business_config_service.check_audit_required(
            tenant_id, "sales_order_change"
        )
        _ = resolve_revoke_to_draft_landing_phase(manual_audit_enabled=audit_required)

        async def _do_revoke() -> SalesOrderChangeWithItemsResponse:
            async with in_transaction():
                doc = await self._lock_change(tenant_id, change_id)
                assert_sales_order_change_capability(doc, "revoke_approval")
                user_info = await self.get_user_info(operator_id)
                doc.status = DocumentStatus.DRAFT.value
                doc.review_status = ReviewStatus.DRAFT.value
                doc.reviewer_id = None
                doc.reviewer_name = None
                doc.review_time = None
                doc.review_remarks = None
                doc.updated_by = operator_id
                doc.updated_by_name = user_info["name"]
                await doc.save()
            return await self._to_detail(doc)

        return await UniAuditService.revoke_with_flow_fallback(
            tenant_id=tenant_id,
            entity_type="sales_order_change",
            entity_id=change_id,
            operator_id=operator_id,
            flow_revoke=_do_revoke,
        )

    async def preview_impact(
        self, tenant_id: int, change_id: int, current_user: User
    ) -> ChangeImpactPreviewResponse:
        from apps.kuaizhizao.services.document_relation_new_service import DocumentRelationNewService

        doc = await self.get_by_id(tenant_id, change_id, current_user=current_user)
        impact = await DocumentRelationNewService().get_change_impact_sales_order(
            tenant_id, doc.source_order_id, current_user=current_user
        )
        return ChangeImpactPreviewResponse(
            blocking_errors=[],
            warnings=[],
            affected_demands=impact.get("affected_demands", []),
            affected_computations=impact.get("affected_computations", []),
            affected_plans=impact.get("affected_plans", []),
            affected_work_orders=impact.get("affected_work_orders", []),
            recommended_actions=impact.get("recommended_actions", []),
        )

    async def apply(
        self, tenant_id: int, change_id: int, operator_id: int, current_user: Optional[User] = None
    ) -> SalesOrderChangeWithItemsResponse:
        from apps.kuaizhizao.services.sales_order_service import (
            SalesOrderService,
            _normalize_customer_order_no,
        )
        from apps.kuaizhizao.constants.price_type import DEFAULT_SALES_PRICE_TYPE
        from apps.kuaizhizao.utils.sales_price_amount import stored_sales_line_amount

        svc = SalesOrderService()
        async with in_transaction():
            doc = await self._lock_change(tenant_id, change_id)
            await self._assert_change_visible_if_user(doc, tenant_id=tenant_id, current_user=current_user)
            if doc.applied_at or doc.status == OrderChangeApplyStatus.APPLIED.value:
                return await self._to_detail(doc)
            assert_sales_order_change_capability(doc, "apply")
            order = await SalesOrder.filter(
                tenant_id=tenant_id, id=doc.source_order_id, deleted_at__isnull=True
            ).select_for_update().first()
            if not order:
                raise NotFoundError("原销售订单不存在")
            old_total = Decimal(str(order.total_amount or 0))
            old_qty = Decimal(str(order.total_quantity or 0))
            items = await SalesOrderChangeItem.filter(tenant_id=tenant_id, change_order_id=doc.id).all()

            current_so_items = await SalesOrderItem.filter(
                tenant_id=tenant_id, sales_order_id=order.id
            ).all()
            remaining_material_by_item_id = {
                int(row.id): int(row.material_id)
                for row in current_so_items
                if int(getattr(row, "material_id", 0) or 0) > 0
            }
            added_material_ids: List[int] = []
            for ch in items:
                if ch.change_type == OrderChangeLineType.LINE_ADD.value:
                    if ch.material_id:
                        added_material_ids.append(int(ch.material_id))
                    continue
                if not ch.source_item_id:
                    continue
                if ch.change_type == OrderChangeLineType.LINE_CANCEL.value:
                    remaining_material_by_item_id.pop(int(ch.source_item_id), None)
            from apps.kuaizhizao.services.document_material_sync_consistency import (
                validate_saved_document_material_sync,
            )

            await validate_saved_document_material_sync(
                tenant_id=tenant_id,
                material_ids=[
                    *remaining_material_by_item_id.values(),
                    *added_material_ids,
                ],
                document_label="销售订单",
            )

            # 生效时行金额与销售订单建单同口径：按订单价格类型与行税率落库，赠品为 0
            order_price_type = getattr(order, "price_type", None) or DEFAULT_SALES_PRICE_TYPE

            def _order_line_amount(qty: Decimal, price: Decimal, tax_rate: Decimal, *, is_gift: bool) -> Decimal:
                return SalesOrderService._money(
                    stored_sales_line_amount(qty, price, tax_rate, order_price_type, is_gift=is_gift)
                )

            header_customer_order_sync = False
            if doc.header_changes:
                for field, val in doc.header_changes.items():
                    if field not in SALES_ORDER_CHANGE_HEADER_FIELDS:
                        continue
                    if field == "customer_order_no":
                        val = _normalize_customer_order_no(val)
                        header_customer_order_sync = True
                    if hasattr(order, field):
                        setattr(order, field, val)

            for ch in items:
                if ch.change_type == OrderChangeLineType.LINE_ADD.value:
                    qty = Decimal(str(ch.after_quantity or 0))
                    price = Decimal(str(ch.after_unit_price or 0))
                    delivery = ch.after_delivery_date or order.delivery_date
                    if not ch.material_id:
                        raise BusinessLogicError("新增行缺少物料")
                    if not delivery:
                        raise BusinessLogicError("新增行缺少交货日期")
                    if ch.tax_rate is None:
                        raise BusinessLogicError("新增行缺少税率，请重新编辑变更单并填写税率后再生效")
                    tax_rate = Decimal(str(ch.tax_rate))
                    # 新增行的赠品标记 / 变体属性随变更行落到新订单行；赠品行金额为 0
                    add_is_gift = bool(ch.after_is_gift)
                    item_amt = _order_line_amount(qty, price, tax_rate, is_gift=add_is_gift)
                    existing_line_nos = [
                        int(v)
                        for v in await SalesOrderItem.filter(
                            tenant_id=tenant_id, sales_order_id=order.id
                        ).values_list("line_no", flat=True)
                        if v
                    ]
                    await SalesOrderItem.create(
                        tenant_id=tenant_id,
                        sales_order_id=order.id,
                        line_no=(max(existing_line_nos) + 1) if existing_line_nos else 1,
                        material_id=ch.material_id,
                        material_code=ch.material_code or "",
                        material_name=ch.material_name or "",
                        material_spec=ch.material_spec,
                        **partner_snapshot_fields_from_source_line(ch),
                        material_unit=ch.material_unit or "",
                        # 新增行的副数量读变更行（新增行没有来源行可沿用）
                        aux_quantity=ch.after_aux_quantity,
                        aux_unit=ch.after_aux_unit,
                        unit_conversion_rate=None,
                        is_gift=add_is_gift,
                        gift_ref_unit_price=price if add_is_gift else None,
                        variant_attributes=ch.after_variant_attributes,
                        order_quantity=qty,
                        delivered_quantity=Decimal("0"),
                        remaining_quantity=qty,
                        unit_price=price,
                        tax_rate=tax_rate,
                        total_amount=item_amt,
                        delivery_date=delivery,
                        notes=ch.notes,
                        customer_order_no=getattr(order, "customer_order_no", None),
                        customer_order_no_is_explicit=False,
                    )
                    continue

                if not ch.source_item_id:
                    continue
                so_item = await SalesOrderItem.get_or_none(
                    tenant_id=tenant_id, id=ch.source_item_id, sales_order_id=order.id
                )
                if not so_item:
                    continue
                if ch.change_type == OrderChangeLineType.LINE_CANCEL.value:
                    await so_item.delete()
                    continue
                if ch.after_quantity is not None:
                    so_item.order_quantity = ch.after_quantity
                if ch.after_unit_price is not None:
                    so_item.unit_price = ch.after_unit_price
                so_item.delivery_date = ch.after_delivery_date or so_item.delivery_date
                if ch.tax_rate is not None:
                    so_item.tax_rate = Decimal(str(ch.tax_rate))
                # 副数量：变更行填了变更后副数量才改订单行，没填保持订单行原值
                if ch.after_aux_quantity is not None:
                    so_item.aux_quantity = Decimal(str(ch.after_aux_quantity))
                delivered = Decimal(str(so_item.delivered_quantity or 0))
                so_item.remaining_quantity = max(Decimal("0"), so_item.order_quantity - delivered)
                so_item.total_amount = _order_line_amount(
                    Decimal(str(so_item.order_quantity or 0)),
                    Decimal(str(so_item.unit_price or 0)),
                    Decimal(str(so_item.tax_rate or 0)),
                    is_gift=bool(getattr(so_item, "is_gift", False)),
                )
                await so_item.save()

            user_info = await self.get_user_info(operator_id)
            order.updated_by = operator_id
            order.updated_by_name = user_info["name"]
            await order.save()
            await svc._sync_sales_order_header_from_items(tenant_id, order.id)
            if header_customer_order_sync:
                await SalesOrderItem.filter(
                    tenant_id=tenant_id,
                    sales_order_id=order.id,
                    customer_order_no_is_explicit=False,
                ).update(customer_order_no=order.customer_order_no)

            contract_id = getattr(order, "contract_id", None)
            if contract_id:
                from apps.kuaizhizao.models.sales_contract import SalesContract

                await order.refresh_from_db(fields=["total_amount", "total_quantity"])
                contract = await SalesContract.filter(
                    tenant_id=tenant_id, id=contract_id, deleted_at__isnull=True
                ).select_for_update().first()
                if contract:
                    delta_amt = Decimal(str(order.total_amount or 0)) - old_total
                    delta_qty = Decimal(str(order.total_quantity or 0)) - old_qty
                    if delta_amt != 0 or delta_qty != 0:
                        new_released_amt = Decimal(str(contract.released_amount or 0)) + delta_amt
                        new_released_qty = Decimal(str(contract.released_quantity or 0)) + delta_qty
                        if new_released_amt < 0 or new_released_qty < 0:
                            raise BusinessLogicError("变更导致合同释放量为负，请先调整变更内容")
                        total_amt = Decimal(str(contract.total_amount or 0))
                        total_qty = Decimal(str(contract.total_quantity or 0))
                        if total_amt > 0 and new_released_amt > total_amt:
                            raise BusinessLogicError("变更导致合同释放金额超过合同总额")
                        if total_qty > 0 and new_released_qty > total_qty:
                            raise BusinessLogicError("变更导致合同释放数量超过合同总量")
                        contract.released_amount = new_released_amt
                        contract.released_quantity = new_released_qty
                        contract.updated_by = operator_id
                        contract.updated_by_name = user_info["name"]
                        await contract.save(
                            update_fields=[
                                "released_amount",
                                "released_quantity",
                                "updated_by",
                                "updated_by_name",
                                "updated_at",
                            ]
                        )

            doc.status = OrderChangeApplyStatus.APPLIED.value
            doc.applied_at = resolve_business_datetime()
            doc.applied_by = operator_id
            doc.updated_by = operator_id
            doc.updated_by_name = user_info["name"]
            await doc.save()

        await svc._sync_demand_if_exists(tenant_id, order.id, operator_id)
        try:
            from apps.kuaizhizao.services.document_relation_service import DocumentRelationService
            await DocumentRelationService().apply_upstream_change_impact(tenant_id, "sales_order", order.id)
        except Exception as e:
            logger.warning("销售变更生效-上游计划影响标记失败 change_id=%s: %s", change_id, e)
        try:
            from apps.kuaizhizao.services.demand_change_event_service import DemandChangeEventService
            await DemandChangeEventService().create_event(
                tenant_id=tenant_id,
                event_type="order",
                source_type="sales_order",
                source_id=order.id,
                source_code=order.order_code,
                source_name=order.order_code,
                changed_fields=["sales_order_change_applied"],
                payload={"change_order_id": doc.id, "change_code": doc.change_code},
                effective_at=resolve_business_datetime(),
                trigger_reason="sales_order_change_applied",
                requested_by=operator_id,
                correlation_id=f"sales_order_change:{doc.id}",
                auto_create_task=True,
            )
        except Exception as e:
            logger.warning(
                "销售变更生效-创建需求变更事件失败 change_id=%s order_id=%s: %s",
                change_id,
                order.id,
                e,
            )

        try:
            from apps.kuaizhizao.schemas.document_relation import DocumentRelationCreate
            from apps.kuaizhizao.services.document_relation_new_service import DocumentRelationNewService
            await DocumentRelationNewService().create_relation(
                tenant_id=tenant_id,
                relation_data=DocumentRelationCreate(
                    source_type="sales_order",
                    source_id=order.id,
                    source_code=order.order_code,
                    source_name=order.order_code,
                    target_type="sales_order_change",
                    target_id=doc.id,
                    target_code=doc.change_code,
                    target_name=doc.change_code,
                    relation_type="source",
                    relation_mode="push",
                    relation_desc="销售订单变更",
                ),
                created_by=operator_id,
            )
        except Exception:
            pass

        return await self._to_detail(doc)

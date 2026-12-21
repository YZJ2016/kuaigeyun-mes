"""
送货单服务模块

在销售出库前/后向客户发送发货通知，记录物流信息。不直接动库存。

Author: RiverEdge Team
Date: 2026-02-19
"""

from typing import List, Dict, Any, Optional, Sequence, Tuple
from datetime import date, datetime
from decimal import Decimal
import logging
from tortoise.transactions import in_transaction
from tortoise.expressions import Q

from apps.common.base_service import AppBaseService
from apps.kuaizhizao.models.delivery_notice import DeliveryNotice
from apps.kuaizhizao.models.delivery_notice_item import DeliveryNoticeItem
from apps.kuaizhizao.models.sales_delivery import SalesDelivery
from apps.kuaizhizao.models.sales_delivery_item import SalesDeliveryItem
from apps.kuaizhizao.schemas.delivery_notice import (
    DeliveryNoticeCreate,
    DeliveryNoticeUpdate,
    DeliveryNoticeResponse,
    DeliveryNoticeListResponse,
    DeliveryNoticeWithItemsResponse,
    DeliveryNoticeItemCreate,
    DeliveryNoticeItemResponse,
    DeliveryNoticePullCandidate,
    DeliveryNoticePullPreviewLine,
    DeliveryNoticePullPreviewResponse,
)
from apps.kuaizhizao.utils.document_line_material_snapshot import (
    partner_snapshot_fields_from_source_line,
)
from apps.kuaizhizao.utils.material_dual_quantity_utils import (
    document_line_dual_quantity_for_push,
)
from apps.kuaizhizao.utils.document_staff_snapshot import (
    STAFF_SNAPSHOT_FIELDS,
    resolve_staff_snapshot_for_create,
    snapshot_department_field,
)
from infra.exceptions.exceptions import NotFoundError, BusinessLogicError, ValidationError
from infra.services.business_config_service import BusinessConfigService
from core.utils.timezone_utils import resolve_business_datetime, today_site_str, to_site_date

logger = logging.getLogger(__name__)


class DeliveryNoticeService(AppBaseService[DeliveryNotice]):
    """送货单服务"""

    def __init__(self):
        super().__init__(DeliveryNotice)
        self.business_config_service = BusinessConfigService()

    @staticmethod
    def _delivery_notice_line_amount(
        qty: Decimal,
        unit_price: Any,
        *,
        sales_delivery_item: Any = None,
        price_type: Optional[str] = None,
        is_gift: bool = False,
    ) -> Decimal:
        if is_gift or bool(getattr(sales_delivery_item, "is_gift", False)):
            # 赠品行不收费：金额为 0
            return Decimal("0")
        if sales_delivery_item is not None and price_type is not None:
            from apps.kuaizhizao.constants.price_type import normalize_price_type
            from apps.kuaizhizao.utils.sales_price_amount import stored_sales_line_amount

            return stored_sales_line_amount(
                qty,
                unit_price,
                getattr(sales_delivery_item, "tax_rate", 0) or 0,
                normalize_price_type(price_type),
            )
        from apps.kuaizhizao.utils.document_amount_write import line_total_qty_unit_price

        return line_total_qty_unit_price(qty, unit_price)

    @staticmethod
    def _resolve_notice_line_gift(item_data: Any, delivery_line: Any = None) -> bool:
        """行上传了赠品标记用行的；没传时取关联的销售出库行；都没有为非赠品。"""
        if "is_gift" in (getattr(item_data, "model_fields_set", set()) or set()):
            return bool(getattr(item_data, "is_gift", False))
        if delivery_line is not None:
            return bool(getattr(delivery_line, "is_gift", False))
        return False

    async def batch_sales_deliveries_have_notice(
        self,
        tenant_id: int,
        sales_delivery_ids: List[int],
    ) -> Dict[int, bool]:
        if not sales_delivery_ids:
            return {}
        rows = await DeliveryNotice.filter(
            tenant_id=tenant_id,
            sales_delivery_id__in=sales_delivery_ids,
            deleted_at__isnull=True,
        ).values_list("sales_delivery_id", flat=True)
        linked = {int(row) for row in rows if row is not None}
        return {int(delivery_id): int(delivery_id) in linked for delivery_id in sales_delivery_ids}

    async def batch_sales_deliveries_have_noticeable_lines(
        self,
        tenant_id: int,
        sales_delivery_ids: List[int],
    ) -> Dict[int, bool]:
        if not sales_delivery_ids:
            return {}
        rows = await SalesDeliveryItem.filter(
            tenant_id=tenant_id,
            delivery_id__in=sales_delivery_ids,
            delivery_quantity__gt=0,
        ).values_list("delivery_id", flat=True)
        with_lines = {int(row) for row in rows if row is not None}
        return {int(delivery_id): int(delivery_id) in with_lines for delivery_id in sales_delivery_ids}

    async def batch_sales_delivery_notice_remaining_flags(
        self,
        tenant_id: int,
        sales_delivery_ids: List[int],
    ) -> Dict[int, Dict[str, bool]]:
        """列表下推送货单：按剩余可通知量计算 has_lines / has_remaining。"""
        result: Dict[int, Dict[str, bool]] = {
            int(delivery_id): {"has_lines": False, "has_remaining": False}
            for delivery_id in sales_delivery_ids
        }
        if not sales_delivery_ids:
            return result
        items = await SalesDeliveryItem.filter(
            tenant_id=tenant_id,
            delivery_id__in=sales_delivery_ids,
            delivery_quantity__gt=0,
        ).all()
        if not items:
            return result
        noticed_by_item = await self.noticed_qty_by_sales_delivery_item_ids(
            tenant_id,
            [int(row.id) for row in items if row.id is not None],
        )
        for item in items:
            delivery_id = int(item.delivery_id)
            if delivery_id not in result:
                continue
            result[delivery_id]["has_lines"] = True
            remaining = max(
                0.0,
                float(item.delivery_quantity or 0) - noticed_by_item.get(int(item.id), 0.0),
            )
            if remaining > 0:
                result[delivery_id]["has_remaining"] = True
        return result

    async def noticed_qty_by_sales_delivery_item_ids(
        self,
        tenant_id: int,
        item_ids: List[int],
    ) -> Dict[int, float]:
        """已通知量按销售出库明细归属，不能按送货单头表出库单号。"""
        noticed, _noticed_aux = await self._noticed_qty_by_sales_delivery_item_ids(
            tenant_id, item_ids
        )
        return noticed

    async def _noticed_qty_by_sales_delivery_item_ids(
        self,
        tenant_id: int,
        item_ids: List[int],
    ) -> Tuple[Dict[int, float], Dict[int, Decimal]]:
        """已通知主数量 / 副数量，均按销售出库明细归属（副数量不按主数量比例反推）。"""
        selected = [int(v) for v in item_ids if v is not None]
        if not selected:
            return {}, {}
        notice_items = await DeliveryNoticeItem.filter(
            tenant_id=tenant_id,
            delivery_item_id__in=selected,
        ).all()
        notice_ids = {int(row.notice_id) for row in notice_items if row.notice_id is not None}
        if not notice_ids:
            return {}, {}
        active_ids = {
            int(row)
            for row in await DeliveryNotice.filter(
                tenant_id=tenant_id,
                id__in=list(notice_ids),
                deleted_at__isnull=True,
            ).values_list("id", flat=True)
        }
        noticed: Dict[int, float] = {}
        noticed_aux: Dict[int, Decimal] = {}
        for row in notice_items:
            if int(row.notice_id) not in active_ids:
                continue
            item_id = int(row.delivery_item_id or 0)
            if item_id <= 0:
                continue
            noticed[item_id] = noticed.get(item_id, 0.0) + float(row.notice_quantity or 0)
            aux = getattr(row, "aux_quantity", None)
            if aux is not None:
                noticed_aux[item_id] = noticed_aux.get(item_id, Decimal("0")) + Decimal(str(aux))
        return noticed, noticed_aux

    async def list_delivery_notice_pull_lines(
        self,
        tenant_id: int,
        *,
        skip: int = 0,
        limit: int = 20,
        keyword: Optional[str] = None,
        sales_delivery_id: Optional[int] = None,
        pullable_only: bool = True,
        date_from: Optional[date] = None,
        date_to: Optional[date] = None,
    ) -> Dict[str, Any]:
        """开口销售出库行：可转送货单的剩余明细。"""
        from apps.kuaizhizao.services.document_action_policy.sales_delivery import (
            _CANCELLED,
        )

        from apps.kuaizhizao.utils.pull_query_date_filter import apply_pull_query_document_date_filter
        from apps.kuaizhizao.utils.sales_delivery_helper import sales_delivery_reference_date_str

        delivery_query = SalesDelivery.filter(tenant_id=tenant_id, deleted_at__isnull=True)
        if sales_delivery_id is not None:
            delivery_query = delivery_query.filter(id=int(sales_delivery_id))
        delivery_query = apply_pull_query_document_date_filter(
            delivery_query,
            field="delivery_time",
            kind="datetime",
            date_from=date_from,
            date_to=date_to,
        )
        deliveries = await delivery_query.only(
            "id",
            "delivery_code",
            "status",
            "customer_id",
            "customer_name",
            "delivery_time",
        )
        delivery_by_id = {int(row.id): row for row in deliveries}
        if not delivery_by_id:
            return {"data": [], "total": 0}

        items = await SalesDeliveryItem.filter(
            tenant_id=tenant_id,
            delivery_id__in=list(delivery_by_id.keys()),
        ).all()
        noticed_by_item, noticed_aux_by_item = await self._noticed_qty_by_sales_delivery_item_ids(
            tenant_id,
            [int(row.id) for row in items if row.id is not None],
        )
        from apps.kuaizhizao.utils.pull_open_line_quantity import enrich_pull_line_from_source_item

        kw = (keyword or "").strip().lower()
        lines: List[Dict[str, Any]] = []
        for item in items:
            delivery = delivery_by_id.get(int(item.delivery_id))
            if not delivery:
                continue
            qty = float(item.delivery_quantity or 0)
            if qty <= 0:
                continue
            pushed = noticed_by_item.get(int(item.id), 0.0)
            remaining = max(0.0, qty - pushed)
            status = str(delivery.status or "").strip()
            selectable = (
                status not in _CANCELLED
                and bool(delivery.customer_id)
                and remaining > 0
            )
            if pullable_only and not selectable:
                continue
            material_code = str(item.material_code or "").strip()
            material_name = str(item.material_name or "").strip()
            material_spec = str(item.material_spec or "").strip()
            if kw:
                haystack = " ".join([material_code, material_name, material_spec]).lower()
                if kw not in haystack:
                    continue
            row: Dict[str, Any] = {
                "id": int(item.id),
                "sales_delivery_id": int(item.delivery_id),
                "delivery_code": delivery.delivery_code,
                "customer_id": delivery.customer_id,
                "customer_name": delivery.customer_name,
                "material_id": item.material_id,
                "material_code": material_code,
                "material_name": material_name,
                "material_spec": material_spec or None,
                **partner_snapshot_fields_from_source_line(item),
                "unit": item.material_unit or "个",
                "required_date": sales_delivery_reference_date_str(delivery),
                "is_gift": bool(getattr(item, "is_gift", False)),
            }
            lines.append(
                enrich_pull_line_from_source_item(
                    row,
                    item,
                    suggested_primary=qty,
                    pushed_primary=pushed,
                    remaining_primary=remaining,
                    occupied_aux_pushed=noticed_aux_by_item.get(int(item.id), Decimal("0")),
                )
            )
        lines.sort(
            key=lambda row: (
                str(row.get("delivery_code") or ""),
                str(row.get("material_code") or ""),
                int(row.get("id") or 0),
            )
        )
        from apps.kuaizhizao.utils.inventory_helper import paginate_pull_lines_with_stock

        return await paginate_pull_lines_with_stock(tenant_id, lines, skip, limit)

    @staticmethod
    async def _link_source_delivery(
        tenant_id: int,
        delivery: SalesDelivery,
        notice: DeliveryNotice,
        created_by: int,
    ) -> None:
        """给来源出库单建一条「出库 → 送货单」单据关联；合并多张出库单时每张都建，保证可追溯。"""
        try:
            from apps.kuaizhizao.schemas.document_relation import DocumentRelationCreate
            from apps.kuaizhizao.services.document_relation_new_service import DocumentRelationNewService

            await DocumentRelationNewService().create_relation(
                tenant_id=tenant_id,
                relation_data=DocumentRelationCreate(
                    source_type="sales_delivery",
                    source_id=int(delivery.id),
                    source_code=delivery.delivery_code,
                    target_type="delivery_notice",
                    target_id=int(notice.id),
                    target_code=notice.notice_code,
                    relation_type="source",
                    relation_mode="push",
                    relation_desc="销售出库单下推送货单",
                ),
                created_by=created_by,
            )
        except Exception as rel_err:
            logger.warning("建立销售出库→送货单关联失败: %s", rel_err)

    async def create_delivery_notices_from_sales_delivery_items(
        self,
        tenant_id: int,
        item_ids: List[int],
        created_by: int,
    ) -> Dict[str, Any]:
        """按销售出库行 id 建送货单，可跨多张出库单；同客户合并一张。"""
        from apps.kuaizhizao.services.document_action_policy.sales_delivery import (
            _CANCELLED,
        )
        from apps.kuaizhizao.utils.sales_delivery_helper import sales_delivery_reference_date

        selected_ids = [int(v) for v in item_ids if v is not None]
        if not selected_ids:
            raise BusinessLogicError("请至少选择一条可通知销售出库明细")
        items = await SalesDeliveryItem.filter(tenant_id=tenant_id, id__in=selected_ids).all()
        if not items:
            raise BusinessLogicError("没有可通知的销售出库行")
        delivery_ids = sorted({int(row.delivery_id) for row in items})
        deliveries = await SalesDelivery.filter(
            tenant_id=tenant_id,
            id__in=delivery_ids,
            deleted_at__isnull=True,
        ).all()
        delivery_by_id = {int(row.id): row for row in deliveries}
        if len(delivery_by_id) != len(delivery_ids):
            raise NotFoundError("销售出库单不存在")
        noticed_by_item = await self.noticed_qty_by_sales_delivery_item_ids(tenant_id, selected_ids)

        def _max_notice_qty(delivery_item: SalesDeliveryItem) -> float:
            qty = float(delivery_item.delivery_quantity or 0)
            pushed = noticed_by_item.get(int(delivery_item.id), 0.0)
            return max(0.0, qty - pushed)

        for delivery in deliveries:
            status = str(delivery.status or "").strip()
            if status in _CANCELLED:
                raise BusinessLogicError("销售出库单已取消，不可下推送货单")
            if not delivery.customer_id:
                raise BusinessLogicError("销售出库单缺少客户，不可下推送货单")

        groups: Dict[int, List[SalesDeliveryItem]] = {}
        for item in items:
            groups.setdefault(int(delivery_by_id[int(item.delivery_id)].customer_id or 0), []).append(item)

        notices_out: List[Dict[str, Any]] = []
        for customer_id, group_items in groups.items():
            if customer_id <= 0:
                raise BusinessLogicError("销售出库单缺少客户，不可下推送货单")
            notice_items: List[DeliveryNoticeItemCreate] = []
            remaining_items: List[SalesDeliveryItem] = []
            for item in group_items:
                qty = _max_notice_qty(item)
                if qty <= 0:
                    continue
                if not item.material_id:
                    raise ValidationError("销售出库单存在缺失物料ID的明细，无法下推送货单")
                remaining_items.append(item)
                notice_items.append(
                    DeliveryNoticeItemCreate(
                        line_no=int(getattr(item, "line_no", 0) or 0) or len(notice_items) + 1,
                        material_id=int(item.material_id),
                        material_code=str(item.material_code or ""),
                        material_name=str(item.material_name or ""),
                        material_spec=item.material_spec or "",
                        **partner_snapshot_fields_from_source_line(item),
                        material_unit=str(item.material_unit or "个"),
                        notice_quantity=qty,
                        **document_line_dual_quantity_for_push(
                            item, source_primary_qty=item.delivery_quantity, push_primary_qty=qty
                        ),
                        unit_price=float(item.unit_price or 0),
                        is_gift=bool(getattr(item, "is_gift", False)),
                        # 属性（配置件）随出库行带到送货单行
                        variant_attributes=getattr(item, "variant_attributes", None),
                        delivery_item_id=int(item.id),
                        notes=getattr(item, "notes", None),
                    )
                )
            if not notice_items:
                raise BusinessLogicError("所选明细已全部通知，无法创建送货单")
            primary = delivery_by_id[int(remaining_items[0].delivery_id)]
            planned = sales_delivery_reference_date(primary) or to_site_date(resolve_business_datetime())
            # 跨出库单合并成一张时，表头只挂第一张：全部来源单号写进备注、并逐张建单据关联，
            # 全链路跟踪与下游都能找全；来源出库单的备注同时带到送货单
            source_delivery_ids = list(dict.fromkeys(int(row.delivery_id) for row in remaining_items))
            notes_parts: List[str] = []
            if len(source_delivery_ids) > 1:
                merged_codes = "、".join(
                    str(delivery_by_id[did].delivery_code or "") for did in source_delivery_ids
                )
                notes_parts.append(f"合并自销售出库单 {merged_codes}")
            source_notes = str(getattr(primary, "notes", None) or "").strip()
            if source_notes:
                notes_parts.append(source_notes)
            # 送货日期（单据日期）取来源出库单的出库日期；承运与运单号随出库单带过来
            created = await self.create_delivery_notice(
                tenant_id,
                DeliveryNoticeCreate(
                    sales_delivery_id=int(primary.id),
                    sales_delivery_code=str(primary.delivery_code or ""),
                    sales_order_id=primary.sales_order_id,
                    sales_order_code=primary.sales_order_code,
                    customer_id=int(primary.customer_id),
                    customer_name=str(primary.customer_name or ""),
                    customer_contact=getattr(primary, "customer_contact", None),
                    customer_phone=getattr(primary, "customer_phone", None),
                    customer_order_no=getattr(primary, "customer_order_no", None),
                    planned_delivery_date=planned,
                    notice_date=planned,
                    carrier=self._carrier_from_source(primary),
                    tracking_number=getattr(primary, "tracking_number", None),
                    shipping_address=getattr(primary, "shipping_address", None),
                    notes="；".join(notes_parts) or None,
                    items=notice_items,
                ),
                created_by,
            )
            for did in source_delivery_ids:
                await self._link_source_delivery(tenant_id, delivery_by_id[did], created, created_by)
            notices_out.append(
                {
                    "notice_id": created.id,
                    "notice_code": created.notice_code,
                }
            )
        return {
            "success": True,
            "message": f"已创建 {len(notices_out)} 张送货单",
            "notice_id": notices_out[0]["notice_id"] if len(notices_out) == 1 else None,
            "notice_code": notices_out[0]["notice_code"] if len(notices_out) == 1 else None,
            "notices": notices_out,
        }

    async def list_delivery_notice_pull_candidates(
        self,
        tenant_id: int,
        *,
        keyword: Optional[str] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> Dict[str, Any]:
        from apps.kuaizhizao.services.document_action_policy.sales_delivery import (
            derive_sales_delivery_pull_capabilities,
        )

        from apps.kuaizhizao.utils.sales_delivery_helper import sales_delivery_reference_date

        query = SalesDelivery.filter(tenant_id=tenant_id, deleted_at__isnull=True)
        if keyword:
            kw = keyword.strip()
            if kw:
                query = query.filter(
                    Q(delivery_code__icontains=kw)
                    | Q(sales_order_code__icontains=kw)
                    | Q(customer_name__icontains=kw)
                )
        total = await query.count()
        deliveries = await query.offset(skip).limit(limit).order_by("-created_at")
        delivery_ids = [int(d.id) for d in deliveries if d.id is not None]
        notice_by_id = await self.batch_sales_deliveries_have_notice(tenant_id, delivery_ids)
        lines_by_id = await self.batch_sales_deliveries_have_noticeable_lines(tenant_id, delivery_ids)

        candidates: List[DeliveryNoticePullCandidate] = []
        for delivery in deliveries:
            delivery_id = int(delivery.id)
            has_notice = notice_by_id.get(delivery_id, False)
            has_lines = lines_by_id.get(delivery_id, False)
            caps = derive_sales_delivery_pull_capabilities(
                delivery,
                has_delivery_notice=has_notice,
                has_noticeable_lines=has_lines,
            )
            pullable = bool(caps.push_delivery_notice.allowed)
            candidates.append(
                DeliveryNoticePullCandidate(
                    id=delivery_id,
                    delivery_code=str(delivery.delivery_code or ""),
                    sales_order_id=delivery.sales_order_id,
                    sales_order_code=delivery.sales_order_code,
                    customer_id=int(delivery.customer_id),
                    customer_name=str(delivery.customer_name or ""),
                    status=str(delivery.status or ""),
                    delivery_date=sales_delivery_reference_date(delivery),
                    updated_at=delivery.updated_at,
                    pullable=pullable,
                    capabilities=caps,
                )
            )
        return {
            "data": [item.model_dump() for item in candidates],
            "total": total,
            "success": True,
        }

    async def get_delivery_notice_pull_preview(
        self,
        tenant_id: int,
        sales_delivery_id: int,
    ) -> DeliveryNoticePullPreviewResponse:
        from apps.kuaizhizao.services.document_action_policy.sales_delivery import (
            assert_sales_delivery_pull_capability,
        )

        from apps.kuaizhizao.utils.sales_delivery_helper import sales_delivery_reference_date

        delivery = await SalesDelivery.get_or_none(
            tenant_id=tenant_id,
            id=sales_delivery_id,
            deleted_at__isnull=True,
        )
        if not delivery:
            raise NotFoundError(f"销售出库单不存在: {sales_delivery_id}")

        has_notice = bool(
            await DeliveryNotice.filter(
                tenant_id=tenant_id,
                sales_delivery_id=sales_delivery_id,
                deleted_at__isnull=True,
            ).exists()
        )
        items = await SalesDeliveryItem.filter(
            tenant_id=tenant_id,
            delivery_id=sales_delivery_id,
            delivery_quantity__gt=0,
        ).all()
        has_lines = len(items) > 0
        assert_sales_delivery_pull_capability(
            delivery,
            "push_delivery_notice",
            has_delivery_notice=has_notice,
            has_noticeable_lines=has_lines,
        )

        preview_lines: List[DeliveryNoticePullPreviewLine] = []
        for item in items:
            qty = float(item.delivery_quantity or 0)
            if qty <= 0:
                continue
            preview_lines.append(
                DeliveryNoticePullPreviewLine(
                    item_id=int(item.id),
                    material_id=int(item.material_id),
                    material_code=str(item.material_code or ""),
                    material_name=str(item.material_name or ""),
                    material_unit=str(item.material_unit or "个"),
                    quantity=qty,
                    pushed_quantity=0.0,
                    max_push_quantity=qty,
                    unit_price=float(item.unit_price or 0),
                    is_gift=bool(getattr(item, "is_gift", False)),
                    variant_attributes=getattr(item, "variant_attributes", None),
                    **document_line_dual_quantity_for_push(
                        item, source_primary_qty=item.delivery_quantity, push_primary_qty=qty
                    ),
                    **partner_snapshot_fields_from_source_line(item),
                )
            )

        message = None
        if not preview_lines:
            message = "sales_delivery.push_delivery_notice.no_lines"

        return DeliveryNoticePullPreviewResponse(
            sales_delivery_id=sales_delivery_id,
            sales_delivery_code=str(delivery.delivery_code or sales_delivery_id),
            customer_id=int(delivery.customer_id),
            customer_name=str(delivery.customer_name or ""),
            customer_contact=getattr(delivery, "customer_contact", None),
            customer_phone=getattr(delivery, "customer_phone", None),
            customer_order_no=getattr(delivery, "customer_order_no", None),
            sales_order_id=delivery.sales_order_id,
            sales_order_code=delivery.sales_order_code,
            planned_delivery_date=sales_delivery_reference_date(delivery),
            shipping_address=getattr(delivery, "shipping_address", None),
            carrier=getattr(delivery, "carrier", None),
            tracking_number=getattr(delivery, "tracking_number", None),
            items=preview_lines,
            message=message,
        )

    async def create_delivery_notice(
        self,
        tenant_id: int,
        notice_data: DeliveryNoticeCreate,
        created_by: int
    ) -> DeliveryNoticeResponse:
        """创建送货单"""
        is_enabled = await self.business_config_service.check_node_enabled(tenant_id, "delivery_notice")
        if not is_enabled:
            raise BusinessLogicError("送货单节点未启用，无法创建送货单")
        source_delivery = None
        if notice_data.sales_delivery_id:
            source_delivery = await SalesDelivery.get_or_none(
                tenant_id=tenant_id,
                id=notice_data.sales_delivery_id,
                deleted_at__isnull=True,
            )
            if not source_delivery:
                raise BusinessLogicError("销售出库单不存在或已删除，无法创建送货单")
            source_items = await SalesDeliveryItem.filter(
                tenant_id=tenant_id,
                delivery_id=notice_data.sales_delivery_id,
                delivery_quantity__gt=0,
            ).all()
            noticed_by_item = await self.noticed_qty_by_sales_delivery_item_ids(
                tenant_id,
                [int(row.id) for row in source_items if row.id is not None],
            )
            has_lines = len(source_items) > 0
            has_remaining = any(
                max(0.0, float(row.delivery_quantity or 0) - noticed_by_item.get(int(row.id), 0.0)) > 0
                for row in source_items
            )
            from apps.kuaizhizao.services.document_action_policy.sales_delivery import (
                assert_sales_delivery_pull_capability,
            )

            assert_sales_delivery_pull_capability(
                source_delivery,
                "push_delivery_notice",
                has_delivery_notice=has_lines and not has_remaining,
                has_noticeable_lines=has_remaining,
            )
        async with in_transaction():
            today = today_site_str()
            code = await self.generate_code(tenant_id, "DELIVERY_NOTICE_CODE", prefix=f"DN{today}")

            dump = notice_data.model_dump(exclude_unset=True, exclude={"items", "notice_code", "notice_date"})
            if notice_data.notice_code:
                code = notice_data.notice_code
            # 送货日期（单据日期）：传了用传的；否则取来源出库单的出库日期，没有来源单则取当天
            if "notice_date" in (getattr(notice_data, "model_fields_set", set()) or set()):
                dump["notice_date"] = notice_data.notice_date
            elif source_delivery is not None:
                from apps.kuaizhizao.utils.sales_delivery_helper import sales_delivery_reference_date

                dump["notice_date"] = sales_delivery_reference_date(source_delivery) or to_site_date(
                    resolve_business_datetime()
                )
            else:
                dump["notice_date"] = to_site_date(resolve_business_datetime())

            user_info = await self.get_user_info(created_by)
            # 业务员 / 部门：请求体传了用请求体的，否则随来源出库单带过来并落库；空白建单回填制单人及其部门
            for field in STAFF_SNAPSHOT_FIELDS:
                dump.pop(field, None)
            dump.update(
                await resolve_staff_snapshot_for_create(
                    data=notice_data,
                    source=source_delivery,
                    created_by=created_by,
                    created_by_name=user_info["name"],
                )
            )
            # 联系人 / 电话 / 客户订单号 / 收货地址 / 承运商 / 运单号：传了用传的，没传从来源出库单带入并落库
            dump.update(self._notice_logistics_kwargs(notice_data, source_delivery))
            notice = await DeliveryNotice.create(
                tenant_id=tenant_id,
                notice_code=code,
                **dump,
                created_by=created_by,
                created_by_name=user_info["name"],
                updated_by=created_by,
                updated_by_name=user_info["name"],
            )

            items = getattr(notice_data, "items", None) or []
            price_type = None
            if source_delivery is not None:
                from apps.kuaizhizao.constants.price_type import normalize_price_type

                price_type = normalize_price_type(getattr(source_delivery, "price_type", None))
            total_quantity, total_amount = await self._write_notice_items(
                tenant_id=tenant_id,
                notice=notice,
                items=items,
                price_type=price_type,
            )

            await DeliveryNotice.filter(tenant_id=tenant_id, id=notice.id).update(
                total_quantity=total_quantity,
                total_amount=total_amount
            )
            notice = await DeliveryNotice.get(tenant_id=tenant_id, id=notice.id)
            return DeliveryNoticeResponse.model_validate(notice)

    @staticmethod
    def _carrier_from_source(delivery: Any) -> Optional[str]:
        """送货单「承运商/物流方式」：来源出库单填了承运商用承运商，没填用它的发货方式。"""
        carrier = str(getattr(delivery, "carrier", None) or "").strip()
        if carrier:
            return carrier
        return str(getattr(delivery, "shipping_method", None) or "").strip() or None

    def _notice_logistics_kwargs(
        self,
        notice_data: Any,
        source_delivery: Any,
    ) -> Dict[str, Any]:
        """送货单物流组：请求体传了用请求体的，否则从来源出库单表头带入。"""
        from apps.kuaizhizao.utils.document_logistics_carry import logistics_kwargs

        inherited = logistics_kwargs(
            notice_data,
            source_delivery,
            fields=(
                "customer_contact",
                "customer_phone",
                "customer_order_no",
                "shipping_address",
                "tracking_number",
            ),
        )
        provided_carrier = str(getattr(notice_data, "carrier", None) or "").strip()
        if provided_carrier:
            inherited["carrier"] = provided_carrier
        elif source_delivery is not None:
            inherited["carrier"] = self._carrier_from_source(source_delivery)
        return inherited

    async def _write_notice_items(
        self,
        *,
        tenant_id: int,
        notice: DeliveryNotice,
        items: Sequence[DeliveryNoticeItemCreate],
        price_type: Optional[str],
    ) -> tuple[Decimal, Decimal]:
        """重建送货单明细并返回合计数量 / 金额（新建与编辑共用）。

        行快照：规格/型号取物料主数据；客户料号/品名行上没带时按客户映射补全，
        关联了销售出库行的优先沿用出库行的快照与副数量（下推带入的值保留）。
        """
        from apps.kuaizhizao.utils.document_line_material_snapshot import (
            apply_snapshot_to_line_dict,
            resolve_line_material_snapshots,
        )

        snapshots = await resolve_line_material_snapshots(
            tenant_id,
            partner_type="customer",
            partner_id=notice.customer_id,
            material_ids=[int(it.material_id) for it in items if it.material_id],
        )
        delivery_line_by_id: Dict[int, SalesDeliveryItem] = {}
        di_ids = {
            int(getattr(it, "delivery_item_id", 0) or 0)
            for it in items
            if int(getattr(it, "delivery_item_id", 0) or 0) > 0
        }
        if di_ids:
            for row in await SalesDeliveryItem.filter(tenant_id=tenant_id, id__in=list(di_ids)):
                delivery_line_by_id[int(row.id)] = row

        await DeliveryNoticeItem.filter(tenant_id=tenant_id, notice_id=notice.id).delete()
        total_quantity = Decimal(0)
        total_amount = Decimal(0)
        for index, item_data in enumerate(items, start=1):
            qty = Decimal(str(item_data.notice_quantity))
            di_id = int(getattr(item_data, "delivery_item_id", 0) or 0)
            delivery_line = delivery_line_by_id.get(di_id) if di_id > 0 else None
            # 赠品标记落在行上：行上传了用行的，没传取关联出库行的
            line_is_gift = self._resolve_notice_line_gift(item_data, delivery_line)
            amt = self._delivery_notice_line_amount(
                qty,
                item_data.unit_price,
                sales_delivery_item=delivery_line,
                price_type=price_type,
                is_gift=line_is_gift,
            )
            line_values: Dict[str, Any] = dict(
                item_data.model_dump(
                    exclude_unset=True,
                    exclude={"notice_quantity", "unit_price", "total_amount", "line_no"},
                )
            )
            line_values["is_gift"] = line_is_gift
            if delivery_line is not None:
                for key, src_val in partner_snapshot_fields_from_source_line(delivery_line).items():
                    if not str(line_values.get(key) or "").strip():
                        line_values[key] = src_val
                for key in ("aux_quantity", "aux_unit", "unit_conversion_rate"):
                    if line_values.get(key) is None:
                        line_values[key] = getattr(delivery_line, key, None)
                # 属性（配置件）随关联出库行带到送货单行
                if line_values.get("variant_attributes") is None:
                    line_values["variant_attributes"] = getattr(
                        delivery_line, "variant_attributes", None
                    )
            snapshot = snapshots.get(int(item_data.material_id)) if item_data.material_id else None
            if snapshot is not None:
                apply_snapshot_to_line_dict(line_values, snapshot)
            await DeliveryNoticeItem.create(
                tenant_id=tenant_id,
                notice_id=notice.id,
                line_no=getattr(item_data, "line_no", None) or index,
                notice_quantity=qty,
                unit_price=Decimal(str(item_data.unit_price or 0)),
                total_amount=amt,
                **line_values,
            )
            total_quantity += qty
            total_amount += amt
        return total_quantity, total_amount

    async def get_delivery_notice_by_id(
        self,
        tenant_id: int,
        notice_id: int
    ) -> DeliveryNoticeWithItemsResponse:
        """根据ID获取送货单（含明细）"""
        notice = await DeliveryNotice.get_or_none(tenant_id=tenant_id, id=notice_id, deleted_at__isnull=True)
        if not notice:
            raise NotFoundError(f"送货单不存在: {notice_id}")

        items = await DeliveryNoticeItem.filter(tenant_id=tenant_id, notice_id=notice_id).all()
        response = DeliveryNoticeWithItemsResponse.model_validate(notice)
        response.items = [DeliveryNoticeItemResponse.model_validate(i) for i in items]
        from apps.kuaizhizao.services.document_lifecycle_service import get_delivery_notice_lifecycle

        response.lifecycle = get_delivery_notice_lifecycle(notice, milestones=[])
        return response

    async def list_delivery_notices(
        self,
        tenant_id: int,
        skip: int = 0,
        limit: int = 20,
        **filters
    ) -> tuple[List[DeliveryNoticeListResponse], int]:
        """获取送货单列表"""
        from apps.kuaizhizao.services.warehouse_list_core import apply_delivery_notice_list_filters

        query = DeliveryNotice.filter(tenant_id=tenant_id, deleted_at__isnull=True)
        from core.utils.list_query_csv import resolve_single_or_in

        status_values = resolve_single_or_in(filters.get("status"), filters.get("status_in"))
        if len(status_values) == 1:
            query = query.filter(status=status_values[0])
        elif len(status_values) > 1:
            query = query.filter(status__in=status_values)
        if filters.get("sales_delivery_id"):
            query = query.filter(sales_delivery_id=filters["sales_delivery_id"])
        if filters.get("sales_order_id"):
            query = query.filter(sales_order_id=filters["sales_order_id"])
        if filters.get("customer_id"):
            query = query.filter(customer_id=filters["customer_id"])

        query, order_clause = apply_delivery_notice_list_filters(
            query,
            keyword=filters.get("keyword"),
            search=filters.get("search"),
            order_by=filters.get("order_by"),
            sent_start_date=filters.get("sent_start_date"),
            sent_end_date=filters.get("sent_end_date"),
            planned_delivery_start_date=filters.get("planned_delivery_start_date"),
            planned_delivery_end_date=filters.get("planned_delivery_end_date"),
            created_start_date=filters.get("created_start_date"),
            created_end_date=filters.get("created_end_date"),
            updated_start_date=filters.get("updated_start_date"),
            updated_end_date=filters.get("updated_end_date"),
        )
        total = await query.count()
        notices = await query.offset(skip).limit(limit).order_by(order_clause)
        from apps.kuaizhizao.services.document_lifecycle_service import get_delivery_notice_lifecycle
        from apps.kuaizhizao.services.document_action_policy.enricher import (
            batch_document_item_material_previews,
        )

        notice_ids = [int(n.id) for n in notices]
        item_previews = await batch_document_item_material_previews(
            tenant_id, DeliveryNoticeItem, "notice_id", notice_ids
        )
        freight_linked = await self.batch_delivery_notice_freight_linked_flags(tenant_id, notice_ids)
        from apps.kuaizhizao.services.document_action_policy.delivery_notice import (
            derive_delivery_notice_capabilities,
        )

        responses = [DeliveryNoticeListResponse.model_validate(r) for r in notices]
        for notice, resp in zip(notices, responses):
            resp.lifecycle = get_delivery_notice_lifecycle(notice, milestones=[])
            resp.items = item_previews.get(int(notice.id), [])
            resp.capabilities = derive_delivery_notice_capabilities(
                notice,
                has_active_freight_order=freight_linked.get(int(notice.id), False),
            )
        return responses, total

    async def batch_delivery_notice_freight_linked_flags(
        self,
        tenant_id: int,
        notice_ids: List[int],
    ) -> dict[int, bool]:
        if not notice_ids:
            return {}
        from apps.kuaizhizao.services.freight_order_service import FreightOrderService

        linked = await FreightOrderService()._active_linked_source_keys(tenant_id)
        return {
            int(nid): ("delivery_notice", int(nid)) in linked
            for nid in notice_ids
        }

    async def push_to_freight_orders(
        self,
        tenant_id: int,
        notice_ids: List[int],
        created_by: int,
    ) -> dict:
        from apps.kuaizhizao.services.freight_order_service import FreightOrderService

        created = await FreightOrderService().create_orders_from_delivery_notices(
            tenant_id,
            notice_ids,
            created_by=created_by,
        )
        if len(created) == 1:
            item = created[0]
            message = (
                f"已创建发货管理单 {item['freight_order_code']}"
            )
        else:
            message = f"已创建 {len(created)} 张发货管理单"
        return {"success": True, "message": message, "items": created}

    async def update_delivery_notice(
        self,
        tenant_id: int,
        notice_id: int,
        notice_data: DeliveryNoticeUpdate,
        updated_by: int
    ) -> DeliveryNoticeResponse:
        """更新送货单（待发送状态）：表头按传入字段更新；传了明细则整单重建并重算合计。"""
        existing = await self.get_delivery_notice_by_id(tenant_id, notice_id)
        if existing.status != "待发送":
            raise BusinessLogicError("只能更新待发送状态的送货单")

        async with in_transaction():
            dump = notice_data.model_dump(exclude_unset=True, exclude={"notice_code", "items"})
            if "department_id" in dump:
                # 部门名称以部门主数据为准重新快照；显式传空表示清掉部门
                dump.update(await snapshot_department_field(dump.get("department_id")))
            user_info = await self.get_user_info(updated_by)
            dump["updated_by"] = updated_by
            dump["updated_by_name"] = user_info["name"]
            await DeliveryNotice.filter(tenant_id=tenant_id, id=notice_id).update(**dump)
            if notice_data.items is not None:
                if not notice_data.items:
                    raise BusinessLogicError("送货单必须至少包含一条明细")
                notice = await DeliveryNotice.get(tenant_id=tenant_id, id=notice_id)
                # 行金额口径沿用来源出库单的价格类型（与建单一致）
                price_type = None
                if notice.sales_delivery_id:
                    source_delivery = await SalesDelivery.get_or_none(
                        tenant_id=tenant_id, id=notice.sales_delivery_id
                    )
                    if source_delivery is not None:
                        from apps.kuaizhizao.constants.price_type import normalize_price_type

                        price_type = normalize_price_type(getattr(source_delivery, "price_type", None))
                total_quantity, total_amount = await self._write_notice_items(
                    tenant_id=tenant_id,
                    notice=notice,
                    items=notice_data.items,
                    price_type=price_type,
                )
                await DeliveryNotice.filter(tenant_id=tenant_id, id=notice_id).update(
                    total_quantity=total_quantity, total_amount=total_amount
                )
            return DeliveryNoticeResponse.model_validate(
                await DeliveryNotice.get(tenant_id=tenant_id, id=notice_id)
            )

    async def delete_delivery_notice(self, tenant_id: int, notice_id: int) -> bool:
        """删除送货单"""
        notice = await DeliveryNotice.get_or_none(tenant_id=tenant_id, id=notice_id, deleted_at__isnull=True)
        if not notice:
            raise NotFoundError(f"送货单不存在: {notice_id}")
        if notice.status != "待发送":
            raise BusinessLogicError("只能删除待发送状态的送货单")

        await DeliveryNotice.filter(tenant_id=tenant_id, id=notice_id).update(deleted_at=resolve_business_datetime())
        return True

    async def send_notice(
        self,
        tenant_id: int,
        notice_id: int,
        sent_by: int
    ) -> DeliveryNoticeResponse:
        """发送通知（标记为已发送，可对接邮件/短信/打印）"""
        notice = await DeliveryNotice.get_or_none(tenant_id=tenant_id, id=notice_id, deleted_at__isnull=True)
        if not notice:
            raise NotFoundError(f"送货单不存在: {notice_id}")
        if notice.status != "待发送":
            raise BusinessLogicError("只有待发送状态的通知单才能发送")

        await DeliveryNotice.filter(tenant_id=tenant_id, id=notice_id).update(
            status="已发送",
            sent_at=resolve_business_datetime(),
            updated_by=sent_by,
            updated_by_name=(await self.get_user_info(sent_by))["name"],
        )
        return DeliveryNoticeResponse.model_validate(
            await DeliveryNotice.get(tenant_id=tenant_id, id=notice_id)
        )

    async def sign_notice(
        self,
        tenant_id: int,
        notice_id: int,
        signed_by: int,
        *,
        signed_at=None,
        notes: str | None = None,
    ) -> DeliveryNoticeResponse:
        """客户签收：已发送 → 已签收，写入签收时间。"""
        notice = await DeliveryNotice.get_or_none(
            tenant_id=tenant_id, id=notice_id, deleted_at__isnull=True
        )
        if not notice:
            raise NotFoundError(f"送货单不存在: {notice_id}")
        if notice.status != "已发送":
            raise BusinessLogicError("只有已发送状态的送货单才能签收")

        stamp = signed_at or resolve_business_datetime()
        if getattr(stamp, "tzinfo", None) is None:
            from core.utils.timezone_utils import coerce_business_datetime_to_utc

            stamp = coerce_business_datetime_to_utc(stamp)

        patch: dict = {
            "status": "已签收",
            "signed_at": stamp,
            "updated_by": signed_by,
            "updated_by_name": (await self.get_user_info(signed_by))["name"],
        }
        if notes is not None:
            existing = (notice.notes or "").strip()
            patch["notes"] = f"{existing}\n{notes}".strip() if existing else notes

        await DeliveryNotice.filter(tenant_id=tenant_id, id=notice_id).update(**patch)
        return DeliveryNoticeResponse.model_validate(
            await DeliveryNotice.get(tenant_id=tenant_id, id=notice_id)
        )

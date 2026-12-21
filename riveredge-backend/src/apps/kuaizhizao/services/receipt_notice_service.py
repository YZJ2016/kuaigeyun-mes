"""
收货通知单服务模块

采购通知仓库收货，不直接动库存。来源为采购订单。

Author: RiverEdge Team
Date: 2026-02-22
"""

from typing import List, Optional, Tuple, Dict, Any
from datetime import datetime, date, time
from decimal import Decimal
from loguru import logger
from tortoise.transactions import in_transaction
from tortoise.expressions import Q

from core.utils.timezone_utils import resolve_business_datetime, today_site_str, to_site_date
from apps.common.base_service import AppBaseService
from apps.kuaizhizao.models.receipt_notice import ReceiptNotice
from apps.kuaizhizao.models.receipt_notice_item import ReceiptNoticeItem
from apps.kuaizhizao.models.purchase_order import PurchaseOrder
from apps.kuaizhizao.schemas.receipt_notice import (
    ReceiptNoticeCreate,
    ReceiptNoticeUpdate,
    ReceiptNoticeResponse,
    ReceiptNoticeListResponse,
    ReceiptNoticeWithItemsResponse,
    ReceiptNoticeItemCreate,
    ReceiptNoticeItemResponse,
)
from infra.exceptions.exceptions import (
    NotFoundError,
    BusinessLogicError,
    ConflictError,
    ValidationError,
)
from infra.infrastructure.cache.cache import cache
from infra.services.business_config_service import BusinessConfigService
from apps.kuaizhizao.services.document_action_policy.receipt_notice import (
    assert_receipt_notice_capability,
)
from apps.kuaizhizao.services.document_action_policy.enricher import (
    enrich_receipt_notice_capabilities_on_response,
    enrich_receipt_notice_list_capabilities,
)


def _receipt_notice_line_amount(
    qty: Decimal,
    unit_price: Any,
    *,
    explicit_total: Any = None,
) -> Decimal:
    from apps.kuaizhizao.utils.document_amount_write import (
        line_total_qty_unit_price,
        resolve_simple_line_total,
    )

    if explicit_total is not None:
        return resolve_simple_line_total(qty, unit_price, explicit_total)
    return line_total_qty_unit_price(qty, unit_price)


async def _first_storage_location_for_warehouse(
    tenant_id: int, warehouse_id: int
) -> Tuple[Optional[int], Optional[str]]:
    """取该仓库下第一个可用库位；无库位时自动建立「整仓」直挂库位。"""
    from apps.master_data.services.warehouse_service import WarehouseService

    return await WarehouseService.ensure_whole_warehouse_location(tenant_id, int(warehouse_id))


RECEIPT_NOTICE_SORTABLE_FIELDS = frozenset({
    "notice_code",
    "notice_date",
    "purchase_order_code",
    "supplier_name",
    "warehouse_name",
    "planned_receipt_date",
    "notified_at",
    "total_quantity",
    "total_amount",
    "status",
    "created_at",
    "updated_at",
})

_PURCHASE_RECEIPT_RECEIVED_STATUSES = frozenset(
    {"已入库", "已完成", "completed", "COMPLETED"},
)
_PURCHASE_RECEIPT_OPEN_STATUSES = frozenset(
    {"草稿", "draft", "DRAFT", "待入库"},
)


async def sync_receipt_notice_status_from_purchase_receipt(
    tenant_id: int,
    purchase_receipt_id: int,
    *,
    updated_by: int | None = None,
) -> int:
    """采购入库过账/撤回后，同步关联收货通知单 status（已通知 ↔ 已入库）。"""
    from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt

    receipt = await PurchaseReceipt.get_or_none(
        tenant_id=tenant_id, id=purchase_receipt_id, deleted_at__isnull=True
    )
    if not receipt:
        return 0

    pr_status = str(receipt.status or "").strip()
    if pr_status in _PURCHASE_RECEIPT_RECEIVED_STATUSES:
        new_status = "已入库"
        from_statuses = ("已通知",)
    elif pr_status in _PURCHASE_RECEIPT_OPEN_STATUSES:
        new_status = "已通知"
        from_statuses = ("已入库",)
    else:
        return 0

    update_fields: Dict[str, Any] = {"status": new_status}
    if updated_by is not None:
        update_fields["updated_by"] = updated_by

    return await ReceiptNotice.filter(
        tenant_id=tenant_id,
        deleted_at__isnull=True,
        purchase_receipt_id=purchase_receipt_id,
        status__in=list(from_statuses),
    ).update(**update_fields)


async def repair_stale_receipt_notice_received_statuses(tenant_id: int) -> int:
    """回填仍为已通知但关联采购入库已完成的收货通知单（幂等）。"""
    from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt

    completed_ids = await PurchaseReceipt.filter(
        tenant_id=tenant_id,
        deleted_at__isnull=True,
        status__in=list(_PURCHASE_RECEIPT_RECEIVED_STATUSES),
    ).values_list("id", flat=True)
    if not completed_ids:
        return 0
    return await ReceiptNotice.filter(
        tenant_id=tenant_id,
        deleted_at__isnull=True,
        status="已通知",
        purchase_receipt_id__in=list(completed_ids),
    ).update(status="已入库")


class ReceiptNoticeService(AppBaseService[ReceiptNotice]):
    """收货通知单服务"""

    def __init__(self):
        super().__init__(ReceiptNotice)
        self.business_config_service = BusinessConfigService()

    async def _notice_receipt_withdrawable(self, tenant_id: int, notice: ReceiptNotice) -> bool:
        receipt_id = getattr(notice, "purchase_receipt_id", None)
        if not receipt_id:
            return True
        from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt

        receipt = await PurchaseReceipt.get_or_none(
            tenant_id=tenant_id, id=receipt_id, deleted_at__isnull=True
        )
        if not receipt:
            return True
        return str(receipt.status or "").strip() in ("草稿", "draft", "DRAFT", "待入库")

    async def _receipt_withdrawable_by_notice_id(
        self, tenant_id: int, notices: List[ReceiptNotice]
    ) -> dict[int, bool]:
        result: dict[int, bool] = {}
        receipt_id_by_notice: dict[int, int] = {}
        for n in notices:
            if str(n.status or "").strip() != "已通知":
                continue
            if not getattr(n, "purchase_receipt_id", None):
                result[int(n.id)] = True
            else:
                receipt_id_by_notice[int(n.id)] = int(n.purchase_receipt_id)

        if not receipt_id_by_notice:
            return result

        from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt

        receipt_ids = list(set(receipt_id_by_notice.values()))
        status_by_id: dict[int, str] = {}
        receipts = await PurchaseReceipt.filter(
            tenant_id=tenant_id, id__in=receipt_ids, deleted_at__isnull=True
        ).all()
        for r in receipts:
            status_by_id[int(r.id)] = str(r.status or "").strip()

        for nid, rid in receipt_id_by_notice.items():
            st = status_by_id.get(rid, "")
            result[nid] = st in ("草稿", "draft", "DRAFT", "待入库") or not st
        return result

    async def _purchase_receipt_status_by_notice_id(
        self, tenant_id: int, notices: List[ReceiptNotice]
    ) -> dict[int, str]:
        receipt_id_by_notice: dict[int, int] = {}
        for n in notices:
            rid = getattr(n, "purchase_receipt_id", None)
            if rid:
                receipt_id_by_notice[int(n.id)] = int(rid)
        if not receipt_id_by_notice:
            return {}

        from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt

        receipt_ids = list(set(receipt_id_by_notice.values()))
        status_by_id: dict[int, str] = {}
        receipts = await PurchaseReceipt.filter(
            tenant_id=tenant_id, id__in=receipt_ids, deleted_at__isnull=True
        ).all()
        for r in receipts:
            status_by_id[int(r.id)] = str(r.status or "").strip()

        return {
            nid: status_by_id.get(rid, "")
            for nid, rid in receipt_id_by_notice.items()
        }

    async def _notice_has_items_map(self, tenant_id: int, notice_ids: List[int]) -> dict[int, bool]:
        if not notice_ids:
            return {}
        from tortoise.functions import Count

        rows = await ReceiptNoticeItem.filter(
            tenant_id=tenant_id,
            notice_id__in=notice_ids,
        ).annotate(cnt=Count("id")).group_by("notice_id").values("notice_id", "cnt")
        return {int(r["notice_id"]): int(r["cnt"] or 0) > 0 for r in rows}

    async def _enrich_notice_response(
        self,
        tenant_id: int,
        notice: ReceiptNotice,
        response: ReceiptNoticeResponse | ReceiptNoticeWithItemsResponse,
    ) -> ReceiptNoticeResponse | ReceiptNoticeWithItemsResponse:
        item_count = await ReceiptNoticeItem.filter(tenant_id=tenant_id, notice_id=notice.id).count()
        receipt_withdrawable = await self._notice_receipt_withdrawable(tenant_id, notice)
        return enrich_receipt_notice_capabilities_on_response(
            notice,
            response,
            has_items=item_count > 0,
            has_warehouse=getattr(notice, "warehouse_id", None) is not None,
            receipt_withdrawable=receipt_withdrawable,
        )

    async def create_receipt_notice(
        self,
        tenant_id: int,
        notice_data: ReceiptNoticeCreate,
        created_by: int
    ) -> ReceiptNoticeResponse:
        """创建收货通知单"""
        is_enabled = await self.business_config_service.check_node_enabled(tenant_id, "receipt_notice")
        if not is_enabled:
            raise BusinessLogicError("收货通知单节点未启用，无法创建收货通知单")
        source_order = await PurchaseOrder.get_or_none(
            tenant_id=tenant_id,
            id=notice_data.purchase_order_id,
        )
        if not source_order:
            raise BusinessLogicError("采购订单不存在或已删除，无法创建收货通知单")
        if int(source_order.supplier_id or 0) <= 0:
            raise BusinessLogicError("采购订单未指定供应商，无法创建收货通知单")

        # 创建与后续自动通知仓库均依赖组织上下文（get_user_info / UserService）
        from infra.domain.tenant_context import get_current_tenant_id, set_current_tenant_id

        prev_tenant = get_current_tenant_id()
        set_current_tenant_id(int(tenant_id))
        try:
            return await self._create_receipt_notice_body(
                tenant_id=tenant_id,
                notice_data=notice_data,
                created_by=created_by,
                source_order=source_order,
            )
        finally:
            set_current_tenant_id(prev_tenant)

    @staticmethod
    async def _load_source_po_items(
        tenant_id: int, items: List[ReceiptNoticeItemCreate]
    ) -> Dict[int, Any]:
        """通知行关联的采购订单行（建单时承接行税率、是否检验、质量要求、行附件）。"""
        from apps.kuaizhizao.models.purchase_order import PurchaseOrderItem

        ids = sorted({
            int(it.purchase_order_item_id)
            for it in items
            if int(getattr(it, "purchase_order_item_id", 0) or 0) > 0
        })
        if not ids:
            return {}
        rows = await PurchaseOrderItem.filter(tenant_id=tenant_id, id__in=ids).all()
        return {int(r.id): r for r in rows}

    async def _create_receipt_notice_body(
        self,
        *,
        tenant_id: int,
        notice_data: ReceiptNoticeCreate,
        created_by: int,
        source_order: Optional[PurchaseOrder] = None,
    ) -> ReceiptNoticeResponse:
        from apps.kuaizhizao.services.warehouse_service import _resolve_warehouse_name_by_id
        from apps.kuaizhizao.utils.document_attachment_count import (
            normalize_document_attachments_for_carry,
        )
        from apps.kuaizhizao.utils.document_line_material_snapshot import (
            enrich_line_dicts_with_partner_snapshots,
            snapshot_kwargs_for_orm,
        )
        from apps.kuaizhizao.utils.material_dual_quantity_utils import (
            document_line_dual_quantity_write_kwargs,
        )

        async with in_transaction():
            today = today_site_str()
            code = await self.generate_code(tenant_id, "RECEIPT_NOTICE_CODE", prefix=f"RN{today}")

            dump = notice_data.model_dump(
                exclude_unset=True,
                exclude={"items", "notice_code", "review_status"},
            )
            if notice_data.notice_code:
                code = notice_data.notice_code
            # 单据日期默认创建当天；币种、汇率没传时与来源采购订单同口径
            dump.setdefault("notice_date", to_site_date(resolve_business_datetime()))
            if source_order is not None:
                dump.setdefault("currency", source_order.currency)
                dump.setdefault("exchange_rate", source_order.exchange_rate)

            user_info = await self.get_user_info(created_by)
            notice = await ReceiptNotice.create(
                tenant_id=tenant_id,
                notice_code=code,
                review_status="草稿",
                **dump,
                created_by=created_by,
                created_by_name=user_info["name"],
                updated_by=created_by,
                updated_by_name=user_info["name"],
            )

            items = getattr(notice_data, "items", None) or []
            source_po_items = await self._load_source_po_items(tenant_id, items)
            # 行快照：规格/型号取物料主数据，往来料号取供应商物料映射（请求体已带的保留）
            line_rows = await enrich_line_dicts_with_partner_snapshots(
                tenant_id,
                partner_type="supplier",
                partner_id=int(notice.supplier_id),
                lines=[
                    {
                        "material_id": it.material_id,
                        "material_spec": it.material_spec,
                        "material_model": getattr(it, "material_model", None),
                        "partner_material_code": getattr(it, "partner_material_code", None),
                        "partner_material_name": getattr(it, "partner_material_name", None),
                    }
                    for it in items
                ],
            )
            total_quantity = Decimal(0)
            total_amount = Decimal(0)
            for idx, (item_data, row) in enumerate(zip(items, line_rows), start=1):
                qty = Decimal(str(item_data.notice_quantity))
                unit_p = Decimal(str(item_data.unit_price or 0))
                amt = _receipt_notice_line_amount(
                    qty,
                    unit_p,
                    explicit_total=item_data.total_amount,
                )
                po_item = (
                    source_po_items.get(int(item_data.purchase_order_item_id))
                    if item_data.purchase_order_item_id
                    else None
                )
                # 行税率、是否检验、质量要求、行附件：传了用传的，否则从来源订单行带过来并落在通知行上；
                # 通知仓库生成入库草稿时只读通知行，不再回查订单行
                line_tax_rate = item_data.tax_rate
                if line_tax_rate is None and po_item is not None:
                    line_tax_rate = float(po_item.tax_rate)
                inspection_required = item_data.inspection_required
                if inspection_required is None and po_item is not None:
                    inspection_required = bool(po_item.inspection_required)
                quality_requirements = item_data.quality_requirements or (
                    getattr(po_item, "quality_requirements", None) if po_item is not None else None
                )
                line_attachments = normalize_document_attachments_for_carry(
                    item_data.attachments
                ) or normalize_document_attachments_for_carry(
                    getattr(po_item, "attachments", None) if po_item is not None else None
                )
                # 行仓库：行没指定时承接表头入库仓库（表头仓库是单据默认仓，行可覆盖）
                line_wh_id = item_data.warehouse_id or notice.warehouse_id
                line_wh_name = item_data.warehouse_name if item_data.warehouse_id else notice.warehouse_name
                if line_wh_id and not line_wh_name:
                    line_wh_name = await _resolve_warehouse_name_by_id(tenant_id, int(line_wh_id))
                # 行要求到货日：传了用传的，否则从来源订单行带过来；都没有取表头计划收货日期（单据级默认值）
                line_required_date = item_data.required_date or (
                    getattr(po_item, "required_date", None) if po_item is not None else None
                ) or notice.planned_receipt_date
                await ReceiptNoticeItem.create(
                    tenant_id=tenant_id,
                    notice_id=notice.id,
                    line_no=item_data.line_no or idx,
                    material_id=int(item_data.material_id),
                    material_code=str(item_data.material_code or ""),
                    material_name=str(item_data.material_name or ""),
                    material_spec=row.get("material_spec"),
                    material_unit=str(item_data.material_unit or "件"),
                    notice_quantity=qty,
                    unit_price=unit_p,
                    display_unit_price=item_data.display_unit_price,
                    tax_rate=line_tax_rate,
                    total_amount=amt,
                    inspection_required=inspection_required,
                    quality_requirements=quality_requirements,
                    required_date=line_required_date,
                    attachments=line_attachments,
                    purchase_order_item_id=item_data.purchase_order_item_id,
                    warehouse_id=line_wh_id,
                    warehouse_name=line_wh_name,
                    notes=item_data.notes,
                    **snapshot_kwargs_for_orm(row),
                    **document_line_dual_quantity_write_kwargs(item_data),
                )
                total_quantity += qty
                total_amount += amt

            await ReceiptNotice.filter(tenant_id=tenant_id, id=notice.id).update(
                total_quantity=total_quantity,
                total_amount=total_amount
            )
            notice = await ReceiptNotice.get(tenant_id=tenant_id, id=notice.id)
            notice_id = int(notice.id)
            order_id = int(notice.purchase_order_id) if notice.purchase_order_id else None

        # 事务提交后再走自动化，避免通知仓库嵌套写单被回滚
        from apps.kuaizhizao.services.manual_create_auto_lifecycle import (
            apply_manual_create_auto_submit,
            explicit_save_draft_requested,
        )
        from apps.kuaizhizao.services.purchase_service import PurchaseService

        save_draft_only = explicit_save_draft_requested(notice_data)
        await apply_manual_create_auto_submit(
            tenant_id=tenant_id,
            node_key="receipt_notice",
            entity_id=notice_id,
            operator_id=created_by,
            skip=save_draft_only,
        )
        if not save_draft_only:
            await PurchaseService().try_auto_notify_warehouse_and_confirm_receipt(
                tenant_id=tenant_id,
                notice_id=notice_id,
                operator_id=created_by,
                order_id=order_id,
            )
        refreshed = await ReceiptNotice.get_or_none(
            tenant_id=tenant_id, id=notice_id, deleted_at__isnull=True
        )
        if refreshed:
            return ReceiptNoticeResponse.model_validate(refreshed)
        return ReceiptNoticeResponse.model_validate(notice)

    async def get_receipt_notice_by_id(
        self,
        tenant_id: int,
        notice_id: int,
        *,
        viewer_id: Optional[int] = None,
    ) -> ReceiptNoticeWithItemsResponse:
        """根据ID获取收货通知单（含明细）"""
        notice = await ReceiptNotice.get_or_none(tenant_id=tenant_id, id=notice_id, deleted_at__isnull=True)
        if not notice:
            raise NotFoundError(f"收货通知单不存在: {notice_id}")

        items = (
            await ReceiptNoticeItem.filter(tenant_id=tenant_id, notice_id=notice_id)
            .order_by("line_no", "id")
            .all()
        )
        response = ReceiptNoticeWithItemsResponse.model_validate(notice)
        response.items = [ReceiptNoticeItemResponse.model_validate(i) for i in items]
        from apps.kuaizhizao.services.document_lifecycle_service import (
            get_document_milestones,
            get_receipt_notice_lifecycle,
        )

        receipt_status_map = await self._purchase_receipt_status_by_notice_id(tenant_id, [notice])
        milestones = await get_document_milestones(tenant_id, "receipt_notice", notice_id)
        response.lifecycle = get_receipt_notice_lifecycle(
            notice,
            milestones=milestones,
            purchase_receipt_status=receipt_status_map.get(int(notice.id)),
        )
        response = await self._enrich_notice_response(tenant_id, notice, response)
        from core.services.approval.audit_record_enricher import enrich_record

        return await enrich_record(
            tenant_id,
            "receipt_notice",
            response,
            viewer_id=viewer_id,
        )

    async def list_receipt_notices(
        self,
        tenant_id: int,
        skip: int = 0,
        limit: int = 20,
        **filters
    ) -> Dict[str, Any]:
        """获取收货通知单列表（含 capabilities 与分页 total）。"""
        await repair_stale_receipt_notice_received_statuses(tenant_id)
        query = ReceiptNotice.filter(tenant_id=tenant_id, deleted_at__isnull=True)
        from core.utils.list_query_csv import resolve_single_or_in

        status_values = resolve_single_or_in(filters.get("status"), filters.get("status_in"))
        if len(status_values) == 1:
            query = query.filter(status=status_values[0])
        elif len(status_values) > 1:
            query = query.filter(status__in=status_values)
        if filters.get("purchase_order_id"):
            query = query.filter(purchase_order_id=filters["purchase_order_id"])
        if filters.get("supplier_id"):
            query = query.filter(supplier_id=int(filters["supplier_id"]))
        if filters.get("warehouse_id"):
            query = query.filter(warehouse_id=int(filters["warehouse_id"]))
        if filters.get("planned_start_date"):
            query = query.filter(planned_receipt_date__gte=filters["planned_start_date"])
        if filters.get("planned_end_date"):
            query = query.filter(planned_receipt_date__lte=filters["planned_end_date"])
        if filters.get("created_start_date"):
            query = query.filter(
                created_at__gte=datetime.combine(filters["created_start_date"], time.min)
            )
        if filters.get("created_end_date"):
            query = query.filter(
                created_at__lte=datetime.combine(filters["created_end_date"], time(23, 59, 59))
            )
        keyword = str(filters.get("keyword") or "").strip()
        if keyword:
            from apps.kuaizhizao.utils.list_item_material_keyword import (
                header_ids_matching_item_material,
            )

            material_notice_ids = await header_ids_matching_item_material(
                tenant_id,
                ReceiptNoticeItem,
                "notice_id",
                keyword,
            )
            query = query.filter(
                Q(notice_code__icontains=keyword)
                | Q(purchase_order_code__icontains=keyword)
                | Q(supplier_name__icontains=keyword)
                | Q(warehouse_name__icontains=keyword)
                | Q(purchase_receipt_code__icontains=keyword)
                | Q(id__in=material_notice_ids)
            )
        if filters.get("notice_code"):
            code = str(filters["notice_code"]).strip()
            if code:
                query = query.filter(notice_code__icontains=code)
        if filters.get("purchase_order_code"):
            order_code = str(filters["purchase_order_code"]).strip()
            if order_code:
                query = query.filter(purchase_order_code__icontains=order_code)

        total = await query.count()
        order_clause = filters.get("order_by") or "-created_at"
        field = order_clause.lstrip("-")
        if field not in RECEIPT_NOTICE_SORTABLE_FIELDS:
            order_clause = "-created_at"
        notices = await query.offset(skip).limit(limit).order_by(order_clause, "-id")
        notice_list = list(notices)
        notice_ids = [int(n.id) for n in notice_list if n.id is not None]
        include_items = bool(filters.get("include_items"))
        items_by_notice: dict[int, list] = {}
        if include_items and notice_ids:
            all_items = (
                await ReceiptNoticeItem.filter(tenant_id=tenant_id, notice_id__in=notice_ids)
                .order_by("notice_id", "line_no", "id")
                .all()
            )
            for it in all_items:
                nid = int(it.notice_id)
                items_by_notice.setdefault(nid, []).append(
                    ReceiptNoticeItemResponse.model_validate(it)
                )
        items_map = await self._notice_has_items_map(tenant_id, notice_ids)
        withdraw_map = await self._receipt_withdrawable_by_notice_id(tenant_id, notice_list)
        receipt_status_map = await self._purchase_receipt_status_by_notice_id(tenant_id, notice_list)
        from apps.kuaizhizao.services.document_lifecycle_service import get_receipt_notice_lifecycle

        list_responses: List[ReceiptNoticeListResponse] = []
        for r in notice_list:
            resp = ReceiptNoticeListResponse.model_validate(r)
            resp.lifecycle = get_receipt_notice_lifecycle(
                r,
                purchase_receipt_status=receipt_status_map.get(int(r.id)) if r.id is not None else None,
            )
            if include_items:
                resp.items = items_by_notice.get(int(r.id), [])
            list_responses.append(resp)
        enriched = enrich_receipt_notice_list_capabilities(
            notice_list,
            list_responses,
            has_items_by_id=items_map,
            receipt_withdrawable_by_id=withdraw_map,
        )
        payload = {
            "data": [item.model_dump() for item in enriched],
            "total": total,
            "success": True,
        }
        from core.services.approval.audit_record_enricher import (
            enrich_data_payload,
            resolve_viewer_id,
        )

        return await enrich_data_payload(
            tenant_id,
            "receipt_notice",
            payload,
            viewer_id=resolve_viewer_id(filters.get("current_user")),
        )

    async def get_receipt_notice_statistics(self, tenant_id: int) -> Dict[str, int]:
        """按 status GROUP BY COUNT，供列表 KPI。"""
        from tortoise.functions import Count

        await repair_stale_receipt_notice_received_statuses(tenant_id)
        rows = await (
            ReceiptNotice.filter(tenant_id=tenant_id, deleted_at__isnull=True)
            .group_by("status")
            .annotate(c=Count("id"))
            .values("status", "c")
        )
        by_status = {str(row.get("status") or "").strip(): int(row.get("c") or 0) for row in rows}
        pending = by_status.get("待收货", 0)
        notified = by_status.get("已通知", 0)
        received = by_status.get("已入库", 0)
        return {
            "total": sum(by_status.values()),
            "pending": pending,
            "notified": notified,
            "received": received,
        }

    async def update_receipt_notice(
        self,
        tenant_id: int,
        notice_id: int,
        notice_data: ReceiptNoticeUpdate,
        updated_by: int
    ) -> ReceiptNoticeResponse:
        """更新收货通知单"""
        notice = await ReceiptNotice.get_or_none(
            tenant_id=tenant_id, id=notice_id, deleted_at__isnull=True
        )
        if not notice:
            raise NotFoundError(f"收货通知单不存在: {notice_id}")
        assert_receipt_notice_capability(notice, "update")

        async with in_transaction():
            dump = notice_data.model_dump(
                exclude_unset=True,
                exclude={"notice_code", "status", "review_status", "items"},
            )
            user_info = await self.get_user_info(updated_by)
            dump["updated_by"] = updated_by
            dump["updated_by_name"] = user_info["name"]
            await ReceiptNotice.filter(tenant_id=tenant_id, id=notice_id).update(**dump)
            await self._sync_line_warehouses_to_header(
                tenant_id, notice_id=notice_id, old_header_wh_id=notice.warehouse_id, dump=dump
            )
            return ReceiptNoticeResponse.model_validate(
                await ReceiptNotice.get(tenant_id=tenant_id, id=notice_id)
            )

    @staticmethod
    async def _sync_line_warehouses_to_header(
        tenant_id: int,
        *,
        notice_id: int,
        old_header_wh_id: Optional[int],
        dump: Dict[str, Any],
    ) -> None:
        """表头入库仓库是单据默认仓：改表头仓库时，跟随旧表头仓的行与未指定仓的行一起改过去。

        行仓库与旧表头仓不同的行是单独指定过的（下推时按行选仓），保持不动。
        """
        if "warehouse_id" not in dump:
            return
        new_wh_id = dump.get("warehouse_id")
        if not new_wh_id or new_wh_id == old_header_wh_id:
            return
        new_wh_name = dump.get("warehouse_name")
        if not new_wh_name:
            from apps.kuaizhizao.services.warehouse_service import _resolve_warehouse_name_by_id

            new_wh_name = await _resolve_warehouse_name_by_id(tenant_id, int(new_wh_id))
        line_query = ReceiptNoticeItem.filter(tenant_id=tenant_id, notice_id=notice_id)
        if old_header_wh_id:
            line_query = line_query.filter(
                Q(warehouse_id=old_header_wh_id) | Q(warehouse_id=None)
            )
        else:
            line_query = line_query.filter(warehouse_id=None)
        await line_query.update(warehouse_id=int(new_wh_id), warehouse_name=new_wh_name)

    async def delete_receipt_notice(self, tenant_id: int, notice_id: int) -> bool:
        """删除收货通知单"""
        notice = await ReceiptNotice.get_or_none(tenant_id=tenant_id, id=notice_id, deleted_at__isnull=True)
        if not notice:
            raise NotFoundError(f"收货通知单不存在: {notice_id}")
        assert_receipt_notice_capability(notice, "delete")

        await ReceiptNotice.filter(tenant_id=tenant_id, id=notice_id).update(deleted_at=resolve_business_datetime())
        return True

    async def _get_notice_or_raise(self, tenant_id: int, notice_id: int) -> ReceiptNotice:
        notice = await ReceiptNotice.get_or_none(
            tenant_id=tenant_id, id=notice_id, deleted_at__isnull=True
        )
        if not notice:
            raise NotFoundError(f"收货通知单不存在: {notice_id}")
        return notice

    async def submit_receipt_notice(
        self,
        tenant_id: int,
        notice_id: int,
        submitted_by: int,
    ) -> ReceiptNoticeResponse:
        """内部一键：草稿直接进入待审核或免审通过。页面提交走 commit。"""
        notice = await self._get_notice_or_raise(tenant_id, notice_id)
        item_count = await ReceiptNoticeItem.filter(tenant_id=tenant_id, notice_id=notice_id).count()
        assert_receipt_notice_capability(notice, "submit", has_items=item_count > 0)
        return await self._enter_receipt_notice_review(tenant_id, notice_id, submitted_by, notice)

    async def commit_receipt_notice(
        self,
        tenant_id: int,
        notice_id: int,
        submitted_by: int,
    ) -> ReceiptNoticeResponse:
        from apps.kuaizhizao.constants import DocumentStatus, is_submitted_status

        notice = await self._get_notice_or_raise(tenant_id, notice_id)
        if is_submitted_status(notice.review_status):
            return await self.get_receipt_notice_by_id(tenant_id, notice_id)
        item_count = await ReceiptNoticeItem.filter(tenant_id=tenant_id, notice_id=notice_id).count()
        assert_receipt_notice_capability(notice, "submit", has_items=item_count > 0)
        await ReceiptNotice.filter(tenant_id=tenant_id, id=notice_id).update(
            review_status=DocumentStatus.SUBMITTED,
            updated_by=submitted_by,
        )
        return await self.get_receipt_notice_by_id(tenant_id, notice_id)

    async def submit_receipt_notice_for_review(
        self,
        tenant_id: int,
        notice_id: int,
        submitted_by: int,
    ) -> ReceiptNoticeResponse:
        from apps.kuaizhizao.constants import is_submitted_status

        notice = await self._get_notice_or_raise(tenant_id, notice_id)
        if not is_submitted_status(notice.review_status):
            raise BusinessLogicError("请先提交收货通知单，再提交审核")
        return await self._enter_receipt_notice_review(tenant_id, notice_id, submitted_by, notice)

    async def _enter_receipt_notice_review(
        self,
        tenant_id: int,
        notice_id: int,
        submitted_by: int,
        notice: ReceiptNotice,
    ) -> ReceiptNoticeResponse:
        audit_required = await BusinessConfigService().check_audit_required(tenant_id, "receipt_notice")
        review = str(notice.review_status or "").strip()
        if review == "待审核":
            from core.services.approval.approval_instance_service import ApprovalInstanceService

            status = await ApprovalInstanceService.get_approval_status(
                tenant_id=tenant_id,
                entity_type="receipt_notice",
                entity_id=notice_id,
            )
            if status.get("has_flow"):
                return await self.get_receipt_notice_by_id(tenant_id, notice_id)

        if not audit_required:
            await ReceiptNotice.filter(tenant_id=tenant_id, id=notice_id).update(
                review_status="审核通过",
                updated_by=submitted_by,
            )
            return await self.get_receipt_notice_by_id(tenant_id, notice_id)

        from core.services.approval.approval_instance_service import ApprovalInstanceService

        instance = await ApprovalInstanceService.start_approval_for_node(
            tenant_id=tenant_id,
            user_id=submitted_by,
            node_key="receipt_notice",
            entity_type="receipt_notice",
            entity_id=notice.id,
            entity_uuid=str(notice.uuid),
            title=f"收货通知审批: {notice.notice_code}",
            content=f"供应商: {notice.supplier_name}, 采购订单: {notice.purchase_order_code}",
        )
        if not instance:
            raise BusinessLogicError(
                "收货通知审核已开启但未找到可用的审批流程，请在配置中心检查 receipt_notice 审批流程是否已激活"
            )
        await ReceiptNotice.filter(tenant_id=tenant_id, id=notice_id).update(
            review_status="待审核",
            updated_by=submitted_by,
        )
        from core.services.approval.audit_flow_guard import approval_instance_finished_on_submit

        if approval_instance_finished_on_submit(instance):
            return await self.approve_receipt_notice(tenant_id, notice_id, submitted_by)
        return await self.get_receipt_notice_by_id(tenant_id, notice_id)

    async def approve_receipt_notice(
        self,
        tenant_id: int,
        notice_id: int,
        approver_id: int,
    ) -> ReceiptNoticeResponse:
        notice = await self._get_notice_or_raise(tenant_id, notice_id)
        assert_receipt_notice_capability(notice, "approve")
        audit_required = await BusinessConfigService().check_audit_required(tenant_id, "receipt_notice")
        if audit_required:
            from core.services.approval.audit_flow_guard import (
                assert_manual_approval_action_allowed,
                get_approval_gate_status,
            )

            gate = await get_approval_gate_status(
                tenant_id=tenant_id,
                entity_type="receipt_notice",
                entity_id=notice_id,
            )
            assert_manual_approval_action_allowed(gate, doc_label="收货通知单", verb="审核")
        await ReceiptNotice.filter(tenant_id=tenant_id, id=notice_id).update(
            review_status="审核通过",
            updated_by=approver_id,
        )
        return await self.get_receipt_notice_by_id(tenant_id, notice_id)

    async def reject_receipt_notice(
        self,
        tenant_id: int,
        notice_id: int,
        approver_id: int,
        *,
        rejection_reason: Optional[str] = None,
    ) -> ReceiptNoticeResponse:
        notice = await self._get_notice_or_raise(tenant_id, notice_id)
        assert_receipt_notice_capability(notice, "reject")
        audit_required = await BusinessConfigService().check_audit_required(tenant_id, "receipt_notice")
        if audit_required:
            from core.services.approval.audit_flow_guard import (
                assert_manual_approval_action_allowed,
                get_approval_gate_status,
            )

            gate = await get_approval_gate_status(
                tenant_id=tenant_id,
                entity_type="receipt_notice",
                entity_id=notice_id,
            )
            assert_manual_approval_action_allowed(gate, doc_label="收货通知单", verb="驳回")
        await ReceiptNotice.filter(tenant_id=tenant_id, id=notice_id).update(
            review_status="审核驳回",
            updated_by=approver_id,
        )
        return await self.get_receipt_notice_by_id(tenant_id, notice_id)

    async def withdraw_receipt_notice_submit(
        self,
        tenant_id: int,
        notice_id: int,
        operator_id: int,
    ) -> ReceiptNoticeResponse:
        from apps.kuaizhizao.constants import DocumentStatus, is_submitted_status

        notice = await self._get_notice_or_raise(tenant_id, notice_id)
        assert_receipt_notice_capability(notice, "withdraw_submit")
        if is_submitted_status(notice.review_status):
            await ReceiptNotice.filter(tenant_id=tenant_id, id=notice_id).update(
                review_status="草稿",
                updated_by=operator_id,
            )
            return await self.get_receipt_notice_by_id(tenant_id, notice_id)

        from core.services.approval.approval_instance_service import ApprovalInstanceService

        cancelled = await ApprovalInstanceService.cancel_approval(
            tenant_id=tenant_id,
            entity_type="receipt_notice",
            entity_id=notice_id,
            operator_id=operator_id,
        )
        if not cancelled:
            raise BusinessLogicError("撤回失败：无法取消审批流程，请重试")
        await ReceiptNotice.filter(tenant_id=tenant_id, id=notice_id).update(
            review_status=DocumentStatus.SUBMITTED,
            updated_by=operator_id,
        )
        return await self.get_receipt_notice_by_id(tenant_id, notice_id)

    async def revoke_receipt_notice_approval(
        self,
        tenant_id: int,
        notice_id: int,
        operator_id: int,
    ) -> ReceiptNoticeResponse:
        from core.services.approval.audit_transition import resolve_revoke_to_draft_landing_phase
        from core.services.approval.uni_audit_service import UniAuditService

        notice = await self._get_notice_or_raise(tenant_id, notice_id)
        assert_receipt_notice_capability(notice, "revoke_approval")
        audit_required = await BusinessConfigService().check_audit_required(tenant_id, "receipt_notice")

        async def _do_revoke(*, reopened: bool = False) -> ReceiptNoticeResponse:
            landing = resolve_revoke_to_draft_landing_phase(
                manual_audit_enabled=audit_required,
                flow_reopened=reopened,
            )
            await ReceiptNotice.filter(tenant_id=tenant_id, id=notice_id).update(
                review_status="待审核" if landing == "pending" else "草稿",
                updated_by=operator_id,
            )
            return await self.get_receipt_notice_by_id(tenant_id, notice_id)

        return await UniAuditService.revoke_with_flow_fallback(
            tenant_id=tenant_id,
            entity_type="receipt_notice",
            entity_id=notice_id,
            operator_id=operator_id,
            flow_revoke=_do_revoke,
        )

    async def preview_notify_warehouse(
        self,
        tenant_id: int,
        notice_id: int,
    ) -> Dict[str, Any]:
        """通知仓库预览：返回通知明细及采购未入库数量门禁，不实际创建入库单。"""
        from apps.kuaizhizao.models.purchase_order import PurchaseOrderItem
        from apps.kuaizhizao.services.warehouse_service import sync_purchase_order_receipt_quantities
        from apps.kuaizhizao.services.document_action_policy.receipt_notice import (
            derive_receipt_notice_capabilities,
        )

        notice = await ReceiptNotice.get_or_none(
            tenant_id=tenant_id, id=notice_id, deleted_at__isnull=True
        )
        if not notice:
            raise NotFoundError(f"收货通知单不存在: {notice_id}")

        notice_items = await ReceiptNoticeItem.filter(
            tenant_id=tenant_id, notice_id=notice_id
        ).order_by("line_no", "id").all()
        if not notice_items:
            raise BusinessLogicError("收货通知单无明细，无法通知仓库")

        has_warehouse = getattr(notice, "warehouse_id", None) is not None
        caps = derive_receipt_notice_capabilities(
            notice,
            has_items=True,
            has_warehouse=has_warehouse,
        )
        push_allowed = caps.notify.allowed
        blocking_reason = caps.notify.reason if not push_allowed else None

        if notice.purchase_order_id:
            await sync_purchase_order_receipt_quantities(tenant_id, int(notice.purchase_order_id))

        po_items_by_id: Dict[int, PurchaseOrderItem] = {}
        if notice.purchase_order_id:
            po_items = await PurchaseOrderItem.filter(
                tenant_id=tenant_id,
                order_id=int(notice.purchase_order_id),
            ).all()
            po_items_by_id = {int(it.id): it for it in po_items}

        from apps.kuaizhizao.utils.over_qty_tolerance import (
            OverQtyToleranceResolver,
            max_remaining_after_tolerance,
        )

        tolerance_resolver = OverQtyToleranceResolver(tenant_id)
        material_ids = [
            int(ni.material_id) for ni in notice_items if int(getattr(ni, "material_id", 0) or 0) > 0
        ]
        await tolerance_resolver.preload_materials(material_ids)

        preview_items: List[Dict[str, Any]] = []
        line_blocking_issues: List[str] = []
        for ni in notice_items:
            notice_qty = float(ni.notice_quantity or 0)
            if notice_qty <= 0:
                continue
            po_item = None
            if ni.purchase_order_item_id:
                po_item = po_items_by_id.get(int(ni.purchase_order_item_id))
            ordered = float(po_item.ordered_quantity or 0) if po_item else notice_qty
            received = float(po_item.received_quantity or 0) if po_item else 0.0
            outstanding = float(po_item.outstanding_quantity or 0) if po_item else notice_qty
            max_receivable = outstanding
            receipt_pct = Decimal("0")
            if po_item is not None:
                from decimal import Decimal as D

                receipt_pct = await tolerance_resolver.resolve_over_receipt_pct(int(po_item.material_id))
                max_receivable = float(
                    max_remaining_after_tolerance(
                        D(str(ordered)),
                        D(str(received)),
                        receipt_pct,
                    )
                )
            if po_item is not None and notice_qty > max_receivable:
                line_blocking_issues.append(
                    f"物料 {ni.material_code or ni.material_name} 的通知数量 {notice_qty} "
                    f"超过容差后剩余可收 {max_receivable}"
                )
            preview_items.append(
                {
                    "item_id": int(ni.id),
                    "purchase_order_item_id": int(ni.purchase_order_item_id)
                    if ni.purchase_order_item_id
                    else None,
                    "material_code": str(ni.material_code or ""),
                    "material_name": str(ni.material_name or ""),
                    "quantity": ordered,
                    "pushed_quantity": received,
                    "max_push_quantity": max_receivable,
                    "notice_quantity": notice_qty,
                    "over_receipt_tolerance_pct": float(receipt_pct),
                }
            )

        if line_blocking_issues:
            push_allowed = False
            blocking_reason = blocking_reason or "receipt_notice.notify.overdelivery"

        pushable_count = sum(
            1 for row in preview_items if float(row.get("max_push_quantity") or 0) > 0
        )
        return {
            "target_type": "purchase_receipt",
            "summary": (
                f"请确认将通知仓库的收货明细（{pushable_count}/{len(preview_items)} 行可通知）"
                if push_allowed
                else "当前收货通知单不可通知仓库"
            ),
            "notice_code": notice.notice_code,
            "warehouse_required": not has_warehouse,
            "warehouse_id": int(notice.warehouse_id) if notice.warehouse_id else None,
            "items": preview_items,
            "has_blocking_issues": not push_allowed,
            "blocking_reason": blocking_reason if not push_allowed else None,
            "line_blocking_issues": line_blocking_issues,
            "tip": "确认后将生成采购入库草稿，由仓库核对后确认入库。",
        }

    async def notify_warehouse(
        self,
        tenant_id: int,
        notice_id: int,
        notified_by: int
    ) -> ReceiptNoticeResponse:
        """通知仓库：标记已通知，并同步生成采购入库单（草稿），供仓库核对后确认入库。

        同一张通知单处理中再点：处理中键立即拒绝（幂等中间件同款 cache.add），
        事务内 CAS 抢「待收货」状态兜底并发；任一失败整体回滚，可再通知。
        """
        from apps.kuaizhizao.models.purchase_order import PurchaseOrderItem
        from apps.kuaizhizao.services.warehouse_service import PurchaseReceiptService, _resolve_warehouse_name_by_id
        from apps.kuaizhizao.schemas.warehouse import PurchaseReceiptCreate, PurchaseReceiptItemCreate

        inflight_key = f"riveredge:receipt-notify:{tenant_id}:{notice_id}"
        inflight_acquired = await cache.add(inflight_key, "1", expire=120.0)
        if not inflight_acquired:
            raise ConflictError("该收货通知单正在通知仓库，请稍候再试")
        try:
            return await self._notify_warehouse_inner(
                tenant_id=tenant_id,
                notice_id=notice_id,
                notified_by=notified_by,
            )
        finally:
            try:
                await cache.delete(inflight_key)
            except Exception:
                logger.warning("收货通知单处理中键释放失败 {}", inflight_key)

    async def _notify_warehouse_inner(
        self,
        tenant_id: int,
        notice_id: int,
        notified_by: int
    ) -> ReceiptNoticeResponse:
        from apps.kuaizhizao.models.purchase_order import PurchaseOrderItem
        from apps.kuaizhizao.services.warehouse_service import PurchaseReceiptService, _resolve_warehouse_name_by_id
        from apps.kuaizhizao.schemas.warehouse import PurchaseReceiptCreate, PurchaseReceiptItemCreate

        notice = await ReceiptNotice.get_or_none(tenant_id=tenant_id, id=notice_id, deleted_at__isnull=True)
        if not notice:
            raise NotFoundError(f"收货通知单不存在: {notice_id}")

        notice_items = (
            await ReceiptNoticeItem.filter(tenant_id=tenant_id, notice_id=notice_id)
            .order_by("line_no", "id")
            .all()
        )
        has_line_warehouse = any(getattr(ni, "warehouse_id", None) for ni in notice_items)
        assert_receipt_notice_capability(
            notice,
            "notify",
            has_items=bool(notice_items),
            has_warehouse=getattr(notice, "warehouse_id", None) is not None or has_line_warehouse,
        )
        if not notice_items:
            raise BusinessLogicError("收货通知单无明细，无法生成采购入库单")

        # 行仓库是唯一真源（建单/保存时已承接表头默认仓），缺仓就报错，不再取「首个启用仓库」顶替
        for pos, ni in enumerate(notice_items, start=1):
            if not getattr(ni, "warehouse_id", None):
                raise BusinessLogicError(
                    f"收货通知单第 {ni.line_no or pos} 行（{ni.material_code or ni.material_name}）"
                    "未指定入库仓库，请先在通知单上选择入库仓库"
                )
        # 入库单表头仓库：通知单表头仓库；表头没有时取首行仓库
        wh_id = notice.warehouse_id or notice_items[0].warehouse_id
        wh_name = notice.warehouse_name if notice.warehouse_id else notice_items[0].warehouse_name
        if wh_id and not wh_name:
            wh_name = await _resolve_warehouse_name_by_id(tenant_id, int(wh_id))

        default_loc_by_wh: dict[int, tuple[Optional[int], Optional[str]]] = {}

        async def _default_location_for_warehouse(warehouse_id: int) -> tuple[Optional[int], Optional[str]]:
            """出入库库位必填：草稿缺省时取仓库首个可用库位。"""
            if warehouse_id in default_loc_by_wh:
                return default_loc_by_wh[warehouse_id]
            loc_id, loc_code = await _first_storage_location_for_warehouse(
                tenant_id, int(warehouse_id)
            )
            default_loc_by_wh[warehouse_id] = (loc_id, loc_code)
            return loc_id, loc_code

        from apps.kuaizhizao.services.warehouse_service import (
            occupied_purchase_receipt_qty_by_notice_item_ids,
        )
        from apps.kuaizhizao.utils.document_attachment_count import (
            normalize_document_attachments_for_carry,
        )
        from apps.kuaizhizao.utils.material_dual_quantity_utils import (
            document_line_dual_quantity_write_kwargs,
        )
        from apps.kuaizhizao.utils.over_qty_tolerance import (
            OverQtyToleranceResolver,
            max_remaining_after_tolerance,
        )

        occupied_by_notice_item = await occupied_purchase_receipt_qty_by_notice_item_ids(
            tenant_id, [int(ni.id) for ni in notice_items]
        )
        # 订单行只用来做通知数量容差校验（已下单/已入库数量）；单价、税率、检验要求一律读通知行
        po_item_ids = sorted({
            int(ni.purchase_order_item_id)
            for ni in notice_items
            if ni.purchase_order_item_id
        })
        po_items_by_id: Dict[int, PurchaseOrderItem] = {}
        if po_item_ids:
            rows = await PurchaseOrderItem.filter(tenant_id=tenant_id, id__in=po_item_ids).all()
            po_items_by_id = {int(r.id): r for r in rows}
        tolerance_resolver = OverQtyToleranceResolver(tenant_id)
        # 容差一次取数：组织默认 + 通知行/订单行物料批量预取，避免逐行重复查询
        await tolerance_resolver.preload_materials(
            [
                int(mid)
                for mid in (
                    [getattr(ni, "material_id", None) for ni in notice_items]
                    + [getattr(pi, "material_id", None) for pi in po_items_by_id.values()]
                )
                if int(mid or 0) > 0
            ]
        )
        receipt_items: List[PurchaseReceiptItemCreate] = []
        for line_idx, ni in enumerate(notice_items, start=1):
            qty = Decimal(str(ni.notice_quantity or 0)) - occupied_by_notice_item.get(int(ni.id), Decimal("0"))
            if qty <= 0:
                continue

            po_item = po_items_by_id.get(int(ni.purchase_order_item_id)) if ni.purchase_order_item_id else None
            if po_item is not None:
                pct = await tolerance_resolver.resolve_over_receipt_pct(int(po_item.material_id))
                max_recv = max_remaining_after_tolerance(
                    Decimal(str(po_item.ordered_quantity or 0)),
                    Decimal(str(po_item.received_quantity or 0)),
                    pct,
                )
                if qty > max_recv:
                    raise ValidationError(
                        f"物料 {ni.material_code} 的通知数量 {qty} 超过容差后剩余可收 {max_recv}"
                    )

            line_wh_id = int(ni.warehouse_id)
            line_wh_name = ni.warehouse_name
            if not line_wh_name:
                line_wh_name = await _resolve_warehouse_name_by_id(tenant_id, line_wh_id)

            # 单价、含税录入价、税率只读通知行（建单/下推时已承接订单行），不再回查订单行
            if ni.tax_rate is None:
                raise ValidationError(
                    f"物料 {ni.material_code or ni.material_name} 的行税率为空，请先补充收货通知单行税率"
                )
            unit_p = Decimal(str(ni.unit_price or 0))
            total_amt = _receipt_notice_line_amount(qty, unit_p)
            po_line_id = int(ni.purchase_order_item_id) if ni.purchase_order_item_id else 0
            display_unit = getattr(ni, "display_unit_price", None)

            item_kwargs = dict(
                line_no=ni.line_no or line_idx,
                purchase_order_item_id=po_line_id,
                receipt_notice_item_id=int(ni.id),
                material_id=int(ni.material_id),
                material_code=str(ni.material_code or ""),
                material_name=str(ni.material_name or ""),
                material_spec=ni.material_spec,
                material_model=getattr(ni, "material_model", None),
                partner_material_code=getattr(ni, "partner_material_code", None),
                partner_material_name=getattr(ni, "partner_material_name", None),
                material_unit=str(ni.material_unit or "件"),
                receipt_quantity=float(qty),
                unit_price=float(unit_p),
                display_unit_price=float(display_unit) if display_unit is not None else None,
                tax_rate=float(ni.tax_rate),
                inspection_required=getattr(ni, "inspection_required", None),
                quality_requirements=getattr(ni, "quality_requirements", None),
                total_amount=float(total_amt),
                qualified_quantity=float(qty),
                unqualified_quantity=0.0,
                status="草稿",
                warehouse_id=line_wh_id,
                warehouse_name=line_wh_name,
                notes=getattr(ni, "notes", None),
                attachments=normalize_document_attachments_for_carry(
                    getattr(ni, "attachments", None)
                ),
                **document_line_dual_quantity_write_kwargs(ni),
            )
            default_loc_id, default_loc_code = await _default_location_for_warehouse(line_wh_id)
            if default_loc_id is not None:
                item_kwargs["location_id"] = default_loc_id
                if default_loc_code:
                    item_kwargs["location_code"] = default_loc_code

            receipt_items.append(PurchaseReceiptItemCreate(**item_kwargs))

        if not receipt_items:
            raise BusinessLogicError("没有有效的通知数量，无法生成采购入库单")

        prev_notes = (notice.notes or "").strip()
        trail_note = f"由收货通知单 {notice.notice_code} 通知仓库生成（草稿）"
        merged_notes = f"{prev_notes}；{trail_note}" if prev_notes else trail_note

        receipt_data = PurchaseReceiptCreate(
            purchase_order_id=int(notice.purchase_order_id),
            purchase_order_code=str(notice.purchase_order_code or ""),
            supplier_id=int(notice.supplier_id),
            supplier_name=str(notice.supplier_name or ""),
            department_id=getattr(notice, "department_id", None),
            department_name=getattr(notice, "department_name", None),
            warehouse_id=int(wh_id),
            warehouse_name=str(wh_name or ""),
            currency=notice.currency,
            exchange_rate=notice.exchange_rate,
            status="草稿",
            review_status="草稿",
            notes=merged_notes,
            items=receipt_items,
        )

        receipt_svc = PurchaseReceiptService()
        operator_name = (await self.get_user_info(notified_by))["name"]
        async with in_transaction():
            # CAS 抢「待收货」：并发第二个请求在生成入库单前被行锁拦下，提交后抢不到即拒绝，
            # 不会产生第二张入库单；后续任一步失败整体回滚，状态退回待收货可再通知
            claimed = await ReceiptNotice.filter(
                tenant_id=tenant_id, id=notice_id, status="待收货"
            ).update(
                status="已通知",
                updated_by=notified_by,
                updated_by_name=operator_name,
            )
            if not claimed:
                raise ConflictError("该收货通知单正在通知仓库或已通知，请勿重复提交")

            receipt = await receipt_svc.create_purchase_receipt(
                tenant_id=tenant_id,
                receipt_data=receipt_data,
                created_by=notified_by,
            )

            await ReceiptNotice.filter(tenant_id=tenant_id, id=notice_id).update(
                notified_at=resolve_business_datetime(),
                updated_by=notified_by,
                updated_by_name=operator_name,
                purchase_receipt_id=receipt.id,
                purchase_receipt_code=receipt.receipt_code,
            )
        updated = await ReceiptNotice.get(tenant_id=tenant_id, id=notice_id)
        resp = ReceiptNoticeResponse.model_validate(updated)
        return await self._enrich_notice_response(tenant_id, updated, resp)

    async def withdraw_notice(
        self,
        tenant_id: int,
        notice_id: int,
        withdrawn_by: int,
    ) -> ReceiptNoticeResponse:
        """撤回通知（已通知 -> 待收货）。已确认入库或关联采购入库单已处理则不允许撤回。"""
        from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt
        from apps.kuaizhizao.models.purchase_receipt_item import PurchaseReceiptItem

        notice = await ReceiptNotice.get_or_none(tenant_id=tenant_id, id=notice_id, deleted_at__isnull=True)
        if not notice:
            raise NotFoundError(f"收货通知单不存在: {notice_id}")

        receipt_withdrawable = await self._notice_receipt_withdrawable(tenant_id, notice)
        assert_receipt_notice_capability(notice, "withdraw", receipt_withdrawable=receipt_withdrawable)

        allowed_receipt_statuses = ("草稿", "draft", "DRAFT", "待入库")
        if getattr(notice, "purchase_receipt_id", None):
            receipt = await PurchaseReceipt.get_or_none(
                tenant_id=tenant_id, id=notice.purchase_receipt_id, deleted_at__isnull=True
            )
            if receipt and receipt.status not in allowed_receipt_statuses:
                raise BusinessLogicError(
                    f"该通知单关联的采购入库单 ({receipt.receipt_code}) 已经在处理（{receipt.status}），无法撤回。"
                    "请先作废或撤回该入库单。"
                )
            if receipt:
                await PurchaseReceipt.filter(tenant_id=tenant_id, id=receipt.id).update(
                    deleted_at=resolve_business_datetime()
                )
                await PurchaseReceiptItem.filter(tenant_id=tenant_id, receipt_id=receipt.id).delete()

        await ReceiptNotice.filter(tenant_id=tenant_id, id=notice_id).update(
            status="待收货",
            notified_at=None,
            updated_by=withdrawn_by,
            updated_by_name=(await self.get_user_info(withdrawn_by))["name"],
            purchase_receipt_id=None,
            purchase_receipt_code=None,
        )
        updated = await ReceiptNotice.get(tenant_id=tenant_id, id=notice_id)
        resp = ReceiptNoticeResponse.model_validate(updated)
        return await self._enrich_notice_response(tenant_id, updated, resp)

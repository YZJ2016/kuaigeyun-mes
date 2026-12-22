"""
入库通知单服务
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, List, Optional, Sequence, Tuple

from tortoise.expressions import Q
from tortoise.transactions import in_transaction

from apps.common.base_service import AppBaseService
from apps.kuaizhizao.models.production_inbound_notice import ProductionInboundNotice
from apps.kuaizhizao.models.production_inbound_notice_item import ProductionInboundNoticeItem
from apps.kuaizhizao.models.work_order import WorkOrder
from apps.kuaizhizao.schemas.production_inbound_notice import (
    ProductionInboundNoticeCreate,
    ProductionInboundNoticeItemCreate,
    ProductionInboundNoticeListPaginatedResponse,
    ProductionInboundNoticeResponse,
    ProductionInboundNoticeUpdate,
    ProductionInboundNoticeWithItemsResponse,
)
from core.utils.timezone_utils import resolve_business_datetime, today_site_str
from infra.exceptions.exceptions import BusinessLogicError, NotFoundError, ValidationError
from infra.services.business_config_service import BusinessConfigService

from apps.kuaizhizao.services.document_action_policy.production_inbound_notice import (
    assert_production_inbound_notice_capability,
    enrich_production_inbound_notice_capabilities_on_response,
)
from apps.kuaizhizao.services.receipt_notice_service import (
    _first_storage_location_for_warehouse,
)
from apps.kuaizhizao.utils.document_staff_snapshot import (
    resolve_department_snapshot,
    snapshot_department_field,
)

_FINISHED_RECEIPT_OPEN = frozenset({"草稿", "draft", "DRAFT", "待入库"})
_FINISHED_RECEIPT_RECEIVED = frozenset({"已入库", "已完成", "completed", "COMPLETED"})


async def sum_open_production_inbound_notice_qty_for_work_order(
    tenant_id: int,
    work_order_id: int,
) -> Decimal:
    notice_ids = await ProductionInboundNotice.filter(
        tenant_id=tenant_id,
        work_order_id=int(work_order_id),
        deleted_at__isnull=True,
        status__in=["待入库", "已通知"],
    ).values_list("id", flat=True)
    if not notice_ids:
        return Decimal("0")
    items = await ProductionInboundNoticeItem.filter(
        tenant_id=tenant_id,
        notice_id__in=list(notice_ids),
    ).all()
    return sum((Decimal(str(i.notice_quantity or 0)) for i in items), Decimal("0"))


def _sum_notice_quantity(rows: Sequence[Any]) -> Decimal:
    """通知数量合计由明细派生（表头合计不收请求体）。"""
    return sum((Decimal(str(row.notice_quantity or 0)) for row in rows), Decimal("0"))


async def _normalize_notice_header_warehouse(
    tenant_id: int, dump: Dict[str, Any]
) -> Dict[str, Any]:
    """通知单表头仓库 id 与名称成对：传了 id 没传名称时名称取仓库主数据；清空仓库时名称一并清空。"""
    from apps.kuaizhizao.services.warehouse_service import _resolve_warehouse_name_by_id

    if "warehouse_id" not in dump:
        return dump
    if dump.get("warehouse_id"):
        dump["warehouse_name"] = await _resolve_warehouse_name_by_id(
            tenant_id, dump["warehouse_id"], dump.get("warehouse_name")
        )
    else:
        dump["warehouse_id"] = None
        dump["warehouse_name"] = None
    return dump


async def sync_production_inbound_notice_status_from_receipt(
    tenant_id: int,
    *,
    finished_goods_receipt_id: Optional[int] = None,
    semi_finished_goods_receipt_id: Optional[int] = None,
    updated_by: Optional[int] = None,
) -> int:
    """入库确认/撤回后同步入库通知单 status。"""
    from apps.kuaizhizao.models.finished_goods_receipt import FinishedGoodsReceipt
    from apps.kuaizhizao.models.semi_finished_goods_receipt import SemiFinishedGoodsReceipt

    receipt = None
    if finished_goods_receipt_id:
        receipt = await FinishedGoodsReceipt.get_or_none(
            tenant_id=tenant_id, id=int(finished_goods_receipt_id), deleted_at__isnull=True
        )
    elif semi_finished_goods_receipt_id:
        receipt = await SemiFinishedGoodsReceipt.get_or_none(
            tenant_id=tenant_id, id=int(semi_finished_goods_receipt_id), deleted_at__isnull=True
        )
    if not receipt:
        return 0

    pr_status = str(receipt.status or "").strip()
    if pr_status in _FINISHED_RECEIPT_RECEIVED:
        new_status = "已入库"
        from_statuses = ("已通知",)
    elif pr_status in _FINISHED_RECEIPT_OPEN:
        new_status = "已通知"
        from_statuses = ("已入库",)
    else:
        return 0

    update_fields: Dict[str, Any] = {"status": new_status}
    if updated_by is not None:
        update_fields["updated_by"] = updated_by

    q = ProductionInboundNotice.filter(
        tenant_id=tenant_id,
        deleted_at__isnull=True,
        status__in=list(from_statuses),
    )
    if finished_goods_receipt_id:
        q = q.filter(finished_goods_receipt_id=int(finished_goods_receipt_id))
    else:
        q = q.filter(semi_finished_goods_receipt_id=int(semi_finished_goods_receipt_id))
    return await q.update(**update_fields)


async def production_inbound_notice_item_occupancy(
    tenant_id: int,
    item_ids: Sequence[int],
) -> Tuple[Dict[int, Decimal], Dict[int, Decimal]]:
    """通知行被成品/半成品入库单占用的主、副数量。

    保存窗口创建的是待入库草稿；草稿同样占用来源行，作废/删除单不计。
    成品与半成品入库可能回链同一通知行，必须两边合计。
    """
    ids = [int(v) for v in item_ids if int(v or 0) > 0]
    if not ids:
        return {}, {}
    from apps.kuaizhizao.models.finished_goods_receipt import FinishedGoodsReceipt
    from apps.kuaizhizao.models.finished_goods_receipt_item import FinishedGoodsReceiptItem
    from apps.kuaizhizao.models.semi_finished_goods_receipt import SemiFinishedGoodsReceipt
    from apps.kuaizhizao.models.semi_finished_goods_receipt_item import (
        SemiFinishedGoodsReceiptItem,
    )

    void_statuses = frozenset(
        {"已取消", "cancelled", "CANCELLED", "已作废", "作废", "void", "VOID"}
    )
    qty_by_line: Dict[int, Decimal] = {}
    aux_by_line: Dict[int, Decimal] = {}

    async def accumulate(item_model: Any, header_model: Any) -> None:
        rows = await item_model.filter(
            tenant_id=tenant_id,
            production_inbound_notice_item_id__in=ids,
        ).values(
            "receipt_id",
            "production_inbound_notice_item_id",
            "receipt_quantity",
            "aux_quantity",
        )
        if not rows:
            return
        receipt_ids = sorted({int(row["receipt_id"]) for row in rows if row.get("receipt_id")})
        active_receipt_ids = set(
            await header_model.filter(
                tenant_id=tenant_id,
                id__in=receipt_ids,
                deleted_at__isnull=True,
            )
            .exclude(status__in=list(void_statuses))
            .values_list("id", flat=True)
        )
        for row in rows:
            receipt_id = int(row.get("receipt_id") or 0)
            if receipt_id not in active_receipt_ids:
                continue
            line_id = int(row.get("production_inbound_notice_item_id") or 0)
            if line_id <= 0:
                continue
            qty_by_line[line_id] = qty_by_line.get(line_id, Decimal("0")) + Decimal(
                str(row.get("receipt_quantity") or 0)
            )
            if row.get("aux_quantity") is not None:
                aux_by_line[line_id] = aux_by_line.get(line_id, Decimal("0")) + Decimal(
                    str(row.get("aux_quantity") or 0)
                )

    await accumulate(FinishedGoodsReceiptItem, FinishedGoodsReceipt)
    await accumulate(SemiFinishedGoodsReceiptItem, SemiFinishedGoodsReceipt)
    return qty_by_line, aux_by_line


async def validate_production_inbound_notice_receipt_items(
    tenant_id: int,
    items: Sequence[Any],
    *,
    receipt_kind: str,
    require_pullable_source: bool = True,
) -> None:
    """保存窗口创建生产入库前，按通知来源行复校可入库数量。"""
    qty_by_line: Dict[int, Decimal] = {}
    aux_by_line: Dict[int, Decimal] = {}
    material_by_line: Dict[int, set[int]] = {}
    for item in items or []:
        line_id = int(getattr(item, "production_inbound_notice_item_id", 0) or 0)
        if line_id <= 0:
            continue
        qty_by_line[line_id] = qty_by_line.get(line_id, Decimal("0")) + Decimal(
            str(getattr(item, "receipt_quantity", 0) or 0)
        )
        aux_raw = getattr(item, "aux_quantity", None)
        if aux_raw is not None:
            aux_by_line[line_id] = aux_by_line.get(line_id, Decimal("0")) + Decimal(
                str(aux_raw or 0)
            )
        material_by_line.setdefault(line_id, set()).add(
            int(getattr(item, "material_id", 0) or 0)
        )
    if not qty_by_line:
        return

    line_ids = sorted(qty_by_line)
    source_rows = await ProductionInboundNoticeItem.filter(
        tenant_id=tenant_id,
        id__in=line_ids,
    ).all()
    source_by_id = {int(row.id): row for row in source_rows}
    missing = [line_id for line_id in line_ids if line_id not in source_by_id]
    if missing:
        raise ValidationError(f"生产入库通知明细不存在: {missing[0]}")

    occupied_by_line, occupied_aux_by_line = await production_inbound_notice_item_occupancy(
        tenant_id,
        line_ids,
    )
    notice_ids = sorted({int(source_by_id[line_id].notice_id) for line_id in line_ids})
    notices = await ProductionInboundNotice.filter(
        tenant_id=tenant_id,
        id__in=notice_ids,
        deleted_at__isnull=True,
    ).all()
    notice_by_id = {int(row.id): row for row in notices}
    approved_statuses = {"审核通过", "已通过", "已审核", "approved", "APPROVED"}
    for line_id, requested_qty in qty_by_line.items():
        source = source_by_id[line_id]
        notice = notice_by_id.get(int(source.notice_id))
        if not notice:
            raise ValidationError(f"生产入库通知单不存在: {int(source.notice_id)}")
        if require_pullable_source and (
            str(notice.status or "").strip() != "待入库"
            or str(notice.review_status or "").strip() not in approved_statuses
        ):
            raise BusinessLogicError("来源生产入库通知当前不可下推入库")
        if str(source.receipt_kind or "finished_goods") != receipt_kind:
            raise BusinessLogicError("生产入库明细类型必须与来源入库通知明细一致")
        if material_by_line.get(line_id) != {int(source.material_id)}:
            raise BusinessLogicError("生产入库明细物料必须与来源入库通知物料一致")
        remaining = Decimal(str(source.notice_quantity or 0)) - occupied_by_line.get(
            line_id, Decimal("0")
        )
        if requested_qty <= 0:
            raise BusinessLogicError("入库通知下推入库数量必须大于 0")
        if requested_qty > remaining + Decimal("0.000001"):
            raise BusinessLogicError(
                f"入库通知下推入库数量 {requested_qty} 超过可入库数量 {remaining}"
            )
        source_aux = getattr(source, "aux_quantity", None)
        requested_aux = aux_by_line.get(line_id)
        if source_aux is not None and requested_aux is not None:
            remaining_aux = Decimal(str(source_aux or 0)) - occupied_aux_by_line.get(
                line_id, Decimal("0")
            )
            if requested_aux > remaining_aux + Decimal("0.000001"):
                raise BusinessLogicError(
                    f"入库通知下推入库副数量 {requested_aux} 超过可入库副数量 {remaining_aux}"
                )


class ProductionInboundNoticeService(AppBaseService[ProductionInboundNotice]):
    def __init__(self) -> None:
        super().__init__(ProductionInboundNotice)
        self.business_config_service = BusinessConfigService()

    async def _enrich_response(
        self,
        tenant_id: int,
        notice: ProductionInboundNotice,
        response: ProductionInboundNoticeResponse,
    ) -> ProductionInboundNoticeResponse:
        item_count = await ProductionInboundNoticeItem.filter(
            tenant_id=tenant_id, notice_id=notice.id
        ).count()
        has_wh = bool(notice.warehouse_id) or await ProductionInboundNoticeItem.filter(
            tenant_id=tenant_id, notice_id=notice.id, warehouse_id__not_isnull=True
        ).exists()
        return enrich_production_inbound_notice_capabilities_on_response(
            notice,
            response,
            has_items=item_count > 0,
            has_warehouse=has_wh,
            receipt_withdrawable=True,
        )

    async def get_work_order_notice_remaining_quantity(
        self,
        tenant_id: int,
        work_order_id: int,
    ) -> Dict[str, Any]:
        """工单可通知入库剩余量：工单生产数量 - 已入（入库单占用） - 已通知占用。

        已通知占用与 create_from_work_order 同一口径（待入库/已通知通知单明细合计）；
        已入与入库取单同一口径（成品+半成品入库单含待入库/草稿，通知下推的入库单不计入，
        避免与通知占用重复扣减）。
        """
        from apps.kuaizhizao.services.warehouse_service import FinishedGoodsReceiptService

        wo = await WorkOrder.get_or_none(
            tenant_id=tenant_id, id=int(work_order_id), deleted_at__isnull=True
        )
        if not wo:
            raise NotFoundError(f"工单不存在: {work_order_id}")
        planned = Decimal(str(wo.quantity or 0))
        received = Decimal(
            str(
                await FinishedGoodsReceiptService()._sum_work_order_inbound_quantity(
                    tenant_id, int(work_order_id)
                )
            )
        )
        open_occ = await sum_open_production_inbound_notice_qty_for_work_order(
            tenant_id, int(work_order_id)
        )
        remaining = planned - received - open_occ
        if remaining < 0:
            remaining = Decimal("0")
        return {
            "work_order_id": int(work_order_id),
            "planned_quantity": float(planned),
            "inbound_occupied_quantity": float(received),
            "notice_occupied_quantity": float(open_occ),
            "remaining_quantity": float(remaining),
        }

    async def create_notice(
        self,
        tenant_id: int,
        data: ProductionInboundNoticeCreate,
        created_by: int,
    ) -> ProductionInboundNoticeResponse:
        wo = await WorkOrder.get_or_none(
            tenant_id=tenant_id, id=data.work_order_id, deleted_at__isnull=True
        )
        if not wo:
            raise BusinessLogicError("工单不存在，无法创建入库通知")

        async with in_transaction():
            code = data.notice_code
            if not code:
                code = await self.generate_code(
                    tenant_id, "PRODUCTION_INBOUND_NOTICE_CODE", prefix=f"PIN{today_site_str()}"
                )
            user_info = await self.get_user_info(created_by)
            # 表头产品、工单号 = 工单的快照（一张通知单只对应一个工单），只认工单，不收请求体
            # （页面选工单后带的工单编码可能为空，工单号以工单记录为准）
            dump = data.model_dump(
                exclude_unset=True,
                exclude={
                    "items", "notice_code", "review_status",
                    "product_id", "product_code", "product_name",
                    "work_order_id", "work_order_code",
                },
            )
            dump = await _normalize_notice_header_warehouse(tenant_id, dump)
            # 通知部门：请求体带了以部门主数据名称为准；没带取制单人所在部门
            if "department_id" in dump:
                dump.update(await snapshot_department_field(dump["department_id"]))
            else:
                dump.update(
                    await resolve_department_snapshot(
                        department_id=None, staff_user_id=None, fallback_user_id=created_by
                    )
                )
            notice = await ProductionInboundNotice.create(
                tenant_id=tenant_id,
                notice_code=code,
                review_status="草稿",
                work_order_id=wo.id,
                work_order_code=wo.code,
                product_id=wo.product_id,
                product_code=wo.product_code,
                product_name=wo.product_name,
                # 车间随工单带出
                workshop_id=getattr(wo, "workshop_id", None),
                workshop_name=getattr(wo, "workshop_name", None),
                **dump,
                created_by=created_by,
                created_by_name=user_info["name"],
                updated_by=created_by,
                updated_by_name=user_info["name"],
            )
            notice_lines = await self._build_notice_lines(tenant_id, notice, data.items or [], work_order=wo)
            if notice_lines:
                await ProductionInboundNoticeItem.bulk_create(notice_lines)
            await ProductionInboundNotice.filter(tenant_id=tenant_id, id=notice.id).update(
                total_quantity=_sum_notice_quantity(notice_lines)
            )
            notice = await ProductionInboundNotice.get(tenant_id=tenant_id, id=notice.id)
            notice_id = int(notice.id)

        from apps.kuaizhizao.services.manual_create_auto_lifecycle import (
            apply_manual_create_auto_submit,
            explicit_save_draft_requested,
        )

        save_draft_only = explicit_save_draft_requested(data)
        await apply_manual_create_auto_submit(
            tenant_id=tenant_id,
            node_key="production_inbound_notice",
            entity_id=notice_id,
            operator_id=created_by,
            skip=save_draft_only,
        )
        if not save_draft_only and await self.business_config_service.auto_notify_warehouse_on_production_inbound_notice(
            tenant_id
        ):
            await self.notify_warehouse(tenant_id, notice_id, created_by)

        refreshed = await ProductionInboundNotice.get(tenant_id=tenant_id, id=notice_id)
        resp = ProductionInboundNoticeResponse.model_validate(refreshed)
        return await self._enrich_response(tenant_id, refreshed, resp)

    async def get_by_id(
        self,
        tenant_id: int,
        notice_id: int,
        *,
        with_items: bool = False,
        viewer_id: Optional[int] = None,
    ) -> ProductionInboundNoticeResponse | ProductionInboundNoticeWithItemsResponse:
        notice = await ProductionInboundNotice.get_or_none(
            tenant_id=tenant_id, id=notice_id, deleted_at__isnull=True
        )
        if not notice:
            raise NotFoundError(f"入库通知单不存在: {notice_id}")
        if with_items:
            from apps.kuaizhizao.schemas.production_inbound_notice import (
                ProductionInboundNoticeItemResponse,
            )

            items = await ProductionInboundNoticeItem.filter(
                tenant_id=tenant_id, notice_id=notice_id
            ).order_by("line_no", "id")
            resp = ProductionInboundNoticeWithItemsResponse.model_validate(notice)
            resp.items = [ProductionInboundNoticeItemResponse.model_validate(i) for i in items]
            await self._attach_notice_line_progress(tenant_id, resp.items)
            enriched = await self._enrich_response(tenant_id, notice, resp)
            if viewer_id is not None:
                from core.services.approval.audit_record_enricher import enrich_record

                return await enrich_record(
                    tenant_id,
                    "production_inbound_notice",
                    enriched,
                    viewer_id=viewer_id,
                )
            return enriched
        resp = ProductionInboundNoticeResponse.model_validate(notice)
        enriched = await self._enrich_response(tenant_id, notice, resp)
        if viewer_id is not None:
            from core.services.approval.audit_record_enricher import enrich_record

            return await enrich_record(
                tenant_id,
                "production_inbound_notice",
                enriched,
                viewer_id=viewer_id,
            )
        return enriched

    async def list_notices(
        self,
        tenant_id: int,
        *,
        skip: int = 0,
        limit: int = 20,
        keyword: Optional[str] = None,
        status: Optional[str] = None,
        status_in: Optional[str] = None,
        work_order_id: Optional[int] = None,
        viewer_id: Optional[int] = None,
    ) -> ProductionInboundNoticeListPaginatedResponse:
        from core.utils.list_query_csv import resolve_single_or_in

        q = ProductionInboundNotice.filter(tenant_id=tenant_id, deleted_at__isnull=True)
        status_values = resolve_single_or_in(status, status_in)
        if len(status_values) == 1:
            q = q.filter(status=status_values[0])
        elif len(status_values) > 1:
            q = q.filter(status__in=status_values)
        if work_order_id:
            q = q.filter(work_order_id=int(work_order_id))
        kw = str(keyword or "").strip()
        if kw:
            q = q.filter(
                Q(notice_code__icontains=kw)
                | Q(work_order_code__icontains=kw)
                | Q(product_name__icontains=kw)
            )
        total = await q.count()
        rows = await q.offset(skip).limit(limit).order_by("-id")
        data: List[ProductionInboundNoticeResponse] = []
        for row in rows:
            resp = ProductionInboundNoticeResponse.model_validate(row)
            data.append(await self._enrich_response(tenant_id, row, resp))
        from core.services.approval.audit_record_enricher import enrich_items

        enriched = await enrich_items(
            tenant_id,
            "production_inbound_notice",
            data,
            viewer_id=viewer_id,
        )
        return ProductionInboundNoticeListPaginatedResponse(data=enriched, total=total)

    async def _get_notice_or_raise(self, tenant_id: int, notice_id: int) -> ProductionInboundNotice:
        notice = await ProductionInboundNotice.get_or_none(
            tenant_id=tenant_id, id=notice_id, deleted_at__isnull=True
        )
        if not notice:
            raise NotFoundError(f"入库通知单不存在: {notice_id}")
        return notice

    async def _attach_notice_line_progress(
        self, tenant_id: int, items: Sequence[Any]
    ) -> None:
        """通知行的已入库 / 待入库数量：回链本行、且入库单已入库的成品 / 半成品入库明细合计（响应派生，不落库）。"""
        item_ids = [int(i.id) for i in items if getattr(i, "id", None)]
        if not item_ids:
            return
        from apps.kuaizhizao.models.finished_goods_receipt import FinishedGoodsReceipt
        from apps.kuaizhizao.models.finished_goods_receipt_item import FinishedGoodsReceiptItem
        from apps.kuaizhizao.models.semi_finished_goods_receipt import SemiFinishedGoodsReceipt
        from apps.kuaizhizao.models.semi_finished_goods_receipt_item import (
            SemiFinishedGoodsReceiptItem,
        )

        received_by_line: Dict[int, Decimal] = {}
        for header_model, item_model in (
            (FinishedGoodsReceipt, FinishedGoodsReceiptItem),
            (SemiFinishedGoodsReceipt, SemiFinishedGoodsReceiptItem),
        ):
            rows = await item_model.filter(
                tenant_id=tenant_id, production_inbound_notice_item_id__in=item_ids
            ).values("receipt_id", "production_inbound_notice_item_id", "receipt_quantity")
            if not rows:
                continue
            receipt_ids = sorted({int(r["receipt_id"]) for r in rows})
            received_receipts = set(
                await header_model.filter(
                    tenant_id=tenant_id,
                    id__in=receipt_ids,
                    deleted_at__isnull=True,
                    status="已入库",
                ).values_list("id", flat=True)
            )
            for row in rows:
                if int(row["receipt_id"]) not in received_receipts:
                    continue
                key = int(row["production_inbound_notice_item_id"])
                received_by_line[key] = received_by_line.get(key, Decimal("0")) + Decimal(
                    str(row["receipt_quantity"] or 0)
                )
        for item in items:
            received = received_by_line.get(int(item.id), Decimal("0"))
            item.received_quantity = float(received)
            item.remaining_quantity = float(
                max(Decimal(str(item.notice_quantity or 0)) - received, Decimal("0"))
            )

    async def create_from_work_order(
        self,
        tenant_id: int,
        work_order_id: int,
        *,
        notice_quantity: Optional[float],
        warehouse_id: Optional[int],
        warehouse_name: Optional[str],
        receipt_kind: Optional[str],
        work_order_reporting_id: Optional[int] = None,
        created_by: int,
    ) -> ProductionInboundNoticeResponse:
        from apps.kuaizhizao.services.document_action_policy.work_order import (
            assert_work_order_capability,
        )
        from apps.kuaizhizao.services.work_order_inbound_bom_role import (
            is_semi_finished_product_by_bom_role,
        )
        from apps.kuaizhizao.services.warehouse_service import FinishedGoodsReceiptService

        wo = await WorkOrder.get_or_none(
            tenant_id=tenant_id, id=work_order_id, deleted_at__isnull=True
        )
        if not wo:
            raise NotFoundError(f"工单不存在: {work_order_id}")
        assert_work_order_capability(wo, "push_production_inbound_notice")

        semi = await is_semi_finished_product_by_bom_role(tenant_id, wo.product_id)
        kind = receipt_kind or ("semi_finished_goods" if semi else "finished_goods")

        wh_svc = FinishedGoodsReceiptService()
        qty = notice_quantity
        if qty is None:
            qty = float(
                await wh_svc._resolve_work_order_suggested_receipt_quantity(
                    tenant_id=tenant_id, work_order_id=work_order_id
                )
            )
        open_occ = await sum_open_production_inbound_notice_qty_for_work_order(
            tenant_id, work_order_id
        )
        max_qty = Decimal(str(qty or 0)) - open_occ
        if max_qty <= 0:
            raise ValidationError("工单可通知数量已被占用")

        wh_id, wh_name = warehouse_id, warehouse_name
        if wh_id and not wh_name:
            from apps.master_data.models.warehouse import Warehouse

            wh = await Warehouse.get_or_none(tenant_id=tenant_id, id=int(wh_id))
            wh_name = wh.name if wh else None
        if not wh_id:
            resolved = await wh_svc.resolve_default_inbound_warehouse_for_work_order(
                tenant_id=tenant_id, work_order=wo
            )
            if not resolved:
                raise ValidationError("未指定入库仓库且无法解析默认仓库")
            wh_id, wh_name = resolved

        from apps.kuaizhizao.utils.material_unit_utils import resolve_work_order_product_unit

        material_unit = await resolve_work_order_product_unit(tenant_id, wo)

        item = ProductionInboundNoticeItemCreate(
            material_id=int(wo.product_id),
            material_code=str(wo.product_code or ""),
            material_name=str(wo.product_name or ""),
            material_unit=material_unit,
            notice_quantity=float(max_qty),
            receipt_kind=kind,
            warehouse_id=int(wh_id) if wh_id else None,
            warehouse_name=wh_name,
            work_order_reporting_id=work_order_reporting_id,
        )
        body = ProductionInboundNoticeCreate(
            work_order_id=int(wo.id),
            work_order_code=str(wo.code or ""),
            warehouse_id=int(wh_id) if wh_id else None,
            warehouse_name=wh_name,
            items=[item],
        )
        return await self.create_notice(tenant_id, body, created_by)

    async def create_from_last_operation_report(
        self,
        tenant_id: int,
        *,
        reporting_record_id: int,
        created_by: int,
    ) -> Optional[ProductionInboundNoticeResponse]:
        from apps.kuaizhizao.models.reporting_record import ReportingRecord

        record = await ReportingRecord.get_or_none(
            id=reporting_record_id, tenant_id=tenant_id, deleted_at__isnull=True
        )
        if not record or record.status != "approved":
            return None
        exists = await ProductionInboundNoticeItem.filter(
            tenant_id=tenant_id,
            work_order_reporting_id=int(reporting_record_id),
        ).exists()
        if exists:
            return None
        qualified = float(record.qualified_quantity or 0)
        if qualified <= 0:
            return None
        return await self.create_from_work_order(
            tenant_id,
            int(record.work_order_id),
            notice_quantity=qualified,
            warehouse_id=int(record.inbound_warehouse_id)
            if record.inbound_warehouse_id
            else None,
            warehouse_name=record.inbound_warehouse_name,
            receipt_kind=None,
            work_order_reporting_id=int(reporting_record_id),
            created_by=created_by,
        )

    async def _build_notice_lines(
        self,
        tenant_id: int,
        notice: ProductionInboundNotice,
        rows: Sequence[ProductionInboundNoticeItemCreate],
        *,
        work_order: Optional[WorkOrder],
    ) -> List[ProductionInboundNoticeItem]:
        """通知明细行（新建 / 保存共用）：字段取请求体，行仓库没给时跟随表头仓库，行号 / 规格 / 批次日期统一收尾。"""
        from apps.kuaizhizao.services.warehouse_service import (
            _document_line_dual_quantity_write_kwargs,
            _resolve_line_location_pair,
        )
        from apps.kuaizhizao.utils.document_line_material_snapshot import (
            enrich_line_dicts_with_partner_snapshots,
            resolve_customer_id_for_finished_goods_receipt,
            snapshot_kwargs_for_orm,
        )
        from apps.kuaizhizao.utils.production_line_fields import finalize_production_lines

        if not rows:
            return []
        # 往来料号 / 品名 / 型号快照：按工单关联销售订单的客户映射（与成品入库同一口径）
        customer_id = await resolve_customer_id_for_finished_goods_receipt(
            tenant_id, sales_order_id=getattr(work_order, "sales_order_id", None)
        )
        enriched_lines = await enrich_line_dicts_with_partner_snapshots(
            tenant_id,
            partner_type="customer" if customer_id else None,
            partner_id=customer_id,
            lines=[
                {"material_id": int(row.material_id), "material_spec": row.material_spec}
                for row in rows
            ],
        )
        lines: List[ProductionInboundNoticeItem] = []
        for row, enriched in zip(rows, enriched_lines):
            spec = row.material_spec
            if spec is not None and str(spec).strip() == "":
                spec = None
            line = ProductionInboundNoticeItem(
                tenant_id=tenant_id,
                notice_id=notice.id,
                line_no=row.line_no,
                material_id=int(row.material_id),
                material_code=str(row.material_code or ""),
                material_name=str(row.material_name or ""),
                material_spec=spec,
                material_unit=str(row.material_unit or "件"),
                notice_quantity=Decimal(str(row.notice_quantity)),
                receipt_kind=str(row.receipt_kind or "finished_goods"),
                warehouse_id=row.warehouse_id,
                warehouse_name=row.warehouse_name,
                location_id=row.location_id,
                location_code=row.location_code,
                batch_number=str(row.batch_number).strip() if row.batch_number else None,
                production_date=row.production_date,
                expiry_date=row.expiry_date,
                work_order_reporting_id=row.work_order_reporting_id,
                notes=row.notes,
                **snapshot_kwargs_for_orm(enriched),
                **_document_line_dual_quantity_write_kwargs(row),
            )
            # 行仓库没给时跟随表头仓库（表头仓库是通知单的默认仓）
            if not line.warehouse_id and notice.warehouse_id:
                line.warehouse_id = int(notice.warehouse_id)
                line.warehouse_name = line.warehouse_name or notice.warehouse_name
            # 行上选了库位：校验归属行仓库，编码取库位主数据
            if line.location_id:
                _, location_code = await _resolve_line_location_pair(
                    tenant_id,
                    warehouse_id=line.warehouse_id,
                    location_id=line.location_id,
                    location_code=None,
                    material_label=line.material_name or line.material_code or "未知物料",
                    direction_label="入库",
                )
                line.location_code = location_code
            lines.append(line)
        await finalize_production_lines(
            tenant_id, lines, requested_line_nos=[getattr(row, "line_no", None) for row in rows]
        )
        return lines

    async def update_notice(
        self,
        tenant_id: int,
        notice_id: int,
        data: ProductionInboundNoticeUpdate,
        updated_by: int,
    ) -> ProductionInboundNoticeResponse:
        notice = await self._get_notice_or_raise(tenant_id, notice_id)
        assert_production_inbound_notice_capability(notice, "update")
        async with in_transaction():
            dump = data.model_dump(
                exclude_unset=True,
                exclude={"items", "notice_code", "status", "review_status"},
            )
            dump = await _normalize_notice_header_warehouse(tenant_id, dump)
            if "department_id" in dump:
                # 通知部门：名称以部门主数据为准（传空即清空）
                dump.update(await snapshot_department_field(dump["department_id"]))
            user_info = await self.get_user_info(updated_by)
            dump["updated_by"] = updated_by
            dump["updated_by_name"] = user_info["name"]
            await ProductionInboundNotice.filter(tenant_id=tenant_id, id=notice_id).update(**dump)
            if data.items is not None:
                await ProductionInboundNoticeItem.filter(
                    tenant_id=tenant_id, notice_id=notice_id
                ).delete()
                refreshed = await ProductionInboundNotice.get(tenant_id=tenant_id, id=notice_id)
                work_order = (
                    await WorkOrder.get_or_none(tenant_id=tenant_id, id=refreshed.work_order_id)
                    if refreshed.work_order_id
                    else None
                )
                notice_lines = await self._build_notice_lines(
                    tenant_id, refreshed, data.items, work_order=work_order
                )
                if notice_lines:
                    await ProductionInboundNoticeItem.bulk_create(notice_lines)
                await ProductionInboundNotice.filter(tenant_id=tenant_id, id=notice_id).update(
                    total_quantity=_sum_notice_quantity(notice_lines)
                )
        refreshed = await ProductionInboundNotice.get(tenant_id=tenant_id, id=notice_id)
        resp = ProductionInboundNoticeResponse.model_validate(refreshed)
        return await self._enrich_response(tenant_id, refreshed, resp)

    async def delete_notice(self, tenant_id: int, notice_id: int) -> bool:
        notice = await self._get_notice_or_raise(tenant_id, notice_id)
        assert_production_inbound_notice_capability(notice, "delete")
        await ProductionInboundNotice.filter(tenant_id=tenant_id, id=notice_id).update(
            deleted_at=resolve_business_datetime()
        )
        return True

    async def submit_notice(
        self, tenant_id: int, notice_id: int, submitted_by: int
    ) -> ProductionInboundNoticeResponse:
        notice = await self._get_notice_or_raise(tenant_id, notice_id)
        item_count = await ProductionInboundNoticeItem.filter(
            tenant_id=tenant_id, notice_id=notice_id
        ).count()
        assert_production_inbound_notice_capability(notice, "submit", has_items=item_count > 0)
        return await self._enter_notice_review(tenant_id, notice_id, submitted_by, notice)

    async def commit_notice(
        self, tenant_id: int, notice_id: int, submitted_by: int
    ) -> ProductionInboundNoticeResponse:
        from apps.kuaizhizao.constants import DocumentStatus, is_submitted_status

        notice = await self._get_notice_or_raise(tenant_id, notice_id)
        if is_submitted_status(notice.review_status):
            return await self.get_by_id(tenant_id, notice_id)
        item_count = await ProductionInboundNoticeItem.filter(
            tenant_id=tenant_id, notice_id=notice_id
        ).count()
        assert_production_inbound_notice_capability(notice, "submit", has_items=item_count > 0)
        await ProductionInboundNotice.filter(tenant_id=tenant_id, id=notice_id).update(
            review_status=DocumentStatus.SUBMITTED,
            updated_by=submitted_by,
        )
        return await self.get_by_id(tenant_id, notice_id)

    async def submit_notice_for_review(
        self, tenant_id: int, notice_id: int, submitted_by: int
    ) -> ProductionInboundNoticeResponse:
        from apps.kuaizhizao.constants import is_submitted_status

        notice = await self._get_notice_or_raise(tenant_id, notice_id)
        if not is_submitted_status(notice.review_status):
            raise BusinessLogicError("请先提交入库通知单，再提交审核")
        return await self._enter_notice_review(tenant_id, notice_id, submitted_by, notice)

    async def _enter_notice_review(
        self,
        tenant_id: int,
        notice_id: int,
        submitted_by: int,
        notice: ProductionInboundNotice,
    ) -> ProductionInboundNoticeResponse:
        audit_required = await BusinessConfigService().check_audit_required(
            tenant_id, "production_inbound_notice"
        )
        review = str(notice.review_status or "").strip()
        if review == "待审核":
            from core.services.approval.approval_instance_service import ApprovalInstanceService

            status = await ApprovalInstanceService.get_approval_status(
                tenant_id=tenant_id,
                entity_type="production_inbound_notice",
                entity_id=notice_id,
            )
            if status.get("has_flow"):
                return await self.get_by_id(tenant_id, notice_id)

        if not audit_required:
            await ProductionInboundNotice.filter(tenant_id=tenant_id, id=notice_id).update(
                review_status="审核通过",
                updated_by=submitted_by,
            )
            if await self.business_config_service.auto_notify_warehouse_on_production_inbound_notice(
                tenant_id
            ):
                await self.notify_warehouse(tenant_id, notice_id, submitted_by)
            return await self.get_by_id(tenant_id, notice_id)

        from core.services.approval.approval_instance_service import ApprovalInstanceService

        instance = await ApprovalInstanceService.start_approval_for_node(
            tenant_id=tenant_id,
            user_id=submitted_by,
            node_key="production_inbound_notice",
            entity_type="production_inbound_notice",
            entity_id=notice.id,
            entity_uuid=str(notice.uuid),
            title=f"入库通知审批: {notice.notice_code}",
            content=f"工单: {notice.work_order_code}, 产品: {notice.product_name}",
        )
        if not instance:
            raise BusinessLogicError(
                "入库通知审核已开启但未找到可用的审批流程，请在配置中心检查 production_inbound_notice 审批流程是否已激活"
            )
        await ProductionInboundNotice.filter(tenant_id=tenant_id, id=notice_id).update(
            review_status="待审核",
            updated_by=submitted_by,
        )
        from core.services.approval.audit_flow_guard import approval_instance_finished_on_submit

        if approval_instance_finished_on_submit(instance):
            return await self.approve_notice(tenant_id, notice_id, submitted_by)
        return await self.get_by_id(tenant_id, notice_id)

    async def approve_notice(
        self, tenant_id: int, notice_id: int, approver_id: int
    ) -> ProductionInboundNoticeResponse:
        notice = await self._get_notice_or_raise(tenant_id, notice_id)
        assert_production_inbound_notice_capability(notice, "approve")
        audit_required = await BusinessConfigService().check_audit_required(
            tenant_id, "production_inbound_notice"
        )
        if audit_required:
            from core.services.approval.audit_flow_guard import (
                assert_manual_approval_action_allowed,
                get_approval_gate_status,
            )

            gate = await get_approval_gate_status(
                tenant_id=tenant_id,
                entity_type="production_inbound_notice",
                entity_id=notice_id,
            )
            assert_manual_approval_action_allowed(gate, doc_label="入库通知单", verb="审核")
        await ProductionInboundNotice.filter(tenant_id=tenant_id, id=notice_id).update(
            review_status="审核通过",
            updated_by=approver_id,
        )
        if await self.business_config_service.auto_notify_warehouse_on_production_inbound_notice(
            tenant_id
        ):
            await self.notify_warehouse(tenant_id, notice_id, approver_id)
        return await self.get_by_id(tenant_id, notice_id)

    async def reject_notice(
        self,
        tenant_id: int,
        notice_id: int,
        approver_id: int,
        *,
        rejection_reason: Optional[str] = None,
    ) -> ProductionInboundNoticeResponse:
        notice = await self._get_notice_or_raise(tenant_id, notice_id)
        assert_production_inbound_notice_capability(notice, "reject")
        await ProductionInboundNotice.filter(tenant_id=tenant_id, id=notice_id).update(
            review_status="审核驳回",
            updated_by=approver_id,
        )
        return await self.get_by_id(tenant_id, notice_id)

    async def withdraw_notice_submit(
        self, tenant_id: int, notice_id: int, operator_id: int
    ) -> ProductionInboundNoticeResponse:
        from apps.kuaizhizao.constants import DocumentStatus, is_submitted_status

        notice = await self._get_notice_or_raise(tenant_id, notice_id)
        assert_production_inbound_notice_capability(notice, "withdraw_submit")
        if is_submitted_status(notice.review_status):
            await ProductionInboundNotice.filter(tenant_id=tenant_id, id=notice_id).update(
                review_status="草稿",
                updated_by=operator_id,
            )
            return await self.get_by_id(tenant_id, notice_id)
        from core.services.approval.approval_instance_service import ApprovalInstanceService

        cancelled = await ApprovalInstanceService.cancel_approval(
            tenant_id=tenant_id,
            entity_type="production_inbound_notice",
            entity_id=notice_id,
            operator_id=operator_id,
        )
        if not cancelled:
            raise BusinessLogicError("撤回失败：无法取消审批流程，请重试")
        await ProductionInboundNotice.filter(tenant_id=tenant_id, id=notice_id).update(
            review_status=DocumentStatus.SUBMITTED,
            updated_by=operator_id,
        )
        return await self.get_by_id(tenant_id, notice_id)

    async def revoke_notice_approval(
        self, tenant_id: int, notice_id: int, operator_id: int
    ) -> ProductionInboundNoticeResponse:
        from core.services.approval.audit_transition import resolve_revoke_to_draft_landing_phase
        from core.services.approval.uni_audit_service import UniAuditService

        notice = await self._get_notice_or_raise(tenant_id, notice_id)
        assert_production_inbound_notice_capability(notice, "revoke_approval")
        audit_required = await BusinessConfigService().check_audit_required(
            tenant_id, "production_inbound_notice"
        )

        async def _do_revoke(*, reopened: bool = False) -> ProductionInboundNoticeResponse:
            landing = resolve_revoke_to_draft_landing_phase(
                manual_audit_enabled=audit_required,
                flow_reopened=reopened,
            )
            await ProductionInboundNotice.filter(tenant_id=tenant_id, id=notice_id).update(
                review_status="待审核" if landing == "pending" else "草稿",
                updated_by=operator_id,
            )
            return await self.get_by_id(tenant_id, notice_id)

        return await UniAuditService.revoke_with_flow_fallback(
            tenant_id=tenant_id,
            entity_type="production_inbound_notice",
            entity_id=notice_id,
            operator_id=operator_id,
            flow_revoke=_do_revoke,
        )

    async def preview_notify_warehouse(self, tenant_id: int, notice_id: int) -> Dict[str, Any]:
        notice = await self._get_notice_or_raise(tenant_id, notice_id)
        items = await ProductionInboundNoticeItem.filter(
            tenant_id=tenant_id, notice_id=notice_id
        ).order_by("line_no", "id").all()
        has_line_wh = any(i.warehouse_id for i in items)
        assert_production_inbound_notice_capability(
            notice,
            "notify",
            has_items=bool(items),
            has_warehouse=bool(notice.warehouse_id) or has_line_wh,
        )
        preview_items = [
            {
                "item_id": int(i.id),
                "line_no": i.line_no,
                "material_code": i.material_code,
                "material_name": i.material_name,
                "notice_quantity": float(i.notice_quantity or 0),
                "receipt_kind": i.receipt_kind,
                "warehouse_id": i.warehouse_id,
                "warehouse_name": i.warehouse_name,
            }
            for i in items
        ]
        return {
            "target_type": "finished_goods_receipt",
            "summary": f"将按明细生成草稿成品/半成品入库单，共 {len(preview_items)} 行",
            "notice_code": notice.notice_code,
            "items": preview_items,
        }

    async def notify_warehouse(
        self, tenant_id: int, notice_id: int, notified_by: int
    ) -> ProductionInboundNoticeResponse:
        from apps.kuaizhizao.schemas.warehouse import (
            FinishedGoodsReceiptCreate,
            FinishedGoodsReceiptItemCreate,
            SemiFinishedGoodsReceiptCreate,
            SemiFinishedGoodsReceiptItemCreate,
        )
        from apps.kuaizhizao.services.warehouse_service import (
            FinishedGoodsReceiptService,
            _resolve_line_location_pair,
            _resolve_warehouse_name_by_id,
        )
        from apps.kuaizhizao.services.semi_finished_goods_receipt_service import (
            SemiFinishedGoodsReceiptService,
        )

        notice = await ProductionInboundNotice.get_or_none(
            tenant_id=tenant_id, id=notice_id, deleted_at__isnull=True
        )
        if not notice:
            raise NotFoundError(f"入库通知单不存在: {notice_id}")
        items = await ProductionInboundNoticeItem.filter(
            tenant_id=tenant_id, notice_id=notice_id
        ).order_by("line_no", "id")
        has_line_wh = any(i.warehouse_id for i in items)
        assert_production_inbound_notice_capability(
            notice,
            "notify",
            has_items=bool(items),
            has_warehouse=bool(notice.warehouse_id) or has_line_wh,
        )
        if not items:
            raise BusinessLogicError("入库通知单无明细，无法通知仓库")

        # 入库单表头仓库 = 通知单表头仓库（单据默认仓）；通知单表头没选时取第一条有仓库的明细行。
        # 每一行的入库仓库以行上的为准（行缺仓库就拦下来补选，不再按 id 取「首个启用仓」顶替）。
        default_wh_id = notice.warehouse_id
        default_wh_name = notice.warehouse_name
        if not default_wh_id:
            first_with_warehouse = next((ni for ni in items if ni.warehouse_id), None)
            if first_with_warehouse is not None:
                default_wh_id = int(first_with_warehouse.warehouse_id)
                default_wh_name = first_with_warehouse.warehouse_name
        if not default_wh_id:
            raise BusinessLogicError("入库通知单未指定入库仓库，请为表头或明细行选择入库仓库后再通知仓库")
        # 仓库 id 与名称成对：名称取仓库主数据（顺带校验仓库仍启用）
        wh_name_cache: Dict[int, str] = {}

        async def _warehouse_name(wh_id: int, preferred: Optional[str]) -> str:
            if wh_id not in wh_name_cache:
                wh_name_cache[wh_id] = await _resolve_warehouse_name_by_id(
                    tenant_id, wh_id, preferred
                )
            return wh_name_cache[wh_id]

        default_wh_name = await _warehouse_name(int(default_wh_id), default_wh_name)
        work_order = (
            await WorkOrder.get_or_none(tenant_id=tenant_id, id=notice.work_order_id)
            if notice.work_order_id
            else None
        )
        # 通知单的经办部门带到入库单；通知单没有部门时不传，由入库单按入库人 / 制单人所在部门落
        department_kwargs: Dict[str, Any] = (
            {"department_id": int(notice.department_id)} if notice.department_id else {}
        )

        fg_lines: List[FinishedGoodsReceiptItemCreate] = []
        sf_lines: List[SemiFinishedGoodsReceiptItemCreate] = []
        loc_cache: Dict[int, Tuple[Optional[int], Optional[str]]] = {}

        for index, ni in enumerate(items, start=1):
            qty = Decimal(str(ni.notice_quantity or 0))
            if qty <= 0:
                continue
            material_label = ni.material_name or ni.material_code or "未知物料"
            if not ni.warehouse_id:
                raise BusinessLogicError(
                    f"入库通知单第 {ni.line_no or index} 行（{material_label}）未指定入库仓库，请补选后再通知仓库"
                )
            line_wh = int(ni.warehouse_id)
            line_wh_name = await _warehouse_name(line_wh, ni.warehouse_name)
            # 行上选了库位：校验归属行仓库、编码取库位主数据；没选：按仓库默认库位（仓下无库位时建「整仓」）
            if ni.location_id:
                _, loc_code = await _resolve_line_location_pair(
                    tenant_id,
                    warehouse_id=line_wh,
                    location_id=ni.location_id,
                    location_code=None,
                    material_label=material_label,
                    direction_label="入库",
                )
                loc_id = int(ni.location_id)
            else:
                if line_wh not in loc_cache:
                    loc_cache[line_wh] = await _first_storage_location_for_warehouse(
                        tenant_id, line_wh
                    )
                loc_id, loc_code = loc_cache[line_wh]
            # 通知行上的信息原样带到入库明细：行号、仓库库位、批号与批次日期、副数量、往来料号 / 型号、行备注、来源行回链
            payload = dict(
                line_no=ni.line_no,
                material_id=int(ni.material_id),
                material_code=str(ni.material_code or ""),
                material_name=str(ni.material_name or ""),
                material_spec=ni.material_spec,
                material_unit=str(ni.material_unit or "件"),
                receipt_quantity=float(qty),
                qualified_quantity=float(qty),
                unqualified_quantity=0.0,
                status="草稿",
                warehouse_id=line_wh,
                warehouse_name=line_wh_name,
                location_id=loc_id,
                location_code=loc_code,
                batch_number=ni.batch_number or None,
                production_date=ni.production_date,
                expiry_date=ni.expiry_date,
                aux_quantity=ni.aux_quantity,
                aux_unit=ni.aux_unit,
                unit_conversion_rate=ni.unit_conversion_rate,
                material_model=ni.material_model,
                partner_material_code=ni.partner_material_code,
                partner_material_name=ni.partner_material_name,
                work_order_id=int(notice.work_order_id),
                work_order_code=str(notice.work_order_code or ""),
                production_inbound_notice_item_id=int(ni.id),
                notes=ni.notes,
            )
            kind = str(ni.receipt_kind or "finished_goods")
            if kind == "semi_finished_goods":
                sf_lines.append(SemiFinishedGoodsReceiptItemCreate(**payload))
            else:
                fg_lines.append(FinishedGoodsReceiptItemCreate(**payload))

        trail = f"由入库通知 {notice.notice_code} 通知仓库生成（草稿）"
        notes = trail if not (notice.notes or "").strip() else f"{notice.notes.strip()}；{trail}"

        fg_receipt_id = notice.finished_goods_receipt_id
        fg_receipt_code = notice.finished_goods_receipt_code
        sf_receipt_id = notice.semi_finished_goods_receipt_id
        sf_receipt_code = notice.semi_finished_goods_receipt_code

        if fg_lines:
            fg = await FinishedGoodsReceiptService().create_finished_goods_receipt(
                tenant_id=tenant_id,
                receipt_data=FinishedGoodsReceiptCreate(
                    work_order_id=int(notice.work_order_id),
                    work_order_code=str(notice.work_order_code or ""),
                    # 来源销售订单随工单带到入库单
                    sales_order_id=(
                        getattr(work_order, "sales_order_id", None) if work_order else None
                    ),
                    sales_order_code=(
                        getattr(work_order, "sales_order_code", None) if work_order else None
                    ),
                    warehouse_id=int(default_wh_id),
                    warehouse_name=str(default_wh_name or ""),
                    **department_kwargs,
                    status="待入库",
                    review_status="草稿",
                    notes=notes,
                    items=fg_lines,
                ),
                created_by=notified_by,
                items=fg_lines,
            )
            fg_receipt_id = fg.id
            fg_receipt_code = fg.receipt_code
        if sf_lines:
            sf = await SemiFinishedGoodsReceiptService().create_semi_finished_goods_receipt(
                tenant_id=tenant_id,
                receipt_data=SemiFinishedGoodsReceiptCreate(
                    work_order_id=int(notice.work_order_id),
                    work_order_code=str(notice.work_order_code or ""),
                    sales_order_id=(
                        getattr(work_order, "sales_order_id", None) if work_order else None
                    ),
                    sales_order_code=(
                        getattr(work_order, "sales_order_code", None) if work_order else None
                    ),
                    warehouse_id=int(default_wh_id),
                    warehouse_name=str(default_wh_name or ""),
                    **department_kwargs,
                    status="待入库",
                    review_status="草稿",
                    notes=notes,
                    items=sf_lines,
                ),
                created_by=notified_by,
            )
            sf_receipt_id = sf.id
            sf_receipt_code = sf.receipt_code

        if not fg_lines and not sf_lines:
            raise BusinessLogicError("没有有效的通知数量")

        await ProductionInboundNotice.filter(tenant_id=tenant_id, id=notice_id).update(
            status="已通知",
            notified_at=resolve_business_datetime(),
            finished_goods_receipt_id=fg_receipt_id,
            finished_goods_receipt_code=fg_receipt_code,
            semi_finished_goods_receipt_id=sf_receipt_id,
            semi_finished_goods_receipt_code=sf_receipt_code,
            updated_by=notified_by,
        )
        refreshed = await ProductionInboundNotice.get(tenant_id=tenant_id, id=notice_id)
        resp = ProductionInboundNoticeResponse.model_validate(refreshed)
        return await self._enrich_response(tenant_id, refreshed, resp)

    async def list_pull_lines(
        self,
        tenant_id: int,
        *,
        skip: int = 0,
        limit: int = 20,
        keyword: Optional[str] = None,
        notice_id: Optional[int] = None,
        pullable_only: bool = True,
        receipt_kind: Optional[str] = None,
    ) -> Dict[str, Any]:
        """开口入库通知行（已审核、待通知仓库）。"""
        from apps.kuaizhizao.services.document_action_policy.production_inbound_notice import (
            derive_production_inbound_notice_capabilities,
        )

        q = ProductionInboundNotice.filter(
            tenant_id=tenant_id,
            deleted_at__isnull=True,
            status="待入库",
            review_status__in=["审核通过", "已通过", "已审核", "approved", "APPROVED"],
        )
        if notice_id is not None:
            q = q.filter(id=int(notice_id))
        notices = await q.all()
        notice_by_id = {int(n.id): n for n in notices}
        if not notice_by_id:
            return {"data": [], "total": 0}
        items = await ProductionInboundNoticeItem.filter(
            tenant_id=tenant_id, notice_id__in=list(notice_by_id.keys())
        ).order_by("notice_id", "line_no", "id")
        occupied_by_line, occupied_aux_by_line = await production_inbound_notice_item_occupancy(
            tenant_id,
            [int(item.id) for item in items],
        )
        kw = (keyword or "").strip().lower()
        lines: List[Dict[str, Any]] = []
        for item in items:
            if receipt_kind and str(item.receipt_kind or "") != receipt_kind:
                continue
            notice = notice_by_id.get(int(item.notice_id))
            if not notice:
                continue
            remaining_decimal = Decimal(str(item.notice_quantity or 0)) - occupied_by_line.get(
                int(item.id), Decimal("0")
            )
            qty = float(max(remaining_decimal, Decimal("0")))
            if qty <= 0:
                continue
            remaining_aux = None
            if item.aux_quantity is not None:
                remaining_aux_decimal = Decimal(str(item.aux_quantity or 0)) - occupied_aux_by_line.get(
                    int(item.id), Decimal("0")
                )
                remaining_aux = float(max(remaining_aux_decimal, Decimal("0")))
            caps = derive_production_inbound_notice_capabilities(
                notice, has_items=True, has_warehouse=True
            )
            if pullable_only and not caps.notify.allowed:
                continue
            if kw:
                hay = " ".join(
                    [
                        str(notice.notice_code or ""),
                        str(notice.work_order_code or ""),
                        str(item.material_code or ""),
                        str(item.material_name or ""),
                    ]
                ).lower()
                if kw not in hay:
                    continue
            lines.append(
                {
                    "id": int(item.id),
                    "notice_id": int(notice.id),
                    "notice_code": notice.notice_code,
                    "work_order_id": notice.work_order_id,
                    "work_order_code": notice.work_order_code,
                    "department_id": notice.department_id,
                    "department_name": notice.department_name,
                    "planned_inbound_date": notice.planned_inbound_date,
                    "line_no": item.line_no,
                    "material_id": item.material_id,
                    "material_code": item.material_code,
                    "material_name": item.material_name,
                    "material_spec": item.material_spec,
                    "unit": item.material_unit or "件",
                    "notice_quantity": float(item.notice_quantity or 0),
                    "pushed_quantity": float(occupied_by_line.get(int(item.id), Decimal("0"))),
                    "remaining_quantity": qty,
                    "max_push_quantity": qty,
                    "receipt_kind": item.receipt_kind,
                    "warehouse_id": item.warehouse_id,
                    "warehouse_name": item.warehouse_name,
                    "location_id": item.location_id,
                    "location_code": item.location_code,
                    "batch_number": item.batch_number,
                    "production_date": item.production_date,
                    "expiry_date": item.expiry_date,
                    "aux_quantity": item.aux_quantity,
                    "remaining_aux_quantity": remaining_aux,
                    "aux_unit": item.aux_unit,
                    "unit_conversion_rate": item.unit_conversion_rate,
                    "notes": item.notes,
                    # 来源行回链：入库明细的 production_inbound_notice_item_id
                    "production_inbound_notice_item_id": int(item.id),
                }
            )
        total = len(lines)
        page = lines[skip : skip + limit]
        return {"data": page, "total": total}

    async def notify_warehouse_for_notice_items(
        self,
        tenant_id: int,
        item_ids: List[int],
        notified_by: int,
    ) -> Dict[str, Any]:
        if not item_ids:
            raise ValidationError("请至少选择一条入库通知明细")
        notice_ids = await ProductionInboundNoticeItem.filter(
            tenant_id=tenant_id,
            id__in=[int(i) for i in item_ids],
        ).values_list("notice_id", flat=True)
        unique = sorted({int(n) for n in notice_ids})
        receipts: List[Dict[str, Any]] = []
        for nid in unique:
            resp = await self.notify_warehouse(tenant_id, nid, notified_by)
            receipts.append(
                {
                    "notice_id": resp.id,
                    "notice_code": resp.notice_code,
                    "finished_goods_receipt_code": resp.finished_goods_receipt_code,
                    "semi_finished_goods_receipt_code": resp.semi_finished_goods_receipt_code,
                }
            )
        return {"success": True, "notices": receipts}
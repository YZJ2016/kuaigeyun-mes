"""
半成品入库单服务（与成品入库单流程一致，库存来源类型与单据追溯类型独立）。
"""

from __future__ import annotations

from apps.kuaizhizao.utils.stock_posting import (
    reuse_or_begin_transaction,
    serialize_stock_document,
)
import json
import uuid
from datetime import datetime
from decimal import Decimal
from typing import List, Optional, Tuple

from loguru import logger
from tortoise.transactions import in_transaction

from core.utils.timezone_utils import resolve_business_datetime, to_site_date, today_site_str

from apps.common.base_service import AppBaseService
from apps.kuaizhizao.models.semi_finished_goods_receipt import SemiFinishedGoodsReceipt
from apps.kuaizhizao.models.semi_finished_goods_receipt_item import SemiFinishedGoodsReceiptItem
from apps.kuaizhizao.constants.work_order_inbound_status import (
    WORK_ORDER_INBOUND_ALLOWED_STATUSES,
)
from apps.kuaizhizao.models.work_order import WorkOrder
from apps.kuaizhizao.schemas.warehouse import (
    SemiFinishedGoodsReceiptCreate,
    SemiFinishedGoodsReceiptUpdate,
    SemiFinishedGoodsReceiptItemCreate,
    SemiFinishedGoodsReceiptResponse,
    SemiFinishedGoodsReceiptWithItemsResponse,
    SemiFinishedGoodsReceiptItemResponse,
    InboundConfirmationRequest,
)
from apps.kuaizhizao.services.warehouse_service import (
    _convert_line_to_posting_quantities,
    _document_line_dual_quantity_write_kwargs,
    _get_warehouse_policy_flags,
    _inventory_posting_call_kwargs,
    _parse_serial_numbers,
    _resolve_line_location_pair,
    _resolve_warehouse_name_by_id,
    _validate_location_if_required,
)
from apps.kuaizhizao.utils.document_staff_snapshot import snapshot_department_field
from apps.kuaizhizao.utils.production_line_fields import snapshot_batch_dates_for_rows
from apps.kuaizhizao.utils.production_receipt_line_fields import (
    apply_receipt_line_expiry,
    finalize_production_receipt_lines,
    resolve_document_site_date,
    resolve_production_receipt_department,
    resolve_receipt_confirm_item_update,
    resolve_receipt_posting_warehouse,
)
from infra.exceptions.exceptions import NotFoundError, ValidationError, BusinessLogicError


class SemiFinishedGoodsReceiptService(AppBaseService[SemiFinishedGoodsReceipt]):
    """半成品入库单服务"""

    def __init__(self):
        super().__init__(SemiFinishedGoodsReceipt)

    async def resolve_default_inbound_warehouse_for_work_order(
        self,
        tenant_id: int,
        work_order: WorkOrder,
    ) -> Optional[Tuple[int, str]]:
        from apps.kuaizhizao.services.warehouse_service import FinishedGoodsReceiptService

        return await FinishedGoodsReceiptService().resolve_default_inbound_warehouse_for_work_order(
            tenant_id,
            work_order,
        )

    async def create_semi_finished_goods_receipt(
        self,
        tenant_id: int,
        receipt_data: SemiFinishedGoodsReceiptCreate,
        created_by: int,
        items: Optional[List[SemiFinishedGoodsReceiptItemCreate]] = None,
    ) -> SemiFinishedGoodsReceiptResponse:
        user_info = await self.get_user_info(created_by)
        # 发号须在业务事务外：generate_code 自带 FOR UPDATE；嵌套外层事务易致 PostgreSQL 挂起（504）。
        if receipt_data.receipt_code:
            code = receipt_data.receipt_code
        else:
            today = today_site_str()
            code = await self.generate_code(
                tenant_id, "SEMI_FINISHED_GOODS_RECEIPT_CODE", prefix=f"SFR{today}"
            )
        if items is None:
            items = getattr(receipt_data, "items", None) or []
        if any(int(getattr(item, "production_inbound_notice_item_id", 0) or 0) > 0 for item in items):
            from apps.kuaizhizao.services.production_inbound_notice_service import (
                validate_production_inbound_notice_receipt_items,
            )

            await validate_production_inbound_notice_receipt_items(
                tenant_id,
                items,
                receipt_kind="semi_finished_goods",
            )
        if any(int(getattr(item, "quality_inspection_id", 0) or 0) > 0 for item in items):
            from apps.kuaizhizao.services.quality_service import FinishedGoodsInspectionService

            await FinishedGoodsInspectionService().validate_receipt_items_for_push_inbound(
                tenant_id,
                items,
            )
        total_quantity = sum(item.receipt_quantity for item in items) if items else 0

        raw_wo_id = getattr(receipt_data, "work_order_id", None)
        work_order_id = int(raw_wo_id) if raw_wo_id not in (None, 0, "0") else None

        if work_order_id:
            from apps.kuaizhizao.services.warehouse_service import FinishedGoodsReceiptService

            await FinishedGoodsReceiptService()._assert_work_order_inbound_quantity(
                tenant_id,
                int(work_order_id),
                float(total_quantity or 0),
            )

        # 让步接收等外层事务内创建：复用外层，避免 NestedTransaction 提前独立提交
        async with reuse_or_begin_transaction():
            receipt = await SemiFinishedGoodsReceipt.create(
                tenant_id=tenant_id,
                uuid=str(uuid.uuid4()),
                receipt_code=code,
                work_order_id=work_order_id,
                work_order_code=str(receipt_data.work_order_code or "").strip(),
                sales_order_id=receipt_data.sales_order_id,
                sales_order_code=receipt_data.sales_order_code,
                warehouse_id=receipt_data.warehouse_id,
                warehouse_name=receipt_data.warehouse_name,
                receipt_time=(
                    resolve_business_datetime(receipt_data.receipt_time)
                    if receipt_data.receipt_time
                    else None
                ),
                receiver_id=receipt_data.receiver_id,
                receiver_name=receipt_data.receiver_name,
                **await resolve_production_receipt_department(
                    receipt_data, created_by=user_info.get("id")
                ),
                attachments=receipt_data.attachments,
                reviewer_id=receipt_data.reviewer_id,
                reviewer_name=receipt_data.reviewer_name,
                review_time=receipt_data.review_time,
                review_status=receipt_data.review_status,
                review_remarks=receipt_data.review_remarks,
                status=receipt_data.status,
                total_quantity=total_quantity,
                notes=receipt_data.notes,
                created_by=user_info.get("id"),
            )

            if items:
                from apps.master_data.models.material import Material
                from apps.kuaizhizao.services.batch_serial_helper import ensure_batch_no_for_item

                location_required, _ = await _get_warehouse_policy_flags(tenant_id)
                from apps.kuaizhizao.services.warehouse_service import (
                    _canonical_material_unit,
                    _load_document_line_materials,
                    _load_unit_name_lookup,
                )

                material_by_id = await _load_document_line_materials(
                    tenant_id,
                    [int(getattr(it, "material_id", 0) or 0) for it in items],
                    alive_only=True,
                )
                unit_lookup = await _load_unit_name_lookup(tenant_id)
                from apps.kuaizhizao.utils.document_line_material_snapshot import (
                    enrich_line_dicts_with_partner_snapshots,
                    resolve_customer_id_for_finished_goods_receipt,
                    snapshot_kwargs_for_orm,
                )

                # 往来料号 / 品名 / 型号快照与成品入库同一口径（按关联销售订单的客户映射）
                customer_id = await resolve_customer_id_for_finished_goods_receipt(
                    tenant_id, sales_order_id=receipt_data.sales_order_id
                )
                enriched_lines = await enrich_line_dicts_with_partner_snapshots(
                    tenant_id,
                    partner_type="customer" if customer_id else None,
                    partner_id=customer_id,
                    lines=[
                        {
                            "material_id": item_data.material_id,
                            "material_spec": getattr(item_data, "material_spec", None),
                        }
                        for item_data in items
                    ],
                )
                # 自制品入库：行上没记生产日期时取单据日期（入库日期），没填单据日期取今天
                document_date = resolve_document_site_date(receipt_data.receipt_time) or to_site_date(
                    resolve_business_datetime()
                )
                sfg_line_rows = []
                sfg_row_materials = []
                for item_data, enriched_line in zip(items, enriched_lines):
                    material = material_by_id.get(int(item_data.material_id))
                    batch_number = getattr(item_data, "batch_number", None)
                    if material:
                        batch_number = await ensure_batch_no_for_item(
                            tenant_id=tenant_id,
                            material=material,
                            item_data=item_data,
                            supplier_code=None,
                        ) or batch_number
                    material_label = (
                        getattr(item_data, "material_name", None)
                        or getattr(item_data, "material_code", "未知物料")
                    )
                    loc_id, loc_code = await _resolve_line_location_pair(
                        tenant_id,
                        warehouse_id=getattr(item_data, "warehouse_id", None)
                        or getattr(receipt_data, "warehouse_id", None),
                        location_id=getattr(item_data, "location_id", None),
                        location_code=getattr(item_data, "location_code", None),
                        material_label=material_label,
                        direction_label="入库",
                    )
                    _validate_location_if_required(
                        location_required=location_required,
                        location_id=loc_id,
                        location_code=loc_code,
                        scene="半成品入库",
                        material_label=material_label,
                    )
                    sfg_line_rows.append(
                        SemiFinishedGoodsReceiptItem(
                            tenant_id=tenant_id,
                            receipt_id=receipt.id,
                            line_no=getattr(item_data, "line_no", None),
                            work_order_id=getattr(item_data, "work_order_id", None) or None,
                            work_order_code=str(
                                getattr(item_data, "work_order_code", None) or ""
                            ).strip()
                            or None,
                            material_id=item_data.material_id,
                            material_code=item_data.material_code,
                            material_name=item_data.material_name,
                            material_spec=getattr(item_data, "material_spec", None)
                            or enriched_line.get("material_spec"),
                            material_unit=await _canonical_material_unit(
                                tenant_id,
                                unit=item_data.material_unit,
                                unit_lookup=unit_lookup,
                            ),
                            **snapshot_kwargs_for_orm(enriched_line),
                            **_document_line_dual_quantity_write_kwargs(item_data),
                            receipt_quantity=item_data.receipt_quantity,
                            qualified_quantity=item_data.qualified_quantity,
                            unqualified_quantity=item_data.unqualified_quantity,
                            warehouse_id=getattr(item_data, "warehouse_id", None),
                            warehouse_name=getattr(item_data, "warehouse_name", None),
                            location_id=loc_id,
                            location_code=loc_code,
                            batch_number=batch_number,
                            serial_numbers=_parse_serial_numbers(
                                getattr(item_data, "serial_numbers", None)
                            )
                            or None,
                            production_date=getattr(item_data, "production_date", None),
                            expiry_date=resolve_document_site_date(getattr(item_data, "expiry_date", None)),
                            production_inbound_notice_item_id=getattr(
                                item_data, "production_inbound_notice_item_id", None
                            ),
                            quality_status=getattr(item_data, "quality_status", "合格"),
                            quality_inspection_id=getattr(item_data, "quality_inspection_id", None),
                            status=getattr(item_data, "status", "待入库"),
                            receipt_time=getattr(item_data, "receipt_time", None),
                            notes=getattr(item_data, "notes", None),
                        )
                    )
                    sfg_row_materials.append(material)
                # 行仓库 → 行工单 → 生产日期 → 行号 / 规格 / 批次日期快照（表头仓库、表头工单是行上没给时的默认值）
                await finalize_production_receipt_lines(
                    tenant_id,
                    sfg_line_rows,
                    requested_line_nos=[getattr(it, "line_no", None) for it in items],
                    header_warehouse=(receipt_data.warehouse_id, receipt_data.warehouse_name),
                    header_work_order=(
                        work_order_id,
                        str(receipt_data.work_order_code or "").strip(),
                    ),
                    document_date=document_date,
                )
                for row, material in zip(sfg_line_rows, sfg_row_materials):
                    apply_receipt_line_expiry(row, material, document_date=document_date)
                if sfg_line_rows:
                    await SemiFinishedGoodsReceiptItem.bulk_create(sfg_line_rows)

        work_order_id = getattr(receipt, "work_order_id", None) or getattr(
            receipt_data, "work_order_id", None
        )
        if work_order_id:
            try:
                from apps.kuaizhizao.services.document_relation_new_service import (
                    DocumentRelationNewService,
                )
                from apps.kuaizhizao.schemas.document_relation import DocumentRelationCreate

                wo = await WorkOrder.get_or_none(
                    tenant_id=tenant_id, id=work_order_id, deleted_at__isnull=True
                )
                if wo:
                    rel_svc = DocumentRelationNewService()
                    await rel_svc.create_relation(
                        tenant_id=tenant_id,
                        relation_data=DocumentRelationCreate(
                            source_type="work_order",
                            source_id=work_order_id,
                            source_code=wo.code,
                            source_name=wo.name,
                            target_type="semi_finished_goods_receipt",
                            target_id=receipt.id,
                            target_code=receipt.receipt_code,
                            target_name=None,
                            relation_type="source",
                            relation_mode="push",
                            relation_desc="工单创建半成品入库单",
                        ),
                        created_by=created_by,
                    )
            except Exception as e:
                logger.warning("建立工单→半成品入库 单据关联失败: %s", e)

        return SemiFinishedGoodsReceiptResponse.model_validate(receipt)
    async def update_semi_finished_goods_receipt(
        self,
        tenant_id: int,
        receipt_id: int,
        receipt_data: SemiFinishedGoodsReceiptUpdate,
        updated_by: int,
    ) -> SemiFinishedGoodsReceiptResponse:
        """更新半成品入库单（待入库/草稿可改表头与明细）。"""
        from apps.kuaizhizao.services.document_action_policy.warehouse_inbound_hub import (
            assert_inbound_hub_capability,
        )

        async with in_transaction():
            receipt = await SemiFinishedGoodsReceipt.get_or_none(
                tenant_id=tenant_id, id=receipt_id, deleted_at__isnull=True
            )
            if not receipt:
                raise NotFoundError(f"半成品入库单不存在: {receipt_id}")
            assert_inbound_hub_capability(receipt, "update", receipt_type="semi_finished_goods")

            items = getattr(receipt_data, "items", None)
            if items is not None and len(items) == 0:
                raise ValidationError("入库明细不能为空")

            total_quantity = (
                sum(float(item.receipt_quantity or 0) for item in items)
                if items is not None
                else float(receipt.total_quantity or 0)
            )
            work_order_id = receipt.work_order_id
            raw_wo = getattr(receipt_data, "work_order_id", None)
            if "work_order_id" in receipt_data.model_fields_set:
                work_order_id = int(raw_wo) if raw_wo not in (None, 0, "0") else None
            if work_order_id and items is not None:
                from apps.kuaizhizao.services.warehouse_service import FinishedGoodsReceiptService

                await FinishedGoodsReceiptService()._assert_work_order_inbound_quantity(
                    tenant_id,
                    int(work_order_id),
                    float(total_quantity or 0),
                    exclude_semi_receipt_id=receipt_id,
                )

            dump = receipt_data.model_dump(
                exclude_unset=True,
                exclude={"receipt_code", "items", "status", "review_status", "total_quantity"},
            )
            if "work_order_id" in dump:
                dump["work_order_id"] = work_order_id
                dump["work_order_code"] = (
                    str(getattr(receipt_data, "work_order_code", None) or "").strip()
                    if work_order_id
                    else ""
                )
            if dump.get("receipt_time") is not None:
                dump["receipt_time"] = resolve_business_datetime(dump["receipt_time"])
            if "department_id" in dump:
                # 经办部门：名称以部门主数据为准（传空即清空）
                dump.update(await snapshot_department_field(dump["department_id"]))
            user_info = await self.get_user_info(updated_by)
            dump["updated_by"] = updated_by
            dump["updated_by_name"] = user_info.get("name", "")
            if items is not None:
                dump["total_quantity"] = total_quantity
            if dump:
                await SemiFinishedGoodsReceipt.filter(
                    tenant_id=tenant_id, id=receipt_id
                ).update(**dump)

            if items is not None:
                from apps.master_data.models.material import Material
                from apps.kuaizhizao.services.batch_serial_helper import ensure_batch_no_for_item

                await SemiFinishedGoodsReceiptItem.filter(
                    tenant_id=tenant_id, receipt_id=receipt_id
                ).delete()
                if any(
                    int(getattr(item, "production_inbound_notice_item_id", 0) or 0) > 0
                    for item in items
                ):
                    from apps.kuaizhizao.services.production_inbound_notice_service import (
                        validate_production_inbound_notice_receipt_items,
                    )

                    # 同一事务内先移除本单旧明细再复校，避免本单既有占用误算；
                    # 校验失败随事务回滚，不会留下空明细单。
                    await validate_production_inbound_notice_receipt_items(
                        tenant_id,
                        items,
                        receipt_kind="semi_finished_goods",
                        require_pullable_source=False,
                    )
                location_required, _ = await _get_warehouse_policy_flags(tenant_id)
                from apps.kuaizhizao.services.warehouse_service import (
                    _canonical_material_unit,
                    _load_document_line_materials,
                    _load_unit_name_lookup,
                )
                header_wh_id = (
                    dump.get("warehouse_id")
                    if "warehouse_id" in dump
                    else receipt.warehouse_id
                )
                material_by_id = await _load_document_line_materials(
                    tenant_id,
                    [int(getattr(it, "material_id", 0) or 0) for it in items],
                    alive_only=True,
                )
                sfg_line_rows = []
                sfg_row_materials = []
                from apps.kuaizhizao.services.warehouse_service import _load_unit_name_lookup
                from apps.kuaizhizao.utils.document_line_material_snapshot import (
                    enrich_line_dicts_with_partner_snapshots,
                    resolve_customer_id_for_finished_goods_receipt,
                    snapshot_kwargs_for_orm,
                )

                sales_order_id = (
                    dump.get("sales_order_id") if "sales_order_id" in dump else receipt.sales_order_id
                )
                customer_id = await resolve_customer_id_for_finished_goods_receipt(
                    tenant_id, sales_order_id=sales_order_id
                )
                enriched_lines = await enrich_line_dicts_with_partner_snapshots(
                    tenant_id,
                    partner_type="customer" if customer_id else None,
                    partner_id=customer_id,
                    lines=[
                        {
                            "material_id": item_data.material_id,
                            "material_spec": getattr(item_data, "material_spec", None),
                        }
                        for item_data in items
                    ],
                )
                unit_lookup = await _load_unit_name_lookup(tenant_id)
                document_date = resolve_document_site_date(
                    dump.get("receipt_time") if "receipt_time" in dump else receipt.receipt_time
                ) or to_site_date(resolve_business_datetime())
                for item_data, enriched_line in zip(items, enriched_lines):
                    material = material_by_id.get(int(item_data.material_id))
                    batch_number = getattr(item_data, "batch_number", None)
                    if material:
                        batch_number = await ensure_batch_no_for_item(
                            tenant_id=tenant_id,
                            material=material,
                            item_data=item_data,
                            supplier_code=None,
                        ) or batch_number
                    material_label = (
                        getattr(item_data, "material_name", None)
                        or getattr(item_data, "material_code", "未知物料")
                    )
                    loc_id, loc_code = await _resolve_line_location_pair(
                        tenant_id,
                        warehouse_id=getattr(item_data, "warehouse_id", None) or header_wh_id,
                        location_id=getattr(item_data, "location_id", None),
                        location_code=getattr(item_data, "location_code", None),
                        material_label=material_label,
                        direction_label="入库",
                    )
                    _validate_location_if_required(
                        location_required=location_required,
                        location_id=loc_id,
                        location_code=loc_code,
                        scene="半成品入库",
                        material_label=material_label,
                    )
                    sfg_line_rows.append(
                        SemiFinishedGoodsReceiptItem(
                            tenant_id=tenant_id,
                            receipt_id=receipt_id,
                            line_no=getattr(item_data, "line_no", None),
                            work_order_id=getattr(item_data, "work_order_id", None) or None,
                            work_order_code=str(
                                getattr(item_data, "work_order_code", None) or ""
                            ).strip()
                            or None,
                            material_id=item_data.material_id,
                            material_code=item_data.material_code,
                            material_name=item_data.material_name,
                            material_spec=getattr(item_data, "material_spec", None)
                            or enriched_line.get("material_spec"),
                            material_unit=await _canonical_material_unit(
                                tenant_id,
                                unit=item_data.material_unit,
                                unit_lookup=unit_lookup,
                            ),
                            **snapshot_kwargs_for_orm(enriched_line),
                            **_document_line_dual_quantity_write_kwargs(item_data),
                            receipt_quantity=item_data.receipt_quantity,
                            qualified_quantity=item_data.qualified_quantity,
                            unqualified_quantity=item_data.unqualified_quantity,
                            warehouse_id=getattr(item_data, "warehouse_id", None),
                            warehouse_name=getattr(item_data, "warehouse_name", None),
                            location_id=loc_id,
                            location_code=loc_code,
                            batch_number=batch_number,
                            serial_numbers=_parse_serial_numbers(
                                getattr(item_data, "serial_numbers", None)
                            )
                            or None,
                            production_date=getattr(item_data, "production_date", None),
                            expiry_date=resolve_document_site_date(getattr(item_data, "expiry_date", None)),
                            production_inbound_notice_item_id=getattr(
                                item_data, "production_inbound_notice_item_id", None
                            ),
                            quality_status=getattr(item_data, "quality_status", "合格"),
                            quality_inspection_id=getattr(item_data, "quality_inspection_id", None),
                            status=getattr(item_data, "status", "待入库"),
                            receipt_time=getattr(item_data, "receipt_time", None),
                            notes=getattr(item_data, "notes", None),
                        )
                    )
                    sfg_row_materials.append(material)
                # 行仓库 → 行工单 → 生产日期 → 行号 / 规格 / 批次日期快照（表头是行上没给时的默认值）
                await finalize_production_receipt_lines(
                    tenant_id,
                    sfg_line_rows,
                    requested_line_nos=[getattr(it, "line_no", None) for it in items],
                    header_warehouse=(header_wh_id, getattr(receipt, "warehouse_name", None)),
                    header_work_order=(
                        dump.get("work_order_id") if "work_order_id" in dump else receipt.work_order_id,
                        dump.get("work_order_code") if "work_order_code" in dump else receipt.work_order_code,
                    ),
                    document_date=document_date,
                )
                for row, material in zip(sfg_line_rows, sfg_row_materials):
                    apply_receipt_line_expiry(row, material, document_date=document_date)
                if sfg_line_rows:
                    await SemiFinishedGoodsReceiptItem.bulk_create(sfg_line_rows)

            updated = await SemiFinishedGoodsReceipt.get(tenant_id=tenant_id, id=receipt_id)
            return SemiFinishedGoodsReceiptResponse.model_validate(updated)
    async def get_semi_finished_goods_receipt_by_id(
        self, tenant_id: int, receipt_id: int
    ) -> SemiFinishedGoodsReceiptWithItemsResponse:
        receipt = await SemiFinishedGoodsReceipt.get_or_none(tenant_id=tenant_id, id=receipt_id)
        if not receipt:
            raise NotFoundError(f"半成品入库单不存在: {receipt_id}")
        items = await SemiFinishedGoodsReceiptItem.filter(
            tenant_id=tenant_id, receipt_id=receipt_id
        ).order_by("line_no", "id")
        resp = SemiFinishedGoodsReceiptWithItemsResponse.model_validate(receipt)
        resp.items = [SemiFinishedGoodsReceiptItemResponse.model_validate(i) for i in items]
        from apps.kuaizhizao.services.document_lifecycle_service import get_other_inbound_lifecycle

        resp.lifecycle = get_other_inbound_lifecycle(receipt)
        return resp

    async def list_semi_finished_goods_receipts(
        self, tenant_id: int, skip: int = 0, limit: int = 20, **filters
    ) -> tuple[List[SemiFinishedGoodsReceiptResponse], int]:
        from apps.kuaizhizao.services.warehouse_list_core import (
            SEMI_FINISHED_GOODS_RECEIPT_KEYWORD_FIELDS,
            SEMI_FINISHED_GOODS_RECEIPT_SORTABLE_FIELDS,
            apply_warehouse_doc_list_filters,
        )

        query = SemiFinishedGoodsReceipt.filter(tenant_id=tenant_id, deleted_at__isnull=True)
        current_user = filters.get("current_user")
        if current_user is not None:
            from apps.kuaizhizao.services.kuaizhizao_data_scope import (
                INBOUND_SCOPE_RESOURCE,
                apply_kuaizhizao_list_scope,
            )

            query = await apply_kuaizhizao_list_scope(
                query,
                tenant_id=tenant_id,
                current_user=current_user,
                resource=INBOUND_SCOPE_RESOURCE,
            )
        from core.utils.list_query_csv import resolve_single_or_in

        status_values = resolve_single_or_in(filters.get("status"), filters.get("status_in"))
        if len(status_values) == 1:
            query = query.filter(status=status_values[0])
        elif len(status_values) > 1:
            query = query.filter(status__in=status_values)
        if filters.get("work_order_id"):
            query = query.filter(work_order_id=filters["work_order_id"])
        if filters.get("warehouse_id"):
            query = query.filter(warehouse_id=filters["warehouse_id"])

        from apps.kuaizhizao.services.equipment_list_core import pick_search_keyword
        from apps.kuaizhizao.utils.list_item_material_keyword import (
            apply_query_header_or_line_material_keyword,
        )
        from apps.kuaizhizao.models.semi_finished_goods_receipt_item import SemiFinishedGoodsReceiptItem

        kw = pick_search_keyword(filters.get("keyword"), filters.get("search"))
        query, order_clause = apply_warehouse_doc_list_filters(
            query,
            keyword=None,
            search=None,
            order_by=filters.get("order_by"),
            allowed_fields=SEMI_FINISHED_GOODS_RECEIPT_SORTABLE_FIELDS,
            default_order="-created_at",
            keyword_fields=SEMI_FINISHED_GOODS_RECEIPT_KEYWORD_FIELDS,
            doc_date_field="receipt_time",
            doc_start_date=filters.get("receipt_start_date"),
            doc_end_date=filters.get("receipt_end_date"),
            created_start_date=filters.get("created_start_date"),
            created_end_date=filters.get("created_end_date"),
            updated_start_date=filters.get("updated_start_date"),
            updated_end_date=filters.get("updated_end_date"),
        )
        if kw:
            query = await apply_query_header_or_line_material_keyword(
                query,
                tenant_id=tenant_id,
                kw=kw,
                keyword_fields=SEMI_FINISHED_GOODS_RECEIPT_KEYWORD_FIELDS,
                item_model=SemiFinishedGoodsReceiptItem,
                item_header_fk_field="receipt_id",
            )
        total = await query.count()
        receipts = await query.offset(skip).limit(limit).order_by(order_clause)
        from apps.kuaizhizao.services.document_action_policy.enricher import (
            batch_document_item_counts,
            batch_document_item_material_previews,
            batch_document_item_homogeneous_units,
            enrich_inbound_hub_list_capabilities,
        )

        responses = [SemiFinishedGoodsReceiptResponse.model_validate(r) for r in receipts]
        receipt_ids = [r.id for r in receipts]
        item_counts = await batch_document_item_counts(
            tenant_id, SemiFinishedGoodsReceiptItem, "receipt_id", receipt_ids
        )
        item_previews = await batch_document_item_material_previews(
            tenant_id, SemiFinishedGoodsReceiptItem, "receipt_id", receipt_ids
        )
        quantity_units = await batch_document_item_homogeneous_units(
            tenant_id, SemiFinishedGoodsReceiptItem, "receipt_id", receipt_ids
        )
        responses = enrich_inbound_hub_list_capabilities(
            receipts,
            responses,
            "semi_finished_goods",
            item_counts=item_counts,
            item_previews=item_previews,
            quantity_units=quantity_units,
        )
        from apps.kuaizhizao.services.document_lifecycle_service import get_other_inbound_lifecycle

        for receipt, resp in zip(receipts, responses):
            resp.lifecycle = get_other_inbound_lifecycle(receipt, milestones=[])
        from apps.kuaizhizao.services.warehouse_service import enrich_production_receipts_with_customer

        enriched = await enrich_production_receipts_with_customer(tenant_id, receipts, responses)
        return enriched, total

    @serialize_stock_document("semi_finished_goods_receipt", "receipt_id")
    async def confirm_receipt(
        self,
        tenant_id: int,
        receipt_id: int,
        confirmed_by: int,
        confirmation_data: Optional[InboundConfirmationRequest] = None,
    ) -> SemiFinishedGoodsReceiptWithItemsResponse:
        # serialize 已开事务；复用外层，避免 NestedTransaction 抢不可重入锁
        async with reuse_or_begin_transaction():
            receipt = await SemiFinishedGoodsReceipt.get_or_none(tenant_id=tenant_id, id=receipt_id)
            if not receipt:
                raise NotFoundError(f"半成品入库单不存在: {receipt_id}")

            from apps.kuaizhizao.services.document_action_policy.warehouse_inbound_hub import (
                assert_inbound_hub_capability,
            )

            assert_inbound_hub_capability(receipt, "confirm", receipt_type="semi_finished_goods")

            if confirmation_data:
                update_dict = {}
                if confirmation_data.warehouse_id:
                    update_dict["warehouse_id"] = confirmation_data.warehouse_id
                    update_dict["warehouse_name"] = await _resolve_warehouse_name_by_id(
                        tenant_id,
                        confirmation_data.warehouse_id,
                        confirmation_data.warehouse_name,
                    )
                if confirmation_data.notes:
                    update_dict["notes"] = confirmation_data.notes
                if update_dict:
                    await SemiFinishedGoodsReceipt.filter(tenant_id=tenant_id, id=receipt_id).update(
                        **update_dict
                    )
                    receipt = await SemiFinishedGoodsReceipt.get(tenant_id=tenant_id, id=receipt_id)
                if confirmation_data.items:
                    current_items = {
                        int(it.id): it
                        for it in await SemiFinishedGoodsReceiptItem.filter(
                            tenant_id=tenant_id, receipt_id=receipt_id
                        ).all()
                    }
                    for item_data in confirmation_data.items:
                        # 行仓库 / 库位 / 批号 / 生产日期落在行上（行仓库是过账真源，库位编码取主数据）
                        item_update = await resolve_receipt_confirm_item_update(
                            tenant_id,
                            item_data,
                            current_item=current_items.get(int(item_data.item_id)),
                            header_warehouse_id=receipt.warehouse_id,
                        )
                        if item_data.serial_numbers:
                            parsed_serials = _parse_serial_numbers(item_data.serial_numbers)
                            if parsed_serials:
                                item_update["serial_numbers"] = parsed_serials
                        if item_update:
                            await SemiFinishedGoodsReceiptItem.filter(
                                tenant_id=tenant_id, receipt_id=receipt_id, id=item_data.item_id
                            ).update(**item_update)

            from apps.master_data.models.material import Material
            from apps.kuaizhizao.services.batch_serial_helper import (
                ensure_batch_no_for_item,
                ensure_serial_nos_for_item,
            )

            items = await SemiFinishedGoodsReceiptItem.filter(
                tenant_id=tenant_id, receipt_id=receipt_id
            ).all()
            for item in items:
                material = await Material.get_or_none(tenant_id=tenant_id, id=item.material_id)
                if not material:
                    continue
                if material.batch_managed and not item.batch_number:
                    batch_no = await ensure_batch_no_for_item(tenant_id, material, item)
                    if batch_no:
                        item.batch_number = batch_no
                        await item.save()
                if material.serial_managed:
                    count = int(item.receipt_quantity or item.qualified_quantity or 0)
                    existing_serials = _parse_serial_numbers(getattr(item, "serial_numbers", None))
                    if len(existing_serials) < count:
                        serial_nos = await ensure_serial_nos_for_item(tenant_id, material, item, count)
                        if serial_nos:
                            item.serial_numbers = serial_nos
                            await item.save()

            from apps.kuaizhizao.services.inspection_policy_service import assert_fqc_for_finished_goods_receipt

            await assert_fqc_for_finished_goods_receipt(
                tenant_id,
                receipt_id,
                receipt.work_order_id,
                items,
            )

            # 确认未传入库时间时保留建单所选业务时刻，禁止一律写成「此刻」
            from apps.kuaizhizao.utils.inbound_confirm_helper import (
                resolve_inbound_confirm_business_time,
                resolve_inbound_confirm_receiver,
            )

            receiver_id, receiver_name = await resolve_inbound_confirm_receiver(
                confirmed_by=confirmed_by,
                confirmation_data=confirmation_data,
                get_user_name=self.get_user_name,
            )
            receipt_time = resolve_inbound_confirm_business_time(
                confirmation_data,
                existing_time=getattr(receipt, "receipt_time", None),
            )
            await SemiFinishedGoodsReceipt.filter(tenant_id=tenant_id, id=receipt_id).update(
                status="已入库",
                receiver_id=receiver_id,
                receiver_name=receiver_name,
                receipt_time=receipt_time,
                updated_by=confirmed_by,
            )
            await SemiFinishedGoodsReceiptItem.filter(
                tenant_id=tenant_id, receipt_id=receipt_id
            ).update(status="已入库", receipt_time=receipt_time)

            try:
                from apps.kuaizhizao.services.inventory_service import InventoryService

                items = await SemiFinishedGoodsReceiptItem.filter(
                    tenant_id=tenant_id, receipt_id=receipt_id
                ).all()
                from apps.master_data.models.material import Material

                material_ids = list({int(it.material_id) for it in items if getattr(it, "material_id", None)})
                materials = await Material.filter(
                    tenant_id=tenant_id,
                    id__in=material_ids,
                    deleted_at__isnull=True,
                ).all() if material_ids else []
                material_by_id = {int(m.id): m for m in materials}
                from apps.master_data.services.material_batch_service import MaterialBatchService

                # 批次日期：带批号的行按批号档案补生产日期 / 有效期（只补空值，建单时手录的不动）；
                # 有效期仍为空的按物料保质期 + 行生产日期（行没有时取入库日）推算并落库
                posting_date = to_site_date(receipt_time) if receipt_time else None
                await snapshot_batch_dates_for_rows(tenant_id, items)
                for item in items:
                    before_dates = (item.production_date, item.expiry_date)
                    apply_receipt_line_expiry(
                        item,
                        material_by_id.get(int(item.material_id)),
                        document_date=posting_date,
                    )
                    if (item.production_date, item.expiry_date) != before_dates:
                        await item.save()

                from apps.kuaizhizao.utils.document_line_location import (
                    resolve_inbound_posting_location,
                )
                from apps.kuaizhizao.utils.inbound_confirm_helper import (
                    resolve_inbound_ledger_production_date,
                )

                default_location_cache: dict[int, tuple[int, str]] = {}
                for item in items:
                    qty = item.receipt_quantity or item.qualified_quantity or Decimal(0)
                    if qty <= 0:
                        continue
                    posting = _convert_line_to_posting_quantities(
                        quantity=qty,
                        material_unit=getattr(item, "material_unit", None),
                        material=material_by_id.get(item.material_id),
                        item=item,
                    )
                    # 行仓库是唯一真源（表头仓库只是建单时的默认仓）；行上没选库位时按仓库默认库位过账并写回行上
                    wh_id = resolve_receipt_posting_warehouse(item)
                    material_label = (
                        getattr(item, "material_name", None)
                        or getattr(item, "material_code", None)
                        or str(item.material_id)
                    )
                    loc_id, loc_code = await resolve_inbound_posting_location(
                        tenant_id,
                        wh_id,
                        location_id=getattr(item, "location_id", None),
                        location_code=getattr(item, "location_code", None),
                        material_label=material_label,
                        default_cache=default_location_cache,
                    )
                    if (
                        int(getattr(item, "location_id", 0) or 0),
                        str(getattr(item, "location_code", None) or ""),
                    ) != (int(loc_id), str(loc_code or "")):
                        item.location_id, item.location_code = loc_id, loc_code
                        await item.save()
                    await InventoryService._increase_stock_no_atomic(
                        tenant_id=tenant_id,
                        material_id=item.material_id,
                        **_inventory_posting_call_kwargs(posting),
                        warehouse_id=wh_id,
                        batch_no=item.batch_number or None,
                        serial_nos=serial_nos or None,
                        location_id=loc_id,
                        location_code=loc_code,
                        source_type="semi_finished_goods_receipt",
                        source_doc_id=receipt_id,
                        source_doc_code=receipt.receipt_code,
                        work_order_id=receipt.work_order_id,
                        work_order_code=receipt.work_order_code,
                        ledger_production_date=resolve_inbound_ledger_production_date(
                            line_manufacturing_date=item.production_date,
                            receipt_date=posting_date,
                        ),
                        ledger_expiry_date=getattr(item, "expiry_date", None),
                        movement_type="semi_fg_receipt",
                        to_warehouse_id=wh_id,
                        idempotency_key=f"semi_finished_goods_receipt:{receipt_id}:inc:{item.id}",
                        quality_status="qualified",
                    operator_id=receiver_id,
                    operator_name=receiver_name,
                )
            except Exception as inv_e:
                logger.error("半成品入库确认-更新库存失败: %s", inv_e)
                raise

            # 会计事件（spec 142）：生产入库与成品同一事件族；半成品无成本结转，记数量事件。
            # 与过账同事务，失败即整单回滚。
            from apps.kuaicaiwu.services.finance_integration_hooks import (
                record_finance_accounting_event,
            )

            sfg_total_qty = Decimal("0")
            for it in items:
                sfg_total_qty += Decimal(str(it.receipt_quantity or it.qualified_quantity or 0))
            await record_finance_accounting_event(
                tenant_id=tenant_id,
                event_type="FINISHED_GOODS_RECEIPT_TO_INVENTORY",
                business_type="inventory",
                source_doc_type="semi_finished_goods_receipt",
                source_doc_id=receipt_id,
                source_doc_code=receipt.receipt_code,
                target_doc_type="semi_finished_goods_receipt",
                target_doc_id=receipt_id,
                target_doc_code=receipt.receipt_code,
                amount=None,
                operator_id=confirmed_by,
                notes=f"半成品入库确认 {receipt.receipt_code}（生产入库）",
                payload={
                    "work_order_id": getattr(receipt, "work_order_id", None),
                    "work_order_code": getattr(receipt, "work_order_code", None),
                    "quantity": str(sfg_total_qty),
                },
            )

        from apps.kuaizhizao.services.production_inbound_notice_service import (
            sync_production_inbound_notice_status_from_receipt,
        )

        await sync_production_inbound_notice_status_from_receipt(
            tenant_id,
            semi_finished_goods_receipt_id=receipt_id,
            updated_by=confirmed_by,
        )
        return await self.get_semi_finished_goods_receipt_by_id(tenant_id, receipt_id)

    @serialize_stock_document("semi_finished_goods_receipt", "receipt_id")
    async def withdraw_receipt_confirmation(
        self,
        tenant_id: int,
        receipt_id: int,
        updated_by: int,
    ) -> SemiFinishedGoodsReceiptWithItemsResponse:
        async with reuse_or_begin_transaction():
            receipt = await SemiFinishedGoodsReceipt.get_or_none(
                tenant_id=tenant_id, id=receipt_id, deleted_at__isnull=True
            )
            if not receipt:
                raise NotFoundError(f"半成品入库单不存在: {receipt_id}")
            if receipt.status != "已入库":
                raise BusinessLogicError("只有已入库状态的半成品入库单才能撤回入库")
            try:
                from apps.kuaizhizao.services.inventory_service import InventoryService

                items = await SemiFinishedGoodsReceiptItem.filter(
                    tenant_id=tenant_id, receipt_id=receipt_id
                ).all()
                for item in items:
                    if (item.receipt_quantity or item.qualified_quantity or Decimal(0)) <= 0:
                        continue
                    await InventoryService.reverse_production_receipt_posting(
                        tenant_id=tenant_id,
                        material_id=item.material_id,
                        receipt_id=receipt_id,
                        item_id=item.id,
                        receipt_type="semi_finished_goods_receipt",
                        receipt_code=receipt.receipt_code,
                        movement_type="semi_fg_receipt_withdraw",
                        operator_id=updated_by,
                        serial_nos=_parse_serial_numbers(getattr(item, "serial_numbers", None)) or None,
                    )
                await SemiFinishedGoodsReceipt.filter(tenant_id=tenant_id, id=receipt_id).update(
                    status="待入库",
                    receiver_id=None,
                    receiver_name=None,
                    receipt_time=None,
                    updated_by=updated_by,
                )
                await SemiFinishedGoodsReceiptItem.filter(
                    tenant_id=tenant_id, receipt_id=receipt_id
                ).update(status="待入库", receipt_time=None)
            except BusinessLogicError:
                raise
            except Exception as e:
                logger.error("撤回半成品入库-库存冲减失败: %s", e)
                raise BusinessLogicError(f"撤回失败: {str(e)}")

            return await self.get_semi_finished_goods_receipt_by_id(tenant_id, receipt_id)
    async def delete_semi_finished_goods_receipt(self, tenant_id: int, receipt_id: int) -> bool:
        deletable_statuses = ("草稿", "draft", "DRAFT", "待入库")
        async with in_transaction():
            receipt = await SemiFinishedGoodsReceipt.get_or_none(
                tenant_id=tenant_id, id=receipt_id, deleted_at__isnull=True
            )
            if not receipt:
                raise NotFoundError(f"半成品入库单不存在: {receipt_id}")
            if receipt.status not in deletable_statuses:
                raise BusinessLogicError(
                    f"仅草稿或待入库状态的半成品入库单可删除，当前状态：{receipt.status}"
                )
            from apps.kuaizhizao.models.document_relation import DocumentRelation
            from apps.kuaizhizao.services.document_relation_new_service import (
                DocumentRelationNewService,
            )

            rel_svc = DocumentRelationNewService()
            target_rows = await DocumentRelation.filter(
                tenant_id=tenant_id,
                target_type="semi_finished_goods_receipt",
                target_id=receipt_id,
            ).all()
            source_rows = await DocumentRelation.filter(
                tenant_id=tenant_id,
                source_type="semi_finished_goods_receipt",
                source_id=receipt_id,
            ).all()
            for row in (*target_rows, *source_rows):
                try:
                    await rel_svc.delete_relation(tenant_id, relation_id=row.id)
                except NotFoundError:
                    continue
            await SemiFinishedGoodsReceiptItem.filter(tenant_id=tenant_id, receipt_id=receipt_id).delete()
            now = resolve_business_datetime()
            await SemiFinishedGoodsReceipt.filter(tenant_id=tenant_id, id=receipt_id).update(
                deleted_at=now,
                is_active=False,
            )
        return True

    _PENDING_STATUSES = ("待入库", "草稿", "draft", "DRAFT")

    async def sync_pending_semi_finished_goods_receipts_for_work_order(
        self,
        tenant_id: int,
        work_order_id: int,
    ) -> None:
        from apps.kuaizhizao.models.work_order_operation import WorkOrderOperation
        from apps.kuaizhizao.models.reporting_record import ReportingRecord

        work_order = await WorkOrder.get_or_none(
            id=work_order_id, tenant_id=tenant_id, deleted_at__isnull=True
        )
        if not work_order:
            return
        operations = await WorkOrderOperation.filter(
            tenant_id=tenant_id,
            work_order_id=work_order_id,
            deleted_at__isnull=True,
        ).all()
        if not operations:
            return
        last_op = max(operations, key=lambda op: (op.sequence or 0, op.id or 0))
        approved_last = await ReportingRecord.filter(
            tenant_id=tenant_id,
            work_order_id=work_order_id,
            operation_id=last_op.operation_id,
            status="approved",
            deleted_at__isnull=True,
        ).all()
        target_qty = sum(
            (Decimal(str(r.qualified_quantity or 0)) for r in approved_last),
            start=Decimal("0"),
        )
        receipts = await SemiFinishedGoodsReceipt.filter(
            tenant_id=tenant_id,
            work_order_id=work_order_id,
            deleted_at__isnull=True,
            status__in=self._PENDING_STATUSES,
        ).all()
        if not receipts:
            return
        product_id = work_order.product_id
        for receipt in receipts:
            if receipt.status not in self._PENDING_STATUSES:
                continue
            if target_qty <= 0:
                try:
                    await self.delete_semi_finished_goods_receipt(tenant_id, receipt.id)
                    logger.info(
                        "末道报工合格数为 0，已删除待入库半成品入库单 receipt_id=%s work_order_id=%s",
                        receipt.id,
                        work_order_id,
                    )
                except BusinessLogicError as e:
                    logger.warning(
                        "末道报工合格数为 0，但无法删除半成品入库单 receipt_id=%s：%s",
                        receipt.id,
                        e,
                    )
                continue
            items = await SemiFinishedGoodsReceiptItem.filter(
                tenant_id=tenant_id,
                receipt_id=receipt.id,
            ).all()
            if not items:
                continue
            product_lines = [it for it in items if int(it.material_id) == int(product_id)]
            if len(product_lines) == 1:
                primary = product_lines[0]
            elif len(items) == 1:
                primary = items[0]
            else:
                logger.warning(
                    "半成品入库单 receipt_id=%s 明细行数=%s 且无法唯一匹配工单成品，跳过报工联动同步",
                    receipt.id,
                    len(items),
                )
                continue
            others_sum = sum(
                (Decimal(str(it.receipt_quantity or 0)) for it in items if it.id != primary.id),
                start=Decimal("0"),
            )
            new_total = target_qty + others_sum
            await SemiFinishedGoodsReceiptItem.filter(tenant_id=tenant_id, id=primary.id).update(
                receipt_quantity=target_qty,
                qualified_quantity=target_qty,
            )
            await SemiFinishedGoodsReceipt.filter(tenant_id=tenant_id, id=receipt.id).update(
                total_quantity=new_total
            )
            logger.info(
                "已同步待入库半成品入库单 receipt_id=%s work_order_id=%s total=%s 主行合格=%s",
                receipt.id,
                work_order_id,
                new_total,
                target_qty,
            )

    async def get_work_order_inbound_preview(
        self,
        tenant_id: int,
        work_order_id: int,
    ):
        from apps.kuaizhizao.models.work_order import WorkOrder
        from apps.kuaizhizao.schemas.warehouse import InboundCreatePreviewLine, WorkOrderInboundPreviewResponse
        from apps.kuaizhizao.services.warehouse_service import FinishedGoodsReceiptService
        from apps.master_data.models.material import Material

        work_order = await WorkOrder.get_or_none(tenant_id=tenant_id, id=work_order_id)
        if not work_order:
            raise NotFoundError(f"工单不存在: {work_order_id}")
        if work_order.status not in WORK_ORDER_INBOUND_ALLOWED_STATUSES:
            raise BusinessLogicError(f"工单状态为 {work_order.status}，无法预览入库明细")

        fg_svc = FinishedGoodsReceiptService()
        quota = await fg_svc._get_work_order_inbound_quota(tenant_id, work_order_id)
        pending = float(quota["pending"])
        suggested = await fg_svc._resolve_work_order_suggested_receipt_quantity(
            tenant_id, work_order_id, strict=False
        )
        reference_qty, received, effective_pending, receipt_qty = (
            await fg_svc._resolve_work_order_inbound_preview_quantities(
                tenant_id,
                work_order_id,
                work_order,
                quota,
                suggested,
            )
        )
        hint = None
        fqc_rem = quota.get("fqc_qualified_remaining")
        if pending <= 0:
            hint = "工单可入库数量已用尽，无法再取单入库"
        elif effective_pending <= 0 and suggested <= 0:
            hint = "暂无质检合格或末道已审报工数量，请手工填写入库数量"
        elif fqc_rem is not None and float(fqc_rem) <= 0:
            hint = f"可创建待入库单（最多 {effective_pending}）；须先完成成品检验后才能确认入库"
        elif fqc_rem is not None:
            confirmable = min(effective_pending, float(fqc_rem))
            hint = f"可创建待入库单（最多 {effective_pending}）；确认入库须 FQC 合格剩余 {confirmable}"

        material = await Material.get_or_none(
            tenant_id=tenant_id,
            id=work_order.product_id,
            deleted_at__isnull=True,
        )
        from apps.kuaizhizao.services.warehouse_service import _canonical_material_unit

        material_unit = await _canonical_material_unit(tenant_id, material=material)
        line = InboundCreatePreviewLine(
            material_id=int(work_order.product_id),
            material_code=(getattr(material, "main_code", None) or getattr(material, "code", None) or work_order.product_code or ""),
            material_name=(getattr(material, "name", None) or work_order.product_name or ""),
            material_spec=getattr(material, "specification", None) or getattr(work_order, "product_spec", None),
            material_model=getattr(material, "model", None),
            material_unit=material_unit,
            source_doc_quantity=reference_qty,
            source_received_quantity=received,
            source_pending_quantity=effective_pending,
            receipt_quantity=receipt_qty,
        )
        return WorkOrderInboundPreviewResponse(
            work_order_id=work_order_id,
            work_order_code=work_order.code or str(work_order_id),
            inbound_doc_kind="semi_finished_goods",
            lines=[line],
            message=hint,
        )

    async def quick_receipt_from_work_order(
        self,
        tenant_id: int,
        work_order_id: int,
        created_by: int,
        warehouse_id: Optional[int] = None,
        warehouse_name: Optional[str] = None,
        receipt_quantity: Optional[float] = None,
        receipt_code: Optional[str] = None,
    ) -> SemiFinishedGoodsReceiptResponse:
        from apps.kuaizhizao.models.reporting_record import ReportingRecord
        from apps.kuaizhizao.models.finished_goods_inspection import FinishedGoodsInspection
        from apps.kuaizhizao.models.work_order_operation import WorkOrderOperation

        from apps.kuaizhizao.services.document_action_policy.work_order import (
            assert_work_order_capability,
        )

        async with in_transaction():
            work_order = await WorkOrder.get_or_none(tenant_id=tenant_id, id=work_order_id)
            if not work_order:
                raise NotFoundError(f"工单不存在: {work_order_id}")
            assert_work_order_capability(work_order, "push_finished_goods_receipt")
            from apps.kuaizhizao.utils.finished_goods_inbound_pull_eligibility import (
                assert_fg_inbound_pull_readiness,
            )

            await assert_fg_inbound_pull_readiness(tenant_id, work_order)

            if receipt_quantity is None:
                qc_records = await FinishedGoodsInspection.filter(
                    tenant_id=tenant_id,
                    work_order_id=work_order_id,
                    quality_status="合格",
                ).all()
                if qc_records:
                    total_qc_qualified = sum(float(qc.qualified_quantity or 0) for qc in qc_records)
                    if total_qc_qualified > 0:
                        receipt_quantity = total_qc_qualified
                        logger.info(f"工单一键半成品入库：自动从成品检验单获取合格数量 {receipt_quantity}")
                if receipt_quantity is None:
                    operations = await WorkOrderOperation.filter(
                        tenant_id=tenant_id,
                        work_order_id=work_order_id,
                        deleted_at__isnull=True,
                    ).all()
                    if not operations:
                        raise ValidationError("工单无工序记录，无法自动获取入库数量")
                    last_op = max(operations, key=lambda op: (op.sequence or 0, op.id or 0))
                    lo_q = float(last_op.qualified_quantity or 0)
                    if lo_q > 0:
                        receipt_quantity = lo_q
                    else:
                        reporting_records = await ReportingRecord.filter(
                            tenant_id=tenant_id,
                            work_order_id=work_order_id,
                            operation_id=last_op.operation_id,
                            status="approved",
                            deleted_at__isnull=True,
                        ).all()
                        if not reporting_records:
                            raise ValidationError(
                                "工单没有质检合格记录，且末道工序无已审核报工记录，无法自动获取入库数量"
                            )
                        total_qualified = sum(
                            float(record.qualified_quantity or 0) for record in reporting_records
                        )
                        if total_qualified <= 0:
                            raise ValidationError("末道工序报工合格数量为0，无法创建入库单")
                        receipt_quantity = total_qualified
            else:
                receipt_quantity = float(receipt_quantity)

            from apps.kuaizhizao.services.warehouse_service import FinishedGoodsReceiptService

            await FinishedGoodsReceiptService()._assert_work_order_inbound_quantity(
                tenant_id,
                work_order_id,
                receipt_quantity,
            )

            if not warehouse_id:
                resolved = await self.resolve_default_inbound_warehouse_for_work_order(
                    tenant_id=tenant_id,
                    work_order=work_order,
                )
                if not resolved:
                    raise ValidationError(
                        "请指定入库仓库，或在主数据中维护与工单工作中心/车间关联的启用仓库"
                    )
                warehouse_id, warehouse_name = resolved[0], resolved[1]
            # 仓库 id 与名称成对：只传了 id 时名称取仓库主数据
            warehouse_name = (
                await _resolve_warehouse_name_by_id(tenant_id, warehouse_id, warehouse_name)
                or warehouse_name
            )

            if receipt_code:
                code = receipt_code
            else:
                today = today_site_str()
                code = await self.generate_code(
                    tenant_id, "SEMI_FINISHED_GOODS_RECEIPT_CODE", prefix=f"SF{today}"
                )
            receipt = await SemiFinishedGoodsReceipt.create(
                tenant_id=tenant_id,
                receipt_code=code,
                work_order_id=work_order_id,
                work_order_code=work_order.code,
                sales_order_id=work_order.sales_order_id,
                sales_order_code=work_order.sales_order_code,
                warehouse_id=warehouse_id,
                warehouse_name=warehouse_name or "",
                status="待入库",
                total_quantity=Decimal(str(receipt_quantity)),
                # 一键入库没有表单：经办部门取制单人所在部门
                **await resolve_production_receipt_department(None, created_by=created_by),
                created_by=created_by,
                updated_by=created_by,
            )
            from apps.master_data.models.material import Material
            from apps.kuaizhizao.services.batch_serial_helper import ensure_batch_no_for_item

            batch_number = None
            material = await Material.get_or_none(
                tenant_id=tenant_id,
                id=work_order.product_id,
                deleted_at__isnull=True,
            )
            if material:

                class _ItemData:
                    batch_number = None

                batch_number = await ensure_batch_no_for_item(
                    tenant_id=tenant_id,
                    material=material,
                    item_data=_ItemData(),
                    supplier_code=None,
                )
            material_unit = (getattr(material, "base_unit", None) or "个") if material else "个"
            from apps.master_data.services.material_batch_service import MaterialBatchService
            from apps.kuaizhizao.services.warehouse_service import _canonical_material_unit

            material_unit = await _canonical_material_unit(tenant_id, material=material)

            # 一键入库当天即生产日期；行号 1、行仓库 = 指定 / 解析出的入库仓、行工单 = 本工单
            receipt_date = to_site_date(resolve_business_datetime())
            quick_line = SemiFinishedGoodsReceiptItem(
                tenant_id=tenant_id,
                receipt_id=receipt.id,
                material_id=work_order.product_id,
                material_code=work_order.product_code,
                material_name=work_order.product_name,
                material_unit=material_unit,
                receipt_quantity=Decimal(str(receipt_quantity)),
                qualified_quantity=Decimal(str(receipt_quantity)),
                unqualified_quantity=Decimal("0"),
                batch_number=batch_number,
                status="待入库",
            )
            await finalize_production_receipt_lines(
                tenant_id,
                [quick_line],
                header_warehouse=(warehouse_id, warehouse_name),
                header_work_order=(work_order_id, work_order.code),
                document_date=receipt_date,
            )
            apply_receipt_line_expiry(quick_line, material, document_date=receipt_date)
            await quick_line.save()
            try:
                from apps.kuaizhizao.services.document_relation_new_service import (
                    DocumentRelationNewService,
                )
                from apps.kuaizhizao.schemas.document_relation import DocumentRelationCreate

                rel_svc = DocumentRelationNewService()
                await rel_svc.create_relation(
                    tenant_id=tenant_id,
                    relation_data=DocumentRelationCreate(
                        source_type="work_order",
                        source_id=work_order_id,
                        source_code=work_order.code,
                        source_name=work_order.name,
                        target_type="semi_finished_goods_receipt",
                        target_id=receipt.id,
                        target_code=receipt.receipt_code,
                        target_name=None,
                        relation_type="source",
                        relation_mode="push",
                        relation_desc="工单一键入库创建半成品入库单",
                    ),
                    created_by=created_by,
                )
            except Exception as e:
                logger.warning("建立工单→半成品入库 单据关联失败: %s", e)

            return SemiFinishedGoodsReceiptResponse.model_validate(receipt)

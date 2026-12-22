"""
库存调拨业务服务模块

提供库存调拨单相关的业务逻辑处理，包括调拨单创建、执行、库存更新等。

Author: Luigi Lu
Date: 2026-01-15
"""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from decimal import Decimal

from tortoise.queryset import Q
from tortoise.transactions import in_transaction
from tortoise.expressions import F

from apps.kuaizhizao.models.inventory_transfer import InventoryTransfer, InventoryTransferItem
from apps.kuaizhizao.services.warehouse_service import (
    _convert_line_to_posting_quantities,
    _document_line_dual_quantity_update_fields,
    _document_line_dual_quantity_write_kwargs,
    _inventory_posting_call_kwargs,
    _parse_serial_numbers,
)
from apps.kuaizhizao.utils.document_batch_snapshot import (
    apply_batch_date_snapshot,
    load_batch_date_snapshots,
    normalize_batch_date_key,
)
from apps.kuaizhizao.utils.document_staff_snapshot import (
    resolve_department_snapshot,
    snapshot_department_field,
)
from apps.kuaizhizao.utils.stock_posting import (
    reuse_or_begin_transaction,
    serialize_stock_document,
)
from core.utils.decimal_limits import assert_amount, assert_price, assert_quantity
from apps.kuaizhizao.schemas.inventory_transfer import (
    InventoryTransferCreate,
    InventoryTransferCreateWithItems,
    InventoryTransferUpdate,
    InventoryTransferResponse,
    InventoryTransferListResponse,
    InventoryTransferItemCreate,
    InventoryTransferItemInput,
    InventoryTransferItemUpdate,
    InventoryTransferItemResponse,
    InventoryTransferWithItemsResponse,
)

from apps.common.base_service import AppBaseService
from infra.exceptions.exceptions import NotFoundError, ValidationError, BusinessLogicError
from infra.services.business_config_service import BusinessConfigService
from core.utils.timezone_utils import resolve_business_datetime, today_site_str, to_site_date


def _normalize_item_serial_numbers(raw) -> Optional[list[str]]:
    serials = _parse_serial_numbers(raw)
    return serials or None


class InventoryTransferService(AppBaseService[InventoryTransfer]):
    """
    库存调拨服务类

    处理库存调拨单相关的所有业务逻辑。
    """

    def __init__(self):
        super().__init__(InventoryTransfer)
        self.business_config_service = BusinessConfigService()

    @staticmethod
    def _infer_transfer_mode(transfer: InventoryTransfer) -> str:
        return "bin_relocation" if transfer.from_warehouse_id == transfer.to_warehouse_id else "transfer"

    @staticmethod
    async def _resolve_header_warehouse_names(
        tenant_id: int,
        *,
        from_warehouse_id: int,
        from_warehouse_name: Optional[str],
        to_warehouse_id: int,
        to_warehouse_name: Optional[str],
    ) -> tuple[str, str]:
        from apps.kuaizhizao.services.warehouse_service import _resolve_warehouse_name_by_id

        from_name = await _resolve_warehouse_name_by_id(
            tenant_id, from_warehouse_id, from_warehouse_name
        )
        to_name = await _resolve_warehouse_name_by_id(
            tenant_id, to_warehouse_id, to_warehouse_name
        )
        return from_name, to_name

    def _to_transfer_response(self, transfer: InventoryTransfer) -> InventoryTransferResponse:
        from apps.kuaizhizao.services.document_lifecycle_service import get_inventory_transfer_lifecycle

        resp = InventoryTransferResponse.model_validate(transfer)
        resp.transfer_mode = self._infer_transfer_mode(transfer)
        resp.lifecycle = get_inventory_transfer_lifecycle(transfer, milestones=[])
        return resp

    @staticmethod
    def _to_item_response(item: InventoryTransferItem) -> InventoryTransferItemResponse:
        resp = InventoryTransferItemResponse.model_validate(item)
        resp.serial_numbers = _normalize_item_serial_numbers(getattr(item, "serial_numbers", None))
        return resp

    @staticmethod
    def _validate_transfer_item(
        transfer: InventoryTransfer,
        *,
        from_storage_area_id: Optional[int],
        from_location_id: Optional[int],
        to_storage_area_id: Optional[int],
        to_location_id: Optional[int],
    ) -> None:
        mode = InventoryTransferService._infer_transfer_mode(transfer)
        if mode != "bin_relocation":
            return
        if not from_storage_area_id or not from_location_id:
            raise ValidationError("库内移位必须填写调出库区/库位")
        if not to_storage_area_id or not to_location_id:
            raise ValidationError("库内移位必须填写调入库区/库位")
        if from_location_id == to_location_id:
            raise ValidationError("库内移位时调出库位和调入库位不能相同")

    async def _create_transfer_item_record(
        self,
        tenant_id: int,
        transfer: InventoryTransfer,
        item_data: InventoryTransferItemInput | InventoryTransferItemCreate,
        *,
        transfer_id: Optional[int] = None,
        line_no: Optional[int] = None,
        batch_dates: Optional[Dict[Tuple[int, str], Tuple[Any, Any]]] = None,
    ) -> InventoryTransferItem:
        from apps.master_data.models.material import Material
        from apps.kuaizhizao.services.warehouse_service import _resolve_material_snapshot_fields

        from_wh = getattr(item_data, "from_warehouse_id", None) or transfer.from_warehouse_id
        to_wh = getattr(item_data, "to_warehouse_id", None) or transfer.to_warehouse_id

        self._validate_transfer_item(
            transfer,
            from_storage_area_id=getattr(item_data, "from_storage_area_id", None),
            from_location_id=getattr(item_data, "from_location_id", None),
            to_storage_area_id=getattr(item_data, "to_storage_area_id", None),
            to_location_id=getattr(item_data, "to_location_id", None),
        )

        material = await Material.get_or_none(
            tenant_id=tenant_id,
            id=item_data.material_id,
            deleted_at__isnull=True,
        )
        if not material:
            raise ValidationError(f"物料不存在: {item_data.material_id}")

        material_code, material_name, material_unit, _ = _resolve_material_snapshot_fields(
            material, item_data
        )
        if not material_code or not material_name:
            raise ValidationError("物料编码/名称不能为空，请重新选择物料")

        assert_quantity(item_data.quantity, "调拨数量")
        assert_price(item_data.unit_price or Decimal("0"), "调拨单价")
        amount = item_data.quantity * (item_data.unit_price or Decimal("0"))
        assert_amount(amount, "调拨金额")

        # 所调批号的生产日期 / 有效期：行上没给时按批号档案取快照落到行上
        date_snapshot: Dict[str, Any] = {
            "production_date": getattr(item_data, "production_date", None),
            "expiry_date": getattr(item_data, "expiry_date", None),
        }
        batch_key = normalize_batch_date_key(item_data.material_id, getattr(item_data, "batch_no", None))
        if batch_key is not None and batch_dates is None:
            batch_dates = await load_batch_date_snapshots(tenant_id, [batch_key])
        apply_batch_date_snapshot(date_snapshot, batch_key, batch_dates or {})

        return await InventoryTransferItem.create(
            tenant_id=tenant_id,
            uuid=str(uuid.uuid4()),
            transfer_id=transfer_id or transfer.id,
            line_no=line_no or 1,
            material_id=item_data.material_id,
            material_code=material_code,
            material_name=material_name,
            material_unit=material_unit,
            from_warehouse_id=from_wh,
            from_storage_area_id=getattr(item_data, "from_storage_area_id", None),
            from_storage_area_code=getattr(item_data, "from_storage_area_code", None),
            from_location_id=getattr(item_data, "from_location_id", None),
            from_location_code=getattr(item_data, "from_location_code", None),
            to_warehouse_id=to_wh,
            to_storage_area_id=getattr(item_data, "to_storage_area_id", None),
            to_storage_area_code=getattr(item_data, "to_storage_area_code", None),
            to_location_id=getattr(item_data, "to_location_id", None),
            to_location_code=getattr(item_data, "to_location_code", None),
            batch_no=getattr(item_data, "batch_no", None),
            production_date=date_snapshot["production_date"],
            expiry_date=date_snapshot["expiry_date"],
            serial_numbers=_normalize_item_serial_numbers(
                getattr(item_data, "serial_numbers", None)
            ),
            quantity=item_data.quantity,
            **_document_line_dual_quantity_write_kwargs(item_data),
            unit_price=item_data.unit_price,
            amount=amount,
            status="pending",
            remarks=getattr(item_data, "remarks", None),
        )

    async def create_inventory_transfer(
        self,
        tenant_id: int,
        transfer_data: InventoryTransferCreate | InventoryTransferCreateWithItems,
        created_by: int,
        items: Optional[List[InventoryTransferItemInput]] = None,
    ) -> InventoryTransferResponse:
        """
        创建库存调拨单

        Args:
            tenant_id: 组织ID
            transfer_data: 调拨单创建数据
            created_by: 创建人ID

        Returns:
            InventoryTransferResponse: 创建的调拨单信息

        Raises:
            ValidationError: 数据验证失败
        """
        is_enabled = await self.business_config_service.check_node_enabled(tenant_id, "inventory_transfer")
        if not is_enabled:
            raise BusinessLogicError("调拨单节点未启用，无法创建调拨单")
        async with in_transaction():
            # 验证调出和调入仓库不能相同
            allow_same = bool(getattr(transfer_data, "allow_same_warehouse", False))
            if transfer_data.from_warehouse_id == transfer_data.to_warehouse_id and not allow_same:
                raise ValidationError("调出仓库和调入仓库不能相同")

            # 前端按编号规则预填时优先使用；未传则服务端发号
            code = (transfer_data.code or "").strip()
            if code:
                duplicate = await InventoryTransfer.filter(
                    tenant_id=tenant_id,
                    code=code,
                    deleted_at__isnull=True,
                ).first()
                if duplicate:
                    raise ValidationError(f"调拨单号已存在: {code}")
            else:
                today = today_site_str()
                code = await self.generate_code(
                    tenant_id=tenant_id,
                    code_type="INVENTORY_TRANSFER_CODE",
                    prefix=f"TR{today}"
                )

            # 获取创建人信息
            user_info = await self.get_user_info(created_by)

            from_wh_name, to_wh_name = await self._resolve_header_warehouse_names(
                tenant_id,
                from_warehouse_id=transfer_data.from_warehouse_id,
                from_warehouse_name=transfer_data.from_warehouse_name,
                to_warehouse_id=transfer_data.to_warehouse_id,
                to_warehouse_name=transfer_data.to_warehouse_name,
            )

            # 创建调拨单（附件此前没有落库：接口收了、服务没写）
            department_snapshot = await resolve_department_snapshot(
                department_id=getattr(transfer_data, "department_id", None),
                staff_user_id=None,
                fallback_user_id=created_by,
            )
            transfer = await InventoryTransfer.create(
                tenant_id=tenant_id,
                uuid=str(uuid.uuid4()),
                code=code,
                from_warehouse_id=transfer_data.from_warehouse_id,
                from_warehouse_name=from_wh_name,
                to_warehouse_id=transfer_data.to_warehouse_id,
                to_warehouse_name=to_wh_name,
                transfer_date=transfer_data.transfer_date,
                status="draft",
                total_items=0,
                total_quantity=Decimal("0"),
                total_amount=Decimal("0"),
                transfer_reason=transfer_data.transfer_reason,
                remarks=transfer_data.remarks,
                attachments=transfer_data.attachments,
                **department_snapshot,
                created_by=created_by,
                created_by_name=user_info["name"],
                updated_by=created_by,
                updated_by_name=user_info["name"],
            )

            line_items = items
            if line_items is None and isinstance(transfer_data, InventoryTransferCreateWithItems):
                line_items = transfer_data.items
            if line_items:
                batch_dates = await load_batch_date_snapshots(
                    tenant_id,
                    [
                        (it.material_id, getattr(it, "batch_no", None))
                        for it in line_items
                    ],
                )
                for line_no, item_data in enumerate(line_items, start=1):
                    await self._create_transfer_item_record(
                        tenant_id,
                        transfer,
                        item_data,
                        line_no=item_data.line_no or line_no,
                        batch_dates=batch_dates,
                    )
                await self._update_transfer_statistics(tenant_id, transfer.id)

            return self._to_transfer_response(transfer)

    async def get_inventory_transfer_by_id(
        self,
        tenant_id: int,
        transfer_id: int
    ) -> InventoryTransferWithItemsResponse:
        """
        根据ID获取库存调拨单详情（包含明细）

        Args:
            tenant_id: 组织ID
            transfer_id: 调拨单ID

        Returns:
            InventoryTransferWithItemsResponse: 调拨单详情（包含明细）

        Raises:
            NotFoundError: 调拨单不存在
        """
        transfer = await InventoryTransfer.get_or_none(
            id=transfer_id,
            tenant_id=tenant_id,
            deleted_at__isnull=True
        )

        if not transfer:
            raise NotFoundError(f"调拨单不存在: {transfer_id}")

        # 获取调拨明细
        items = await InventoryTransferItem.filter(
            transfer_id=transfer_id,
            tenant_id=tenant_id,
            deleted_at__isnull=True
        ).order_by('id')

        # 构建响应
        from apps.kuaizhizao.services.document_lifecycle_service import get_inventory_transfer_lifecycle, get_document_milestones
        milestones = await get_document_milestones(transfer.tenant_id, "inventory_transfer", transfer.id)

        response = InventoryTransferWithItemsResponse.model_validate(transfer)
        response.transfer_mode = self._infer_transfer_mode(transfer)
        response.items = [self._to_item_response(item) for item in items]
        response.lifecycle = get_inventory_transfer_lifecycle(transfer, milestones=milestones)

        return response

    async def delete_inventory_transfer(self, tenant_id: int, transfer_id: int) -> bool:
        """删除调拨单（软删除，仅草稿可删）"""
        transfer = await InventoryTransfer.get_or_none(
            id=transfer_id,
            tenant_id=tenant_id,
            deleted_at__isnull=True
        )
        if not transfer:
            raise NotFoundError(f"调拨单不存在: {transfer_id}")
        if transfer.status != "draft":
            raise BusinessLogicError("只有草稿状态的调拨单才能删除")
        await InventoryTransfer.filter(id=transfer_id, tenant_id=tenant_id).update(
            deleted_at=resolve_business_datetime()
        )
        return True

    async def update_inventory_transfer(
        self,
        tenant_id: int,
        transfer_id: int,
        transfer_data: InventoryTransferUpdate,
        updated_by: int
    ) -> InventoryTransferResponse:
        """
        更新库存调拨单

        Args:
            tenant_id: 组织ID
            transfer_id: 调拨单ID
            transfer_data: 调拨单更新数据
            updated_by: 更新人ID

        Returns:
            InventoryTransferResponse: 更新后的调拨单信息

        Raises:
            NotFoundError: 调拨单不存在
            ValidationError: 数据验证失败
        """
        async with in_transaction():
            # 获取调拨单
            transfer = await InventoryTransfer.get_or_none(
                id=transfer_id,
                tenant_id=tenant_id,
                deleted_at__isnull=True
            )

            if not transfer:
                raise NotFoundError(f"调拨单不存在: {transfer_id}")

            # 检查调拨单状态
            if transfer.status not in ['draft']:
                raise ValidationError(f"调拨单状态为{transfer.status}，不能修改")

            # 验证调出和调入仓库不能相同
            from_warehouse_id = transfer_data.from_warehouse_id if transfer_data.from_warehouse_id is not None else transfer.from_warehouse_id
            to_warehouse_id = transfer_data.to_warehouse_id if transfer_data.to_warehouse_id is not None else transfer.to_warehouse_id
            allow_same = bool(getattr(transfer_data, "allow_same_warehouse", False))
            if from_warehouse_id == to_warehouse_id and not allow_same:
                raise ValidationError("调出仓库和调入仓库不能相同")

            # 获取更新人信息
            user_info = await self.get_user_info(updated_by)

            # 更新调拨单字段
            if transfer_data.code is not None:
                code = transfer_data.code.strip()
                if not code:
                    raise ValidationError("调拨单号不能为空")
                if code != transfer.code:
                    duplicate = await InventoryTransfer.filter(
                        tenant_id=tenant_id,
                        code=code,
                        deleted_at__isnull=True,
                    ).exclude(id=transfer_id).first()
                    if duplicate:
                        raise ValidationError(f"调拨单号已存在: {code}")
                transfer.code = code
            if transfer_data.from_warehouse_id is not None:
                transfer.from_warehouse_id = transfer_data.from_warehouse_id
            if transfer_data.from_warehouse_name is not None:
                transfer.from_warehouse_name = transfer_data.from_warehouse_name
            if transfer_data.to_warehouse_id is not None:
                transfer.to_warehouse_id = transfer_data.to_warehouse_id
            if transfer_data.to_warehouse_name is not None:
                transfer.to_warehouse_name = transfer_data.to_warehouse_name
            if transfer_data.transfer_date is not None:
                transfer.transfer_date = transfer_data.transfer_date
            if transfer_data.transfer_reason is not None:
                transfer.transfer_reason = transfer_data.transfer_reason
            if transfer_data.remarks is not None:
                transfer.remarks = transfer_data.remarks
            if transfer_data.attachments is not None:
                transfer.attachments = transfer_data.attachments
            if "department_id" in transfer_data.model_fields_set:
                # 部门改了：名称以部门主数据为准（快照），传空即清空
                for key, value in (await snapshot_department_field(transfer_data.department_id)).items():
                    setattr(transfer, key, value)

            from_wh_name, to_wh_name = await self._resolve_header_warehouse_names(
                tenant_id,
                from_warehouse_id=transfer.from_warehouse_id,
                from_warehouse_name=transfer.from_warehouse_name,
                to_warehouse_id=transfer.to_warehouse_id,
                to_warehouse_name=transfer.to_warehouse_name,
            )
            transfer.from_warehouse_name = from_wh_name
            transfer.to_warehouse_name = to_wh_name

            transfer.updated_by = updated_by
            transfer.updated_by_name = user_info["name"]

            await transfer.save()

            return self._to_transfer_response(transfer)

    async def list_inventory_transfers(
        self,
        tenant_id: int,
        skip: int = 0,
        limit: int = 100,
        code: Optional[str] = None,
        from_warehouse_id: Optional[int] = None,
        to_warehouse_id: Optional[int] = None,
        status: Optional[str] = None,
        status_in: Optional[str] = None,
        transfer_mode: Optional[str] = None,
        keyword: Optional[str] = None,
        search: Optional[str] = None,
        order_by: Optional[str] = None,
        transfer_date_start: Optional[str] = None,
        transfer_date_end: Optional[str] = None,
        created_start_date: Optional[str] = None,
        created_end_date: Optional[str] = None,
        updated_start_date: Optional[str] = None,
        updated_end_date: Optional[str] = None,
    ) -> InventoryTransferListResponse:
        """
        获取库存调拨单列表

        Args:
            tenant_id: 组织ID
            skip: 跳过数量
            limit: 限制数量
            code: 调拨单号（模糊搜索）
            from_warehouse_id: 调出仓库ID
            to_warehouse_id: 调入仓库ID
            status: 状态

        Returns:
            InventoryTransferListResponse: 调拨单列表
        """
        query = InventoryTransfer.filter(
            tenant_id=tenant_id,
            deleted_at__isnull=True
        )

        from apps.kuaizhizao.services.equipment_list_core import pick_search_keyword
        from apps.kuaizhizao.services.warehouse_list_core import (
            INVENTORY_TRANSFER_KEYWORD_FIELDS,
            INVENTORY_TRANSFER_SORTABLE_FIELDS,
            apply_warehouse_doc_list_filters,
        )

        if from_warehouse_id:
            query = query.filter(from_warehouse_id=from_warehouse_id)
        if to_warehouse_id:
            query = query.filter(to_warehouse_id=to_warehouse_id)
        from core.utils.list_query_csv import resolve_single_or_in

        status_values = resolve_single_or_in(status, status_in)
        if len(status_values) == 1:
            query = query.filter(status=status_values[0])
        elif len(status_values) > 1:
            query = query.filter(status__in=status_values)

        if transfer_mode == "bin_relocation":
            query = query.filter(from_warehouse_id=F("to_warehouse_id"))
        elif transfer_mode == "transfer":
            query = query.exclude(from_warehouse_id=F("to_warehouse_id"))

        merged_keyword = pick_search_keyword(keyword, search) or (code.strip() if code and code.strip() else None)
        query, order_clause = apply_warehouse_doc_list_filters(
            query,
            keyword=merged_keyword,
            order_by=order_by,
            allowed_fields=INVENTORY_TRANSFER_SORTABLE_FIELDS,
            default_order="-created_at",
            keyword_fields=INVENTORY_TRANSFER_KEYWORD_FIELDS,
            doc_date_field="transfer_date",
            doc_start_date=transfer_date_start,
            doc_end_date=transfer_date_end,
            created_start_date=created_start_date,
            created_end_date=created_end_date,
            updated_start_date=updated_start_date,
            updated_end_date=updated_end_date,
        )

        total = await query.count()
        transfers = await query.order_by(order_clause).offset(skip).limit(limit)

        from apps.kuaizhizao.services.document_action_policy.enricher import (
            batch_document_item_material_previews,
        )

        transfer_ids = [int(t.id) for t in transfers]
        item_previews = await batch_document_item_material_previews(
            tenant_id, InventoryTransferItem, "transfer_id", transfer_ids
        )
        rows = [
            self._to_transfer_response(t).model_copy(
                update={"items": item_previews.get(int(t.id), [])}
            )
            for t in transfers
        ]
        return InventoryTransferListResponse(items=rows, total=total)

    async def create_inventory_transfer_item(
        self,
        tenant_id: int,
        transfer_id: int,
        item_data: InventoryTransferItemCreate,
        created_by: int
    ) -> InventoryTransferItemResponse:
        """
        创建调拨明细

        Args:
            tenant_id: 组织ID
            transfer_id: 调拨单ID
            item_data: 调拨明细创建数据
            created_by: 创建人ID

        Returns:
            InventoryTransferItemResponse: 创建的调拨明细信息

        Raises:
            NotFoundError: 调拨单不存在
            ValidationError: 数据验证失败
        """
        async with in_transaction():
            # 检查调拨单是否存在
            transfer = await InventoryTransfer.get_or_none(
                id=transfer_id,
                tenant_id=tenant_id,
                deleted_at__isnull=True
            )

            if not transfer:
                raise NotFoundError(f"调拨单不存在: {transfer_id}")

            # 检查调拨单状态
            if transfer.status not in ['draft', 'in_progress']:
                raise ValidationError(f"调拨单状态为{transfer.status}，不能添加明细")

            existing_line_nos = await InventoryTransferItem.filter(
                transfer_id=transfer_id, tenant_id=tenant_id, deleted_at__isnull=True
            ).values_list("line_no", flat=True)
            next_line_no = max((int(v or 0) for v in existing_line_nos), default=0) + 1
            item = await self._create_transfer_item_record(
                tenant_id,
                transfer,
                item_data,
                transfer_id=transfer_id,
                line_no=item_data.line_no or next_line_no,
            )

            await self._update_transfer_statistics(tenant_id, transfer_id)

            return self._to_item_response(item)

    async def update_inventory_transfer_item(
        self,
        tenant_id: int,
        item_id: int,
        item_data: InventoryTransferItemUpdate,
        updated_by: int
    ) -> InventoryTransferItemResponse:
        """
        更新调拨明细

        Args:
            tenant_id: 组织ID
            item_id: 调拨明细ID
            item_data: 调拨明细更新数据
            updated_by: 更新人ID

        Returns:
            InventoryTransferItemResponse: 更新后的调拨明细信息

        Raises:
            NotFoundError: 调拨明细不存在
            ValidationError: 数据验证失败
        """
        async with in_transaction():
            # 获取调拨明细
            item = await InventoryTransferItem.get_or_none(
                id=item_id,
                tenant_id=tenant_id,
                deleted_at__isnull=True
            )

            if not item:
                raise NotFoundError(f"调拨明细不存在: {item_id}")

            # 检查调拨明细状态
            if item.status != 'pending':
                raise ValidationError(f"调拨明细状态为{item.status}，不能修改")

            transfer = await InventoryTransfer.get_or_none(
                id=item.transfer_id,
                tenant_id=tenant_id,
                deleted_at__isnull=True,
            )
            if not transfer:
                raise NotFoundError(f"调拨单不存在: {item.transfer_id}")
            if transfer.status != "draft":
                raise ValidationError(f"调拨单状态为{transfer.status}，不能修改明细")

            # 获取更新人信息
            user_info = await self.get_user_info(updated_by)

            if item_data.material_id is not None:
                item.material_id = item_data.material_id
            if item_data.material_code is not None:
                item.material_code = item_data.material_code
            if item_data.material_name is not None:
                item.material_name = item_data.material_name
            if item_data.material_unit is not None:
                item.material_unit = item_data.material_unit

            need_material_snapshot = (
                not str(item.material_code or "").strip()
                or not str(item.material_name or "").strip()
                or not str(item.material_unit or "").strip()
                or item_data.material_id is not None
            )
            if need_material_snapshot:
                from apps.master_data.models.material import Material
                from apps.kuaizhizao.services.warehouse_service import (
                    _resolve_material_snapshot_fields,
                )

                material = await Material.get_or_none(
                    tenant_id=tenant_id,
                    id=item.material_id,
                    deleted_at__isnull=True,
                )
                if not material:
                    raise ValidationError(f"物料不存在: {item.material_id}")
                material_code, material_name, material_unit, _ = _resolve_material_snapshot_fields(
                    material, item
                )
                if not material_code or not material_name:
                    raise ValidationError("物料编码/名称不能为空，请重新选择物料")
                item.material_code = material_code
                item.material_name = material_name
                item.material_unit = material_unit

            # 更新字段
            if item_data.quantity is not None:
                item.quantity = item_data.quantity
            if item_data.unit_price is not None:
                item.unit_price = item_data.unit_price
            if item_data.from_warehouse_id is not None:
                item.from_warehouse_id = item_data.from_warehouse_id
            if item_data.to_warehouse_id is not None:
                item.to_warehouse_id = item_data.to_warehouse_id
            if item_data.from_storage_area_id is not None:
                item.from_storage_area_id = item_data.from_storage_area_id
            if item_data.from_storage_area_code is not None:
                item.from_storage_area_code = item_data.from_storage_area_code
            if item_data.from_location_id is not None:
                item.from_location_id = item_data.from_location_id
            if item_data.from_location_code is not None:
                item.from_location_code = item_data.from_location_code
            if item_data.to_storage_area_id is not None:
                item.to_storage_area_id = item_data.to_storage_area_id
            if item_data.to_storage_area_code is not None:
                item.to_storage_area_code = item_data.to_storage_area_code
            if item_data.to_location_id is not None:
                item.to_location_id = item_data.to_location_id
            if item_data.to_location_code is not None:
                item.to_location_code = item_data.to_location_code
            previous_batch_no = item.batch_no
            if item_data.batch_no is not None:
                item.batch_no = item_data.batch_no or None
            if item_data.line_no is not None:
                item.line_no = item_data.line_no
            # 请求体显式带了副数量字段的才写（尊重 exclude_unset）
            for key, value in _document_line_dual_quantity_update_fields(item_data).items():
                setattr(item, key, value)
            if item_data.production_date is not None:
                item.production_date = item_data.production_date
            if item_data.expiry_date is not None:
                item.expiry_date = item_data.expiry_date
            if (
                item_data.batch_no is not None
                and item_data.production_date is None
                and item_data.expiry_date is None
            ):
                # 传了批号没传日期：行上还没有日期、或批号换了，按新批号从批号档案取快照
                batch_key = normalize_batch_date_key(item.material_id, item.batch_no)
                batch_changed = (previous_batch_no or None) != (item.batch_no or None)
                if batch_key is not None and (batch_changed or not item.production_date):
                    dates = await load_batch_date_snapshots(tenant_id, [batch_key])
                    item.production_date, item.expiry_date = dates.get(
                        batch_key, (None if batch_changed else item.production_date, None if batch_changed else item.expiry_date)
                    )
            if item_data.serial_numbers is not None:
                item.serial_numbers = _normalize_item_serial_numbers(item_data.serial_numbers)
            if item_data.remarks is not None:
                item.remarks = item_data.remarks

            self._validate_transfer_item(
                transfer,
                from_storage_area_id=item.from_storage_area_id,
                from_location_id=item.from_location_id,
                to_storage_area_id=item.to_storage_area_id,
                to_location_id=item.to_location_id,
            )

            # 重新计算金额
            item.amount = item.quantity * item.unit_price

            item.updated_by = updated_by
            item.updated_by_name = user_info["name"]

            await item.save()

            # 更新调拨单统计信息
            await self._update_transfer_statistics(tenant_id, item.transfer_id)

            return self._to_item_response(item)

    async def delete_inventory_transfer_item(
        self,
        tenant_id: int,
        item_id: int,
        deleted_by: int,
    ) -> None:
        """删除调拨明细（软删除，仅草稿单且明细待调拨可删）"""
        async with in_transaction():
            item = await InventoryTransferItem.get_or_none(
                id=item_id,
                tenant_id=tenant_id,
                deleted_at__isnull=True,
            )
            if not item:
                raise NotFoundError(f"调拨明细不存在: {item_id}")
            if item.status != "pending":
                raise ValidationError(f"调拨明细状态为{item.status}，不能删除")

            transfer = await InventoryTransfer.get_or_none(
                id=item.transfer_id,
                tenant_id=tenant_id,
                deleted_at__isnull=True,
            )
            if not transfer:
                raise NotFoundError(f"调拨单不存在: {item.transfer_id}")
            if transfer.status != "draft":
                raise ValidationError(f"调拨单状态为{transfer.status}，不能删除明细")

            user_info = await self.get_user_info(deleted_by)
            item.deleted_at = resolve_business_datetime()
            item.updated_by = deleted_by
            item.updated_by_name = user_info["name"]
            await item.save()

            await self._update_transfer_statistics(tenant_id, item.transfer_id)

    @serialize_stock_document("inventory_transfer", "transfer_id")
    async def execute_inventory_transfer(
        self,
        tenant_id: int,
        transfer_id: int,
        executed_by: int
    ) -> InventoryTransferResponse:
        """
        执行调拨（更新库存）

        Args:
            tenant_id: 组织ID
            transfer_id: 调拨单ID
            executed_by: 执行人ID

        Returns:
            InventoryTransferResponse: 更新后的调拨单信息

        Raises:
            NotFoundError: 调拨单不存在
            ValidationError: 数据验证失败
        """
        _draft = frozenset({"draft", "DRAFT", "草稿"})
        async with reuse_or_begin_transaction():
            # 获取调拨单（行锁：与 serialize advisory 叠加，防并发双过账）
            transfer = await InventoryTransfer.filter(
                id=transfer_id,
                tenant_id=tenant_id,
                deleted_at__isnull=True
            ).select_for_update().first()

            if not transfer:
                raise NotFoundError(f"调拨单不存在: {transfer_id}")

            if transfer.status not in _draft:
                raise ValidationError(f"调拨单状态为{transfer.status}，不能执行调拨")

            # 获取所有待调拨的明细
            items = await InventoryTransferItem.filter(
                transfer_id=transfer_id,
                tenant_id=tenant_id,
                deleted_at__isnull=True,
                status='pending'
            )

            if not items:
                raise ValidationError("调拨单没有待调拨的明细")

            for item in items:
                self._validate_transfer_item(
                    transfer,
                    from_storage_area_id=item.from_storage_area_id,
                    from_location_id=item.from_location_id,
                    to_storage_area_id=item.to_storage_area_id,
                    to_location_id=item.to_location_id,
                )

            # 调用统一库存服务：从调出仓库扣减，向调入仓库增加
            from apps.kuaizhizao.services.inventory_service import InventoryService
            from apps.master_data.models.material import Material

            material_ids = list({int(it.material_id) for it in items if getattr(it, "material_id", None)})
            materials = await Material.filter(
                tenant_id=tenant_id,
                id__in=material_ids,
                deleted_at__isnull=True,
            ).all() if material_ids else []
            material_by_id = {int(m.id): m for m in materials}

            from apps.kuaizhizao.services.inventory_service import InventoryService

            batch_management_enabled, serial_management_enabled = (
                await InventoryService._get_warehouse_management_flags(tenant_id)
            )

            for item in items:
                material = material_by_id.get(int(item.material_id))
                material_code = (
                    (getattr(material, "main_code", None) or getattr(material, "code", ""))
                    if material
                    else getattr(item, "material_code", "")
                )
                if (
                    batch_management_enabled
                    and material
                    and getattr(material, "batch_managed", False)
                    and not str(getattr(item, "batch_no", "") or "").strip()
                ):
                    raise ValidationError(
                        f"物料 {material.name}（{material_code}）启用了批号管理，调拨须指定批号"
                    )
                item_serials = _parse_serial_numbers(getattr(item, "serial_numbers", None))
                if (
                    serial_management_enabled
                    and material
                    and getattr(material, "serial_managed", False)
                ):
                    if not item_serials:
                        raise ValidationError(
                            f"物料 {material.name}（{material_code}）启用了序列号管理，调拨须提供序列号"
                        )
                    qty_check = Decimal(str(item.quantity or 0))
                    if abs(qty_check - Decimal(len(item_serials))) > Decimal("0.001"):
                        raise ValidationError(
                            f"物料 {material.name}（{material_code}）调拨数量（{qty_check}）"
                            f"与序列号数量（{len(item_serials)}）不一致"
                        )

            transfer_ledger_date = (
                to_site_date(transfer.transfer_date) if transfer.transfer_date else None
            )

            for item in items:
                qty = Decimal(str(item.quantity or 0))
                if qty <= 0:
                    continue
                # 与其他出入库同一套过账数量换算（库存单位数量 + 基本数量 + 手录副数量增量）
                posting_kwargs = _inventory_posting_call_kwargs(
                    _convert_line_to_posting_quantities(
                        quantity=qty,
                        material_unit=getattr(item, "material_unit", None),
                        material=material_by_id.get(item.material_id),
                        item=item,
                    )
                )
                item_batch_no = getattr(item, "batch_no", None)
                item_serials = _parse_serial_numbers(getattr(item, "serial_numbers", None)) or None
                # 行上选了库位的按库位扣 / 加（库内移位即靠这两个库位完成），没选的走仓级
                from_location = InventoryService._normalize_location_kwargs(
                    item.from_location_id, item.from_location_code
                )
                to_location = InventoryService._normalize_location_kwargs(
                    item.to_location_id, item.to_location_code
                )
                ledger_production_date = await InventoryService._resolve_ledger_production_date(
                    tenant_id=tenant_id,
                    material_id=int(item.material_id),
                    batch_no=item_batch_no,
                    warehouse_id=item.from_warehouse_id,
                )
                if ledger_production_date is None:
                    ledger_production_date = getattr(item, "production_date", None) or transfer_ledger_date
                await InventoryService.decrease_stock(
                    tenant_id=tenant_id,
                    material_id=item.material_id,
                    **posting_kwargs,
                    warehouse_id=item.from_warehouse_id,
                    batch_no=getattr(item, "batch_no", None),
                    serial_nos=item_serials,
                    source_type="inventory_transfer",
                    source_doc_id=transfer_id,
                    source_doc_code=transfer.code,
                    movement_type="transfer",
                    from_warehouse_id=item.from_warehouse_id,
                    to_warehouse_id=item.to_warehouse_id,
                    idempotency_key=f"inventory_transfer:{transfer_id}:dec:{item.id}",
                    **from_location,
                    location_scoped=bool(from_location.get("location_id")),
                    operator_id=executed_by,
                    operator_name=None,
                )
                await InventoryService.increase_stock(
                    tenant_id=tenant_id,
                    material_id=item.material_id,
                    **posting_kwargs,
                    warehouse_id=item.to_warehouse_id,
                    batch_no=item_batch_no,
                    serial_nos=item_serials,
                    source_type="inventory_transfer",
                    source_doc_id=transfer_id,
                    source_doc_code=transfer.code,
                    movement_type="transfer",
                    from_warehouse_id=item.from_warehouse_id,
                    to_warehouse_id=item.to_warehouse_id,
                    **to_location,
                    # 所调批号的生产日期 / 有效期带到调入仓台账（此前调入仓台账不记有效期）
                    ledger_production_date=ledger_production_date,
                    ledger_expiry_date=getattr(item, "expiry_date", None),
                    idempotency_key=f"inventory_transfer:{transfer_id}:inc:{item.id}",
                    operator_id=executed_by,
                    operator_name=None,
                )
                item.status = "transferred"
                await item.save()

            # 获取执行人信息
            user_info = await self.get_user_info(executed_by)

            # 更新调拨单状态为已完成
            transfer.status = "completed"
            transfer.executed_by = executed_by
            transfer.executed_by_name = user_info["name"]
            transfer.executed_at = resolve_business_datetime()
            transfer.updated_by = executed_by
            transfer.updated_by_name = user_info["name"]

            await transfer.save()

        # 调拨完成与无感外推分库事务：推送失败不回滚已完成调拨（结果写在数据互通记录）
        from core.services.integration.document_push_silent import (
            maybe_silent_push_after_audit,
        )

        await maybe_silent_push_after_audit(
            tenant_id=tenant_id,
            user_id=executed_by,
            entity_type="inventory_transfer",
            entity_id=transfer_id,
            action="execute",
        )

        return self._to_transfer_response(transfer)

    async def _update_transfer_statistics(
        self,
        tenant_id: int,
        transfer_id: int
    ) -> None:
        """
        更新调拨单统计信息

        Args:
            tenant_id: 组织ID
            transfer_id: 调拨单ID
        """
        # 获取所有明细
        items = await InventoryTransferItem.filter(
            transfer_id=transfer_id,
            tenant_id=tenant_id,
            deleted_at__isnull=True
        )

        # 计算统计信息
        total_items = len(items)
        total_quantity = sum(item.quantity for item in items)
        total_amount = sum(item.amount for item in items)

        # 更新调拨单
        transfer = await InventoryTransfer.get(id=transfer_id)
        transfer.total_items = total_items
        transfer.total_quantity = total_quantity
        transfer.total_amount = total_amount
        await transfer.save()

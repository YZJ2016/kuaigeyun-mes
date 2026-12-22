"""
库存盘点业务服务模块

提供库存盘点单相关的业务逻辑处理，包括盘点单创建、执行、差异处理等。

Author: Luigi Lu
Date: 2025-01-04
"""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional
from decimal import Decimal

from tortoise.queryset import Q
from tortoise.transactions import in_transaction

from apps.kuaizhizao.models.stocktaking import Stocktaking, StocktakingItem
from apps.kuaizhizao.utils.stock_posting import (
    reuse_or_begin_transaction,
    serialize_stock_document,
)
from core.utils.decimal_limits import assert_amount, assert_price, assert_quantity
from apps.kuaizhizao.schemas.stocktaking import (
    StocktakingCreate,
    StocktakingUpdate,
    StocktakingResponse,
    StocktakingListResponse,
    StocktakingItemCreate,
    StocktakingItemUpdate,
    StocktakingItemResponse,
    StocktakingWithItemsResponse,
    StartStocktakingRequest,
)

from apps.common.base_service import AppBaseService
from apps.kuaizhizao.services.warehouse_service import (
    _UnitNameLookup,
    _canonical_material_unit,
    _load_document_line_materials,
    _load_unit_name_lookup,
    _resolve_warehouse_name_by_id,
)
from apps.kuaizhizao.utils.document_staff_snapshot import (
    resolve_department_snapshot,
    snapshot_department_field,
)
from infra.exceptions.exceptions import NotFoundError, ValidationError, BusinessLogicError
from infra.services.business_config_service import BusinessConfigService
from core.utils.timezone_utils import resolve_business_datetime, today_site_str


class StocktakingService(AppBaseService[Stocktaking]):
    """
    库存盘点服务类

    处理库存盘点单相关的所有业务逻辑。
    """

    def __init__(self):
        super().__init__(Stocktaking)
        self.business_config_service = BusinessConfigService()

    @staticmethod
    async def _fill_missing_warehouse_names(
        tenant_id: int,
        stocktakings: List[Stocktaking],
    ) -> None:
        """补齐冗余 warehouse_name（创建时未写入的历史数据）。"""
        need = [
            s for s in stocktakings
            if s.warehouse_id and not str(s.warehouse_name or "").strip()
        ]
        if not need:
            return
        from apps.master_data.models.warehouse import Warehouse

        ids = list({int(s.warehouse_id) for s in need})
        rows = await Warehouse.filter(
            tenant_id=tenant_id,
            id__in=ids,
            deleted_at__isnull=True,
        ).values("id", "name")
        name_map = {int(r["id"]): str(r.get("name") or "").strip() for r in rows}
        dirty: List[Stocktaking] = []
        for s in need:
            name = name_map.get(int(s.warehouse_id), "")
            if not name:
                continue
            s.warehouse_name = name
            dirty.append(s)
        if dirty:
            await Stocktaking.bulk_update(dirty, fields=["warehouse_name"])

    async def create_stocktaking(
        self,
        tenant_id: int,
        stocktaking_data: StocktakingCreate,
        created_by: int
    ) -> StocktakingResponse:
        """
        创建库存盘点单

        Args:
            tenant_id: 组织ID
            stocktaking_data: 盘点单创建数据
            created_by: 创建人ID

        Returns:
            StocktakingResponse: 创建的盘点单信息

        Raises:
            ValidationError: 数据验证失败
        """
        # 0. 检查节点是否启用
        is_enabled = await self.business_config_service.check_node_enabled(tenant_id, "stocktaking")
        if not is_enabled:
            raise BusinessLogicError("盘点单节点未启用，无法创建盘点单")

        warehouse_name = await _resolve_warehouse_name_by_id(
            tenant_id,
            stocktaking_data.warehouse_id,
            stocktaking_data.warehouse_name,
        )

        async with in_transaction():
            # 前端按编号规则预填时优先使用；未传则服务端发号
            code = (stocktaking_data.code or "").strip()
            if code:
                duplicate = await Stocktaking.filter(
                    tenant_id=tenant_id,
                    code=code,
                    deleted_at__isnull=True,
                ).first()
                if duplicate:
                    raise ValidationError(f"盘点单号已存在: {code}")
            else:
                today = today_site_str()
                code = await self.generate_code(
                    tenant_id=tenant_id,
                    code_type="STOCKTAKING_CODE",
                    prefix=f"ST{today}"
                )

            # 获取创建人信息
            user_info = await self.get_user_info(created_by)

            # 部门：传了按部门主数据落快照；没传取制单人所在部门
            department_snapshot = await resolve_department_snapshot(
                department_id=getattr(stocktaking_data, "department_id", None),
                staff_user_id=None,
                fallback_user_id=created_by,
            )

            # 创建盘点单
            stocktaking = await Stocktaking.create(
                tenant_id=tenant_id,
                uuid=str(uuid.uuid4()),
                code=code,
                warehouse_id=stocktaking_data.warehouse_id,
                warehouse_name=warehouse_name,
                **department_snapshot,
                stocktaking_date=stocktaking_data.stocktaking_date,
                stocktaking_type=stocktaking_data.stocktaking_type,
                line_granularity=stocktaking_data.line_granularity,
                include_zero_stock=stocktaking_data.include_zero_stock,
                status="draft",
                total_items=0,
                counted_items=0,
                total_differences=0,
                total_difference_amount=Decimal("0"),
                remarks=stocktaking_data.remarks,
                attachments=stocktaking_data.attachments,
                created_by=created_by,
                created_by_name=user_info["name"],
                updated_by=created_by,
                updated_by_name=user_info["name"],
            )

            return StocktakingResponse.model_validate(stocktaking)

    async def get_stocktaking_by_id(
        self,
        tenant_id: int,
        stocktaking_id: int
    ) -> StocktakingWithItemsResponse:
        """
        根据ID获取库存盘点单详情（包含明细）

        Args:
            tenant_id: 组织ID
            stocktaking_id: 盘点单ID

        Returns:
            StocktakingWithItemsResponse: 盘点单详情（包含明细）

        Raises:
            NotFoundError: 盘点单不存在
        """
        stocktaking = await Stocktaking.get_or_none(
            id=stocktaking_id,
            tenant_id=tenant_id,
            deleted_at__isnull=True
        )

        if not stocktaking:
            raise NotFoundError(f"盘点单不存在: {stocktaking_id}")

        await self._fill_missing_warehouse_names(tenant_id, [stocktaking])

        # 获取盘点明细
        items = await StocktakingItem.filter(
            stocktaking_id=stocktaking_id,
            tenant_id=tenant_id,
            deleted_at__isnull=True
        ).order_by('id')

        # 构建响应
        from apps.kuaizhizao.services.document_lifecycle_service import get_stocktaking_lifecycle, get_document_milestones
        milestones = await get_document_milestones(stocktaking.tenant_id, "stocktaking", stocktaking.id)
        
        response = StocktakingWithItemsResponse.model_validate(stocktaking)
        response.items = [StocktakingItemResponse.model_validate(item) for item in items]
        response.lifecycle = get_stocktaking_lifecycle(stocktaking, milestones=milestones)
        from apps.kuaizhizao.services.kingdee_push_bill_detail import attach_stocktaking_kingdee_bills_detail

        return await attach_stocktaking_kingdee_bills_detail(
            response, tenant_id=tenant_id, stocktaking_id=stocktaking_id
        )

    async def delete_stocktaking(self, tenant_id: int, stocktaking_id: int) -> bool:
        """删除盘点单（软删除，仅草稿可删）"""
        stocktaking = await Stocktaking.get_or_none(
            id=stocktaking_id,
            tenant_id=tenant_id,
            deleted_at__isnull=True
        )
        if not stocktaking:
            raise NotFoundError(f"盘点单不存在: {stocktaking_id}")
        if stocktaking.status != "draft":
            raise BusinessLogicError("只有草稿状态的盘点单才能删除")
        await Stocktaking.filter(id=stocktaking_id, tenant_id=tenant_id).update(
            deleted_at=resolve_business_datetime()
        )
        return True

    async def update_stocktaking(
        self,
        tenant_id: int,
        stocktaking_id: int,
        stocktaking_data: StocktakingUpdate,
        updated_by: int
    ) -> StocktakingResponse:
        """
        更新库存盘点单

        Args:
            tenant_id: 组织ID
            stocktaking_id: 盘点单ID
            stocktaking_data: 盘点单更新数据
            updated_by: 更新人ID

        Returns:
            StocktakingResponse: 更新后的盘点单信息

        Raises:
            NotFoundError: 盘点单不存在
            ValidationError: 数据验证失败
        """
        async with in_transaction():
            # 获取盘点单
            stocktaking = await Stocktaking.get_or_none(
                id=stocktaking_id,
                tenant_id=tenant_id,
                deleted_at__isnull=True
            )

            if not stocktaking:
                raise NotFoundError(f"盘点单不存在: {stocktaking_id}")

            # 检查盘点单状态
            if stocktaking.status not in ['draft']:
                raise ValidationError(f"盘点单状态为{stocktaking.status}，不能修改")

            # 获取更新人信息
            user_info = await self.get_user_info(updated_by)

            # 更新盘点单字段
            if stocktaking_data.code is not None:
                code = stocktaking_data.code.strip()
                if not code:
                    raise ValidationError("盘点单号不能为空")
                if code != stocktaking.code:
                    duplicate = await Stocktaking.filter(
                        tenant_id=tenant_id,
                        code=code,
                        deleted_at__isnull=True,
                    ).exclude(id=stocktaking_id).first()
                    if duplicate:
                        raise ValidationError(f"盘点单号已存在: {code}")
                stocktaking.code = code
            if stocktaking_data.warehouse_id is not None:
                stocktaking.warehouse_id = stocktaking_data.warehouse_id
            if (
                stocktaking_data.warehouse_id is not None
                or stocktaking_data.warehouse_name is not None
                or not str(stocktaking.warehouse_name or "").strip()
            ):
                stocktaking.warehouse_name = await _resolve_warehouse_name_by_id(
                    tenant_id,
                    stocktaking.warehouse_id,
                    stocktaking_data.warehouse_name
                    if stocktaking_data.warehouse_name is not None
                    else stocktaking.warehouse_name,
                )
            if stocktaking_data.stocktaking_date is not None:
                stocktaking.stocktaking_date = stocktaking_data.stocktaking_date
            if stocktaking_data.stocktaking_type is not None:
                stocktaking.stocktaking_type = stocktaking_data.stocktaking_type
            if stocktaking_data.line_granularity is not None:
                stocktaking.line_granularity = stocktaking_data.line_granularity
            if stocktaking_data.include_zero_stock is not None:
                stocktaking.include_zero_stock = stocktaking_data.include_zero_stock
            if stocktaking_data.remarks is not None:
                stocktaking.remarks = stocktaking_data.remarks
            # 部门：显式传了（含传空）按请求体落快照；没传保留原值。附件同理
            if "department_id" in stocktaking_data.model_fields_set:
                department_snapshot = await snapshot_department_field(stocktaking_data.department_id)
                stocktaking.department_id = department_snapshot["department_id"]
                stocktaking.department_name = department_snapshot["department_name"]
            if stocktaking_data.attachments is not None:
                stocktaking.attachments = stocktaking_data.attachments

            stocktaking.updated_by = updated_by
            stocktaking.updated_by_name = user_info["name"]

            await stocktaking.save()

            return StocktakingResponse.model_validate(stocktaking)

    async def start_stocktaking(
        self,
        tenant_id: int,
        stocktaking_id: int,
        started_by: int,
        start_request: Optional[StartStocktakingRequest] = None,
    ) -> StocktakingResponse:
        """
        开始盘点（将状态从draft改为in_progress）

        全盘且无明细时自动快照仓库账面库存生成盘点行。
        """
        # 0. 检查节点是否启用
        is_enabled = await self.business_config_service.check_node_enabled(tenant_id, "stocktaking")
        if not is_enabled:
            raise BusinessLogicError("盘点单节点未启用，无法开始盘点")

        async with in_transaction():
            stocktaking = await Stocktaking.get_or_none(
                id=stocktaking_id,
                tenant_id=tenant_id,
                deleted_at__isnull=True
            )

            if not stocktaking:
                raise NotFoundError(f"盘点单不存在: {stocktaking_id}")

            if stocktaking.status != 'draft':
                raise ValidationError(f"盘点单状态为{stocktaking.status}，不能开始盘点")

            existing_count = await StocktakingItem.filter(
                stocktaking_id=stocktaking_id,
                tenant_id=tenant_id,
                deleted_at__isnull=True,
            ).count()

            if start_request and existing_count == 0:
                if start_request.line_granularity is not None:
                    stocktaking.line_granularity = start_request.line_granularity
                if start_request.include_zero_stock is not None:
                    stocktaking.include_zero_stock = start_request.include_zero_stock

            if stocktaking.stocktaking_type == "full" and existing_count == 0:
                from apps.kuaizhizao.services.stocktaking_inventory_snapshot import build_inventory_snapshot

                snapshot_lines = await build_inventory_snapshot(
                    tenant_id=tenant_id,
                    warehouse_id=stocktaking.warehouse_id,
                    granularity=stocktaking.line_granularity or "batch",
                    include_zero_stock=bool(stocktaking.include_zero_stock),
                )
                if not snapshot_lines:
                    raise ValidationError("该仓库无可盘点库存，无法开始全盘")

                # 快照行带上库位 / 批次日期 / 单位 / 规格：盘点差异调整库存时按库位定位台账行
                bulk_items = [
                    StocktakingItemCreate(
                        stocktaking_id=stocktaking_id,
                        line_no=line_no,
                        material_id=line.material_id,
                        material_code=line.material_code,
                        material_name=line.material_name,
                        material_spec=line.material_spec,
                        material_unit=line.material_unit,
                        warehouse_id=line.warehouse_id,
                        location_id=line.location_id,
                        location_code=line.location_code,
                        batch_no=line.batch_no,
                        production_date=line.production_date,
                        expiry_date=line.expiry_date,
                        book_quantity=line.book_quantity,
                        unit_price=line.unit_price,
                    )
                    for line_no, line in enumerate(snapshot_lines, start=1)
                ]
                await self._create_stocktaking_items_internal(
                    tenant_id=tenant_id,
                    stocktaking=stocktaking,
                    items=bulk_items,
                    created_by=started_by,
                )
                stocktaking.total_items = await StocktakingItem.filter(
                    stocktaking_id=stocktaking_id,
                    tenant_id=tenant_id,
                    deleted_at__isnull=True,
                ).count()

            user_info = await self.get_user_info(started_by)

            stocktaking.status = 'in_progress'
            stocktaking.updated_by = started_by
            stocktaking.updated_by_name = user_info["name"]

            await stocktaking.save()

            return StocktakingResponse.model_validate(stocktaking)

    async def create_stocktaking_item(
        self,
        tenant_id: int,
        stocktaking_id: int,
        item_data: StocktakingItemCreate,
        created_by: int
    ) -> StocktakingItemResponse:
        """
        创建盘点明细

        Args:
            tenant_id: 组织ID
            stocktaking_id: 盘点单ID
            item_data: 盘点明细创建数据
            created_by: 创建人ID

        Returns:
            StocktakingItemResponse: 创建的盘点明细信息

        Raises:
            NotFoundError: 盘点单不存在
            ValidationError: 数据验证失败
        """
        async with in_transaction():
            # 检查盘点单是否存在
            stocktaking = await Stocktaking.get_or_none(
                id=stocktaking_id,
                tenant_id=tenant_id,
                deleted_at__isnull=True
            )

            if not stocktaking:
                raise NotFoundError(f"盘点单不存在: {stocktaking_id}")

            # 检查盘点单状态
            if stocktaking.status not in ['draft', 'in_progress']:
                raise ValidationError(f"盘点单状态为{stocktaking.status}，不能添加明细")

            # 获取创建人信息
            user_info = await self.get_user_info(created_by)

            item = await self._create_single_item_record(
                tenant_id=tenant_id,
                stocktaking=stocktaking,
                item_data=item_data,
                created_by=created_by,
                user_name=user_info["name"],
                line_no=item_data.line_no or await self._next_line_no(tenant_id, stocktaking_id),
            )

            # 更新盘点单的物料总数
            stocktaking.total_items = await StocktakingItem.filter(
                stocktaking_id=stocktaking_id,
                tenant_id=tenant_id,
                deleted_at__isnull=True
            ).count()

            await stocktaking.save()

            return StocktakingItemResponse.model_validate(item)

    async def update_stocktaking_item(
        self,
        tenant_id: int,
        item_id: int,
        item_data: StocktakingItemUpdate,
        updated_by: int
    ) -> StocktakingItemResponse:
        """
        更新盘点明细（主要用于更新实际数量）

        Args:
            tenant_id: 组织ID
            item_id: 盘点明细ID
            item_data: 盘点明细更新数据
            updated_by: 更新人ID

        Returns:
            StocktakingItemResponse: 更新后的盘点明细信息

        Raises:
            NotFoundError: 盘点明细不存在
            ValidationError: 数据验证失败
        """
        async with in_transaction():
            # 获取盘点明细
            item = await StocktakingItem.get_or_none(
                id=item_id,
                tenant_id=tenant_id,
                deleted_at__isnull=True
            )

            if not item:
                raise NotFoundError(f"盘点明细不存在: {item_id}")

            # 获取更新人信息
            user_info = await self.get_user_info(updated_by)

            # 更新字段
            if item_data.actual_quantity is not None:
                assert_quantity(item_data.actual_quantity, "实际数量")
                assert_quantity(item.book_quantity, "账面数量")
                assert_price(item.unit_price or Decimal("0"), "盘点单价")
                item.actual_quantity = item_data.actual_quantity
                # 重新计算差异数量
                item.difference_quantity = item.actual_quantity - item.book_quantity
                # 重新计算差异金额
                item.difference_amount = item.difference_quantity * (item.unit_price or Decimal("0"))
                assert_quantity(item.difference_quantity, "差异数量")
                assert_amount(item.difference_amount, "差异金额")
            if item_data.remarks is not None:
                item.remarks = item_data.remarks
            # 旧盘点明细没记库位、而批次按库位分行记账时，在此补录库位（完成盘点按它定位台账行）
            if "location_id" in item_data.model_fields_set or "location_code" in item_data.model_fields_set:
                item.location_id = item_data.location_id
                item.location_code = item_data.location_code

            item.updated_by = updated_by
            item.updated_by_name = user_info["name"]

            await item.save()

            # 更新盘点单统计信息
            await self._update_stocktaking_statistics(tenant_id, item.stocktaking_id)

            return StocktakingItemResponse.model_validate(item)

    async def list_stocktakings(
        self,
        tenant_id: int,
        skip: int = 0,
        limit: int = 100,
        code: Optional[str] = None,
        warehouse_id: Optional[int] = None,
        status: Optional[str] = None,
        status_in: Optional[str] = None,
        stocktaking_type: Optional[str] = None,
        keyword: Optional[str] = None,
        search: Optional[str] = None,
        order_by: Optional[str] = None,
        stocktaking_date_start: Optional[str] = None,
        stocktaking_date_end: Optional[str] = None,
        created_start_date: Optional[str] = None,
        created_end_date: Optional[str] = None,
        updated_start_date: Optional[str] = None,
        updated_end_date: Optional[str] = None,
    ) -> StocktakingListResponse:
        """
        获取库存盘点单列表

        Args:
            tenant_id: 组织ID
            skip: 跳过数量
            limit: 限制数量
            warehouse_id: 仓库ID（可选）
            status: 状态（可选）
            stocktaking_date_start: 盘点开始日期（可选）
            stocktaking_date_end: 盘点结束日期（可选）

        Returns:
            List[StocktakingListResponse]: 盘点单列表
        """
        query = Stocktaking.filter(
            tenant_id=tenant_id,
            deleted_at__isnull=True
        )

        from apps.kuaizhizao.services.equipment_list_core import pick_search_keyword
        from apps.kuaizhizao.services.warehouse_list_core import (
            STOCKTAKING_KEYWORD_FIELDS,
            STOCKTAKING_SORTABLE_FIELDS,
            apply_warehouse_doc_list_filters,
        )

        if warehouse_id:
            query = query.filter(warehouse_id=warehouse_id)
        from core.utils.list_query_csv import resolve_single_or_in

        status_values = resolve_single_or_in(status, status_in)
        if len(status_values) == 1:
            query = query.filter(status=status_values[0])
        elif len(status_values) > 1:
            query = query.filter(status__in=status_values)
        if stocktaking_type:
            query = query.filter(stocktaking_type=stocktaking_type)

        merged_keyword = pick_search_keyword(keyword, search) or (code.strip() if code and code.strip() else None)
        query, order_clause = apply_warehouse_doc_list_filters(
            query,
            keyword=merged_keyword,
            order_by=order_by,
            allowed_fields=STOCKTAKING_SORTABLE_FIELDS,
            default_order="-created_at",
            keyword_fields=STOCKTAKING_KEYWORD_FIELDS,
            doc_date_field="stocktaking_date",
            doc_start_date=stocktaking_date_start,
            doc_end_date=stocktaking_date_end,
            created_start_date=created_start_date,
            created_end_date=created_end_date,
            updated_start_date=updated_start_date,
            updated_end_date=updated_end_date,
        )

        total = await query.count()
        stocktakings = await query.order_by(order_clause).offset(skip).limit(limit)
        await self._fill_missing_warehouse_names(tenant_id, list(stocktakings))

        from apps.kuaizhizao.services.document_lifecycle_service import get_stocktaking_lifecycle
        from apps.kuaizhizao.services.document_action_policy.enricher import (
            batch_document_item_material_previews,
        )

        stocktaking_ids = [int(s.id) for s in stocktakings]
        item_previews = await batch_document_item_material_previews(
            tenant_id, StocktakingItem, "stocktaking_id", stocktaking_ids
        )
        items: list[StocktakingResponse] = []
        for stocktaking in stocktakings:
            resp = StocktakingResponse.model_validate(stocktaking)
            resp.lifecycle = get_stocktaking_lifecycle(stocktaking, milestones=[])
            resp = resp.model_copy(update={"items": item_previews.get(int(stocktaking.id), [])})
            items.append(resp)
        return StocktakingListResponse(items=items, total=total)

    async def add_stocktaking_items(
        self,
        tenant_id: int,
        stocktaking_id: int,
        items: List[StocktakingItemCreate],
        created_by: int
    ) -> List[StocktakingItemResponse]:
        """批量添加盘点明细"""
        async with in_transaction():
            stocktaking = await Stocktaking.get_or_none(
                id=stocktaking_id,
                tenant_id=tenant_id,
                deleted_at__isnull=True
            )

            if not stocktaking:
                raise NotFoundError(f"盘点单不存在: {stocktaking_id}")

            if stocktaking.status not in ['draft', 'in_progress']:
                raise ValidationError(f"盘点单状态为{stocktaking.status}，不能添加明细")

            created_items = await self._create_stocktaking_items_internal(
                tenant_id=tenant_id,
                stocktaking=stocktaking,
                items=items,
                created_by=created_by,
            )

            stocktaking.total_items = await StocktakingItem.filter(
                stocktaking_id=stocktaking_id,
                tenant_id=tenant_id,
                deleted_at__isnull=True
            ).count()
            await stocktaking.save()

            return [StocktakingItemResponse.model_validate(item) for item in created_items]

    async def execute_stocktaking_item(
        self,
        tenant_id: int,
        item_id: int,
        actual_quantity: Decimal,
        counted_by: int,
        remarks: Optional[str] = None
    ) -> StocktakingItemResponse:
        """
        执行盘点明细（更新实际数量）

        Args:
            tenant_id: 组织ID
            item_id: 盘点明细ID
            actual_quantity: 实际数量
            counted_by: 盘点人ID
            remarks: 备注（可选）

        Returns:
            StocktakingItemResponse: 更新后的盘点明细信息

        Raises:
            NotFoundError: 盘点明细不存在
            ValidationError: 数据验证失败
        """
        async with in_transaction():
            # 获取盘点明细
            item = await StocktakingItem.get_or_none(
                id=item_id,
                tenant_id=tenant_id,
                deleted_at__isnull=True
            )

            if not item:
                raise NotFoundError(f"盘点明细不存在: {item_id}")

            # 检查盘点单状态
            stocktaking = await Stocktaking.get_or_none(
                id=item.stocktaking_id,
                tenant_id=tenant_id,
                deleted_at__isnull=True
            )

            if not stocktaking:
                raise NotFoundError(f"盘点单不存在: {item.stocktaking_id}")

            if stocktaking.status not in ['draft', 'in_progress']:
                raise ValidationError(f"盘点单状态为{stocktaking.status}，不能执行盘点")

            # 获取盘点人信息
            user_info = await self.get_user_info(counted_by)

            assert_quantity(actual_quantity, "实际数量")
            assert_quantity(item.book_quantity, "账面数量")
            assert_price(item.unit_price or Decimal("0"), "盘点单价")
            # 计算差异
            difference_quantity = actual_quantity - item.book_quantity
            difference_amount = difference_quantity * (item.unit_price or Decimal("0"))
            assert_quantity(difference_quantity, "差异数量")
            assert_amount(difference_amount, "差异金额")

            # 更新盘点明细
            item.actual_quantity = actual_quantity
            item.difference_quantity = difference_quantity
            item.difference_amount = difference_amount
            item.counted_by = counted_by
            item.counted_by_name = user_info["name"]
            item.counted_at = resolve_business_datetime()
            item.status = "counted"
            if remarks:
                item.remarks = remarks
            item.updated_by = counted_by
            item.updated_by_name = user_info["name"]

            await item.save()

            # 更新盘点单统计信息
            await self._update_stocktaking_statistics(tenant_id, item.stocktaking_id)

            return StocktakingItemResponse.model_validate(item)

    async def adjust_stocktaking_differences(
        self,
        tenant_id: int,
        stocktaking_id: int,
        adjusted_by: int
    ) -> StocktakingResponse:
        """处理盘点差异（调整库存），兼容旧接口，委托 complete_stocktaking"""
        return await self.complete_stocktaking(
            tenant_id=tenant_id,
            stocktaking_id=stocktaking_id,
            completed_by=adjusted_by,
        )

    @serialize_stock_document("stocktaking", "stocktaking_id")
    async def complete_stocktaking(
        self,
        tenant_id: int,
        stocktaking_id: int,
        completed_by: int,
    ) -> StocktakingResponse:
        """完成盘点：校验全部已盘点，有差异则调库存，无差异直接结案"""
        async with reuse_or_begin_transaction():
            stocktaking = await Stocktaking.filter(
                id=stocktaking_id,
                tenant_id=tenant_id,
                deleted_at__isnull=True
            ).select_for_update().first()

            if not stocktaking:
                raise NotFoundError(f"盘点单不存在: {stocktaking_id}")

            if stocktaking.status != 'in_progress':
                raise ValidationError(f"盘点单状态为{stocktaking.status}，不能完成盘点")

            all_items = await StocktakingItem.filter(
                stocktaking_id=stocktaking_id,
                tenant_id=tenant_id,
                deleted_at__isnull=True,
            )

            if not all_items:
                raise ValidationError("盘点单无明细，不能完成盘点")

            pending = [i for i in all_items if i.status != "counted"]
            if pending:
                raise ValidationError(f"尚有 {len(pending)} 条明细未盘点，请先录入实盘数量")

            diff_items = [i for i in all_items if i.difference_quantity != Decimal("0")]

            from apps.kuaizhizao.services.inventory_service import InventoryService

            for item in diff_items:
                location_code = getattr(item, "location_code", None)
                if location_code is None and item.batch_no:
                    await self._assert_adjustable_without_location(tenant_id, item)
                await InventoryService.adjust_inventory(
                    tenant_id=tenant_id,
                    material_id=item.material_id,
                    quantity=item.actual_quantity,
                    warehouse_id=item.warehouse_id,
                    batch_no=item.batch_no,
                    # 库位编码是台账行的定位键：带库位的明细只调整该库位行
                    location_code=location_code,
                    reason="stocktaking",
                )

            try:
                from apps.kuaicaiwu.services.inventory_cost_service import InventoryCostService
                cost_svc = InventoryCostService()
                for item in diff_items:
                    if Decimal(str(item.difference_quantity or 0)) <= 0:
                        continue
                    await cost_svc.on_stocktaking_difference_adjusted(
                        tenant_id,
                        material_id=int(item.material_id),
                        difference_quantity=item.difference_quantity,
                        unit_price=item.unit_price,
                    )
            except Exception as cost_e:
                import logging
                logging.getLogger(__name__).warning("盘点差异成本回写失败: %s", cost_e)

            for item in all_items:
                item.status = "adjusted"
                await item.save()

            user_info = await self.get_user_info(completed_by)

            stocktaking.status = "completed"
            stocktaking.completed_by = completed_by
            stocktaking.completed_by_name = user_info["name"]
            stocktaking.completed_at = resolve_business_datetime()
            stocktaking.updated_by = completed_by
            stocktaking.updated_by_name = user_info["name"]

            await stocktaking.save()

            return StocktakingResponse.model_validate(stocktaking)

    @staticmethod
    async def _assert_adjustable_without_location(tenant_id: int, item: StocktakingItem) -> None:
        """没记库位的盘点明细，遇到批次在本仓按库位分行记账时不能盲调（原先落到任意一行）。"""
        from apps.kuaizhizao.services.inventory_service import InventoryService
        from apps.master_data.models.material_batch import MaterialBatch

        batch_no = InventoryService._normalize_batch_no_for_ledger(item.batch_no)
        warehouse_id = InventoryService._normalize_main_warehouse_id(item.warehouse_id)
        located_rows = await MaterialBatch.filter(
            tenant_id=tenant_id,
            material_id=item.material_id,
            batch_no=batch_no,
            warehouse_id=warehouse_id,
            deleted_at__isnull=True,
        ).exclude(location_code="").count()
        if located_rows:
            raise ValidationError(
                f"物料 {item.material_code} 批号 {item.batch_no} 在本仓按库位分 {located_rows} 行记账，"
                f"该盘点明细未记录库位，无法确定要调整的库存行；请先在明细上补录库位，再完成盘点"
            )

    async def withdraw_stocktaking(
        self,
        tenant_id: int,
        stocktaking_id: int,
        withdrawn_by: int,
    ) -> StocktakingResponse:
        """
        撤回盘点（盘点中 -> 草稿）。

        未录入实盘数量时可撤回并清空明细，以便删除误开始的盘点单。
        """
        async with in_transaction():
            stocktaking = await Stocktaking.get_or_none(
                id=stocktaking_id,
                tenant_id=tenant_id,
                deleted_at__isnull=True,
            )
            if not stocktaking:
                raise NotFoundError(f"盘点单不存在: {stocktaking_id}")
            if stocktaking.status != "in_progress":
                raise BusinessLogicError("只有盘点中状态的盘点单才能撤回")

            counted = await StocktakingItem.filter(
                stocktaking_id=stocktaking_id,
                tenant_id=tenant_id,
                deleted_at__isnull=True,
                status__in=["counted", "adjusted"],
            ).count()
            if counted > 0:
                raise BusinessLogicError("已有盘点录入，不能撤回")

            now = resolve_business_datetime()
            await StocktakingItem.filter(
                stocktaking_id=stocktaking_id,
                tenant_id=tenant_id,
                deleted_at__isnull=True,
            ).update(deleted_at=now)

            user_info = await self.get_user_info(withdrawn_by)
            stocktaking.status = "draft"
            stocktaking.total_items = 0
            stocktaking.counted_items = 0
            stocktaking.total_differences = 0
            stocktaking.total_difference_amount = Decimal("0")
            stocktaking.updated_by = withdrawn_by
            stocktaking.updated_by_name = user_info["name"]
            await stocktaking.save()

            return StocktakingResponse.model_validate(stocktaking)

    async def _resolve_book_quantity(
        self,
        tenant_id: int,
        material_id: int,
        warehouse_id: int,
        batch_no: Optional[str],
        book_quantity: Optional[Decimal],
    ) -> Decimal:
        if book_quantity is not None:
            return book_quantity
        from apps.kuaizhizao.services.inventory_service import InventoryService
        return await InventoryService.get_quantity(
            tenant_id=tenant_id,
            material_id=material_id,
            warehouse_id=warehouse_id,
            batch_no=batch_no,
        ) or Decimal("0")

    async def _create_single_item_record(
        self,
        tenant_id: int,
        stocktaking: Stocktaking,
        item_data: StocktakingItemCreate,
        created_by: int,
        user_name: str,
        *,
        line_no: int = 1,
        materials: Optional[Dict[int, Any]] = None,
        unit_lookup: Optional[_UnitNameLookup] = None,
    ) -> StocktakingItem:
        warehouse_id = item_data.warehouse_id or stocktaking.warehouse_id
        book_quantity = await self._resolve_book_quantity(
            tenant_id=tenant_id,
            material_id=item_data.material_id,
            warehouse_id=warehouse_id,
            batch_no=item_data.batch_no,
            book_quantity=item_data.book_quantity,
        )
        # 单位统一落单位目录名称（行上没给取物料主数据），规格没给取物料主数据
        material = (materials or {}).get(int(item_data.material_id))
        material_unit = await _canonical_material_unit(
            tenant_id,
            unit=getattr(item_data, "material_unit", None),
            material=material,
            unit_lookup=unit_lookup,
        )
        material_spec = str(getattr(item_data, "material_spec", None) or "").strip() or (
            str(getattr(material, "specification", None) or "").strip() or None if material else None
        )
        assert_quantity(book_quantity, "账面数量")
        assert_quantity(item_data.actual_quantity, "实际数量")
        assert_price(item_data.unit_price or Decimal("0"), "盘点单价")
        return await StocktakingItem.create(
            tenant_id=tenant_id,
            uuid=str(uuid.uuid4()),
            stocktaking_id=stocktaking.id,
            line_no=line_no,
            material_id=item_data.material_id,
            material_code=item_data.material_code,
            material_name=item_data.material_name,
            material_spec=material_spec,
            material_unit=material_unit,
            warehouse_id=warehouse_id,
            location_id=item_data.location_id,
            location_code=item_data.location_code,
            batch_no=item_data.batch_no,
            production_date=item_data.production_date,
            expiry_date=item_data.expiry_date,
            book_quantity=book_quantity,
            actual_quantity=item_data.actual_quantity,
            difference_quantity=Decimal("0"),
            unit_price=item_data.unit_price or Decimal("0"),
            difference_amount=Decimal("0"),
            status="pending",
            remarks=item_data.remarks,
            created_by=created_by,
            created_by_name=user_name,
            updated_by=created_by,
            updated_by_name=user_name,
        )

    @staticmethod
    async def _next_line_no(tenant_id: int, stocktaking_id: int) -> int:
        """单据内下一个行号：从已有明细的最大行号顺延（撤回后旧行软删，不占号段）。"""
        existing = await StocktakingItem.filter(
            tenant_id=tenant_id,
            stocktaking_id=stocktaking_id,
            deleted_at__isnull=True,
        ).values_list("line_no", flat=True)
        return max((int(v or 0) for v in existing), default=0) + 1

    async def _create_stocktaking_items_internal(
        self,
        tenant_id: int,
        stocktaking: Stocktaking,
        items: List[StocktakingItemCreate],
        created_by: int,
    ) -> List[StocktakingItem]:
        user_info = await self.get_user_info(created_by)
        material_by_id = await _load_document_line_materials(
            tenant_id, [int(it.material_id) for it in items], alive_only=True
        )
        unit_lookup = await _load_unit_name_lookup(tenant_id)
        next_line_no = await self._next_line_no(tenant_id, stocktaking.id)
        created_items: List[StocktakingItem] = []
        for index, item_data in enumerate(items):
            item_data.stocktaking_id = stocktaking.id
            created_items.append(
                await self._create_single_item_record(
                    tenant_id=tenant_id,
                    stocktaking=stocktaking,
                    item_data=item_data,
                    created_by=created_by,
                    user_name=user_info["name"],
                    line_no=item_data.line_no or (next_line_no + index),
                    materials=material_by_id,
                    unit_lookup=unit_lookup,
                )
            )
        return created_items

    async def _update_stocktaking_statistics(
        self,
        tenant_id: int,
        stocktaking_id: int
    ) -> None:
        """
        更新盘点单统计信息
        """
        # 获取所有明细
        items = await StocktakingItem.filter(
            stocktaking_id=stocktaking_id,
            tenant_id=tenant_id,
            deleted_at__isnull=True
        )

        # 统计信息
        total_items = len(items)
        counted_items = sum(1 for item in items if item.status == "counted")
        total_differences = sum(1 for item in items if item.difference_quantity != Decimal("0"))
        total_difference_amount = sum(item.difference_amount for item in items)

        # 更新盘点单
        stocktaking = await Stocktaking.get_or_none(
            id=stocktaking_id,
            tenant_id=tenant_id,
            deleted_at__isnull=True
        )

        if stocktaking:
            stocktaking.total_items = total_items
            stocktaking.counted_items = counted_items
            stocktaking.total_differences = total_differences
            stocktaking.total_difference_amount = total_difference_amount

            # 如果所有明细都已盘点，更新状态为in_progress
            if counted_items == total_items and total_items > 0:
                if stocktaking.status == "draft":
                    stocktaking.status = "in_progress"

            await stocktaking.save()


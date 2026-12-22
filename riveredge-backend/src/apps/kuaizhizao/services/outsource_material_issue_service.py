"""
委外发料业务服务模块

提供委外发料相关的业务逻辑处理。

一张发料单多种物料：发料信息的真源在明细行 OutsourceMaterialIssueItem（同物料不同批号 / 库位拆行），
表头的物料 / 单位 / 仓库 / 库位 / 批号只留首行的兼容值、quantity 是明细合计。库存按行过账；
按物料统计发料数量一律读明细行（services.outsource_issue_lines），不要拿表头当一条发料记录。

根据功能点2.1.10：委外工单管理（核心功能，新增）

Author: Auto (AI Assistant)
Date: 2026-01-16
"""

import uuid
from typing import Any, Dict, List, Optional, Sequence, Tuple

from decimal import Decimal

from tortoise.queryset import Q
from tortoise.transactions import in_transaction
from tortoise import Tortoise

from infra.exceptions.exceptions import NotFoundError, ValidationError, BusinessLogicError

from apps.common.base_service import AppBaseService
from apps.kuaizhizao.models.outsource_order import OutsourceOrder
from apps.kuaizhizao.models.outsource_work_order import (
    OutsourceMaterialIssue,
    OutsourceMaterialIssueItem,
    OutsourceMaterialReturn,
    OutsourceWorkOrder,
)
from apps.kuaizhizao.schemas.outsource_work_order import (
    OutsourceMaterialIssueBatchCreate,
    OutsourceMaterialIssueBatchResponse,
    OutsourceMaterialIssueCreate,
    OutsourceMaterialIssueItemResponse,
    OutsourceMaterialIssueLineCreate,
    OutsourceMaterialIssuePreviewLine,
    OutsourceMaterialIssuePreviewResponse,
    OutsourceMaterialIssueResponse,
)
from apps.kuaizhizao.services.outsource_issue_lines import (
    line_quantity,
    load_lines_by_issue_ids,
    sum_issued_by_material,
    sum_lines_by_material,
)
from apps.kuaizhizao.utils.outsource_work_order_state import apply_outsource_work_order_execution_start
from core.utils.timezone_utils import resolve_business_datetime, today_site_str
from loguru import logger


def _dec(value: Any) -> Decimal:
    return Decimal(str(value if value is not None else 0))


def _clean_text(value: Any, max_len: int) -> Optional[str]:
    """去空白并截断的文本快照；空值归 None。"""
    text = str(value or "").strip()
    if not text:
        return None
    return text[:max_len]


def normalize_issue_serial_numbers(raw: Any) -> Optional[List[str]]:
    """发料行序列号：去空白、去空项；没有返回 None（不过账、不落行）。"""
    if not raw:
        return None
    if isinstance(raw, str):
        raw = [part.strip() for part in raw.split(",")]
    cleaned = [str(s).strip() for s in raw if str(s).strip()]
    return cleaned or None


def issue_header_compat_fields(first_line: Any) -> Dict[str, Any]:
    """表头兼容值：首行的物料 / 单位 / 成本快照 / 仓库 / 库位 / 批号（真源在明细行）。"""
    return {
        "material_id": first_line.material_id,
        "material_code": first_line.material_code,
        "material_name": first_line.material_name,
        "unit": first_line.material_unit,
        "issue_unit_cost": first_line.unit_cost,
        "warehouse_id": first_line.warehouse_id,
        "warehouse_name": first_line.warehouse_name,
        "location_id": first_line.location_id,
        "location_name": first_line.location_name or first_line.location_code,
        "batch_number": first_line.batch_number,
    }


def derive_issue_totals(lines: Sequence[Any]) -> Dict[str, Any]:
    """明细派生的合计：数量合计、行数、单位一致时的单位（表头 quantity 与响应 total_quantity 都用它）。"""
    total = Decimal("0")
    units = set()
    for line in lines:
        total += line_quantity(line)
        unit = str(getattr(line, "material_unit", "") or "").strip()
        if unit:
            units.add(unit)
    return {
        "quantity": total,
        "total_quantity": float(total),
        "total_items": len(lines),
        "quantity_unit": units.pop() if len(units) == 1 else None,
    }


def supplier_snapshot_fields(source: Any) -> Dict[str, Any]:
    """表头供应商快照：随来源委外工单 / 工序委外原样带（id + 编码 + 名称 + 联系人）。"""
    return {
        "supplier_id": getattr(source, "supplier_id", None),
        "supplier_code": _clean_text(getattr(source, "supplier_code", None), 50),
        "supplier_name": _clean_text(getattr(source, "supplier_name", None), 200),
        "supplier_contact": _clean_text(getattr(source, "supplier_contact", None), 100),
        "supplier_phone": _clean_text(getattr(source, "supplier_phone", None), 30),
    }


def resolve_issue_line_material_snapshots(material_by_id: Dict[int, Any]) -> Dict[int, Dict[str, Any]]:
    """物料主数据 → 行快照：规格 / 型号恒取主数据；发料成本取物料当前单位成本，取不到留空（None）。"""
    from apps.kuaicaiwu.services.inventory_cost_service import InventoryCostService
    from apps.kuaizhizao.utils.document_line_material_snapshot import snapshot_from_material

    snapshots: Dict[int, Dict[str, Any]] = {}
    for mid, material in material_by_id.items():
        base = snapshot_from_material(material)
        snapshots[mid] = {
            "material_spec": base.material_spec,
            "material_model": base.material_model,
            "unit_cost": InventoryCostService.resolve_material_unit_cost(material),
        }
    return snapshots


class OutsourceMaterialIssueService(AppBaseService[OutsourceMaterialIssue]):
    """
    委外发料服务类

    处理委外发料相关的所有业务逻辑。
    """

    def __init__(self):
        super().__init__(OutsourceMaterialIssue)

    @staticmethod
    def _attach_lifecycle(
        issue: OutsourceMaterialIssue,
        resp: OutsourceMaterialIssueResponse,
    ) -> OutsourceMaterialIssueResponse:
        from apps.kuaizhizao.services.document_lifecycle_service import (
            get_outsource_material_issue_lifecycle,
        )

        return resp.model_copy(
            update={"lifecycle": get_outsource_material_issue_lifecycle(issue, milestones=[])}
        )

    @classmethod
    def _response_for(
        cls,
        issue: OutsourceMaterialIssue,
        lines: Sequence[OutsourceMaterialIssueItem],
    ) -> OutsourceMaterialIssueResponse:
        """单据响应：明细行真源 + 明细派生的合计 / 行数 / 单位（行缺失时不拿表头顶替）。"""
        resp = OutsourceMaterialIssueResponse.model_validate(issue)
        return cls._attach_lifecycle(
            issue,
            resp.model_copy(
                update={
                    **derive_issue_totals(lines),
                    "items": [OutsourceMaterialIssueItemResponse.model_validate(row) for row in lines],
                }
            ),
        )

    async def create_material_issue(
        self,
        tenant_id: int,
        issue_data: OutsourceMaterialIssueCreate,
        created_by: int,
    ) -> OutsourceMaterialIssueResponse:
        """旧的单行发料请求：生成一张只有一行的发料单（与新接口同一建单口径）。"""
        if not issue_data.outsource_work_order_id:
            raise ValidationError("委外工单ID不能为空")
        result = await self.create_material_issues_batch(
            tenant_id,
            OutsourceMaterialIssueBatchCreate(
                code=issue_data.code,
                outsource_work_order_id=issue_data.outsource_work_order_id,
                outsource_work_order_code=issue_data.outsource_work_order_code,
                issued_at=issue_data.issued_at,
                issued_by=issue_data.issued_by,
                issued_by_name=issue_data.issued_by_name,
                remarks=issue_data.remarks,
                lines=[
                    OutsourceMaterialIssueLineCreate(
                        material_id=issue_data.material_id,
                        material_code=issue_data.material_code,
                        material_name=issue_data.material_name,
                        quantity=issue_data.quantity,
                        unit=issue_data.unit,
                        warehouse_id=issue_data.warehouse_id,
                        warehouse_name=issue_data.warehouse_name,
                        location_id=issue_data.location_id,
                        location_name=issue_data.location_name,
                        batch_number=issue_data.batch_number,
                        serial_numbers=issue_data.serial_numbers,
                    )
                ],
            ),
            created_by,
        )
        return result.issues[0]

    async def create_material_issue_for_outsource_order(
        self,
        tenant_id: int,
        issue_data: OutsourceMaterialIssueCreate,
        *,
        outsource_order,
        created_by: int,
    ) -> OutsourceMaterialIssueResponse:
        """旧的单行工序委外发料请求：生成一张只有一行的发料单。"""
        if issue_data.quantity <= 0:
            raise ValidationError("发料数量必须大于 0")
        result = await self.create_material_issues_batch(
            tenant_id,
            OutsourceMaterialIssueBatchCreate(
                code=issue_data.code,
                outsource_order_id=int(outsource_order.id),
                outsource_order_code=str(outsource_order.code or ""),
                issued_at=issue_data.issued_at,
                issued_by=issue_data.issued_by,
                issued_by_name=issue_data.issued_by_name,
                remarks=issue_data.remarks,
                lines=[
                    OutsourceMaterialIssueLineCreate(
                        material_id=issue_data.material_id,
                        material_code=issue_data.material_code,
                        material_name=issue_data.material_name,
                        quantity=issue_data.quantity,
                        unit=issue_data.unit,
                        warehouse_id=issue_data.warehouse_id,
                        warehouse_name=issue_data.warehouse_name,
                        location_id=issue_data.location_id,
                        location_name=issue_data.location_name,
                        batch_number=issue_data.batch_number,
                        serial_numbers=issue_data.serial_numbers,
                    )
                ],
            ),
            created_by,
        )
        return result.issues[0]

    @staticmethod
    def _should_issue_for_outsource(issue_method: Optional[str], source_type: Optional[str]) -> bool:
        from apps.kuaizhizao.utils.issue_method_resolver import resolve_issue_method, ISSUE_METHOD_NONE

        if (source_type or "").strip() in ("Phantom", "Service"):
            return False
        return resolve_issue_method(issue_method, source_type) != ISSUE_METHOD_NONE

    async def _bom_required_qty(
        self,
        tenant_id: int,
        *,
        product_id: Optional[int],
        required_quantity: Any,
    ) -> Dict[int, Decimal]:
        """产品 BOM 展开后需要发料的子件 {物料ID: 应发数量}；没有已审核 BOM 返回空。"""
        from apps.kuaizhizao.utils.bom_helper import calculate_material_requirements_from_bom

        required_qty = Decimal(str(required_quantity or 0))
        if not product_id or required_qty <= 0:
            return {}
        try:
            reqs = await calculate_material_requirements_from_bom(
                tenant_id=tenant_id,
                material_id=int(product_id),
                required_quantity=required_qty,
                only_approved=True,
                for_kitting_analysis=True,
            )
        except NotFoundError:
            return {}
        required: Dict[int, Decimal] = {}
        for r in reqs:
            if not self._should_issue_for_outsource(
                getattr(r, "issue_method", None),
                getattr(r, "component_type", None),
            ):
                continue
            mid = int(r.component_id)
            qty = Decimal(str(r.net_requirement or r.gross_requirement or 0))
            required[mid] = required.get(mid, Decimal("0")) + qty
        return required

    async def _bom_required_qty_for_outsource_order(
        self,
        tenant_id: int,
        outsource_order,
    ) -> Dict[int, Decimal]:
        from apps.kuaizhizao.models.work_order import WorkOrder

        work_order = await WorkOrder.filter(
            tenant_id=tenant_id,
            id=int(outsource_order.work_order_id),
            deleted_at__isnull=True,
        ).first()
        if not work_order:
            return {}
        return await self._bom_required_qty(
            tenant_id,
            product_id=work_order.product_id,
            required_quantity=outsource_order.outsource_quantity,
        )

    async def _bom_required_qty_by_material(
        self,
        tenant_id: int,
        outsource_work_order: OutsourceWorkOrder,
    ) -> Dict[int, Decimal]:
        return await self._bom_required_qty(
            tenant_id,
            product_id=outsource_work_order.product_id,
            required_quantity=outsource_work_order.quantity,
        )

    async def _net_issued_qty_by_outsource_order(
        self,
        tenant_id: int,
        outsource_order_id: int,
    ) -> Dict[int, Decimal]:
        """工序委外单下各物料的已发数量（读发料明细行）。"""
        return await sum_issued_by_material(tenant_id, outsource_order_id=outsource_order_id)

    async def _net_issued_qty_by_material(
        self,
        tenant_id: int,
        outsource_work_order_id: int,
    ) -> Dict[int, Decimal]:
        """按物料净发数量：已发 − 已退（退料后可再发），已发读发料明细行。"""
        issued = await sum_issued_by_material(
            tenant_id, outsource_work_order_id=outsource_work_order_id
        )
        returns = await OutsourceMaterialReturn.filter(
            tenant_id=tenant_id,
            outsource_work_order_id=outsource_work_order_id,
            deleted_at__isnull=True,
            status="completed",
        ).all()
        net = dict(issued)
        for row in returns:
            mid = int(row.material_id)
            net[mid] = net.get(mid, Decimal("0")) - _dec(row.quantity)
        return {mid: max(Decimal("0"), qty) for mid, qty in net.items()}

    async def _assert_within_bom_pending(
        self,
        *,
        required_map: Dict[int, Decimal],
        net_issued: Dict[int, Decimal],
        requested_by_material: Dict[int, Decimal],
        labels: Dict[int, str],
    ) -> None:
        """BOM 内物料硬卡待发上限（一次请求里同物料多行合并后比较）；BOM 外手工行不按配方卡（仍受库存扣减约束）。"""
        for mid, requested in requested_by_material.items():
            required = required_map.get(int(mid))
            if required is None:
                continue
            issued = net_issued.get(int(mid), Decimal("0"))
            pending = max(Decimal("0"), required - issued)
            if requested > pending:
                raise ValidationError(
                    f"物料 {labels.get(int(mid), mid)} 发料数量 {requested} 不能超过待发数量 {pending}"
                )

    async def _next_issue_code(self, tenant_id: int) -> str:
        today = today_site_str()
        existing_codes = await OutsourceMaterialIssue.filter(
            tenant_id=tenant_id,
            code__startswith=f"OWI-{today}",
            deleted_at__isnull=True,
        ).order_by("-code").limit(1).values_list("code", flat=True)
        if existing_codes:
            tail = existing_codes[0].split("-")[-1]
            seq = int(tail) if tail.isdigit() else 0
            return f"OWI-{today}-{seq + 1:04d}"
        return f"OWI-{today}-0001"

    async def _build_issue_lines(
        self,
        tenant_id: int,
        lines: Sequence[OutsourceMaterialIssueLineCreate],
        *,
        default_warehouse_id: Optional[int],
        default_warehouse_name: Optional[str],
        require_line_warehouse: bool,
    ) -> Tuple[List[OutsourceMaterialIssueItem], Dict[int, Any]]:
        """请求明细 → 发料明细行实例（未落库）与行上用到的物料。

        工单委外发料每行必须选仓库；工序委外发料行上没选仓库时按物料默认仓解析（既有口径）。
        规格 / 型号 / 发料成本取物料主数据；库位按（仓库, 库位）缓存，同仓同库位的多行只解析一次。
        """
        from apps.kuaizhizao.services.warehouse_service import (
            _load_active_warehouses_by_ids,
            _load_document_line_materials,
            _resolve_line_location_pair,
            _warehouse_name_from_loaded,
        )
        from apps.kuaizhizao.utils.production_line_fields import finalize_production_lines

        for line in lines:
            if Decimal(str(line.quantity)) <= 0:
                raise ValidationError("发料数量必须大于 0")

        drafts: List[Dict[str, Any]] = []
        for line in lines:
            label = str(line.material_code or line.material_name or line.material_id)
            wh_id = line.warehouse_id or default_warehouse_id
            wh_name = line.warehouse_name or default_warehouse_name
            if not wh_id or int(wh_id) <= 0:
                if require_line_warehouse:
                    raise ValidationError(f"物料 {label} 须指定出库仓库")
                from apps.kuaizhizao.services.warehouse_wo_outsource_pull_service import (
                    _resolve_material_warehouse,
                )

                wh_id, wh_name = await _resolve_material_warehouse(
                    tenant_id, int(line.material_id), label
                )
            drafts.append(
                {
                    "line": line,
                    "label": label,
                    "warehouse_id": int(wh_id),
                    "warehouse_name": wh_name,
                }
            )

        material_by_id = await _load_document_line_materials(
            tenant_id, [int(draft["line"].material_id) for draft in drafts], alive_only=True
        )
        for draft in drafts:
            if int(draft["line"].material_id) not in material_by_id:
                raise NotFoundError(f"物料不存在: {draft['line'].material_id}")
        wh_by_id = await _load_active_warehouses_by_ids(
            tenant_id, [draft["warehouse_id"] for draft in drafts]
        )
        for draft in drafts:
            draft["warehouse_name"] = _warehouse_name_from_loaded(
                wh_by_id, draft["warehouse_id"], draft["warehouse_name"]
            )
        material_snapshots = resolve_issue_line_material_snapshots(material_by_id)

        location_cache: Dict[Tuple[int, int], Tuple[Optional[int], Optional[str]]] = {}
        rows: List[OutsourceMaterialIssueItem] = []
        for draft in drafts:
            line: OutsourceMaterialIssueLineCreate = draft["line"]
            snapshot = material_snapshots[int(line.material_id)]
            cache_key = (draft["warehouse_id"], int(line.location_id or 0))
            if cache_key not in location_cache:
                location_cache[cache_key] = await _resolve_line_location_pair(
                    tenant_id,
                    warehouse_id=draft["warehouse_id"],
                    location_id=line.location_id,
                    location_code=line.location_code or line.location_name,
                    material_label=draft["label"],
                    direction_label="出库",
                )
            location_id, location_code = location_cache[cache_key]
            rows.append(
                OutsourceMaterialIssueItem(
                    tenant_id=tenant_id,
                    line_no=line.line_no,
                    material_id=int(line.material_id),
                    material_code=str(line.material_code).strip(),
                    material_name=str(line.material_name).strip(),
                    material_spec=snapshot["material_spec"],
                    material_model=snapshot["material_model"],
                    material_unit=str(line.unit).strip(),
                    quantity=Decimal(str(line.quantity)),
                    unit_cost=snapshot["unit_cost"],
                    aux_quantity=line.aux_quantity,
                    aux_unit=_clean_text(line.aux_unit, 20),
                    unit_conversion_rate=line.unit_conversion_rate,
                    warehouse_id=draft["warehouse_id"],
                    warehouse_name=draft["warehouse_name"],
                    location_id=location_id,
                    location_code=location_code,
                    location_name=None,
                    batch_number=_clean_text(line.batch_number, 100),
                    production_date=line.production_date,
                    expiry_date=line.expiry_date,
                    serial_numbers=normalize_issue_serial_numbers(line.serial_numbers) or None,
                    notes=str(line.notes or "").strip() or None,
                )
            )

        # 行号、批次日期快照（带批号没给日期的行按批号档案补）
        await finalize_production_lines(
            tenant_id, rows, requested_line_nos=[line.line_no for line in lines]
        )

        # 库位名称快照：同一次发料里出现的库位一次查出
        location_ids = sorted({int(row.location_id) for row in rows if row.location_id})
        if location_ids:
            from apps.master_data.models.warehouse import StorageLocation

            names = {
                int(row["id"]): str(row["name"] or "").strip()
                for row in await StorageLocation.filter(
                    tenant_id=tenant_id, id__in=location_ids, deleted_at__isnull=True
                ).values("id", "name")
            }
            for row in rows:
                row.location_name = names.get(int(row.location_id or 0)) or None
        return rows, material_by_id

    async def create_material_issues_batch(
        self,
        tenant_id: int,
        batch_data: OutsourceMaterialIssueBatchCreate,
        created_by: int,
    ) -> OutsourceMaterialIssueBatchResponse:
        """批量发料：生成一张发料单，lines 一行一物料（同物料不同批号 / 库位拆行），库存按行过账。"""
        if not batch_data.lines:
            raise ValidationError("请至少填写一条发料明细")

        has_owo = bool(batch_data.outsource_work_order_id)
        has_oo = bool(batch_data.outsource_order_id)
        if has_owo and has_oo:
            raise ValidationError("委外工单与工序委外单只能二选一")
        if not has_owo and not has_oo:
            raise ValidationError("委外工单ID不能为空")

        user_info = await self.get_user_info(created_by)
        response: Optional[OutsourceMaterialIssueResponse] = None

        async with in_transaction():
            conn = Tortoise.get_connection("default")
            await conn.execute_query("SET LOCAL lock_timeout = '8000'")
            # 锁来源单据：待发上限按「已发 + 本次」比较，并发发料串行，避免双发
            if has_owo:
                owo = await OutsourceWorkOrder.filter(
                    tenant_id=tenant_id,
                    id=batch_data.outsource_work_order_id,
                    deleted_at__isnull=True,
                ).select_for_update().first()
                if not owo:
                    raise NotFoundError(f"委外工单ID {batch_data.outsource_work_order_id} 不存在")

                from apps.kuaizhizao.services.document_action_policy.outsource_work_order import (
                    assert_outsource_work_order_capability,
                )

                assert_outsource_work_order_capability(owo, "push_outsource_issue")
                source_fields = {
                    "outsource_work_order_id": int(owo.id),
                    "outsource_work_order_code": str(owo.code or ""),
                }
                supplier_fields = supplier_snapshot_fields(owo)
                # 台账行的工单号沿用既有口径：记委外工单
                posting_work_order = {
                    "work_order_id": int(owo.id),
                    "work_order_code": str(owo.code or ""),
                }
            else:
                oo = await OutsourceOrder.filter(
                    tenant_id=tenant_id,
                    id=batch_data.outsource_order_id,
                    deleted_at__isnull=True,
                ).select_for_update().first()
                if not oo:
                    raise NotFoundError(f"工序委外单不存在: {batch_data.outsource_order_id}")

                from apps.kuaizhizao.services.document_action_policy.outsource_order import (
                    assert_outsource_order_push_issue,
                )

                assert_outsource_order_push_issue(oo)
                supplier_fields = supplier_snapshot_fields(oo)
                source_fields = {
                    "outsource_order_id": int(oo.id),
                    "outsource_order_code": str(oo.code or ""),
                }
                from apps.kuaizhizao.models.work_order import WorkOrder

                work_order = await WorkOrder.filter(
                    tenant_id=tenant_id,
                    id=int(oo.work_order_id),
                    deleted_at__isnull=True,
                ).first()
                if not work_order:
                    raise NotFoundError("工单不存在")
                posting_work_order = {
                    "work_order_id": int(work_order.id),
                    "work_order_code": str(work_order.code or ""),
                }

            line_rows, material_by_id = await self._build_issue_lines(
                tenant_id,
                batch_data.lines,
                default_warehouse_id=batch_data.warehouse_id,
                default_warehouse_name=batch_data.warehouse_name,
                require_line_warehouse=has_owo,
            )

            requested_by_material = sum_lines_by_material(line_rows)
            labels = {int(row.material_id): str(row.material_name or row.material_code or row.material_id) for row in line_rows}
            if has_owo:
                await self._assert_within_bom_pending(
                    required_map=await self._bom_required_qty_by_material(tenant_id, owo),
                    net_issued=await self._net_issued_qty_by_material(tenant_id, int(owo.id)),
                    requested_by_material=requested_by_material,
                    labels=labels,
                )
            else:
                await self._assert_within_bom_pending(
                    required_map=await self._bom_required_qty_for_outsource_order(tenant_id, oo),
                    net_issued=await self._net_issued_qty_by_outsource_order(tenant_id, int(oo.id)),
                    requested_by_material=requested_by_material,
                    labels=labels,
                )

            code = _clean_text(batch_data.code, 50)
            if code:
                existing = await OutsourceMaterialIssue.filter(
                    tenant_id=tenant_id,
                    code=code,
                    deleted_at__isnull=True,
                ).first()
                if existing:
                    raise ValidationError(f"委外发料单编码 {code} 已存在")
            else:
                code = await self._next_issue_code(tenant_id)

            now = resolve_business_datetime(batch_data.issued_at)
            issued_by = (
                int(batch_data.issued_by)
                if getattr(batch_data, "issued_by", None) and int(batch_data.issued_by) > 0
                else created_by
            )
            issued_by_name = (
                str(getattr(batch_data, "issued_by_name", None) or "").strip() or user_info["name"]
            )
            department = {"department_id": None, "department_name": None}
            if batch_data.department_id:
                from apps.kuaizhizao.utils.document_staff_snapshot import snapshot_department_field

                department = await snapshot_department_field(batch_data.department_id)

            totals = derive_issue_totals(line_rows)
            material_issue = await OutsourceMaterialIssue.create(
                tenant_id=tenant_id,
                uuid=str(uuid.uuid4()),
                code=code,
                **source_fields,
                **issue_header_compat_fields(line_rows[0]),
                quantity=totals["quantity"],
                **supplier_fields,
                department_id=department["department_id"],
                department_name=department["department_name"],
                status="completed",
                issued_at=now,
                issued_by=issued_by,
                issued_by_name=issued_by_name,
                remarks=batch_data.remarks,
                attachments=batch_data.attachments,
                created_by=created_by,
                created_by_name=user_info["name"],
            )
            for row in line_rows:
                row.issue_id = int(material_issue.id)
            await OutsourceMaterialIssueItem.bulk_create(line_rows)
            # bulk_create 不回填自增主键：按单据重取一次行（过账幂等键与响应用行 ID）
            saved_rows = await OutsourceMaterialIssueItem.filter(
                tenant_id=tenant_id, issue_id=int(material_issue.id), deleted_at__isnull=True
            ).order_by("line_no", "id").all()

            if has_owo:
                owo.issued_quantity = _dec(owo.issued_quantity) + totals["quantity"]
                apply_outsource_work_order_execution_start(owo, now=now)
                await owo.save()

            logger.info(f"创建委外发料单成功: {code}，明细 {len(saved_rows)} 行")

            # 库存按行扣减，与发料单创建同事务（来源单据行锁串行），中途失败整体回滚
            from apps.kuaizhizao.services.inventory_service import InventoryService
            from apps.kuaizhizao.services.warehouse_service import (
                _convert_line_to_posting_quantities,
                _inventory_posting_call_kwargs,
            )

            for row in saved_rows:
                posting = _convert_line_to_posting_quantities(
                    quantity=row.quantity,
                    material_unit=row.material_unit,
                    material=material_by_id.get(int(row.material_id)),
                    item=row,
                )
                await InventoryService._decrease_stock_no_atomic(
                    tenant_id=tenant_id,
                    material_id=int(row.material_id),
                    **_inventory_posting_call_kwargs(posting),
                    warehouse_id=row.warehouse_id,
                    batch_no=row.batch_number or None,
                    serial_nos=list(row.serial_numbers) if row.serial_numbers else None,
                    source_type="outsource_material_issue",
                    source_doc_id=int(material_issue.id),
                    source_doc_code=code,
                    movement_type="outsource_issue",
                    from_warehouse_id=row.warehouse_id,
                    from_warehouse_name=row.warehouse_name,
                    **posting_work_order,
                    operator_id=created_by,
                    operator_name=user_info["name"],
                    **InventoryService.location_kwargs_from_line_item(row),
                    location_scoped=InventoryService.line_item_location_scoped(row),
                    idempotency_key=f"outsource_material_issue:{material_issue.id}:dec:{row.id}",
                )

            await material_issue.refresh_from_db()
            response = self._response_for(material_issue, saved_rows)

        if response is None:
            raise BusinessLogicError("委外发料创建失败")
        return OutsourceMaterialIssueBatchResponse(created_count=1, issues=[response])

    async def get_issue_preview(
        self,
        tenant_id: int,
        outsource_work_order_id: int,
    ) -> OutsourceMaterialIssuePreviewResponse:
        """根据委外工单产品 BOM 生成待发料明细预览。"""
        from apps.kuaizhizao.utils.inventory_helper import batch_get_material_inventory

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

        assert_outsource_work_order_capability(owo, "push_outsource_issue")

        message: Optional[str] = None
        reqs = await self._bom_issue_requirements(owo)
        if reqs is None:
            reqs = []
            message = "未找到已审核的产品 BOM，可在发料页手动选择物料"

        issued_map = await self._net_issued_qty_by_material(tenant_id, outsource_work_order_id)

        mat_ids = [int(r.component_id) for r in reqs]
        inv_map = await batch_get_material_inventory(tenant_id, mat_ids)

        # BOM 中同一物料可能出现在多行。保存校验按物料汇总应发后再减净已发，
        # 预览必须沿用同一口径；否则每条重复 BOM 行都各减一次已发，待发量会虚高。
        req_by_material: Dict[int, Dict[str, Any]] = {}
        for r in reqs:
            mid = int(r.component_id)
            qty = Decimal(str(r.net_requirement or r.gross_requirement or 0))
            bucket = req_by_material.setdefault(
                mid,
                {
                    "required": Decimal("0"),
                    "component_code": "",
                    "component_name": "",
                    "unit": "",
                    "issue_method": None,
                },
            )
            bucket["required"] += qty
            if not bucket["component_code"]:
                bucket["component_code"] = r.component_code or ""
            if not bucket["component_name"]:
                bucket["component_name"] = r.component_name or ""
            if not bucket["unit"]:
                bucket["unit"] = r.unit or ""
            if not bucket["issue_method"]:
                bucket["issue_method"] = getattr(r, "issue_method", None)

        lines: List[OutsourceMaterialIssuePreviewLine] = []
        for mid, req_row in req_by_material.items():
            required = Decimal(str(req_row["required"] or 0))
            issued = Decimal(str(issued_map.get(mid, 0)))
            pending = max(Decimal("0"), required - issued)
            inv_row = inv_map.get(mid) or {}
            available = Decimal(str(inv_row.get("available_quantity") or 0))
            lines.append(
                OutsourceMaterialIssuePreviewLine(
                    material_id=mid,
                    material_code=str(req_row["component_code"] or ""),
                    material_name=str(req_row["component_name"] or ""),
                    unit=str(req_row["unit"] or ""),
                    required_quantity=required,
                    issued_quantity=issued,
                    pending_quantity=pending,
                    available_quantity=available,
                    issue_method=str(req_row["issue_method"] or "pick"),
                )
            )

        if not lines and not message:
            message = "BOM 中无需要发料的子件，可在发料页手动选择物料"

        return OutsourceMaterialIssuePreviewResponse(
            outsource_work_order_id=owo.id,
            outsource_work_order_code=owo.code,
            product_name=owo.product_name,
            supplier_code=str(owo.supplier_code or "") or None,
            supplier_name=str(owo.supplier_name or "") or None,
            planned_start_date=owo.planned_start_date,
            planned_end_date=owo.planned_end_date,
            quantity=owo.quantity or Decimal("0"),
            lines=lines,
            message=message,
            allow_manual_lines=True,
        )
    async def _bom_issue_requirements(self, owo: OutsourceWorkOrder):
        """委外工单产品 BOM 里需要发料的子件；没有已审核 BOM 返回 None。"""
        from apps.kuaizhizao.utils.bom_helper import calculate_material_requirements_from_bom

        try:
            reqs = await calculate_material_requirements_from_bom(
                tenant_id=int(owo.tenant_id),
                material_id=owo.product_id,
                required_quantity=owo.quantity or Decimal("0"),
                only_approved=True,
                for_kitting_analysis=True,
            )
        except NotFoundError:
            return None
        return [
            r
            for r in reqs
            if self._should_issue_for_outsource(
                getattr(r, "issue_method", None),
                getattr(r, "component_type", None),
            )
        ]

    async def _normalize_legacy_draft_issues(
        self, issues: List[OutsourceMaterialIssue]
    ) -> None:
        """历史数据：创建时已扣库存但状态仍为 draft，补写为 completed。"""
        for issue in issues:
            if issue.status != "draft":
                continue
            issue.status = "completed"
            if not issue.issued_at:
                issue.issued_at = issue.created_at or resolve_business_datetime()
            if not issue.issued_by:
                issue.issued_by = issue.created_by
            if not issue.issued_by_name:
                issue.issued_by_name = issue.created_by_name
            await issue.save()
            logger.info(f"补写委外发料单状态 draft->completed: {issue.code}")

    async def _issue_ids_matching_line_keyword(self, tenant_id: int, keyword: str) -> List[int]:
        """明细物料编码 / 名称命中关键词的发料单（表头物料只是首行兼容值，不能只搜表头）。"""
        return [
            int(v)
            for v in await OutsourceMaterialIssueItem.filter(
                tenant_id=tenant_id,
                deleted_at__isnull=True,
            )
            .filter(Q(material_code__icontains=keyword) | Q(material_name__icontains=keyword))
            .values_list("issue_id", flat=True)
        ]

    async def list_material_issues(
        self,
        tenant_id: int,
        skip: int = 0,
        limit: int = 100,
        outsource_work_order_id: Optional[int] = None,
        status: Optional[str] = None,
        status_in: Optional[str] = None,
        keyword: Optional[str] = None,
    ) -> List[OutsourceMaterialIssueResponse]:
        """
        获取委外发料单列表（每张带明细行与明细派生的合计）

        Args:
            tenant_id: 组织ID
            skip: 跳过数量
            limit: 限制数量
            outsource_work_order_id: 委外工单ID筛选
            status: 状态筛选
            keyword: 关键词搜索（单号 / 来源单号 / 明细物料编码与名称）

        Returns:
            List[OutsourceMaterialIssueResponse]: 委外发料单列表
        """
        query = Q(tenant_id=tenant_id, deleted_at__isnull=True)

        if outsource_work_order_id:
            query &= Q(outsource_work_order_id=outsource_work_order_id)
        from core.utils.list_query_csv import resolve_single_or_in

        status_values = resolve_single_or_in(status, status_in)
        if len(status_values) == 1:
            query &= Q(status=status_values[0])
        elif len(status_values) > 1:
            query &= Q(status__in=status_values)
        kw = (keyword or "").strip()
        if kw:
            matched_issue_ids = await self._issue_ids_matching_line_keyword(tenant_id, kw)
            query &= (
                Q(code__icontains=kw)
                | Q(outsource_work_order_code__icontains=kw)
                | Q(outsource_order_code__icontains=kw)
                | Q(id__in=matched_issue_ids or [-1])
            )

        issues = await OutsourceMaterialIssue.filter(query).order_by("-created_at").offset(skip).limit(limit).all()

        await self._normalize_legacy_draft_issues(issues)

        lines_by_issue = await load_lines_by_issue_ids(
            tenant_id, [int(issue.id) for issue in issues]
        )
        return [
            self._response_for(issue, lines_by_issue.get(int(issue.id), []))
            for issue in issues
        ]

    async def get_material_issue(
        self,
        tenant_id: int,
        issue_id: int,
    ) -> OutsourceMaterialIssueResponse:
        """
        获取委外发料单详情（带明细行）

        Args:
            tenant_id: 组织ID
            issue_id: 委外发料单ID

        Returns:
            OutsourceMaterialIssueResponse: 委外发料单信息

        Raises:
            NotFoundError: 委外发料单不存在
        """
        issue = await OutsourceMaterialIssue.filter(
            tenant_id=tenant_id,
            id=issue_id,
            deleted_at__isnull=True
        ).first()

        if not issue:
            raise NotFoundError(f"委外发料单ID {issue_id} 不存在")

        await self._normalize_legacy_draft_issues([issue])

        lines_by_issue = await load_lines_by_issue_ids(tenant_id, [int(issue.id)])
        return self._response_for(issue, lines_by_issue.get(int(issue.id), []))

    async def complete_material_issue(
        self,
        tenant_id: int,
        issue_id: int,
        completed_by: int
    ) -> OutsourceMaterialIssueResponse:
        """
        完成委外发料（草稿单据更新状态为 completed，记录发料人和各行发料成本快照）

        Args:
            tenant_id: 组织ID
            issue_id: 委外发料单ID
            completed_by: 完成人ID

        Returns:
            OutsourceMaterialIssueResponse: 更新后的委外发料单信息

        Raises:
            NotFoundError: 委外发料单不存在
        """
        issue = await OutsourceMaterialIssue.filter(
            tenant_id=tenant_id,
            id=issue_id,
            deleted_at__isnull=True
        ).first()

        if not issue:
            raise NotFoundError(f"委外发料单ID {issue_id} 不存在")

        if issue.status == "completed":
            raise BusinessLogicError("委外发料单已完成，不能重复完成")

        # 获取完成人信息
        user_info = await self.get_user_info(completed_by)

        from apps.kuaicaiwu.services.inventory_cost_service import InventoryCostService
        from apps.kuaizhizao.services.warehouse_service import _load_document_line_materials

        lines = await OutsourceMaterialIssueItem.filter(
            tenant_id=tenant_id, issue_id=issue.id, deleted_at__isnull=True
        ).order_by("line_no", "id").all()
        material_by_id = await _load_document_line_materials(
            tenant_id, [int(row.material_id) for row in lines], alive_only=False
        )
        snapshots = resolve_issue_line_material_snapshots(material_by_id)
        for row in lines:
            row.unit_cost = snapshots.get(int(row.material_id), {}).get("unit_cost")
            await row.save(update_fields=["unit_cost", "updated_at"])

        # 更新状态；保留建单手填的 issued_at，未填保持空（禁止用此刻冒充制单日）
        issue.status = "completed"
        issue.issued_by = completed_by
        issue.issued_by_name = user_info["name"]
        issue.issue_unit_cost = lines[0].unit_cost if lines else None
        issue.updated_by = completed_by
        issue.updated_by_name = user_info["name"]
        await issue.save()

        logger.info(f"完成委外发料单: {issue.code}")

        await issue.refresh_from_db()
        return self._response_for(issue, lines)
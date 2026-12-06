"""成品 / 半成品入库明细行的建单收尾（写路径真源）：行号、行仓库、行工单、生产日期、批次日期快照。

成品 / 半成品入库有多个建单入口（手工空白建单、编辑保存、工单取单、工单一键入库、入库通知通知仓库、
成品检验取单），各入口构造完模型实例、bulk_create / create 之前统一走这里，避免逐个入口各写一套：

- 行仓库：行上没给时跟随表头仓库（表头仓库是单据的默认仓）；落库后行仓库是唯一真源，确认入库 / 撤回只认行仓库；
- 行工单：行上没给时跟随表头工单；
- 生产日期：行上没记时取单据日期（自制品入库，生产日期即入库日）；
- 行号、规格、批次日期快照：与领料 / 退料同一套（production_line_fields.finalize_production_lines）。
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Optional, Sequence, Tuple

from apps.kuaizhizao.utils.production_line_fields import finalize_production_lines
from infra.exceptions.exceptions import ValidationError


def resolve_document_site_date(value: Any) -> Optional[date]:
    """单据日期（入库日期）的站点日历日；接受 datetime / date / ISO 字符串，没填返回 None。"""
    from core.utils.timezone_utils import resolve_business_datetime, to_site_date

    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if len(text) == 10:
            return date.fromisoformat(text)
        value = datetime.fromisoformat(text.replace("Z", "+00:00").replace("z", "+00:00"))
    if isinstance(value, datetime):
        return to_site_date(resolve_business_datetime(value))
    if isinstance(value, date):
        return value
    raise ValidationError(f"单据日期格式无效: {value!r}")


def apply_receipt_line_warehouse(
    row: Any,
    *,
    header_warehouse_id: Optional[int],
    header_warehouse_name: Optional[str],
    material_label: str = "",
) -> None:
    """行上没给仓库时跟随表头仓库（表头仓库是单据的默认仓）；表头也没有 warehouse 时直接报错（过账必须有行仓库）。"""
    if int(getattr(row, "warehouse_id", 0) or 0) > 0:
        return
    if not header_warehouse_id or int(header_warehouse_id) <= 0:
        raise ValidationError(
            f"无法确定入库仓库：物料 {material_label or '…'}，请为入库明细指定行仓库，或为入库单指定表头仓库"
        )
    row.warehouse_id = int(header_warehouse_id)
    if not str(getattr(row, "warehouse_name", None) or "").strip():
        row.warehouse_name = header_warehouse_name


def apply_receipt_line_work_order(
    row: Any,
    *,
    header_work_order_id: Optional[int],
    header_work_order_code: Optional[str],
) -> None:
    """行上没给工单时跟随表头工单（空白建单可整单无工单）。"""
    header_code = str(header_work_order_code or "").strip() or None
    line_wo_id = int(getattr(row, "work_order_id", 0) or 0)
    if line_wo_id <= 0 and header_work_order_id and int(header_work_order_id) > 0:
        line_wo_id = int(header_work_order_id)
        row.work_order_id = line_wo_id
    if line_wo_id > 0 and not str(getattr(row, "work_order_code", None) or "").strip():
        row.work_order_code = header_code


def apply_receipt_line_production_date(row: Any, *, document_date: Optional[date]) -> None:
    """行上没记生产日期时取单据日期（自制品入库：生产日期即入库日）。"""
    if getattr(row, "production_date", None) is None and document_date is not None:
        row.production_date = document_date


def apply_receipt_line_expiry(row: Any, material: Any, *, document_date: Optional[date] = None) -> None:
    """有效期没填：按物料保质期 + 行生产日期（行没有时取单据日期）推算；手录的有效期不动。"""
    if getattr(row, "expiry_date", None) is not None or material is None:
        return
    from apps.master_data.services.material_batch_service import MaterialBatchService

    production_date = getattr(row, "production_date", None) or document_date
    if production_date is None:
        return
    row.expiry_date = MaterialBatchService.resolve_inbound_item_expiry_date(
        material=material,
        production_date=production_date,
        explicit_expiry=None,
    )


async def finalize_production_receipt_lines(
    tenant_id: int,
    rows: Sequence[Any],
    *,
    requested_line_nos: Optional[Sequence[Any]] = None,
    header_warehouse: Tuple[Optional[int], Optional[str]] = (None, None),
    header_work_order: Tuple[Optional[int], Optional[str]] = (None, None),
    document_date: Optional[date] = None,
) -> None:
    """直接改明细模型实例（落库之前调用）：行仓库 → 行工单 → 生产日期 → 行号 / 规格 / 批次日期快照。"""
    if not rows:
        return
    for row in rows:
        label = str(
            getattr(row, "material_name", None) or getattr(row, "material_code", None) or ""
        )
        apply_receipt_line_warehouse(
            row,
            header_warehouse_id=header_warehouse[0],
            header_warehouse_name=header_warehouse[1],
            material_label=label,
        )
        apply_receipt_line_work_order(
            row,
            header_work_order_id=header_work_order[0],
            header_work_order_code=header_work_order[1],
        )
        apply_receipt_line_production_date(row, document_date=document_date)
    # 仓库 id 与名称成对：行上仓库不是从表头继承来的、名称又没给时，名称取仓库主数据（同仓只查一次）
    name_cache: dict[int, str] = {}
    for row in rows:
        if str(getattr(row, "warehouse_name", None) or "").strip():
            continue
        warehouse_id = int(getattr(row, "warehouse_id", 0) or 0)
        if warehouse_id <= 0:
            continue
        if warehouse_id not in name_cache:
            from apps.kuaizhizao.services.warehouse_service import _resolve_warehouse_name_by_id

            name_cache[warehouse_id] = await _resolve_warehouse_name_by_id(tenant_id, warehouse_id, None)
        row.warehouse_name = name_cache[warehouse_id]
    await finalize_production_lines(tenant_id, rows, requested_line_nos=requested_line_nos)


async def resolve_production_receipt_department(receipt_data: Any, *, created_by: Any) -> dict:
    """成品 / 半成品入库单的经办部门（id + 名称快照）。

    请求体带了部门：名称以部门主数据为准（传空即清空）；没带取入库人所在部门，入库人没填或没有部门时取制单人所在部门。
    """
    from apps.kuaizhizao.utils.document_staff_snapshot import (
        resolve_department_snapshot,
        snapshot_department_field,
    )

    fields_set = set(getattr(receipt_data, "model_fields_set", set()) or set())
    if "department_id" in fields_set or "department_name" in fields_set:
        return await snapshot_department_field(getattr(receipt_data, "department_id", None))
    return await resolve_department_snapshot(
        department_id=None,
        staff_user_id=getattr(receipt_data, "receiver_id", None),
        fallback_user_id=created_by,
    )


async def resolve_receipt_confirm_item_update(
    tenant_id: int,
    item_data: Any,
    *,
    current_item: Any,
    header_warehouse_id: Optional[int],
) -> dict:
    """确认入库时明细行的更新字段（成品 / 半成品入库共用）。

    - 行仓库：确认体带了就落行上（行仓库是过账真源），名称以仓库主数据为准；
    - 库位：编码取库位主数据并校验归属本仓，不写「库位{id}」占位；
    - 批号：换了批号，生产日期 / 有效期跟着新批号档案走；批号没动只给仍为空的补档案值
      （确认弹窗会把行上已有的批号原样回传，不能因此冲掉建单时手录的日期）；
    - 确认时手录的生产日期、有效期优先。
    """
    from apps.kuaizhizao.services.warehouse_service import (
        _resolve_line_location_pair,
        _resolve_warehouse_name_by_id,
    )
    from apps.kuaizhizao.utils.assembly_line_fields import batch_date_pair

    item_update: dict = {}
    if getattr(item_data, "warehouse_id", None):
        item_update["warehouse_id"] = int(item_data.warehouse_id)
        item_update["warehouse_name"] = (
            str(getattr(item_data, "warehouse_name", None) or "").strip()
            or await _resolve_warehouse_name_by_id(tenant_id, item_data.warehouse_id, None)
        )

    material_label = (
        getattr(current_item, "material_name", None)
        or getattr(current_item, "material_code", None)
        or "未知物料"
    )
    if getattr(item_data, "location_id", None):
        _, location_code = await _resolve_line_location_pair(
            tenant_id,
            warehouse_id=(
                item_update.get("warehouse_id")
                or getattr(current_item, "warehouse_id", None)
                or header_warehouse_id
            ),
            location_id=item_data.location_id,
            location_code=None,
            material_label=material_label,
            direction_label="入库",
        )
        item_update["location_id"] = int(item_data.location_id)
        item_update["location_code"] = location_code

    confirmed_batch = str(getattr(item_data, "batch_number", None) or "").strip()
    if confirmed_batch:
        item_update["batch_number"] = confirmed_batch
        if current_item is not None:
            current_batch = str(getattr(current_item, "batch_number", None) or "").strip()
            archive_dates = await batch_date_pair(
                tenant_id, int(current_item.material_id), confirmed_batch
            )
            if confirmed_batch != current_batch:
                # 换了批号：生产日期 / 有效期跟着新批号走（档案里没有就清空）
                item_update["production_date"], item_update["expiry_date"] = archive_dates
            elif archive_dates != (None, None):
                # 批号没动：行上的日期可能是建单时手录的，不动；只给仍为空的补档案值
                if archive_dates[0] and not getattr(current_item, "production_date", None):
                    item_update["production_date"] = archive_dates[0]
                if archive_dates[1] and not getattr(current_item, "expiry_date", None):
                    item_update["expiry_date"] = archive_dates[1]
    if getattr(item_data, "manufacturing_date", None):
        # 确认时手录的生产日期优先于批号档案快照
        item_update["production_date"] = item_data.manufacturing_date.date()
    raw_expiry = getattr(item_data, "expiry_date", None)
    if raw_expiry:
        item_update["expiry_date"] = raw_expiry.date() if isinstance(raw_expiry, datetime) else raw_expiry
    return item_update


def resolve_receipt_posting_warehouse(item: Any) -> int:
    """入库过账 / 撤回冲减用的行仓库：行仓库是唯一真源，没有就不允许过账（不回退读表头）。"""
    wh_id = int(getattr(item, "warehouse_id", 0) or 0)
    if wh_id <= 0:
        label = getattr(item, "material_name", None) or getattr(item, "material_code", None) or ""
        raise ValidationError(
            f"无法确定入库仓库：物料 {label}，请为入库明细指定行仓库，或为入库单指定表头仓库后重新保存"
        )
    return wh_id

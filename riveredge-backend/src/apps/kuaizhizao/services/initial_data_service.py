"""
期初数据导入服务模块

提供期初数据导入的业务逻辑处理，包括期初库存、在制品、应收应付的导入。

Author: Luigi Lu
Date: 2026-01-15
"""

from typing import List, Optional, Dict, Any, Sequence
from datetime import datetime, date
from decimal import Decimal
import uuid
from tortoise.transactions import in_transaction
from tortoise.expressions import Q
from loguru import logger

from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt
from apps.kuaizhizao.models.purchase_receipt_item import PurchaseReceiptItem
from apps.kuaizhizao.models.work_order import WorkOrder
from apps.kuaizhizao.models.work_order_operation import WorkOrderOperation
from apps.kuaicaiwu.models.receivable import Receivable
from apps.kuaicaiwu.models.payable import Payable
from apps.kuaizhizao.models.launch_countdown import LaunchCountdown
from apps.kuaizhizao.models.finished_goods_receipt import FinishedGoodsReceipt
from apps.kuaizhizao.models.sales_delivery import SalesDelivery
from apps.kuaizhizao.models.material_stock_movement import MaterialStockMovement
from apps.master_data.models.material import Material
from apps.master_data.models.warehouse import Warehouse
from apps.master_data.models.factory import Workshop
from apps.master_data.models.process import Operation
from apps.master_data.models.customer import Customer
from apps.master_data.models.supplier import Supplier
from apps.master_data.services.material_code_mapping_service import MaterialCodeMappingService
from apps.master_data.schemas.material_schemas import MaterialCodeConvertRequest
from apps.common.base_service import AppBaseService
from infra.exceptions.exceptions import NotFoundError, ValidationError
from core.utils.timezone_utils import (
    resolve_business_datetime,
    today_site_str,
    to_api_isoformat,
    to_site_date,
)

_OPENING_DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y-%m-%d %H:%M:%S")


def parse_opening_inventory_serials(raw: Any) -> List[str]:
    """期初导入序列号：逗号/中文逗号/分号分隔，去掉空白。"""
    text = str(raw or "").strip()
    if not text:
        return []
    for sep in ("，", ";", "；", "\n"):
        text = text.replace(sep, ",")
    serials = [part.strip() for part in text.split(",") if part.strip()]
    return serials


def parse_opening_inventory_date(raw: Any) -> Optional[date]:
    """解析期初入库日期。空值返回 None；无法识别则抛 ValueError。"""
    text = str(raw or "").strip()
    if not text:
        return None
    for fmt in _OPENING_DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"入库日期格式错误: {text}")


async def resolve_opening_inventory_warehouse(
    tenant_id: int,
    *,
    warehouse_code: Optional[str],
    warehouse_name: Optional[str],
) -> Warehouse:
    """仓库可填编码或名称。同名多仓直接失败，禁止猜一个。"""
    code = str(warehouse_code or "").strip()
    name = str(warehouse_name or "").strip()
    if not code and not name:
        raise ValidationError("仓库编码或仓库名称为空")

    by_code = None
    if code:
        by_code = await Warehouse.filter(
            tenant_id=tenant_id,
            code=code,
            deleted_at__isnull=True,
        ).first()

    name_matches: Sequence[Warehouse] = []
    lookup_name = name or (code if not by_code else "")
    if lookup_name:
        name_matches = await Warehouse.filter(
            tenant_id=tenant_id,
            name=lookup_name,
            deleted_at__isnull=True,
        ).all()
        if len(name_matches) > 1:
            raise ValidationError(f"仓库名称重复，无法确定仓库: {lookup_name}")

    by_name = name_matches[0] if len(name_matches) == 1 else None
    if by_code and by_name and int(by_code.id) != int(by_name.id):
        raise ValidationError(f"仓库编码与仓库名称不一致: {code} / {name or lookup_name}")
    warehouse = by_code or by_name
    if not warehouse:
        raise ValidationError(f"仓库不存在: {code or name}")
    return warehouse


class InitialDataService:
    """
    期初数据导入服务类
    
    提供期初库存、在制品、应收应付的导入功能。
    """

    async def import_initial_inventory(
        self,
        tenant_id: int,
        data: List[List[Any]],  # 二维数组数据（从 uni_import 组件传递）
        snapshot_time: Optional[datetime] = None,
        created_by: int = 1
    ) -> Dict[str, Any]:
        """
        导入期初库存
        
        接收前端 uni_import 组件传递的二维数组数据，批量创建期初库存入库单。
        数据格式：第一行为表头，第二行为示例数据（跳过），从第三行开始为实际数据。
        
        Args:
            tenant_id: 组织ID
            data: 二维数组数据（从 uni_import 组件传递）
            snapshot_time: 快照时间点（可选，用于标记期初数据的时间点）
            created_by: 创建人ID
            
        Returns:
            dict: 导入结果（成功数、失败数、错误列表）
        """
        if not data or len(data) < 2:
            raise ValidationError("导入数据格式错误：至少需要表头和示例数据行")
        
        # 解析表头（第一行，索引0）
        headers = [str(cell).strip() if cell is not None else '' for cell in data[0]]
        
        # 表头字段映射（支持中英文）
        header_map = {
            '物料编码': 'material_code',
            '*物料编码': 'material_code',
            '物料编号': 'material_code',
            '*物料编号': 'material_code',
            'material_code': 'material_code',
            '*material_code': 'material_code',
            'material_no': 'material_code',
            'item_code': 'material_code',
            'SKU': 'material_code',
            'sku': 'material_code',
            '仓库编码': 'warehouse_code',
            '*仓库编码': 'warehouse_code',
            '仓库编号': 'warehouse_code',
            '*仓库编号': 'warehouse_code',
            'warehouse_code': 'warehouse_code',
            '*warehouse_code': 'warehouse_code',
            'warehouse_no': 'warehouse_code',
            '期初数量': 'quantity',
            '*期初数量': 'quantity',
            'quantity': 'quantity',
            '*quantity': 'quantity',
            'qty': 'quantity',
            '库存数': 'quantity',
            '*库存数': 'quantity',
            '期初金额': 'amount',
            'amount': 'amount',
            '批次号': 'batch_number',
            'batch_number': 'batch_number',
            'batch_no': 'batch_number',
            '库位编码': 'location_code',
            '库位编号': 'location_code',
            '*库位编号': 'location_code',
            'location_code': 'location_code',
            'bin_code': 'location_code',
            '仓库名称': 'warehouse_name',
            'warehouse_name': 'warehouse_name',
            '序列号': 'serial_numbers',
            'serial_numbers': 'serial_numbers',
            'serial_no': 'serial_numbers',
            '入库日期': 'inbound_date',
            'inbound_date': 'inbound_date',
            '备注': 'notes',
            '特殊事项': 'notes',
            'notes': 'notes',
            'remark': 'notes',
        }
        
        # 找到表头索引
        header_index_map = {}
        for idx, header in enumerate(headers):
            if header and header in header_map:
                header_index_map[header_map[header]] = idx
        
        # 验证必填字段：仓库编码与仓库名称至少一列
        required_fields = ['material_code', 'quantity']
        missing_fields = [f for f in required_fields if f not in header_index_map]
        if 'warehouse_code' not in header_index_map and 'warehouse_name' not in header_index_map:
            missing_fields.append('warehouse_code')
        if missing_fields:
            raise ValidationError(f"缺少必填字段：{', '.join(missing_fields)}")
        
        # 解析数据行（从第三行开始，索引2，跳过表头和示例数据行）
        rows = data[2:] if len(data) > 2 else []
        
        # 过滤空行
        non_empty_rows = [
            (row, idx + 3) for idx, row in enumerate(rows)
            if any(cell is not None and str(cell).strip() for cell in row)
        ]
        
        if not non_empty_rows:
            raise ValidationError("没有可导入的数据行（所有行都为空）")
        
        success_count = 0
        failure_count = 0
        errors = []
        
        # 用于批量创建入库单（按仓库分组）
        receipts_by_warehouse: Dict[str, Dict[str, Any]] = {}
        seen_serials: set[str] = set()
        
        for row, row_idx in non_empty_rows:
            try:
                # 解析行数据
                row_data = {}
                for field, col_idx in header_index_map.items():
                    if col_idx < len(row):
                        value = row[col_idx]
                        if value is not None:
                            row_data[field] = str(value).strip()
                    
                # 验证必填字段
                if not row_data.get('material_code'):
                    errors.append({
                        "row": row_idx,
                        "error": "物料编码为空"
                    })
                    failure_count += 1
                    continue
                    
                if not row_data.get('warehouse_code') and not row_data.get('warehouse_name'):
                    errors.append({
                        "row": row_idx,
                        "error": "仓库编码或仓库名称为空"
                    })
                    failure_count += 1
                    continue
                    
                if not row_data.get('quantity'):
                    errors.append({
                        "row": row_idx,
                        "error": "期初数量为空"
                    })
                    failure_count += 1
                    continue
                    
                # 转换物料编码（支持部门编码，自动映射到主编码）
                material_code = row_data['material_code']
                try:
                    # 尝试通过编码映射转换
                    convert_request = MaterialCodeConvertRequest(
                        external_code=material_code,
                        external_system="期初数据导入"
                    )
                    convert_result = await MaterialCodeMappingService.convert_code(
                        tenant_id=tenant_id,
                        request=convert_request
                    )
                    if convert_result.found:
                        material_code = convert_result.internal_code
                except Exception as e:
                    logger.warning(f"物料编码映射转换失败: {material_code}, 错误: {e}")
                    # 如果映射失败，继续使用原始编码
                    
                # 查找物料
                material = await Material.filter(
                    tenant_id=tenant_id,
                    code=material_code,
                    deleted_at__isnull=True
                ).first()
                    
                if not material:
                    errors.append({
                        "row": row_idx,
                        "error": f"物料不存在: {material_code}"
                    })
                    failure_count += 1
                    continue

                serials = parse_opening_inventory_serials(row_data.get('serial_numbers'))
                serial_managed = bool(getattr(material, "serial_managed", False))
                if serial_managed:
                    if not serials:
                        errors.append({
                            "row": row_idx,
                            "error": f"物料 {material_code} 启用了序列号管理，必须填写序列号"
                        })
                        failure_count += 1
                        continue
                    if len(serials) != len(set(serials)):
                        errors.append({
                            "row": row_idx,
                            "error": f"物料 {material_code} 本行序列号重复"
                        })
                        failure_count += 1
                        continue
                    duplicated = [sn for sn in serials if sn in seen_serials]
                    if duplicated:
                        errors.append({
                            "row": row_idx,
                            "error": f"序列号重复: {duplicated[0]}"
                        })
                        failure_count += 1
                        continue
                    from apps.master_data.models.material_serial import MaterialSerial

                    existing_serial = await MaterialSerial.filter(
                        tenant_id=tenant_id,
                        serial_no__in=serials,
                        deleted_at__isnull=True,
                    ).first()
                    if existing_serial:
                        errors.append({
                            "row": row_idx,
                            "error": f"序列号已存在: {existing_serial.serial_no}"
                        })
                        failure_count += 1
                        continue
                elif serials:
                    errors.append({
                        "row": row_idx,
                        "error": f"物料 {material_code} 未启用序列号管理，不能填写序列号"
                    })
                    failure_count += 1
                    continue

                try:
                    warehouse = await resolve_opening_inventory_warehouse(
                        tenant_id,
                        warehouse_code=row_data.get('warehouse_code'),
                        warehouse_name=row_data.get('warehouse_name'),
                    )
                except ValidationError as exc:
                    errors.append({
                        "row": row_idx,
                        "error": str(exc),
                    })
                    failure_count += 1
                    continue
                    
                # 解析数量
                try:
                    quantity = Decimal(str(row_data['quantity']))
                    if quantity <= 0:
                        raise ValueError("数量必须大于0")
                except (ValueError, TypeError) as e:
                    errors.append({
                        "row": row_idx,
                        "error": f"期初数量格式错误: {row_data['quantity']}"
                    })
                    failure_count += 1
                    continue

                if serial_managed and quantity != Decimal(len(serials)):
                    errors.append({
                        "row": row_idx,
                        "error": f"物料 {material_code} 序列号数量（{len(serials)}）与期初数量（{quantity}）不一致"
                    })
                    failure_count += 1
                    continue

                inbound_date = None
                if row_data.get('inbound_date'):
                    try:
                        inbound_date = parse_opening_inventory_date(row_data.get('inbound_date'))
                    except ValueError:
                        errors.append({
                            "row": row_idx,
                            "error": f"入库日期格式错误: {row_data['inbound_date']}"
                        })
                        failure_count += 1
                        continue
                    
                # 解析金额（可选）
                amount = Decimal('0')
                if row_data.get('amount'):
                    try:
                        amount = Decimal(str(row_data['amount']))
                    except (ValueError, TypeError):
                        # 金额格式错误，使用0
                        pass
                    
                # 按仓库+入库日期分组，同一仓不同入库日期分别建单
                inbound_key = inbound_date.isoformat() if inbound_date else ""
                warehouse_key = f"{warehouse.id}_{warehouse.code}_{inbound_key}"
                if warehouse_key not in receipts_by_warehouse:
                    receipts_by_warehouse[warehouse_key] = {
                        'warehouse': warehouse,
                        'inbound_date': inbound_date,
                        'items': []
                    }
                    
                receipts_by_warehouse[warehouse_key]['items'].append({
                    'material': material,
                    'quantity': quantity,
                    'amount': amount,
                    'batch_number': row_data.get('batch_number'),
                    'location_code': row_data.get('location_code'),
                    'serial_numbers': serials,
                    'notes': row_data.get('notes') or None,
                    'row_idx': row_idx,
                })
                seen_serials.update(serials)
                    
            except Exception as e:
                logger.error(f"处理第 {row_idx} 行数据时出错: {e}")
                errors.append({
                    "row": row_idx,
                    "error": f"处理数据时出错: {str(e)}"
                })
                failure_count += 1
                continue
            
        # 批量创建期初库存入库单（按仓库独立事务），同事务写入即时库存
        for warehouse_key, receipt_data in receipts_by_warehouse.items():
            warehouse = receipt_data['warehouse']
            items = receipt_data['items']
            inbound_date = receipt_data.get('inbound_date')

            try:
                async with in_transaction():
                    snapshot_label = (
                        to_api_isoformat(snapshot_time)
                        if snapshot_time
                        else "未指定"
                    )
                    inbound_label = inbound_date.isoformat() if inbound_date else "未指定"
                    receipt_notes = (
                        f"期初库存导入（快照时间点：{snapshot_label}；入库日期：{inbound_label}）"
                    )
                    receipt_time = (
                        resolve_business_datetime(datetime.combine(inbound_date, datetime.min.time()))
                        if inbound_date
                        else resolve_business_datetime(snapshot_time)
                    )
                    # 期初幂等：同租户+仓库+快照时间+入库日期+期初来源 已存在则沿用原单补记，
                    # 不重复建单；即时库存按行幂等键查重补记（防重跑翻倍）
                    existing_query = PurchaseReceipt.filter(
                        tenant_id=tenant_id,
                        warehouse_id=warehouse.id,
                        purchase_order_code="期初库存",
                        supplier_name="期初库存导入",
                        notes__contains=f"快照时间点：{snapshot_label}",
                        deleted_at__isnull=True,
                    )
                    if inbound_date:
                        existing_query = existing_query.filter(
                            notes__contains=f"入库日期：{inbound_label}",
                        )
                    existing = await existing_query.first()
                    if existing:
                        receipt = existing
                        receipt_items = await PurchaseReceiptItem.filter(
                            tenant_id=tenant_id,
                            receipt_id=existing.id,
                        ).all()
                        logger.info(
                            "期初库存导入沿用已有期初单补记 tenant={} warehouse={} receipt={}",
                            tenant_id,
                            warehouse.id,
                            existing.receipt_code,
                        )
                    else:
                        # 生成入库单编码
                        today = today_site_str()
                        from apps.common.base_service import AppBaseService
                        base_service = AppBaseService(PurchaseReceipt)
                        receipt_code = await base_service.generate_code(
                            tenant_id,
                            "PURCHASE_RECEIPT_CODE",
                            prefix=f"INIT-INV{today}"
                        )

                        # 计算总数量和总金额（保持 Decimal，禁止 float 落库）
                        total_quantity = sum(
                            (item["quantity"] for item in items), Decimal("0")
                        )
                        total_amount = sum(
                            (item["amount"] for item in items), Decimal("0")
                        )

                        # 创建期初库存入库单（标记为"期初库存"）
                        receipt = await PurchaseReceipt.create(
                            tenant_id=tenant_id,
                            uuid=str(uuid.uuid4()),
                            receipt_code=receipt_code,
                            purchase_order_id=None,  # 期初库存没有关联采购订单
                            purchase_order_code="期初库存",
                            supplier_id=0,
                            supplier_name="期初库存导入",
                            warehouse_id=warehouse.id,
                            warehouse_name=warehouse.name,
                            receipt_time=receipt_time,
                            status="已入库",  # 期初库存直接标记为已入库
                            review_status="已审核",  # 期初库存直接标记为已审核
                            total_quantity=total_quantity,
                            total_amount=total_amount,
                            notes=receipt_notes,
                            created_by=created_by,
                            updated_by=created_by,
                        )

                        # 创建入库单明细
                        receipt_items = []
                        for item in items:
                            receipt_items.append(await PurchaseReceiptItem.create(
                                tenant_id=tenant_id,
                                receipt_id=receipt.id,
                                purchase_order_item_id=None,  # 期初库存没有关联采购订单明细
                                material_id=item['material'].id,
                                material_code=item['material'].code,
                                material_name=item['material'].name,
                                material_spec=getattr(item['material'], 'specification', None),
                                material_unit=item['material'].base_unit,
                                receipt_quantity=item['quantity'],
                                qualified_quantity=item['quantity'],  # 期初库存默认为合格数量
                                unqualified_quantity=Decimal('0'),
                                unit_price=item['amount'] / item['quantity'] if item['quantity'] > 0 else Decimal('0'),
                                total_amount=item['amount'],
                                quality_status="合格",
                                batch_number=item.get('batch_number'),
                                location_code=item.get('location_code'),
                                serial_numbers=item.get('serial_numbers') or None,
                                notes=item.get('notes'),
                                status="已入库",
                            ))

                    # 同步记入即时库存：逐行确定性幂等键，重跑只补未记行不加量
                    from apps.kuaizhizao.services.inventory_service import InventoryService
                    from apps.kuaicaiwu.services.inventory_cost_service import (
                        InventoryCostService,
                    )

                    ledger_date = to_site_date(
                        receipt.receipt_time or receipt_time
                    )
                    newly_posted = 0
                    for receipt_item in receipt_items:
                        idem_key = (
                            f"initial_inventory:{receipt.id}:inc:{receipt_item.id}"
                        )
                        already_posted = await MaterialStockMovement.filter(
                            tenant_id=tenant_id,
                            idempotency_key=idem_key,
                        ).exists()
                        if already_posted:
                            continue
                        await InventoryService.increase_stock(
                            tenant_id=tenant_id,
                            material_id=receipt_item.material_id,
                            quantity=receipt_item.receipt_quantity,
                            warehouse_id=warehouse.id,
                            batch_no=receipt_item.batch_number or None,
                            serial_nos=(
                                [
                                    str(serial).strip()
                                    for serial in (receipt_item.serial_numbers or [])
                                    if str(serial).strip()
                                ]
                                if isinstance(getattr(receipt_item, "serial_numbers", None), list)
                                else parse_opening_inventory_serials(
                                    getattr(receipt_item, "serial_numbers", None)
                                )
                            ) or None,
                            source_type="initial_inventory",
                            source_doc_id=receipt.id,
                            source_doc_code=receipt.receipt_code,
                            ledger_production_date=ledger_date,
                            movement_type="purchase_receipt",
                            to_warehouse_id=warehouse.id,
                            to_warehouse_name=warehouse.name,
                            remark=str(getattr(receipt_item, "notes", None) or "").strip() or "期初库存导入",
                            idempotency_key=idem_key,
                            location_id=getattr(receipt_item, "location_id", None),
                            location_code=getattr(receipt_item, "location_code", None),
                            operator_id=created_by,
                        )
                        newly_posted += 1

                    # 期初金额记为成本（移动加权平均；重跑为不动点，不漂移）
                    if newly_posted > 0:
                        await InventoryCostService().on_purchase_receipt_confirmed(
                            tenant_id, receipt.id
                        )

                    success_count += len(items)

            except Exception as e:
                logger.error(f"期初库存导入/库存补记失败（仓库：{warehouse.code}）: {e}")
                # 记录所有相关行的错误
                for item in items:
                    errors.append({
                        "row": item['row_idx'],
                        "error": f"期初库存导入或即时库存补记失败: {str(e)}"
                    })
                    failure_count += 1
        
        return {
            "success_count": success_count,
            "failure_count": failure_count,
            "errors": errors,
            "total": success_count + failure_count,
        }

    async def import_initial_wip(
        self,
        tenant_id: int,
        data: List[List[Any]],  # 二维数组数据（从 uni_import 组件传递）
        snapshot_time: Optional[datetime] = None,
        created_by: int = 1
    ) -> Dict[str, Any]:
        """
        导入期初在制品
        
        接收前端 uni_import 组件传递的二维数组数据，批量创建期初在制品工单。
        数据格式：第一行为表头，第二行为示例数据（跳过），从第三行开始为实际数据。
        
        Args:
            tenant_id: 组织ID
            data: 二维数组数据（从 uni_import 组件传递）
            snapshot_time: 快照时间点（可选，用于标记期初数据的时间点）
            created_by: 创建人ID
            
        Returns:
            dict: 导入结果（成功数、失败数、错误列表）
        """
        if not data or len(data) < 2:
            raise ValidationError("导入数据格式错误：至少需要表头和示例数据行")
        
        # 解析表头（第一行，索引0）
        headers = [str(cell).strip() if cell is not None else '' for cell in data[0]]
        
        # 表头字段映射（支持中英文）
        header_map = {
            '工单号': 'work_order_code',
            'work_order_code': 'work_order_code',
            'wo_no': 'work_order_code',
            '产品编码': 'product_code',
            '*产品编码': 'product_code',
            '产品编号': 'product_code',
            '*产品编号': 'product_code',
            'product_code': 'product_code',
            '*product_code': 'product_code',
            'product_no': 'product_code',
            '当前工序': 'current_operation',
            '*当前工序': 'current_operation',
            'current_operation': 'current_operation',
            '*current_operation': 'current_operation',
            'operation_code': 'current_operation',
            '在制品数量': 'wip_quantity',
            '*在制品数量': 'wip_quantity',
            'wip_quantity': 'wip_quantity',
            '*wip_quantity': 'wip_quantity',
            '已投入数量': 'input_quantity',
            'input_quantity': 'input_quantity',
            '预计完成时间': 'estimated_completion_time',
            'estimated_completion_time': 'estimated_completion_time',
            '车间编码': 'workshop_code',
            '车间编号': 'workshop_code',
            '*车间编号': 'workshop_code',
            'workshop_code': 'workshop_code',
            'workshop_no': 'workshop_code',
        }
        
        # 找到表头索引
        header_index_map = {}
        for idx, header in enumerate(headers):
            if header and header in header_map:
                header_index_map[header_map[header]] = idx
        
        # 验证必填字段
        required_fields = ['product_code', 'current_operation', 'wip_quantity']
        missing_fields = [f for f in required_fields if f not in header_index_map]
        if missing_fields:
            raise ValidationError(f"缺少必填字段：{', '.join(missing_fields)}")
        
        # 解析数据行（从第三行开始，索引2，跳过表头和示例数据行）
        rows = data[2:] if len(data) > 2 else []
        
        # 过滤空行
        non_empty_rows = [
            (row, idx + 3) for idx, row in enumerate(rows)
            if any(cell is not None and str(cell).strip() for cell in row)
        ]
        
        if not non_empty_rows:
            raise ValidationError("没有可导入的数据行（所有行都为空）")
        
        success_count = 0
        failure_count = 0
        errors = []
        
        # 逐行独立写入：单行失败不影响其它行（支持 FE 分片多次调用）
        for row, row_idx in non_empty_rows:
            try:
                # 解析行数据
                row_data = {}
                for field, col_idx in header_index_map.items():
                    if col_idx < len(row):
                        value = row[col_idx]
                        if value is not None:
                            row_data[field] = str(value).strip()
                    
                # 验证必填字段
                if not row_data.get('product_code'):
                    errors.append({
                        "row": row_idx,
                        "error": "产品编码为空"
                    })
                    failure_count += 1
                    continue
                    
                if not row_data.get('current_operation'):
                    errors.append({
                        "row": row_idx,
                        "error": "当前工序为空"
                    })
                    failure_count += 1
                    continue
                    
                if not row_data.get('wip_quantity'):
                    errors.append({
                        "row": row_idx,
                        "error": "在制品数量为空"
                    })
                    failure_count += 1
                    continue
                    
                # 转换产品编码（支持部门编码，自动映射到主编码）
                product_code = row_data['product_code']
                try:
                    convert_request = MaterialCodeConvertRequest(
                        external_code=product_code,
                        external_system="期初数据导入"
                    )
                    convert_result = await MaterialCodeMappingService.convert_code(
                        tenant_id=tenant_id,
                        request=convert_request
                    )
                    if convert_result.found:
                        product_code = convert_result.internal_code
                except Exception as e:
                    logger.warning(f"产品编码映射转换失败: {product_code}, 错误: {e}")
                    
                # 查找产品（物料）
                product = await Material.filter(
                    tenant_id=tenant_id,
                    code=product_code,
                    deleted_at__isnull=True
                ).first()
                    
                if not product:
                    errors.append({
                        "row": row_idx,
                        "error": f"产品不存在: {product_code}"
                    })
                    failure_count += 1
                    continue
                    
                # 查找当前工序
                current_operation_code = row_data['current_operation']
                operation = await Operation.filter(
                    tenant_id=tenant_id,
                    code=current_operation_code,
                    deleted_at__isnull=True
                ).first()
                    
                if not operation:
                    errors.append({
                        "row": row_idx,
                        "error": f"工序不存在: {current_operation_code}"
                    })
                    failure_count += 1
                    continue
                    
                # 解析在制品数量
                try:
                    wip_quantity = Decimal(str(row_data['wip_quantity']))
                    if wip_quantity <= 0:
                        raise ValueError("在制品数量必须大于0")
                except (ValueError, TypeError) as e:
                    errors.append({
                        "row": row_idx,
                        "error": f"在制品数量格式错误: {row_data['wip_quantity']}"
                    })
                    failure_count += 1
                    continue
                    
                # 解析已投入数量（可选）
                input_quantity = Decimal('0')
                if row_data.get('input_quantity'):
                    try:
                        input_quantity = Decimal(str(row_data['input_quantity']))
                    except (ValueError, TypeError):
                        pass
                    
                # 解析预计完成时间（可选）
                estimated_completion_time = None
                if row_data.get('estimated_completion_time'):
                    try:
                        from datetime import datetime as dt
                        # 尝试多种日期格式
                        for fmt in ['%Y-%m-%d %H:%M:%S', '%Y-%m-%d', '%Y/%m/%d', '%Y.%m.%d']:
                            try:
                                estimated_completion_time = dt.strptime(row_data['estimated_completion_time'], fmt)
                                break
                            except ValueError:
                                continue
                    except Exception:
                        pass
                    
                # 查找车间（可选）
                workshop = None
                if row_data.get('workshop_code'):
                    workshop = await Workshop.filter(
                        tenant_id=tenant_id,
                        code=row_data['workshop_code'],
                        deleted_at__isnull=True
                    ).first()
                    
                # 生成工单编码（如果未提供）
                work_order_code = row_data.get('work_order_code')
                if not work_order_code:
                    today = today_site_str()
                    base_service = AppBaseService(WorkOrder)
                    work_order_code = await base_service.generate_code(
                        tenant_id,
                        "WORK_ORDER_CODE",
                        prefix=f"INIT-WIP{today}"
                    )
                    
                # 检查工单是否已存在
                existing_work_order = await WorkOrder.filter(
                    tenant_id=tenant_id,
                    code=work_order_code,
                    deleted_at__isnull=True
                ).first()
                    
                if existing_work_order:
                    errors.append({
                        "row": row_idx,
                        "error": f"工单已存在: {work_order_code}"
                    })
                    failure_count += 1
                    continue
                    
                # 创建期初在制品工单（标记为"期初在制品"）
                work_order = await WorkOrder.create(
                    tenant_id=tenant_id,
                    uuid=str(uuid.uuid4()),
                    code=work_order_code,
                    name=f"期初在制品-{product.name}",
                    product_id=product.id,
                    product_code=product.code,
                    product_name=product.name,
                    quantity=wip_quantity,
                    production_mode="MTS",
                    workshop_id=workshop.id if workshop else None,
                    workshop_name=workshop.name if workshop else None,
                    status="进行中",  # 期初在制品直接标记为进行中
                    priority="normal",
                    actual_start_date=snapshot_time or resolve_business_datetime(),
                    completed_quantity=Decimal('0'),
                    qualified_quantity=Decimal('0'),
                    unqualified_quantity=Decimal('0'),
                    remarks=f"期初在制品导入（快照时间点：{to_api_isoformat(snapshot_time) if snapshot_time else '未指定'}，当前工序：{operation.name}）",
                    created_by=created_by,
                    updated_by=created_by,
                )
                    
                # 创建工单工序（当前工序标记为进行中）
                await WorkOrderOperation.create(
                    tenant_id=tenant_id,
                    uuid=str(uuid.uuid4()),
                    work_order_id=work_order.id,
                    work_order_code=work_order.code,
                    operation_id=operation.id,
                    operation_code=operation.code,
                    operation_name=operation.name,
                    sequence=1,  # 期初在制品只有一个当前工序
                    workshop_id=workshop.id if workshop else None,
                    workshop_name=workshop.name if workshop else None,
                    actual_start_date=snapshot_time or resolve_business_datetime(),
                    completed_quantity=Decimal('0'),  # 当前工序未完成
                    qualified_quantity=Decimal('0'),
                    unqualified_quantity=Decimal('0'),
                    status="进行中",
                    remarks=f"期初在制品，在制品数量：{wip_quantity}",
                )
                    
                # TODO: 如果提供了已投入数量，可以创建生产领料单记录
                # 这里暂时不实现，因为需要更复杂的BOM展开逻辑
                    
                success_count += 1
                    
            except Exception as e:
                logger.error(f"处理第 {row_idx} 行数据时出错: {e}")
                errors.append({
                    "row": row_idx,
                    "error": f"处理数据时出错: {str(e)}"
                })
                failure_count += 1
                continue
        
        return {
            "success_count": success_count,
            "failure_count": failure_count,
            "errors": errors,
            "total": success_count + failure_count,
        }

    async def import_initial_receivables_payables(
        self,
        tenant_id: int,
        data: List[List[Any]],  # 二维数组数据（从 uni_import 组件传递）
        snapshot_time: Optional[datetime] = None,
        created_by: int = 1
    ) -> Dict[str, Any]:
        """
        导入期初应收应付
        
        接收前端 uni_import 组件传递的二维数组数据，批量创建期初应收/应付单。
        数据格式：第一行为表头，第二行为示例数据（跳过），从第三行开始为实际数据。
        
        Args:
            tenant_id: 组织ID
            data: 二维数组数据（从 uni_import 组件传递）
            snapshot_time: 快照时间点（可选，用于标记期初数据的时间点）
            created_by: 创建人ID

        Returns:
            dict: 导入结果（成功数、失败数、错误列表）
        """
        from apps.common.app_orm import finance_orm_ready, require_finance_orm

        if not finance_orm_ready():
            require_finance_orm()

        if not data or len(data) < 2:
            raise ValidationError("导入数据格式错误：至少需要表头和示例数据行")

        # 解析表头（第一行，索引0）
        headers = [str(cell).strip() if cell is not None else '' for cell in data[0]]

        # 表头字段映射（支持中英文）
        header_map = {
            '类型': 'type', '*类型': 'type', 'type': 'type',
            '客户编码': 'customer_code',
            '客户编号': 'customer_code',
            '*客户编号': 'customer_code',
            'customer_code': 'customer_code',
            '供应商编码': 'supplier_code',
            '供应商编号': 'supplier_code',
            '*供应商编号': 'supplier_code',
            'supplier_code': 'supplier_code',
            '单据类型': 'source_type', '*单据类型': 'source_type', 'source_type': 'source_type',
            '单据号': 'source_code', '*单据号': 'source_code', 'source_code': 'source_code',
            '单据日期': 'business_date', '*单据日期': 'business_date', 'business_date': 'business_date',
            '应收金额': 'receivable_amount', 'receivable_amount': 'receivable_amount',
            '应付金额': 'payable_amount', 'payable_amount': 'payable_amount',
            '已收金额': 'received_amount', 'received_amount': 'received_amount',
            '已付金额': 'paid_amount', 'paid_amount': 'paid_amount',
            '到期日期': 'due_date', 'due_date': 'due_date',
            '发票号': 'invoice_number', 'invoice_number': 'invoice_number',
        }
        
        # 找到表头索引
        header_index_map = {}
        for idx, header in enumerate(headers):
            if header and header in header_map:
                header_index_map[header_map[header]] = idx
        
        # 验证必填字段
        required_fields = ['type', 'source_type', 'source_code', 'business_date']
        missing_fields = [f for f in required_fields if f not in header_index_map]
        if missing_fields:
            raise ValidationError(f"缺少必填字段：{', '.join(missing_fields)}")
        
        # 解析数据行（从第三行开始，索引2，跳过表头和示例数据行）
        rows = data[2:] if len(data) > 2 else []
        
        # 过滤空行
        non_empty_rows = [
            (row, idx + 3) for idx, row in enumerate(rows)
            if any(cell is not None and str(cell).strip() for cell in row)
        ]
        
        if not non_empty_rows:
            raise ValidationError("没有可导入的数据行（所有行都为空）")
        
        success_count = 0
        failure_count = 0
        errors = []
        
        # 逐行独立写入：单行失败不影响其它行（支持 FE 分片多次调用）
        for row, row_idx in non_empty_rows:
            try:
                # 解析行数据
                row_data = {}
                for field, col_idx in header_index_map.items():
                    if col_idx < len(row):
                        value = row[col_idx]
                        if value is not None:
                            row_data[field] = str(value).strip()
                    
                # 验证类型
                if not row_data.get('type'):
                    errors.append({"row": row_idx, "error": "类型为空（应收/应付）"})
                    failure_count += 1
                    continue
                    
                data_type = row_data['type'].strip().upper()
                if data_type not in ['应收', '应付', 'RECEIVABLE', 'PAYABLE', 'AR', 'AP']:
                    errors.append({"row": row_idx, "error": f"类型错误: {row_data['type']}，应为'应收'或'应付'"})
                    failure_count += 1
                    continue
                    
                is_receivable = data_type in ['应收', 'RECEIVABLE', 'AR']
                    
                # 验证客户/供应商编码
                if is_receivable:
                    if not row_data.get('customer_code'):
                        errors.append({"row": row_idx, "error": "客户编码为空"})
                        failure_count += 1
                        continue
                else:
                    if not row_data.get('supplier_code'):
                        errors.append({"row": row_idx, "error": "供应商编码为空"})
                        failure_count += 1
                        continue
                    
                # 验证其他必填字段
                for field in ['source_type', 'source_code', 'business_date']:
                    if not row_data.get(field):
                        errors.append({"row": row_idx, "error": f"{field}为空"})
                        failure_count += 1
                        break
                else:
                    # 解析金额和日期
                    from datetime import datetime as dt, date
                        
                    # 解析金额
                    if is_receivable:
                        if not row_data.get('receivable_amount'):
                            errors.append({"row": row_idx, "error": "应收金额为空"})
                            failure_count += 1
                            continue
                        try:
                            total_amount = Decimal(str(row_data['receivable_amount']))
                            if total_amount <= 0:
                                raise ValueError("应收金额必须大于0")
                        except (ValueError, TypeError):
                            errors.append({"row": row_idx, "error": f"应收金额格式错误: {row_data['receivable_amount']}"})
                            failure_count += 1
                            continue
                            
                        received_amount = Decimal('0')
                        if row_data.get('received_amount'):
                            try:
                                received_amount = Decimal(str(row_data['received_amount']))
                            except (ValueError, TypeError):
                                pass
                        remaining_amount = total_amount - received_amount
                    else:
                        if not row_data.get('payable_amount'):
                            errors.append({"row": row_idx, "error": "应付金额为空"})
                            failure_count += 1
                            continue
                        try:
                            total_amount = Decimal(str(row_data['payable_amount']))
                            if total_amount <= 0:
                                raise ValueError("应付金额必须大于0")
                        except (ValueError, TypeError):
                            errors.append({"row": row_idx, "error": f"应付金额格式错误: {row_data['payable_amount']}"})
                            failure_count += 1
                            continue
                            
                        paid_amount = Decimal('0')
                        if row_data.get('paid_amount'):
                            try:
                                paid_amount = Decimal(str(row_data['paid_amount']))
                            except (ValueError, TypeError):
                                pass
                        remaining_amount = total_amount - paid_amount
                        
                    # 解析日期
                    try:
                        business_date_str = row_data['business_date']
                        business_date = None
                        for fmt in ['%Y-%m-%d', '%Y/%m/%d', '%Y.%m.%d', '%Y-%m-%d %H:%M:%S']:
                            try:
                                business_date = dt.strptime(business_date_str, fmt).date()
                                break
                            except ValueError:
                                continue
                        if not business_date:
                            raise ValueError(f"日期格式错误: {business_date_str}")
                    except Exception:
                        errors.append({"row": row_idx, "error": f"单据日期格式错误: {row_data['business_date']}"})
                        failure_count += 1
                        continue
                        
                    # 解析到期日期（可选）
                    due_date = business_date
                    if row_data.get('due_date'):
                        try:
                            due_date_str = row_data['due_date']
                            for fmt in ['%Y-%m-%d', '%Y/%m/%d', '%Y.%m.%d']:
                                try:
                                    due_date = dt.strptime(due_date_str, fmt).date()
                                    break
                                except ValueError:
                                    continue
                        except Exception:
                            pass
                        
                    # 查找客户/供应商并创建应收/应付单
                    if is_receivable:
                        customer = await Customer.filter(
                            tenant_id=tenant_id,
                            code=row_data['customer_code'],
                            deleted_at__isnull=True
                        ).first()
                            
                        if not customer:
                            errors.append({"row": row_idx, "error": f"客户不存在: {row_data['customer_code']}"})
                            failure_count += 1
                            continue
                            
                        # 生成应收单编码
                        today = today_site_str()
                        base_service = AppBaseService(Receivable)
                        receivable_code = await base_service.generate_code(
                            tenant_id, "RECEIVABLE_CODE", prefix=f"INIT-AR{today}"
                        )
                            
                        # 创建期初应收单
                        await Receivable.create(
                            tenant_id=tenant_id,
                            uuid=str(uuid.uuid4()),
                            receivable_code=receivable_code,
                            source_type=row_data['source_type'],
                            source_id=0,
                            source_code=row_data['source_code'],
                            customer_id=customer.id,
                            customer_name=customer.name,
                            total_amount=total_amount,
                            received_amount=received_amount,
                            remaining_amount=remaining_amount,
                            due_date=due_date,
                            status="未收款" if remaining_amount > 0 else "已收款",
                            business_date=business_date,
                            invoice_issued=bool(row_data.get('invoice_number')),
                            invoice_number=row_data.get('invoice_number'),
                            review_status="已审核",
                            notes=f"期初应收导入（快照时间点：{to_api_isoformat(snapshot_time) if snapshot_time else '未指定'}）",
                            created_by=created_by,
                            updated_by=created_by,
                        )
                        success_count += 1
                    else:
                        supplier = await Supplier.filter(
                            tenant_id=tenant_id,
                            code=row_data['supplier_code'],
                            deleted_at__isnull=True
                        ).first()
                            
                        if not supplier:
                            errors.append({"row": row_idx, "error": f"供应商不存在: {row_data['supplier_code']}"})
                            failure_count += 1
                            continue
                            
                        # 生成应付单编码
                        today = today_site_str()
                        base_service = AppBaseService(Payable)
                        payable_code = await base_service.generate_code(
                            tenant_id, "PAYABLE_CODE", prefix=f"INIT-AP{today}"
                        )
                            
                        # 创建期初应付单
                        await Payable.create(
                            tenant_id=tenant_id,
                            uuid=str(uuid.uuid4()),
                            payable_code=payable_code,
                            source_type=row_data['source_type'],
                            source_id=0,
                            source_code=row_data['source_code'],
                            supplier_id=supplier.id,
                            supplier_name=supplier.name,
                            total_amount=total_amount,
                            paid_amount=paid_amount,
                            remaining_amount=remaining_amount,
                            due_date=due_date,
                            status="未付款" if remaining_amount > 0 else "已付款",
                            business_date=business_date,
                            invoice_received=bool(row_data.get('invoice_number')),
                            invoice_number=row_data.get('invoice_number'),
                            review_status="已审核",
                            notes=f"期初应付导入（快照时间点：{to_api_isoformat(snapshot_time) if snapshot_time else '未指定'}）",
                            created_by=created_by,
                            updated_by=created_by,
                        )
                        success_count += 1

            except Exception as e:
                logger.error(f"处理第 {row_idx} 行数据时出错: {e}")
                errors.append({"row": row_idx, "error": f"处理数据时出错: {str(e)}"})
                failure_count += 1
                continue

        return {
            "success_count": success_count,
            "failure_count": failure_count,
            "errors": errors,
            "total": success_count + failure_count,
        }

    async def list_initial_documents(
        self,
        tenant_id: int,
        stage: str,
        keyword: Optional[str] = None,
        skip: int = 0,
        limit: int = 20,
    ) -> Dict[str, Any]:
        """期初数据三个页签的已导入单据列表（按单号、名称搜索）。

        stage: inventory（期初库存）/ wip（期初在制品）/ receivables_payables（期初应收应付）
        """
        kw = (keyword or "").strip()
        if stage == "inventory":
            return await self._list_initial_inventory_documents(tenant_id, kw, skip, limit)
        if stage == "wip":
            return await self._list_initial_wip_documents(tenant_id, kw, skip, limit)
        if stage == "receivables_payables":
            return await self._list_initial_arap_documents(tenant_id, kw, skip, limit)
        raise ValidationError(f"stage 必须是之一: inventory / wip / receivables_payables")

    async def repost_initial_inventory_document(
        self,
        tenant_id: int,
        receipt_id: int,
        operator_id: int = 1,
    ) -> Dict[str, Any]:
        """期初库存重新过账：只补未记入即时库存的行，已记行跳过（spec 424）。

        幂等键与导入时一致（initial_inventory:{receipt_id}:inc:{item_id}），
        重复调用不会重复加数量。序列号物料无序列号则整单拒绝并说明原因。
        """
        from apps.kuaizhizao.services.inventory_service import InventoryService
        from apps.kuaicaiwu.services.inventory_cost_service import InventoryCostService

        receipt = await PurchaseReceipt.get_or_none(
            tenant_id=tenant_id,
            id=int(receipt_id),
            deleted_at__isnull=True,
        )
        if not receipt or str(receipt.purchase_order_code or "").strip() != "期初库存":
            raise NotFoundError("期初库存入库单不存在")
        items = await PurchaseReceiptItem.filter(
            tenant_id=tenant_id, receipt_id=receipt.id
        ).all()
        if not items:
            raise ValidationError("期初库存入库单没有明细，无法重新过账")
        if not getattr(receipt, "warehouse_id", None):
            raise ValidationError("期初库存入库单缺少仓库，无法重新过账")
        material_ids = sorted(
            {int(i.material_id) for i in items if getattr(i, "material_id", None)}
        )
        materials = await Material.filter(
            tenant_id=tenant_id, id__in=material_ids
        ).all() if material_ids else []
        material_by_id = {int(m.id): m for m in materials}
        for item in items:
            material = material_by_id.get(int(item.material_id or 0))
            serials = item.serial_numbers or []
            if (
                material is not None
                and bool(getattr(material, "serial_managed", False))
                and not serials
            ):
                label = item.material_code or item.material_name or item.material_id
                raise ValidationError(
                    f"物料 {label} 启用序列号管理但该入库明细未录入序列号，无法重新过账；"
                    "请在期初库存入库单上补录序列号"
                )
        ledger_date = to_site_date(
            receipt.receipt_time or resolve_business_datetime()
        )
        async with in_transaction():
            newly_posted = 0
            for item in items:
                idem_key = f"initial_inventory:{receipt.id}:inc:{item.id}"
                already_posted = await MaterialStockMovement.filter(
                    tenant_id=tenant_id,
                    idempotency_key=idem_key,
                ).exists()
                if already_posted:
                    continue
                serials = item.serial_numbers or None
                await InventoryService.increase_stock(
                    tenant_id=tenant_id,
                    material_id=item.material_id,
                    quantity=item.receipt_quantity,
                    warehouse_id=receipt.warehouse_id,
                    batch_no=item.batch_number or None,
                    serial_nos=serials,
                    source_type="initial_inventory",
                    source_doc_id=receipt.id,
                    source_doc_code=receipt.receipt_code,
                    ledger_production_date=ledger_date,
                    movement_type="purchase_receipt",
                    to_warehouse_id=receipt.warehouse_id,
                    to_warehouse_name=receipt.warehouse_name,
                    remark="期初库存重新过账",
                    idempotency_key=idem_key,
                    location_id=getattr(item, "location_id", None),
                    location_code=getattr(item, "location_code", None),
                    operator_id=operator_id,
                )
                newly_posted += 1
            # 期初金额记为成本（移动加权平均；重跑为不动点，不漂移）
            if newly_posted > 0:
                await InventoryCostService().on_purchase_receipt_confirmed(
                    tenant_id, receipt.id
                )
        return {
            "receipt_id": int(receipt.id),
            "posted_count": newly_posted,
            "skipped_count": len(items) - newly_posted,
            "stock_posted": True,
        }

    async def _list_initial_inventory_documents(
        self, tenant_id: int, keyword: str, skip: int, limit: int
    ) -> Dict[str, Any]:
        """期初库存页签：期初入库单 + 即时库存记入状态。"""
        query = PurchaseReceipt.filter(
            tenant_id=tenant_id,
            purchase_order_code="期初库存",
            supplier_name="期初库存导入",
            deleted_at__isnull=True,
        )
        if keyword:
            query = query.filter(
                Q(receipt_code__icontains=keyword) | Q(warehouse_name__icontains=keyword)
            )
        total = await query.count()
        receipts = (
            await query.order_by("-id").offset(skip).limit(limit).all()
        )
        receipt_ids = [r.id for r in receipts]
        item_counts: Dict[int, int] = {}
        posted_counts: Dict[int, int] = {}
        if receipt_ids:
            items = await PurchaseReceiptItem.filter(
                tenant_id=tenant_id, receipt_id__in=receipt_ids
            ).values("receipt_id")
            for row in items:
                item_counts[row["receipt_id"]] = item_counts.get(row["receipt_id"], 0) + 1
            movements = await MaterialStockMovement.filter(
                tenant_id=tenant_id,
                source_doc_type="initial_inventory",
                source_doc_id__in=receipt_ids,
            ).values("source_doc_id")
            for row in movements:
                posted_counts[row["source_doc_id"]] = (
                    posted_counts.get(row["source_doc_id"], 0) + 1
                )
        out = []
        for r in receipts:
            item_count = item_counts.get(r.id, 0)
            posted_count = posted_counts.get(r.id, 0)
            out.append(
                {
                    "id": r.id,
                    "code": r.receipt_code,
                    "name": r.warehouse_name,
                    "warehouse_name": r.warehouse_name,
                    "total_quantity": str(r.total_quantity or 0),
                    "total_amount": str(r.total_amount or 0),
                    "receipt_time": to_api_isoformat(r.receipt_time),
                    "status": r.status,
                    "item_count": item_count,
                    "posted_count": posted_count,
                    # 全部明细行都写过即时库存流水才算已记满；否则标黄提示补记
                    "stock_posted": item_count > 0 and posted_count >= item_count,
                }
            )
        return {"items": out, "total": total}

    async def _list_initial_wip_documents(
        self, tenant_id: int, keyword: str, skip: int, limit: int
    ) -> Dict[str, Any]:
        """期初在制品页签：期初导入生成的工单。"""
        query = WorkOrder.filter(
            tenant_id=tenant_id,
            deleted_at__isnull=True,
        ).filter(
            Q(code__startswith="INIT-WIP") | Q(remarks__contains="期初在制品导入")
        )
        if keyword:
            query = query.filter(
                Q(code__icontains=keyword)
                | Q(name__icontains=keyword)
                | Q(product_name__icontains=keyword)
            )
        total = await query.count()
        rows = await query.order_by("-id").offset(skip).limit(limit).all()
        out = [
            {
                "id": w.id,
                "code": w.code,
                "name": w.name or w.product_name,
                "product_code": w.product_code,
                "product_name": w.product_name,
                "quantity": str(w.quantity or 0),
                "workshop_name": w.workshop_name,
                "status": w.status,
                "actual_start_date": to_api_isoformat(w.actual_start_date),
            }
            for w in rows
        ]
        return {"items": out, "total": total}

    async def _list_initial_arap_documents(
        self, tenant_id: int, keyword: str, skip: int, limit: int
    ) -> Dict[str, Any]:
        """期初应收应付页签：应收单与应付单合并列表。"""
        recv_query = Receivable.filter(
            tenant_id=tenant_id,
            receivable_code__startswith="INIT-AR",
            deleted_at__isnull=True,
        )
        pay_query = Payable.filter(
            tenant_id=tenant_id,
            payable_code__startswith="INIT-AP",
            deleted_at__isnull=True,
        )
        if keyword:
            recv_query = recv_query.filter(
                Q(receivable_code__icontains=keyword)
                | Q(customer_name__icontains=keyword)
            )
            pay_query = pay_query.filter(
                Q(payable_code__icontains=keyword)
                | Q(supplier_name__icontains=keyword)
            )
        receivables = await recv_query.order_by("-id").all()
        payables = await pay_query.order_by("-id").all()
        merged = [
            {
                "id": f"ar-{r.id}",
                "doc_id": r.id,
                "code": r.receivable_code,
                "name": r.customer_name,
                "type": "应收",
                "partner_name": r.customer_name,
                "total_amount": str(r.total_amount or 0),
                "remaining_amount": str(r.remaining_amount or 0),
                "business_date": to_api_isoformat(r.business_date),
                "due_date": to_api_isoformat(r.due_date),
                "status": r.status,
            }
            for r in receivables
        ] + [
            {
                "id": f"ap-{p.id}",
                "doc_id": p.id,
                "code": p.payable_code,
                "name": p.supplier_name,
                "type": "应付",
                "partner_name": p.supplier_name,
                "total_amount": str(p.total_amount or 0),
                "remaining_amount": str(p.remaining_amount or 0),
                "business_date": to_api_isoformat(p.business_date),
                "due_date": to_api_isoformat(p.due_date),
                "status": p.status,
            }
            for p in payables
        ]
        merged.sort(key=lambda row: str(row["code"] or ""), reverse=True)
        total = len(merged)
        return {"items": merged[skip : skip + limit], "total": total}


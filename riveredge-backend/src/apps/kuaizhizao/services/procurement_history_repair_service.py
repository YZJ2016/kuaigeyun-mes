"""采购链历史缺值的可审计修复服务。

只补齐为空的快照字段；证据缺失、来源删除或证据冲突时只记录异常，不猜值、
不覆盖已有非空值。服务本身不写目标库连接配置，由显式管理脚本初始化 ORM 后调用。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple, Type

from tortoise.expressions import Q
from tortoise.transactions import in_transaction

from core.utils.timezone_utils import now_utc

from apps.kuaizhizao.models.demand_computation import DemandComputation
from apps.kuaizhizao.models.material_call_request import MaterialCallRequest
from apps.kuaizhizao.models.purchase_inquiry import PurchaseInquiryItem
from apps.kuaizhizao.models.purchase_requisition import PurchaseRequisition
from apps.kuaizhizao.models.replenishment_suggestion import ReplenishmentSuggestion
from apps.kuaizhizao.models.sales_order import SalesOrder
from apps.kuaizhizao.models.work_order import WorkOrder
from apps.master_data.models.material import Material

SYSTEM_REPAIR_OPERATOR_NAME = "系统历史修复"


def _is_blank(value: Any) -> bool:
    return value is None or not str(value).strip()


def _canonical_material_code(material: Any) -> str:
    # 物料真源编码是 main_code；兼容列 code 可能承载历史显示值，不能当作修复凭证。
    return str(getattr(material, "main_code", None) or "").strip()


def _base_result(repair_type: str, tenant_id: int, dry_run: bool) -> Dict[str, Any]:
    return {
        "repair_type": repair_type,
        "tenant_id": tenant_id,
        "dry_run": dry_run,
        "generated_at": now_utc().isoformat(),
        "stats": {
            "scanned_rows": 0,
            "candidate_rows": 0,
            "planned_rows": 0,
            "planned_fields": 0,
            "applied_rows": 0,
            "applied_fields": 0,
            "partially_applied_rows": 0,
            "exception_rows": 0,
            "skipped_rows": 0,
        },
        "changes": [],
        "exceptions": [],
    }


def evaluate_inquiry_material_snapshot_repair(
    item: Any,
    material: Optional[Any],
) -> Dict[str, Any]:
    """评估单个询价行可补字段。返回 updates/evidence/exception，不执行写库。"""
    existing_code = str(getattr(item, "material_code", None) or "").strip()
    existing_name = str(getattr(item, "material_name", None) or "").strip()
    updates: Dict[str, str] = {}
    evidence: Dict[str, Any] = {
        "material_id": getattr(item, "material_id", None),
    }
    exception: Optional[Dict[str, Any]] = None

    material_id = getattr(item, "material_id", None)
    if not material_id:
        exception = {
            "reason": "missing_material_id",
            "message": "询价行没有物料ID，无法证明物料快照",
        }
    elif material is None:
        exception = {
            "reason": "material_missing_or_cross_tenant",
            "message": "同租户找不到该行物料ID对应的物料",
        }
    elif getattr(material, "deleted_at", None):
        exception = {
            "reason": "material_deleted",
            "message": "物料已删除，不能用当前物料资料证明历史快照",
        }
    else:
        canonical_code = _canonical_material_code(material)
        material_name = str(getattr(material, "name", None) or "").strip()
        evidence.update(
            {
                "material_code": canonical_code or None,
                "material_name": material_name or None,
            }
        )
        conflicts: List[str] = []
        if existing_code and canonical_code and existing_code != canonical_code:
            conflicts.append("material_code")
        if existing_name and material_name and existing_name != material_name:
            conflicts.append("material_name")
        if conflicts:
            exception = {
                "reason": "conflicting_material_snapshot_evidence",
                "message": "行内已有快照与当前物料资料不一致，禁止用当前资料推断其余缺值",
                "conflict_fields": conflicts,
                "existing_material_code": existing_code or None,
                "existing_material_name": existing_name or None,
                "evidence_material_code": canonical_code or None,
                "evidence_material_name": material_name or None,
            }
        else:
            if _is_blank(getattr(item, "material_code", None)):
                if canonical_code:
                    updates["material_code"] = canonical_code
                else:
                    exception = {
                        "reason": "material_code_evidence_empty",
                        "message": "物料主编码为空，无法证明物料编码",
                    }
            if _is_blank(getattr(item, "material_name", None)):
                if material_name:
                    updates["material_name"] = material_name
                elif exception is None:
                    exception = {
                        "reason": "material_name_evidence_empty",
                        "message": "物料名称为空，无法证明物料名称",
                    }
            if not updates and exception is None:
                exception = {
                    "reason": "no_blank_snapshot_fields",
                    "message": "行快照已非空，无需修复",
                }

    return {"updates": updates, "evidence": evidence, "exception": exception}


async def _apply_blank_fields(
    model: Type[Any],
    *,
    tenant_id: int,
    row_id: int,
    updates: Dict[str, str],
    operator_id: int,
    operator_name: str,
) -> List[str]:
    """按字段条件更新空值（含纯空白字符串），避免并发下覆盖已被业务写入的非空快照。"""
    applied_fields: List[str] = []
    async with in_transaction():
        current = await model.filter(tenant_id=tenant_id, id=row_id).select_for_update().first()
        if current is None:
            return applied_fields
        field_updates: Dict[str, Any] = {}
        for field, value in updates.items():
            if _is_blank(getattr(current, field, None)):
                field_updates[field] = value
                applied_fields.append(field)
        if applied_fields:
            field_updates["updated_by"] = operator_id
            field_updates["updated_by_name"] = operator_name
            field_updates["updated_at"] = now_utc()
            await model.filter(tenant_id=tenant_id, id=row_id).update(**field_updates)
    return applied_fields


class ProcurementHistoryRepairService:
    """279/282 共用的有界历史修复入口。tenant_id 必须显式传入。"""

    def _assert_tenant(self, tenant_id: int) -> int:
        tid = int(tenant_id or 0)
        if tid <= 0:
            raise ValueError("历史修复必须显式指定 positive tenant_id")
        return tid

    async def repair_inquiry_material_snapshots(
        self,
        *,
        tenant_id: int,
        dry_run: bool = True,
        limit: Optional[int] = None,
        operator_id: int = 0,
        operator_name: str = SYSTEM_REPAIR_OPERATOR_NAME,
    ) -> Dict[str, Any]:
        """spec 279：只补询价行空物料编码/名称，证据来自同租户未删除物料。"""
        tid = self._assert_tenant(tenant_id)
        result = _base_result("purchase_inquiry_item_material_snapshots", tid, dry_run)
        stats = result["stats"]

        from apps.kuaizhizao.models.purchase_inquiry import PurchaseInquiry

        active_inquiry_ids = list(
            await PurchaseInquiry.filter(
                tenant_id=tid,
                deleted_at__isnull=True,
            ).values_list("id", flat=True)
        )
        if not active_inquiry_ids:
            return result
        all_items = await PurchaseInquiryItem.filter(
            tenant_id=tid,
            inquiry_id__in=active_inquiry_ids,
        ).order_by("id").all()
        items = [
            it
            for it in all_items
            if _is_blank(getattr(it, "material_code", None))
            or _is_blank(getattr(it, "material_name", None))
        ]
        if limit:
            items = items[: int(limit)]
        stats["scanned_rows"] = len(items)

        material_ids = sorted(
            {int(item.material_id) for item in items if getattr(item, "material_id", None)}
        )
        materials = (
            await Material.filter(tenant_id=tid, id__in=material_ids).all()
            if material_ids
            else []
        )
        material_by_id = {int(m.id): m for m in materials if getattr(m, "id", None) is not None}

        for item in items:
            row_id = int(item.id)
            material = material_by_id.get(int(item.material_id or 0))
            decision = evaluate_inquiry_material_snapshot_repair(item, material)
            updates = decision["updates"]
            if not updates:
                stats["skipped_rows"] += 1
            else:
                stats["candidate_rows"] += 1
            if decision["exception"] is not None:
                stats["exception_rows"] += 1
                result["exceptions"].append(
                    {
                        "row_id": row_id,
                        "inquiry_id": getattr(item, "inquiry_id", None),
                        "material_id": getattr(item, "material_id", None),
                        **decision["exception"],
                    }
                )
            if not updates:
                continue

            before = {
                "material_code": getattr(item, "material_code", None),
                "material_name": getattr(item, "material_name", None),
            }
            entry: Dict[str, Any] = {
                "row_id": row_id,
                "inquiry_id": getattr(item, "inquiry_id", None),
                "material_id": getattr(item, "material_id", None),
                "before": before,
                "after": {**before, **updates},
                "updates": dict(updates),
                "evidence": decision["evidence"],
            }
            stats["planned_rows"] += 1
            stats["planned_fields"] += len(updates)
            if dry_run:
                entry["status"] = "planned"
            else:
                applied_fields = await _apply_blank_fields(
                    PurchaseInquiryItem,
                    tenant_id=tid,
                    row_id=row_id,
                    updates=updates,
                    operator_id=operator_id,
                    operator_name=operator_name,
                )
                entry["applied_fields"] = applied_fields
                stats["applied_fields"] += len(applied_fields)
                if len(applied_fields) == len(updates):
                    entry["status"] = "applied"
                    stats["applied_rows"] += 1
                elif applied_fields:
                    entry["status"] = "partially_applied"
                    stats["partially_applied_rows"] += 1
                else:
                    entry["status"] = "not_applied_values_already_present"
                    stats["skipped_rows"] += 1
            result["changes"].append(entry)
        return result

    def _normalize_source_type(self, source_type: Any) -> str:
        return str(source_type or "").strip().lower().replace("-", "_").replace(" ", "_")

    def _source_model_and_code_field(self, source_type: Any) -> Tuple[Optional[Type[Any]], Optional[str], str]:
        normalized = self._normalize_source_type(source_type)
        if normalized in {"sales_order", "salesorder"}:
            return SalesOrder, "order_code", "sales_order"
        if normalized in {"demandcomputation", "demand_computation"}:
            return DemandComputation, "computation_code", "demand_computation"
        if normalized in {"replenishmentsuggestion", "replenishment_suggestion"}:
            return ReplenishmentSuggestion, None, "replenishment_suggestion"
        if normalized in {"material_call", "material_call_request"}:
            return MaterialCallRequest, "code", "material_call"
        if normalized == "work_order":
            return WorkOrder, "code", "work_order"
        return None, None, normalized or "empty"

    async def resolve_requisition_source_code_evidence(
        self,
        *,
        tenant_id: int,
        source_type: Any,
        source_id: Any,
    ) -> Dict[str, Any]:
        """按真实 source_type/source_id 找同租户源单编码；找不到不猜。"""
        if not source_type:
            return {
                "code": None,
                "evidence": {},
                "exception": {
                    "reason": "missing_source_type",
                    "message": "来源类型为空，无法证明来源编码",
                },
            }
        if not source_id:
            return {
                "code": None,
                "evidence": {"source_type": source_type},
                "exception": {
                    "reason": "missing_source_id",
                    "message": "来源ID为空，无法证明来源编码",
                },
            }
        model, code_field, normalized = self._source_model_and_code_field(source_type)
        evidence: Dict[str, Any] = {
            "source_type": source_type,
            "normalized_source_type": normalized,
            "source_id": int(source_id),
        }
        if model is None:
            return {
                "code": None,
                "evidence": evidence,
                "exception": {
                    "reason": "unsupported_source_type",
                    "message": "该来源类型没有已确认的可证明编码解析器",
                },
            }
        source = await model.get_or_none(
            tenant_id=tenant_id,
            id=int(source_id),
            deleted_at__isnull=True,
        )
        if source is None:
            return {
                "code": None,
                "evidence": evidence,
                "exception": {
                    "reason": "source_missing_or_deleted",
                    "message": "同租户找不到未删除源单，禁止按数字ID猜编码",
                },
            }
        evidence["source_exists"] = True
        if normalized == "replenishment_suggestion":
            # 现行写入可能是 RS-id 或 RS-id+n；历史行只存首建议 ID，无法证明合并条数。
            return {
                "code": None,
                "evidence": evidence,
                "exception": {
                    "reason": "unprovable_replenishment_merge_count",
                    "message": "补货建议来源可证明首建议ID，但无法证明历史合并条数，禁止重建编码",
                },
            }
        code = str(getattr(source, code_field or "", None) or "").strip()
        evidence["source_code"] = code or None
        if not code:
            return {
                "code": None,
                "evidence": evidence,
                "exception": {
                    "reason": "source_code_empty",
                    "message": "源单编码为空，无法证明来源编码",
                },
            }
        return {"code": code, "evidence": evidence, "exception": None}

    async def repair_requisition_source_codes(
        self,
        *,
        tenant_id: int,
        dry_run: bool = True,
        limit: Optional[int] = None,
        operator_id: int = 0,
        operator_name: str = SYSTEM_REPAIR_OPERATOR_NAME,
    ) -> Dict[str, Any]:
        """spec 282：只补采购申请空 source_code，证据来自同租户 source_type/source_id。"""
        tid = self._assert_tenant(tenant_id)
        result = _base_result("purchase_requisition_source_codes", tid, dry_run)
        stats = result["stats"]

        from apps.kuaizhizao.models.document_relation import DocumentRelation

        all_rows = await PurchaseRequisition.filter(
            tenant_id=tid,
            deleted_at__isnull=True,
        ).filter(
            Q(source_type__not_isnull=True) | Q(source_id__not_isnull=True)
        ).order_by("id").all()
        rows = [r for r in all_rows if _is_blank(getattr(r, "source_code", None))]
        if limit:
            rows = rows[: int(limit)]
        stats["scanned_rows"] = len(rows)

        req_ids = [int(r.id) for r in rows if getattr(r, "id", None) is not None]
        rels_by_req: Dict[int, List[Any]] = {}
        if req_ids:
            for rel in await DocumentRelation.filter(
                tenant_id=tid,
                target_type="purchase_requisition",
                target_id__in=req_ids,
            ).all():
                rels_by_req.setdefault(int(rel.target_id), []).append(rel)

        for row in rows:
            row_id = int(row.id)
            resolution = await self.resolve_requisition_source_code_evidence(
                tenant_id=tid,
                source_type=getattr(row, "source_type", None),
                source_id=getattr(row, "source_id", None),
            )
            if resolution["exception"] is None and resolution["code"]:
                expected_type = self._normalize_source_type(getattr(row, "source_type", None))
                expected_id = int(getattr(row, "source_id", 0) or 0)
                for rel in rels_by_req.get(row_id, []):
                    rel_type = self._normalize_source_type(getattr(rel, "source_type", None))
                    rel_id = int(getattr(rel, "source_id", 0) or 0)
                    rel_code = str(getattr(rel, "source_code", None) or "").strip()
                    if (
                        (rel_type and expected_type and rel_type != expected_type)
                        or (rel_id > 0 and expected_id > 0 and rel_id != expected_id)
                        or (rel_code and rel_code != resolution["code"])
                    ):
                        resolution = {
                            "code": None,
                            "evidence": {
                                **resolution["evidence"],
                                "relation_source_type": getattr(rel, "source_type", None),
                                "relation_source_id": rel_id,
                                "relation_source_code": rel_code or None,
                            },
                            "exception": {
                                "reason": "source_relation_conflict",
                                "message": "单据关联记录与采购申请源单字段或编码不一致，禁止自动覆盖",
                            },
                        }
                        break
            code = resolution["code"]
            if resolution["exception"] is not None:
                stats["exception_rows"] += 1
                result["exceptions"].append(
                    {
                        "row_id": row_id,
                        "requisition_code": getattr(row, "requisition_code", None),
                        "source_type": getattr(row, "source_type", None),
                        "source_id": getattr(row, "source_id", None),
                        **resolution["exception"],
                    }
                )
            if not code:
                stats["skipped_rows"] += 1
                continue

            stats["candidate_rows"] += 1
            stats["planned_rows"] += 1
            stats["planned_fields"] += 1
            before = {"source_code": getattr(row, "source_code", None)}
            entry = {
                "row_id": row_id,
                "requisition_code": getattr(row, "requisition_code", None),
                "source_type": getattr(row, "source_type", None),
                "source_id": getattr(row, "source_id", None),
                "before": before,
                "after": {"source_code": code},
                "updates": {"source_code": code},
                "evidence": resolution["evidence"],
            }
            if dry_run:
                entry["status"] = "planned"
            else:
                applied_fields = await _apply_blank_fields(
                    PurchaseRequisition,
                    tenant_id=tid,
                    row_id=row_id,
                    updates={"source_code": code},
                    operator_id=operator_id,
                    operator_name=operator_name,
                )
                entry["applied_fields"] = applied_fields
                stats["applied_fields"] += len(applied_fields)
                if applied_fields:
                    entry["status"] = "applied"
                    stats["applied_rows"] += 1
                else:
                    entry["status"] = "not_applied_values_already_present"
                    stats["skipped_rows"] += 1
            result["changes"].append(entry)
        return result

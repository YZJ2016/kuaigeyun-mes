"""集团主数据分配服务（spec 527）。

负责物料、客户、供应商从管控型集团向直属子公司的复制/认领、锁定字段同步，
以及普通更新入口的服务端锁定校验。分配关系本身复用 spec 526 的
``GroupAssignmentService`` 底座。
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Iterable, Mapping, Optional, Type

from tortoise.backends.base.client import BaseDBAsyncClient
from tortoise.transactions import in_transaction

from apps.master_data.models.customer import Customer
from apps.master_data.models.material import Material
from apps.master_data.models.supplier import Supplier
from core.utils.model_audit import load_audit_fields_for_create, load_audit_fields_for_update
from infra.domain.tenant_context import with_tenant
from infra.exceptions.exceptions import AuthorizationError, ConflictError, NotFoundError, ValidationError
from infra.models.group_assignment import GroupAssignmentRelation, GroupAssignmentStatus
from infra.models.tenant import Tenant, TenantOrganizationType
from infra.services.group_assignment_service import GroupAssignmentService

OBJECT_TYPE_MATERIAL = "material"
OBJECT_TYPE_CUSTOMER = "customer"
OBJECT_TYPE_SUPPLIER = "supplier"
OBJECT_TYPES = frozenset({OBJECT_TYPE_MATERIAL, OBJECT_TYPE_CUSTOMER, OBJECT_TYPE_SUPPLIER})

SAME_CODE_CLAIM = "claim"
SAME_CODE_SKIP = "skip"
SAME_CODE_STRATEGIES = frozenset({SAME_CODE_CLAIM, SAME_CODE_SKIP})

MATERIAL_LOCKED_FIELDS = [
    "main_code",
    "code",
    "name",
    "specification",
    "base_unit",
    "inventory_unit",
    "units",
    "batch_managed",
    "serial_managed",
    "variant_managed",
    "variant_attributes",
    "source_type",
    "inventory_category",
    "is_active",
]

CUSTOMER_LOCKED_FIELDS = [
    "code",
    "name",
    "short_name",
    "category",
    "tax_registration_no",
    "invoice_title",
    "invoice_type_code",
    "taxpayer_type_code",
    "legal_representative",
    "enterprise_type_code",
    "is_active",
]

SUPPLIER_LOCKED_FIELDS = [
    "code",
    "name",
    "short_name",
    "category",
    "tax_registration_no",
    "invoice_title",
    "invoice_type_code",
    "taxpayer_type_code",
    "legal_representative",
    "enterprise_type_code",
    "is_active",
]

LOCKED_FIELDS_BY_TYPE = {
    OBJECT_TYPE_MATERIAL: MATERIAL_LOCKED_FIELDS,
    OBJECT_TYPE_CUSTOMER: CUSTOMER_LOCKED_FIELDS,
    OBJECT_TYPE_SUPPLIER: SUPPLIER_LOCKED_FIELDS,
}

MODEL_BY_TYPE: dict[str, Type[Material] | Type[Customer] | Type[Supplier]] = {
    OBJECT_TYPE_MATERIAL: Material,
    OBJECT_TYPE_CUSTOMER: Customer,
    OBJECT_TYPE_SUPPLIER: Supplier,
}

# 可复制字段不含目标组织本地外键/配置：物料分组、工艺路线、批号/序列号规则、
# 质检方案、材质档案、source_config、defaults、扩展字段、外部同步时间；客户池/业务员、
# 供应商采购员/评级、外部同步时间也均为目标组织自管。
MATERIAL_COPY_FIELDS = [
    "main_code",
    "code",
    "name",
    "specification",
    "base_unit",
    "inventory_unit",
    "units",
    "batch_managed",
    "serial_managed",
    "variant_managed",
    "variant_attributes",
    "source_type",
    "over_report_mode",
    "over_report_value",
    "over_receipt_tolerance_pct",
    "over_issue_tolerance_pct",
    "description",
    "brand",
    "model",
    "texture",
    "inventory_category",
    "images",
    "weight",
    "volume",
    "barcode",
    "shelf_life_managed",
    "shelf_life_days",
    "is_giftable",
    "reference_cost",
    "country_of_origin",
    "customs_code",
    "is_active",
]

CUSTOMER_COPY_FIELDS = [
    "code",
    "name",
    "short_name",
    "contact_person",
    "phone",
    "email",
    "contacts",
    "settlement_accounts",
    "addresses",
    "address",
    "category",
    "project_description",
    "intent_material_name",
    "region_text",
    "market_scope",
    "country_code",
    "campaign_name",
    "required_capacity_text",
    "contact_title",
    "industry_code",
    "customer_level_code",
    "estimated_annual_purchase",
    "lead_source_code",
    "credit_limit",
    "tax_registration_no",
    "invoice_title",
    "invoice_address",
    "invoice_phone",
    "invoice_bank_name",
    "invoice_bank_account",
    "invoice_type_code",
    "taxpayer_type_code",
    "invoice_tax_rate",
    "legal_representative",
    "enterprise_type_code",
    "partner_type",
    "biz_function",
    "payment_terms_days",
    "default_payment_method_code",
    "default_payment_wire_percent",
    "default_payment_acceptance_percent",
    "settlement_terms_code",
    "default_currency_code",
    "default_exchange_rate",
    "finance_contact_name",
    "finance_contact_phone",
    "finance_contact_email",
    "delivery_contact_name",
    "delivery_contact_phone",
    "delivery_address",
    "is_active",
]

SUPPLIER_COPY_FIELDS = [
    "code",
    "name",
    "short_name",
    "contact_person",
    "phone",
    "email",
    "contacts",
    "settlement_accounts",
    "addresses",
    "address",
    "category",
    "contact_title",
    "industry_code",
    "estimated_annual_purchase",
    "source_channel_code",
    "credit_limit",
    "tax_registration_no",
    "invoice_title",
    "invoice_address",
    "invoice_phone",
    "invoice_bank_name",
    "invoice_bank_account",
    "invoice_type_code",
    "taxpayer_type_code",
    "legal_representative",
    "enterprise_type_code",
    "payment_terms_days",
    "default_payment_method_code",
    "default_payment_wire_percent",
    "default_payment_acceptance_percent",
    "settlement_terms_code",
    "default_currency_code",
    "default_exchange_rate",
    "finance_contact_name",
    "finance_contact_phone",
    "finance_contact_email",
    "delivery_contact_name",
    "delivery_contact_phone",
    "delivery_address",
    "is_active",
    "qualification_status",
    "qualifications",
]

COPY_FIELDS_BY_TYPE = {
    OBJECT_TYPE_MATERIAL: MATERIAL_COPY_FIELDS,
    OBJECT_TYPE_CUSTOMER: CUSTOMER_COPY_FIELDS,
    OBJECT_TYPE_SUPPLIER: SUPPLIER_COPY_FIELDS,
}


def normalize_object_type(object_type: str) -> str:
    value = str(object_type or "").strip().lower()
    if value not in OBJECT_TYPES:
        raise ValidationError("分配对象类型仅支持 material/customer/supplier")
    return value


def locked_fields_for(object_type: str) -> list[str]:
    return list(LOCKED_FIELDS_BY_TYPE[normalize_object_type(object_type)])


def _text(value: Any) -> str:
    return str(value or "").strip()


def _same_text(left: Any, right: Any) -> bool:
    return _text(left).casefold() == _text(right).casefold()


def _canonical_json(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _canonical_json(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        return [_canonical_json(item) for item in value]
    return value


def _blank_variant_attrs(value: Any) -> bool:
    return value is None or value == {}


def _copy_payload(source: Any, object_type: str, target_tenant_id: int) -> dict[str, Any]:
    payload = {
        field: deepcopy(getattr(source, field, None))
        for field in COPY_FIELDS_BY_TYPE[object_type]
    }
    payload["tenant_id"] = target_tenant_id
    if object_type == OBJECT_TYPE_MATERIAL:
        if not _text(payload.get("code")):
            payload["code"] = payload.get("main_code")
        # 目标组织本地引用与配置一律不跨组织复制。
        payload.update(
            {
                "group_id": None,
                "process_route_id": None,
                "default_batch_rule_id": None,
                "default_serial_rule_id": None,
                "texture_ref_id": None,
                "default_inspection_plan_id": None,
                "inspection_mode": "none",
                "inspection_stages": None,
                "source_config": None,
                "defaults": None,
                "images": deepcopy(getattr(source, "images", None)),
                "ext_field1": None,
                "ext_field2": None,
                "ext_field3": None,
                "ext_field4": None,
                "ext_field5": None,
                "external_sync_at": None,
                "bom_updated_at": None,
            }
        )
    elif object_type == OBJECT_TYPE_CUSTOMER:
        payload.update(
            {
                "salesman_id": None,
                "salesman_name": None,
                "pool_status": "pool",
                "assigned_at": None,
                "last_follow_up_at": None,
                "recycle_at": None,
                "follow_status": "pending",
                "revenue_recognition_override": None,
                "contract_billing_mode": None,
                "external_sync_at": None,
            }
        )
    else:
        payload.update(
            {
                "buyer_id": None,
                "buyer_name": None,
                "payable_recognition_override": None,
                "rating_grade": None,
                "rating_score": None,
                "rated_at": None,
                "external_sync_at": None,
            }
        )
    return payload


def _business_code(record: Any, object_type: str) -> str:
    if object_type == OBJECT_TYPE_MATERIAL:
        return _text(getattr(record, "code", None)) or _text(getattr(record, "main_code", None))
    return _text(getattr(record, "code", None))


def _result(
    *,
    object_type: str,
    target_tenant_id: int,
    source_record: Any | None,
    status: str,
    message: str = "",
    target_record: Any | None = None,
    assignment: GroupAssignmentRelation | None = None,
) -> dict[str, Any]:
    return {
        "object_type": object_type,
        "target_tenant_id": target_tenant_id,
        "source_record_id": getattr(source_record, "id", None),
        "source_record_uuid": getattr(source_record, "uuid", None),
        "source_record_code": _business_code(source_record, object_type) if source_record else "",
        "target_record_id": getattr(target_record, "id", None),
        "target_record_uuid": getattr(target_record, "uuid", None),
        "target_record_code": _business_code(target_record, object_type) if target_record else "",
        "assignment_id": getattr(assignment, "id", None),
        "assignment_status": getattr(assignment, "status", None),
        "status": status,
        "message": message,
    }


def _locked_changes(record: Any, proposed: Mapping[str, Any], locked_fields: Iterable[str]) -> list[str]:
    changed: list[str] = []
    for field in locked_fields:
        if field not in proposed:
            continue
        current = getattr(record, field, None)
        incoming = proposed[field]
        if _canonical_json(incoming) != _canonical_json(current):
            changed.append(field)
    return changed


async def active_assignment_for_target_record(
    *,
    object_type: str,
    tenant_id: int,
    target_record_uuid: str,
    using_db: Optional[BaseDBAsyncClient] = None,
) -> GroupAssignmentRelation | None:
    """读取目标记录当前生效的集团分配关系（关系表为平台级）。"""
    query = GroupAssignmentRelation.filter(
        object_type=normalize_object_type(object_type),
        target_tenant_id=int(tenant_id),
        target_record_uuid=str(target_record_uuid),
        status=GroupAssignmentStatus.ACTIVE,
    )
    if using_db is not None:
        query = query.using_db(using_db)
    return await query.first()


async def assert_group_update_allowed(
    *,
    tenant_id: int,
    object_type: str,
    record: Any,
    proposed: Mapping[str, Any],
    using_db: Optional[BaseDBAsyncClient] = None,
) -> None:
    """若目标记录受集团管控，禁止在本组织修改会变化的锁定字段。"""
    relation = await active_assignment_for_target_record(
        object_type=object_type,
        tenant_id=tenant_id,
        target_record_uuid=str(record.uuid),
        using_db=using_db,
    )
    if not relation:
        return
    locked = list(relation.locked_fields or locked_fields_for(object_type))
    changed = _locked_changes(record, proposed, locked)
    if changed:
        raise ValidationError(
            "该记录由集团分配管控，不能在本组织修改锁定字段: " + ", ".join(changed)
        )


async def assert_group_bulk_update_allowed(
    *,
    tenant_id: int,
    object_type: str,
    queryset,
    proposed_factory,
    action_label: str,
) -> None:
    """批量/同步整批写入前校验：受控记录若会改变锁定字段则拒绝本动作。

    queryset 应先带齐本次业务过滤条件；本函数只在其中筛出存在生效分配关系的
    记录物化，避免大批量同步时把全部候选行读入内存。
    """
    relations = await GroupAssignmentRelation.filter(
        object_type=normalize_object_type(object_type),
        target_tenant_id=int(tenant_id),
        status=GroupAssignmentStatus.ACTIVE,
    ).values_list("target_record_uuid", flat=True)
    controlled_uuids = [str(item) for item in relations if item]
    if not controlled_uuids:
        return
    rows = await queryset.filter(uuid__in=controlled_uuids).all()
    blocked = await filter_records_with_locked_changes(
        tenant_id=tenant_id,
        object_type=object_type,
        records=rows,
        proposed_factory=proposed_factory,
    )
    if blocked:
        preview = ", ".join(
            f"{_business_code(row, object_type)}({','.join(fields[:3])})"
            for row, fields in blocked[:5]
        )
        raise ValidationError(f"集团分配管控的记录不能{action_label}: {preview}")


async def filter_records_with_locked_changes(
    *,
    tenant_id: int,
    object_type: str,
    records: Iterable[Any],
    proposed_factory,
) -> list[tuple[Any, list[str]]]:
    """批量路径用：返回会改变锁定字段的受控记录及字段清单。"""
    rows = list(records or [])
    if not rows:
        return []
    relations = await GroupAssignmentRelation.filter(
        object_type=normalize_object_type(object_type),
        target_tenant_id=int(tenant_id),
        target_record_uuid__in=[str(row.uuid) for row in rows],
        status=GroupAssignmentStatus.ACTIVE,
    ).all()
    by_uuid = {str(item.target_record_uuid): item for item in relations}
    blocked: list[tuple[Any, list[str]]] = []
    for row in rows:
        relation = by_uuid.get(str(row.uuid))
        if not relation:
            continue
        proposed = proposed_factory(row)
        changed = _locked_changes(row, proposed, list(relation.locked_fields or locked_fields_for(object_type)))
        if changed:
            blocked.append((row, changed))
    return blocked


class GroupDataDistributionService:
    """物料、客户、供应商集团分配领域服务。"""

    def __init__(self) -> None:
        self.assignment_service = GroupAssignmentService()

    async def list_available_targets(self, source_tenant_id: int) -> list[Tenant]:
        await self.assignment_service.assert_controlling_group(source_tenant_id)
        return await Tenant.filter(
            parent_tenant_id=int(source_tenant_id),
            is_subtenant=True,
            organization_type=TenantOrganizationType.SUBSIDIARY,
        ).order_by("id").all()

    async def distribute(
        self,
        *,
        source_tenant_id: int,
        object_type: str,
        source_record_uuids: list[str],
        target_tenant_ids: list[int],
        same_code_strategy: str,
        current_user_id: int,
    ) -> list[dict[str, Any]]:
        object_type = normalize_object_type(object_type)
        strategy = str(same_code_strategy or "").strip().lower()
        if strategy not in SAME_CODE_STRATEGIES:
            raise ValidationError("同编码处理策略仅支持 claim 或 skip")
        uuids = list(dict.fromkeys(str(item).strip() for item in source_record_uuids if str(item).strip()))
        target_ids = list(dict.fromkeys(int(item) for item in target_tenant_ids or []))
        if not uuids:
            raise ValidationError("请选择要分配的记录")
        if not target_ids:
            raise ValidationError("请选择目标子公司")

        async with with_tenant(source_tenant_id, reason="集团分配读取来源主数据"):
            await self.assignment_service.assert_controlling_group(source_tenant_id)
            model = MODEL_BY_TYPE[object_type]
            rows = await model.filter(
                tenant_id=source_tenant_id,
                uuid__in=uuids,
                deleted_at__isnull=True,
            ).all()
            by_uuid = {str(row.uuid): row for row in rows}
            ordered: list[Any | None] = [by_uuid.get(item) for item in uuids]
            if object_type == OBJECT_TYPE_MATERIAL:
                # 属性 SKU 依赖同 main_code 主物料；同批分配时先复制主物料。
                ordered.sort(
                    key=lambda row: 1
                    if row is not None and not _blank_variant_attrs(getattr(row, "variant_attributes", None))
                    else 0
                )

            results: list[dict[str, Any]] = []
            for target_id in target_ids:
                for source in ordered:
                    if source is None:
                        results.append(
                            _result(
                                object_type=object_type,
                                target_tenant_id=target_id,
                                source_record=None,
                                status="failed",
                                message="来源记录不存在或已删除",
                            )
                        )
                        continue
                    try:
                        results.append(
                            await self._distribute_one(
                                source_tenant_id=source_tenant_id,
                                target_tenant_id=target_id,
                                object_type=object_type,
                                source=source,
                                same_code_strategy=strategy,
                                current_user_id=current_user_id,
                            )
                        )
                    except Exception as exc:  # noqa: BLE001 - 每个目标独立返回失败，不影响其他目标
                        results.append(
                            _result(
                                object_type=object_type,
                                target_tenant_id=target_id,
                                source_record=source,
                                status="failed",
                                message=str(exc),
                            )
                        )
            return results

    async def _distribute_one(
        self,
        *,
        source_tenant_id: int,
        target_tenant_id: int,
        object_type: str,
        source: Any,
        same_code_strategy: str,
        current_user_id: int,
    ) -> dict[str, Any]:
        model = MODEL_BY_TYPE[object_type]
        async with in_transaction() as conn:
            await self.assignment_service.assert_controlling_group_target(
                source_tenant_id,
                target_tenant_id,
                using_db=conn,
                lock_rows=True,
            )
            relation = await GroupAssignmentRelation.filter(
                object_type=object_type,
                source_tenant_id=source_tenant_id,
                source_record_id=source.id,
                target_tenant_id=target_tenant_id,
            ).using_db(conn).select_for_update().first()
            create_audit = await load_audit_fields_for_create(source_tenant_id, current_user_id)
            update_audit = await load_audit_fields_for_update(source_tenant_id, current_user_id)

            async with with_tenant(target_tenant_id, reason="集团分配写入目标子公司主数据"):
                target = None
                if relation and relation.status == GroupAssignmentStatus.ACTIVE:
                    target = await model.filter(
                        tenant_id=target_tenant_id,
                        uuid=relation.target_record_uuid,
                        deleted_at__isnull=True,
                    ).using_db(conn).select_for_update().first()
                    if target:
                        return _result(
                            object_type=object_type,
                            target_tenant_id=target_tenant_id,
                            source_record=source,
                            target_record=target,
                            assignment=relation,
                            status="already_assigned",
                            message="该记录已分配，重复请求未重复创建",
                        )

                if relation and relation.status != GroupAssignmentStatus.ACTIVE:
                    target = await model.filter(
                        tenant_id=target_tenant_id,
                        uuid=relation.target_record_uuid,
                        deleted_at__isnull=True,
                    ).using_db(conn).select_for_update().first()

                if target is None:
                    code = _business_code(source, object_type)
                    target = await model.filter(
                        tenant_id=target_tenant_id,
                        code=code,
                        deleted_at__isnull=True,
                    ).using_db(conn).select_for_update().first()
                    if target is None and object_type == OBJECT_TYPE_MATERIAL and _blank_variant_attrs(
                        getattr(source, "variant_attributes", None)
                    ):
                        # 历史物料可能只有 main_code、code 为空；主物料/普通物料按主编码识别同码。
                        target = await model.filter(
                            tenant_id=target_tenant_id,
                            main_code=code,
                            deleted_at__isnull=True,
                        ).using_db(conn).select_for_update().first()
                    if target:
                        if same_code_strategy == SAME_CODE_SKIP:
                            return _result(
                                object_type=object_type,
                                target_tenant_id=target_tenant_id,
                                source_record=source,
                                target_record=target,
                                status="skipped",
                                message="目标组织已存在同编码记录，按策略跳过",
                            )
                        conflict = self._claim_conflict(object_type, source, target)
                        if conflict:
                            raise ConflictError(conflict)
                        blocking = await GroupAssignmentRelation.filter(
                            object_type=object_type,
                            target_tenant_id=target_tenant_id,
                            target_record_uuid=str(target.uuid),
                            status=GroupAssignmentStatus.ACTIVE,
                        ).using_db(conn).first()
                        if blocking:
                            raise ConflictError("目标记录已受其他集团分配关系管控，不能重复认领")
                        await self._apply_locked_fields(
                            object_type,
                            source,
                            target,
                            source_tenant_id=source_tenant_id,
                            current_user_id=current_user_id,
                            using_db=conn,
                            update_audit=update_audit,
                        )
                        action = "claimed"
                    else:
                        await self._assert_copy_allowed(object_type, source, target_tenant_id, conn)
                        payload = _copy_payload(source, object_type, target_tenant_id)
                        payload.update(create_audit)
                        target = await model.create(using_db=conn, **payload)
                        action = "created"
                else:
                    blocking = await GroupAssignmentRelation.filter(
                        object_type=object_type,
                        target_tenant_id=target_tenant_id,
                        target_record_uuid=str(target.uuid),
                        status=GroupAssignmentStatus.ACTIVE,
                    ).using_db(conn).first()
                    if blocking:
                        raise ConflictError("目标记录已受其他集团分配关系管控，不能重新分配")
                    await self._apply_locked_fields(
                        object_type,
                        source,
                        target,
                        source_tenant_id=source_tenant_id,
                        current_user_id=current_user_id,
                        using_db=conn,
                        update_audit=update_audit,
                    )
                    action = "reassigned"

                # create_assignment 必须在来源组织上下文执行；其内部嵌套事务复用当前 conn。
            assignment = await self.assignment_service.create_assignment(
                source_tenant_id=source_tenant_id,
                target_tenant_id=target_tenant_id,
                object_type=object_type,
                source_record_id=source.id,
                source_record_uuid=str(source.uuid),
                source_record_code=_business_code(source, object_type),
                target_record_id=target.id,
                target_record_uuid=str(target.uuid),
                locked_fields=locked_fields_for(object_type),
                current_user_id=current_user_id,
            )
            return _result(
                object_type=object_type,
                target_tenant_id=target_tenant_id,
                source_record=source,
                target_record=target,
                assignment=assignment,
                status=action,
            )

    @staticmethod
    def _claim_conflict(object_type: str, source: Any, target: Any) -> str:
        if not _same_text(getattr(source, "name", None), getattr(target, "name", None)):
            return "目标组织同编码记录名称不同，不能认领"
        if object_type == OBJECT_TYPE_MATERIAL:
            if not _same_text(getattr(source, "main_code", None), getattr(target, "main_code", None)):
                return "目标组织同编码物料主编码不同，不能认领"
            if _text(source.specification) and _text(target.specification) and not _same_text(
                source.specification, target.specification
            ):
                return "目标组织同编码物料规格不同，不能认领"
            if not _same_text(source.base_unit, target.base_unit):
                return "目标组织同编码物料基础单位不同，不能认领"
            if _canonical_json(source.variant_attributes) != _canonical_json(target.variant_attributes):
                return "目标组织同编码物料属性组合不同，不能认领"
        else:
            source_tax = _text(getattr(source, "tax_registration_no", None))
            target_tax = _text(getattr(target, "tax_registration_no", None))
            if source_tax and target_tax and source_tax != target_tax:
                return "目标组织同编码记录税号不同，不能认领"
        return ""

    @staticmethod
    async def _apply_locked_fields(
        object_type: str,
        source: Any,
        target: Any,
        *,
        source_tenant_id: int,
        current_user_id: int,
        using_db: BaseDBAsyncClient,
        update_audit: Optional[dict[str, Any]] = None,
    ) -> list[str]:
        changed: list[str] = []
        old_material_main_code = _text(getattr(target, "main_code", None))
        for field in locked_fields_for(object_type):
            value = deepcopy(getattr(source, field, None))
            if _canonical_json(getattr(target, field, None)) != _canonical_json(value):
                setattr(target, field, value)
                changed.append(field)
        if changed:
            audit = update_audit or await load_audit_fields_for_update(source_tenant_id, current_user_id)
            for field, value in audit.items():
                setattr(target, field, value)
            await target.save(using_db=using_db, update_fields=[*changed, *audit.keys()])
            if object_type == OBJECT_TYPE_MATERIAL and "main_code" in changed:
                # main_code 是物料族键：源端改主编号时本地服务会整族级联，集团同步也必须
                # 保持同一目标族一致；SKU 的独立 code 保留，主行 code=old_main 时随主编号改。
                new_main_code = _text(getattr(source, "main_code", None))
                if old_material_main_code and new_main_code:
                    family_rows = await Material.filter(
                        tenant_id=target.tenant_id,
                        main_code=old_material_main_code,
                        deleted_at__isnull=True,
                    ).using_db(using_db).all()
                    for row in family_rows:
                        if row.id == target.id:
                            continue
                        row_fields = ["main_code"]
                        row.main_code = new_main_code
                        if not _text(getattr(row, "code", None)) or _text(row.code) == old_material_main_code:
                            row.code = new_main_code
                            row_fields.append("code")
                        for field, value in audit.items():
                            setattr(row, field, value)
                        await row.save(
                            using_db=using_db,
                            update_fields=[*row_fields, *audit.keys()],
                        )
        return changed

    @staticmethod
    async def _assert_copy_allowed(
        object_type: str,
        source: Any,
        target_tenant_id: int,
        using_db: BaseDBAsyncClient,
    ) -> None:
        if object_type == OBJECT_TYPE_MATERIAL:
            if not _blank_variant_attrs(getattr(source, "variant_attributes", None)):
                family_rows = await Material.filter(
                    tenant_id=target_tenant_id,
                    main_code=source.main_code,
                    variant_managed=True,
                    deleted_at__isnull=True,
                ).using_db(using_db).all()
                if not any(_blank_variant_attrs(row.variant_attributes) for row in family_rows):
                    raise ValidationError(
                        "目标组织缺少同主编码的属性主物料，请先分配主物料或同批包含主物料"
                    )
            return

        model = MODEL_BY_TYPE[object_type]
        duplicate_name = await model.filter(
            tenant_id=target_tenant_id,
            name=source.name,
            deleted_at__isnull=True,
        ).using_db(using_db).first()
        if duplicate_name:
            label = "客户" if object_type == OBJECT_TYPE_CUSTOMER else "供应商"
            raise ConflictError(f"目标组织已存在同名{label}，不能复制")

    async def sync_assignments(
        self,
        *,
        source_tenant_id: int,
        object_type: str,
        source_record_uuids: list[str],
        target_tenant_ids: Optional[list[int]] = None,
        current_user_id: int,
    ) -> list[dict[str, Any]]:
        object_type = normalize_object_type(object_type)
        uuids = list(dict.fromkeys(str(item).strip() for item in source_record_uuids if str(item).strip()))
        if not uuids:
            raise ValidationError("请选择要同步的记录")
        async with with_tenant(source_tenant_id, reason="集团分配同步读取来源主数据"):
            await self.assignment_service.assert_controlling_group(source_tenant_id)
            model = MODEL_BY_TYPE[object_type]
            sources = await model.filter(
                tenant_id=source_tenant_id,
                uuid__in=uuids,
                deleted_at__isnull=True,
            ).all()
            by_uuid = {str(row.uuid): row for row in sources}
            missing = [item for item in uuids if item not in by_uuid]
            if missing:
                raise NotFoundError("来源记录不存在或已删除: " + ", ".join(missing[:5]))
            query = GroupAssignmentRelation.filter(
                object_type=object_type,
                source_tenant_id=source_tenant_id,
                source_record_uuid__in=uuids,
                status=GroupAssignmentStatus.ACTIVE,
            )
            if target_tenant_ids:
                query = query.filter(target_tenant_id__in=[int(item) for item in target_tenant_ids])
            relations = await query.order_by("id").all()

            results: list[dict[str, Any]] = []
            for relation in relations:
                source = by_uuid.get(str(relation.source_record_uuid))
                if source is None:
                    continue
                try:
                    results.append(
                        await self._sync_one(
                            object_type=object_type,
                            source=source,
                            relation=relation,
                            current_user_id=current_user_id,
                        )
                    )
                except Exception as exc:  # noqa: BLE001 - 逐目标独立失败
                    results.append(
                        _result(
                            object_type=object_type,
                            target_tenant_id=relation.target_tenant_id,
                            source_record=source,
                            assignment=relation,
                            status="failed",
                            message=str(exc),
                        )
                    )
            synced_source_uuids = {str(relation.source_record_uuid) for relation in relations}
            for source_uuid in uuids:
                if source_uuid in synced_source_uuids:
                    continue
                source = by_uuid[source_uuid]
                results.append(
                    {
                        "object_type": object_type,
                        "source_record_id": source.id,
                        "source_record_uuid": source_uuid,
                        "source_record_code": _business_code(source, object_type),
                        "status": "failed",
                        "message": "没有可同步的有效分配关系",
                    }
                )
            return results

    async def _sync_one(
        self,
        *,
        object_type: str,
        source: Any,
        relation: GroupAssignmentRelation,
        current_user_id: int,
    ) -> dict[str, Any]:
        model = MODEL_BY_TYPE[object_type]
        async with in_transaction() as conn:
            await self.assignment_service.assert_controlling_group_target(
                relation.source_tenant_id,
                relation.target_tenant_id,
                using_db=conn,
                lock_rows=True,
            )
            locked_relation = await GroupAssignmentRelation.filter(id=relation.id).using_db(
                conn
            ).select_for_update().first()
            if not locked_relation or locked_relation.status != GroupAssignmentStatus.ACTIVE:
                raise ConflictError("分配关系已不是生效状态")
            update_audit = await load_audit_fields_for_update(
                relation.source_tenant_id, current_user_id
            )
            async with with_tenant(
                relation.target_tenant_id,
                reason="集团分配同步写入目标子公司主数据",
            ):
                target = await model.filter(
                    tenant_id=relation.target_tenant_id,
                    uuid=locked_relation.target_record_uuid,
                    deleted_at__isnull=True,
                ).using_db(conn).select_for_update().first()
                if not target:
                    raise NotFoundError("目标记录不存在或已删除，未自动重建")
                changed = await self._apply_locked_fields(
                    object_type,
                    source,
                    target,
                    source_tenant_id=relation.source_tenant_id,
                    current_user_id=current_user_id,
                    using_db=conn,
                    update_audit=update_audit,
                )

            code = _business_code(source, object_type)
            relation_fields: list[str] = []
            if locked_relation.source_record_code != code:
                locked_relation.source_record_code = code
                relation_fields.append("source_record_code")
            if relation_fields:
                audit = await load_audit_fields_for_update(
                    relation.source_tenant_id, current_user_id
                )
                for field, value in audit.items():
                    setattr(locked_relation, field, value)
                await locked_relation.save(
                    using_db=conn,
                    update_fields=[*relation_fields, *audit.keys()],
                )
            return _result(
                object_type=object_type,
                target_tenant_id=relation.target_tenant_id,
                source_record=source,
                target_record=target,
                assignment=locked_relation,
                status="updated" if changed else "no_change",
                message=("已同步锁定字段: " + ", ".join(changed)) if changed else "锁定字段已一致",
            )

    async def finish_assignments(
        self,
        *,
        source_tenant_id: int,
        object_type: str,
        source_record_uuids: list[str],
        target_tenant_ids: Optional[list[int]] = None,
        action: str,
        current_user_id: int,
    ) -> list[dict[str, Any]]:
        object_type = normalize_object_type(object_type)
        finish_action = str(action or "").strip().lower()
        if finish_action not in {"release", "cancel"}:
            raise ValidationError("解除动作仅支持 release 或 cancel")
        uuids = list(dict.fromkeys(str(item).strip() for item in source_record_uuids or [] if str(item).strip()))
        if not uuids:
            raise ValidationError("请选择要操作的记录")
        target_ids = list(dict.fromkeys(int(item) for item in (target_tenant_ids or [])))
        await self.assignment_service.assert_controlling_group(source_tenant_id)
        for target_id in target_ids:
            await self.assignment_service.assert_controlling_group_target(source_tenant_id, target_id)

        model = MODEL_BY_TYPE[object_type]
        async with with_tenant(source_tenant_id, reason="集团分配解除读取来源主数据"):
            sources = await model.filter(
                tenant_id=source_tenant_id,
                uuid__in=uuids,
                deleted_at__isnull=True,
            ).all()
        by_uuid = {str(row.uuid): row for row in sources}

        finish_status = (
            GroupAssignmentStatus.RELEASED
            if finish_action == "release"
            else GroupAssignmentStatus.CANCELLED
        )
        action_status = "released" if finish_action == "release" else "cancelled"
        already_status = f"already_{action_status}"
        results: list[dict[str, Any]] = []
        for source_uuid in uuids:
            source = by_uuid.get(source_uuid)
            if source is None:
                results.append(
                    {
                        "object_type": object_type,
                        "source_record_uuid": source_uuid,
                        "status": "failed",
                        "message": "来源记录不存在或已删除",
                    }
                )
                continue
            query = GroupAssignmentRelation.filter(
                object_type=object_type,
                source_tenant_id=source_tenant_id,
                source_record_uuid=source_uuid,
            )
            if target_ids:
                query = query.filter(target_tenant_id__in=target_ids)
            relations = await query.order_by("id").all()
            if not relations:
                results.append(
                    {
                        "object_type": object_type,
                        "source_record_id": source.id,
                        "source_record_uuid": source_uuid,
                        "source_record_code": _business_code(source, object_type),
                        "status": "failed",
                        "message": "分配关系不存在",
                    }
                )
                continue
            for relation in relations:
                try:
                    if relation.status == finish_status:
                        finished = relation
                        item_status = already_status
                        message = "分配关系已处于目标状态，目标记录按保守策略保留"
                    elif relation.status != GroupAssignmentStatus.ACTIVE:
                        raise ConflictError("分配关系已解除，不能重复执行另一类解除动作")
                    else:
                        if finish_action == "release":
                            finished = await self.assignment_service.release_assignment(
                                assignment_id=relation.id,
                                source_tenant_id=source_tenant_id,
                                target_tenant_id=relation.target_tenant_id,
                                current_user_id=current_user_id,
                            )
                        else:
                            finished = await self.assignment_service.cancel_assignment(
                                assignment_id=relation.id,
                                source_tenant_id=source_tenant_id,
                                target_tenant_id=relation.target_tenant_id,
                                current_user_id=current_user_id,
                            )
                        item_status = action_status
                        message = "解除成功，目标记录按保守策略保留"
                    results.append(
                        {
                            "assignment_id": finished.id,
                            "object_type": object_type,
                            "target_tenant_id": finished.target_tenant_id,
                            "source_record_id": source.id,
                            "source_record_uuid": source_uuid,
                            "source_record_code": _business_code(source, object_type),
                            "target_record_id": finished.target_record_id,
                            "target_record_uuid": finished.target_record_uuid,
                            "assignment_status": finished.status,
                            "status": item_status,
                            "message": message,
                        }
                    )
                except Exception as exc:  # noqa: BLE001 - 每条关系独立返回失败
                    results.append(
                        {
                            "assignment_id": relation.id,
                            "object_type": object_type,
                            "target_tenant_id": relation.target_tenant_id,
                            "source_record_id": source.id,
                            "source_record_uuid": source_uuid,
                            "source_record_code": _business_code(source, object_type),
                            "target_record_id": relation.target_record_id,
                            "target_record_uuid": relation.target_record_uuid,
                            "status": "failed",
                            "message": str(exc),
                        }
                    )
        return results

    async def list_assignments(
        self,
        *,
        source_tenant_id: int,
        object_type: str,
        source_record_uuids: Optional[list[str]] = None,
    ) -> list[GroupAssignmentRelation]:
        object_type = normalize_object_type(object_type)
        await self.assignment_service.assert_controlling_group(source_tenant_id)
        query = GroupAssignmentRelation.filter(
            object_type=object_type,
            source_tenant_id=source_tenant_id,
        )
        if source_record_uuids:
            query = query.filter(
                source_record_uuid__in=[str(item).strip() for item in source_record_uuids if str(item).strip()]
            )
        return await query.order_by("id").all()

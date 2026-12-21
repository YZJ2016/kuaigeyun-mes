"""业务适配：库存调拨单 → 金蝶云苍穹直接调拨单批量新增（im_transdirbill/batchAdd）。"""

from __future__ import annotations

import copy
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from loguru import logger

from apps.kuaizhizao.models.document_relation import DocumentRelation
from apps.kuaizhizao.models.inventory_transfer import (
    InventoryTransfer,
    InventoryTransferItem,
)
from core.services.integration.document_push_codes import (
    DEFAULT_UNIT_NUMBER,
    apply_unit_code_map,
    load_save_api_unit_code_map,
    resolve_unit_for_push,
)
from core.services.integration.document_push_mapping import (
    apply_field_map,
    resolve_kingdee_local_bill_no,
    set_path,
)
from core.services.integration.document_push_pipeline import (
    DocumentPushPipeline,
    DocumentPushPrepared,
    DocumentPushRequest,
)
from core.services.integration.kingdee_warehouse_document_push_config import (
    enrich_kingdee_warehouse_push_config,
    merge_warehouse_kingdee_push_config,
)
from core.services.integration.kingdee_cosmic_api_presets import (
    BIZ_IM_TRANSDIRBILL,
    IM_TRANSDIRBILL_BATCH_ADD_PATH,
)
from core.utils.timezone_utils import (
    resolve_business_datetime,
    to_api_isoformat,
    to_site_date,
    today_site_str,
)
from infra.exceptions.exceptions import BusinessLogicError
from infra.services.business_config_service import BusinessConfigService

DEFAULT_FORM_ID = BIZ_IM_TRANSDIRBILL
DEFAULT_SAVE_PATH = IM_TRANSDIRBILL_BATCH_ADD_PATH
TARGET_TYPE = "kingdee_im_transdirbill"
TARGET_PROFILE = "kingdee_im_transdirbill"
SOURCE_TYPE = "inventory_transfer"
PUSHABLE_STATUSES = frozenset({"completed", "COMPLETED", "已完成"})


def inventory_transfer_push_skip_reason(
    transfer: InventoryTransfer,
    *,
    already_pushed: bool = False,
    items: Optional[List[InventoryTransferItem]] = None,
) -> Optional[str]:
    if already_pushed:
        return "已推送过金蝶直接调拨单"
    status = str(getattr(transfer, "status", None) or "").strip()
    status_upper = status.upper()
    if status not in PUSHABLE_STATUSES and status_upper not in PUSHABLE_STATUSES:
        return f"调拨单状态 {status or '-'} 不可推送（需已完成）"
    if items is not None and not items:
        return "调拨单无明细行"
    return None


def _to_float(value: Any) -> float:
    if value is None:
        return 0.0
    if isinstance(value, Decimal):
        return float(value)
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _date_string(value: Any) -> str:
    if isinstance(value, datetime):
        try:
            return to_site_date(value).isoformat()
        except Exception:
            return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if value:
        text = str(value).strip()
        if text:
            return text[:10]
    return today_site_str("%Y-%m-%d")


def _compact_text(*parts: Any) -> str:
    return " ".join(str(part).strip() for part in parts if str(part or "").strip())


async def _resolve_warehouse_number(
    tenant_id: int,
    *,
    warehouse_id: Optional[int],
    cfg: Dict[str, Any],
    config_keys: tuple[str, ...] = (),
) -> Optional[str]:
    for key in config_keys:
        configured = str(cfg.get(key) or "").strip()
        if configured:
            return configured
    configured = str(cfg.get("warehouse_number") or cfg.get("stock_number") or "").strip()
    if configured:
        return configured
    wh_id = int(warehouse_id or 0)
    if wh_id <= 0:
        return None
    try:
        from apps.master_data.models.warehouse import Warehouse

        warehouse = await Warehouse.get_or_none(
            tenant_id=tenant_id,
            id=wh_id,
            deleted_at__isnull=True,
        )
        if warehouse and str(warehouse.code or "").strip():
            return str(warehouse.code).strip()
    except Exception as exc:
        logger.warning("resolve warehouse number failed warehouse_id={} err={}", wh_id, exc)
    return None


def build_kingdee_transdir_model(
    *,
    transfer: InventoryTransfer,
    items: List[InventoryTransferItem],
    cfg: Optional[Dict[str, Any]] = None,
    outwarehouse_number: Optional[str] = None,
    inwarehouse_number: Optional[str] = None,
) -> Dict[str, Any]:
    config = cfg or {}
    template = config.get("model_template")
    if isinstance(template, dict) and template:
        model = copy.deepcopy(template)
    else:
        model = {"billentry": []}

    org_number = str(
        config.get("org_number") or config.get("bizorg_number") or config.get("createorg_number") or ""
    ).strip()
    bill_date = _date_string(transfer.executed_at or transfer.transfer_date or transfer.created_at)
    out_owner_type = str(config.get("outownertype") or "bos_org").strip() or "bos_org"
    out_keeper_type = str(config.get("outkeepertype") or "bos_org").strip() or "bos_org"
    in_owner_type = str(config.get("inownertype") or "bos_org").strip() or "bos_org"
    in_keeper_type = str(config.get("inkeepertype") or "bos_org").strip() or "bos_org"
    out_owner_number = str(config.get("outowner_number") or org_number).strip()
    out_keeper_number = str(config.get("outkeeper_number") or org_number).strip()
    in_owner_number = str(config.get("inowner_number") or org_number).strip()
    in_keeper_number = str(config.get("inkeeper_number") or org_number).strip()

    entries: List[Dict[str, Any]] = []
    unit_map = (
        config.get("api_unit_code_map")
        if isinstance(config.get("api_unit_code_map"), dict)
        else None
    )
    for item in items:
        qty = _to_float(item.quantity)
        if qty <= 0:
            continue
        unit_raw = str(item.material_unit or "").strip()
        unit_number = (
            apply_unit_code_map(unit_raw, unit_map)
            or str(config.get("unit_number") or DEFAULT_UNIT_NUMBER).strip()
            or DEFAULT_UNIT_NUMBER
        )
        entry: Dict[str, Any] = {
            "material_number": str(item.material_code or "").strip(),
            "qty": qty,
            "unit_number": unit_number,
            "outownertype": out_owner_type,
            "outkeepertype": out_keeper_type,
            "outowner_number": out_owner_number,
            "outkeeper_number": out_keeper_number,
            "inownertype": in_owner_type,
            "inkeepertype": in_keeper_type,
            "inowner_number": in_owner_number,
            "inkeeper_number": in_keeper_number,
        }
        if outwarehouse_number:
            entry["outwarehouse_number"] = outwarehouse_number
        if inwarehouse_number:
            entry["inwarehouse_number"] = inwarehouse_number
        for key in ("linetype_number", "outlinetype_number", "inlinetype_number"):
            val = str(config.get(key) or "").strip()
            if val:
                entry[key] = val
        for key in ("outinvstatus_number", "ininvstatus_number", "outinvtype_number", "ininvtype_number"):
            val = str(config.get(key) or "").strip()
            if val:
                entry[key] = val
        out_location = str(item.from_location_code or "").strip() or str(
            config.get("outlocation_number") or ""
        ).strip()
        in_location = str(item.to_location_code or "").strip() or str(
            config.get("inlocation_number") or ""
        ).strip()
        if out_location:
            entry["outlocation_number"] = out_location
        if in_location:
            entry["inlocation_number"] = in_location
        if item.batch_no:
            entry["lotnumber"] = str(item.batch_no).strip()
        if item.remarks:
            entry["entrycomment"] = str(item.remarks)
        entries.append(entry)

    if entries:
        model["billentry"] = entries

    default_field_map = {
        "billno": "billno",
        "biztime": "biztime",
        "bookdate": "bookdate",
        "org_number": "org_number",
        "billtype_number": "billtype_number",
        "biztype_number": "biztype_number",
        "invscheme_number": "invscheme_number",
        "dept_number": "dept_number",
        "comment": "comment",
    }

    def local_value(key: str) -> Any:
        if key == "billno":
            return resolve_kingdee_local_bill_no(
                config=config,
                local_code=transfer.code,
                org_number=org_number,
            )
        if key in {"biztime", "bookdate"}:
            return bill_date
        if key == "org_number":
            return org_number
        if key == "billtype_number":
            return config.get("billtype_number") or config.get("bill_type_number")
        if key == "biztype_number":
            return config.get("biztype_number")
        if key == "invscheme_number":
            return (
                config.get("invscheme_number")
                or config.get("inwscheme_number")
                or config.get("inv_scheme_number")
            )
        if key == "dept_number":
            return str(config.get("dept_number") or "").strip() or None
        if key == "comment":
            return _compact_text("快格云库存调拨", transfer.code, transfer.remarks)
        return getattr(transfer, key, None)

    apply_field_map(model, dict(default_field_map), local_value)

    fixed_values = config.get("fixed_values")
    if isinstance(fixed_values, dict):
        for target_path, value in fixed_values.items():
            set_path(model, str(target_path), value)

    return model


class KingdeeInventoryTransferPushService:
    TARGET_PROFILE = TARGET_PROFILE

    async def push_inventory_transfer(
        self,
        *,
        tenant_id: int,
        transfer_id: int,
        acting_user_id: int,
        connection_code: Optional[str] = None,
        save_api_uuid: Optional[str] = None,
        dry_run: bool = False,
    ) -> Optional[Dict[str, Any]]:
        config = await self.get_push_config(tenant_id)
        code = str(connection_code or "").strip()
        api_uuid = str(save_api_uuid or "").strip()
        if code or api_uuid:
            config = {
                **config,
                **({"connection_code": code} if code else {}),
                **({"save_api_uuid": api_uuid} if api_uuid else {}),
                "enabled": True,
            }
        if not bool(config.get("enabled", False)):
            return None

        transfer = await InventoryTransfer.get_or_none(
            tenant_id=tenant_id,
            id=transfer_id,
            deleted_at__isnull=True,
        )
        if not transfer:
            return None

        items = await InventoryTransferItem.filter(
            tenant_id=tenant_id,
            transfer_id=transfer_id,
            deleted_at__isnull=True,
        ).order_by("id")
        items = list(items)

        already_pushed = await DocumentRelation.filter(
            tenant_id=tenant_id,
            source_type=SOURCE_TYPE,
            source_id=transfer_id,
            target_type=TARGET_TYPE,
        ).exists()
        skip_reason = inventory_transfer_push_skip_reason(
            transfer,
            already_pushed=already_pushed,
            items=items,
        )
        if skip_reason:
            return {"success": True, "skipped": True, "message": skip_reason}

        try:
            return await self._push_now(
                tenant_id=tenant_id,
                transfer=transfer,
                items=items,
                acting_user_id=acting_user_id,
                config=config,
                dry_run=dry_run,
            )
        except Exception as exc:
            logger.warning(
                "库存调拨推送金蝶直接调拨单失败 tenant_id={} transfer_id={} err={}",
                tenant_id,
                transfer_id,
                exc,
            )
            if bool(config.get("fail_on_error", False)):
                raise BusinessLogicError(f"推送金蝶直接调拨单失败：{exc}")
            return {"success": False, "message": str(exc)}

    async def get_push_config(self, tenant_id: int) -> Dict[str, Any]:
        biz_config = await BusinessConfigService().get_business_config(tenant_id)
        warehouse = (biz_config.get("parameters", {}) or {}).get("warehouse", {}) or {}
        return merge_warehouse_kingdee_push_config(warehouse, "kingdee_inventory_transfer_push")

    async def _push_now(
        self,
        *,
        tenant_id: int,
        transfer: InventoryTransfer,
        items: List[InventoryTransferItem],
        acting_user_id: int,
        config: Dict[str, Any],
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        config = await enrich_kingdee_warehouse_push_config(tenant_id, config)
        form_id = str(config.get("form_id") or DEFAULT_FORM_ID).strip() or DEFAULT_FORM_ID
        save_path = str(config.get("save_path") or DEFAULT_SAVE_PATH).strip() or DEFAULT_SAVE_PATH

        required_cfg = (
            "org_number",
            "billtype_number",
            "biztype_number",
            "invscheme_number",
        )
        missing = []
        for key in required_cfg:
            if key == "billtype_number":
                if not (
                    config.get("billtype_number") or config.get("bill_type_number")
                ):
                    missing.append(key)
            elif key == "invscheme_number":
                if not (
                    config.get("invscheme_number")
                    or config.get("inwscheme_number")
                    or config.get("inv_scheme_number")
                ):
                    missing.append(key)
            elif key == "org_number":
                if not (
                    config.get("org_number")
                    or config.get("bizorg_number")
                    or config.get("createorg_number")
                ):
                    missing.append(key)
            elif not str(config.get(key) or "").strip():
                missing.append(key)
        if missing and not dry_run:
            raise BusinessLogicError(
                "金蝶直接调拨推送缺少配置：" + "、".join(missing)
                + "（业务配置 parameters.warehouse.kingdee_inventory_transfer_push）"
            )

        outwarehouse_number = await _resolve_warehouse_number(
            tenant_id,
            warehouse_id=transfer.from_warehouse_id,
            cfg=config,
            config_keys=("outwarehouse_number",),
        )
        inwarehouse_number = await _resolve_warehouse_number(
            tenant_id,
            warehouse_id=transfer.to_warehouse_id,
            cfg=config,
            config_keys=("inwarehouse_number",),
        )
        if not outwarehouse_number and not dry_run:
            raise BusinessLogicError("缺少调出仓库编码，无法推送金蝶直接调拨单")
        if not inwarehouse_number and not dry_run:
            raise BusinessLogicError("缺少调入仓库编码，无法推送金蝶直接调拨单")

        first_code = items[0].material_code if items else None
        first_unit = (
            str(getattr(items[0], "material_unit", None) or "").strip() if items else ""
        )
        unit_code_map = await load_save_api_unit_code_map(
            tenant_id, str(config.get("save_api_uuid") or "").strip() or None
        )
        units = await resolve_unit_for_push(
            tenant_id,
            product_code=first_code,
            unit_hint=first_unit or None,
            unit_code_map=unit_code_map,
        )
        config = {
            **config,
            **units,
            "api_unit_code_map": unit_code_map,
            "save_path": save_path,
            "body_wrap": str(config.get("body_wrap") or "data_list").strip() or "data_list",
        }

        model = build_kingdee_transdir_model(
            transfer=transfer,
            items=items,
            cfg=config,
            outwarehouse_number=outwarehouse_number,
            inwarehouse_number=inwarehouse_number,
        )
        if not (model.get("billentry") or []) and not dry_run:
            raise BusinessLogicError("调拨单无有效明细，无法推送")

        request = DocumentPushRequest(
            source_type=SOURCE_TYPE,
            source_id=int(transfer.id),
            target_profile=TARGET_PROFILE,
            source_code=transfer.code,
            source_name=transfer.code,
            connection_code=str(config.get("connection_code") or "").strip() or None,
            save_api_uuid=str(config.get("save_api_uuid") or "").strip() or None,
            dry_run=dry_run,
        )
        prepared = DocumentPushPrepared(
            form_id=form_id,
            model=model,
            target_type=TARGET_TYPE,
            target_name="金蝶苍穹直接调拨单",
            relation_desc="库存调拨推送金蝶苍穹直接调拨单",
            connector_type="kingdee_cosmic",
            config=config,
        )

        async def _persist(result: Dict[str, Any]) -> None:
            await DocumentRelation.create(
                tenant_id=tenant_id,
                source_type=str(result.get("source_type") or SOURCE_TYPE),
                source_id=int(result.get("source_id") or transfer.id),
                source_code=result.get("source_code") or transfer.code,
                source_name=result.get("source_name") or transfer.code,
                target_type=str(result.get("target_type") or TARGET_TYPE),
                target_id=int(result.get("bill_id") or 0),
                target_code=(result.get("bill_no") or None),
                target_name=str(result.get("target_name") or "金蝶苍穹直接调拨单"),
                relation_type="source",
                relation_mode="push",
                relation_desc=str(
                    result.get("relation_desc") or "库存调拨推送金蝶苍穹直接调拨单"
                ),
                notes=to_api_isoformat(resolve_business_datetime()),
                created_by=acting_user_id,
            )

        return await DocumentPushPipeline().push(
            tenant_id=tenant_id,
            acting_user_id=acting_user_id,
            request=request,
            prepared=prepared,
            persist_relation=None if dry_run else _persist,
        )

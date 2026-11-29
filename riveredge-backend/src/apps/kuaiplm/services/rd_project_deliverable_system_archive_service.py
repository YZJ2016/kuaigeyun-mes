"""研发项目体系归档合并态服务（决策 3A：清单并入交付物单一真源）。

体系预置条目即 `RdProjectDeliverable` 中 `system_archive_type_code` 非空的行；
填报态不落库，由 `compute_deliverable_fill_status` 计算。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from tortoise.exceptions import IntegrityError

from apps.kuaiplm.constants.rd_project_system_archive import (
    ARCHIVE_PROTOTYPE_ROUND_BY_CODE,
    SYSTEM_ARCHIVE_TOTAL_COUNT,
    SYSTEM_ARCHIVE_TYPE_BY_CODE,
    SYSTEM_ARCHIVE_TYPE_DEFINITIONS,
    SYSTEM_ARCHIVE_UPLOAD_TEMPLATES,
    RdSystemArchiveAcceptanceStatus,
    RdSystemArchiveFillStatus,
)
from apps.kuaiplm.models.project_proposal import ProjectProposal
from apps.kuaiplm.models.prototype_build_sheet import PrototypeBuildSheet
from apps.kuaiplm.models.lab_request import LabRequest
from apps.kuaiplm.models.bom_collaboration import BomCollaboration
from apps.kuaiplm.models.mold_sample_order import MoldSampleOrder
from apps.kuaiplm.models.trial_flow import TrialFlow
from apps.kuaiplm.models.phase2 import RdDesignReview
from apps.kuaiplm.models.rd_project import RdProject, RdProjectDeliverable
from apps.kuaiplm.utils.system_archive_capabilities import compute_system_archive_capabilities
from apps.kuaioa.models.form_request import KuaioaFormRequest
from infra.exceptions.exceptions import NotFoundError, ValidationError
from core.utils.timezone_utils import resolve_business_datetime

SYSTEM_ARCHIVE_DELIVERABLE_TYPE = "system_archive"

# 关联目标类型 → (模型, 单号字段, 名称字段)
_LINK_TARGET_META = {
    "project_proposal": (ProjectProposal, "proposal_code", "title"),
    "design_review": (RdDesignReview, "review_code", "title"),
    "kuaioa_form_request": (KuaioaFormRequest, "request_code", "title"),
    "prototype_build_sheet": (PrototypeBuildSheet, "sheet_code", "title"),
    "lab_request": (LabRequest, "code", "title"),
    "rd_deliverable": (RdProjectDeliverable, None, "name"),
    "bom_collaboration": (BomCollaboration, "collab_code", "title"),
    "trial_flow": (TrialFlow, "trial_code", "title"),
    "mold_sample_order": (MoldSampleOrder, "order_code", "title"),
}

_OA_PROJECT_ID_KEYS = ("project_id", "projectId", "rd_project_id", "rdProjectId")
_OA_PROJECT_CODE_KEYS = ("project_code", "projectCode", "rd_project_code", "rdProjectCode")


def _type_def(code: str) -> Dict[str, Any]:
    row = SYSTEM_ARCHIVE_TYPE_BY_CODE.get(str(code or "").strip())
    if not row:
        raise ValidationError(f"未知归档类型: {code}")
    return row


def compute_deliverable_fill_status(row: RdProjectDeliverable) -> str:
    """合并态填报态：missing_marked > uploaded > linked > empty。"""
    if row.missing_marked_at is not None:
        return RdSystemArchiveFillStatus.MISSING_MARKED.value
    if row.file_uuid or row.file_url:
        return RdSystemArchiveFillStatus.UPLOADED.value
    if (
        row.linked_target_id
        or row.linked_target_uuid
        or row.linked_target_code
        or row.linked_target_name
    ):
        return RdSystemArchiveFillStatus.LINKED.value
    return RdSystemArchiveFillStatus.EMPTY.value


def _deliverable_acceptance_status(row: RdProjectDeliverable) -> str:
    status = str(row.status or "").strip().upper()
    if status == "APPROVED":
        return RdSystemArchiveAcceptanceStatus.ACCEPTED.value
    if status == "REJECTED":
        return RdSystemArchiveAcceptanceStatus.REJECTED.value
    return RdSystemArchiveAcceptanceStatus.NONE.value


def _is_filled(fill_status: str) -> bool:
    return fill_status in {
        RdSystemArchiveFillStatus.UPLOADED.value,
        RdSystemArchiveFillStatus.LINKED.value,
        RdSystemArchiveFillStatus.MISSING_MARKED.value,
    }


def enrich_deliverable_system_archive_fields(row: RdProjectDeliverable) -> Dict[str, Any]:
    """交付物 → 体系归档展示字段（fill_status/modes/名称/模板/验收态）。"""
    code = str(row.system_archive_type_code or "").strip()
    type_def = SYSTEM_ARCHIVE_TYPE_BY_CODE.get(code)
    extra: Dict[str, Any] = {
        "fill_status": compute_deliverable_fill_status(row),
        "acceptance_status": _deliverable_acceptance_status(row),
        "modes": list(type_def.get("modes") or []) if type_def else [],
        "link_target_types": list(type_def.get("link_target_types") or []) if type_def else [],
        "system_archive_type_name": (type_def or {}).get("name") or row.name,
        "system_archive_sort_order": (type_def or {}).get("sort_order") or 99999,
        "system_archive_type_description": (type_def or {}).get("description"),
        "upload_template": SYSTEM_ARCHIVE_UPLOAD_TEMPLATES.get(str(type_def.get("template_key") or "")) if type_def else None,
    }
    return extra


def summarize_archive_deliverables(items: List[RdProjectDeliverable]) -> Dict[str, Any]:
    fill_statuses = [compute_deliverable_fill_status(i) for i in items]
    filled = sum(1 for s in fill_statuses if _is_filled(s))
    missing_marked = sum(
        1 for s in fill_statuses if s == RdSystemArchiveFillStatus.MISSING_MARKED.value
    )
    accepted = sum(
        1
        for i in items
        if _deliverable_acceptance_status(i) == RdSystemArchiveAcceptanceStatus.ACCEPTED.value
    )
    pending_acceptance = sum(
        1
        for s, i in zip(fill_statuses, items)
        if s != RdSystemArchiveFillStatus.EMPTY.value
        and _deliverable_acceptance_status(i)
        == RdSystemArchiveAcceptanceStatus.NONE.value
    )
    return {
        "total": SYSTEM_ARCHIVE_TOTAL_COUNT,
        "filled": filled,
        "missing_marked": missing_marked,
        "empty": sum(1 for s in fill_statuses if s == RdSystemArchiveFillStatus.EMPTY.value)
        + max(0, SYSTEM_ARCHIVE_TOTAL_COUNT - len(items)),
        "complete": len(items) >= SYSTEM_ARCHIVE_TOTAL_COUNT
        and all(s != RdSystemArchiveFillStatus.EMPTY.value for s in fill_statuses),
        "all_accepted": len(items) >= SYSTEM_ARCHIVE_TOTAL_COUNT
        and accepted >= SYSTEM_ARCHIVE_TOTAL_COUNT,
        "accepted": accepted,
        "pending_acceptance": pending_acceptance,
    }


def _row_belongs_to_project(obj: Any, project_id: int, project_code: str) -> bool:
    pid = getattr(obj, "project_id", None)
    if pid is not None:
        return int(pid) == int(project_id)
    pcode = str(getattr(obj, "project_code", "") or "").strip()
    return bool(pcode) and pcode == project_code


def _oa_form_request_belongs_to_project(
    obj: KuaioaFormRequest, project_id: int, project_code: str
) -> bool:
    data = obj.form_data if isinstance(obj.form_data, dict) else {}
    for key in _OA_PROJECT_ID_KEYS:
        val = data.get(key)
        if val is None or str(val).strip() == "":
            continue
        try:
            if int(val) == int(project_id):
                return True
        except (TypeError, ValueError):
            continue
    code = project_code.strip()
    if code:
        for key in _OA_PROJECT_CODE_KEYS:
            if str(data.get(key) or "").strip() == code:
                return True
    return False


class RdProjectDeliverableSystemArchiveService:
    """体系归档合并态读写入口（单一交付物真源）。"""

    async def _get_project(self, tenant_id: int, project_id: int) -> RdProject:
        project = await RdProject.filter(
            tenant_id=tenant_id, id=project_id, deleted_at__isnull=True
        ).first()
        if not project:
            raise NotFoundError("研发项目不存在")
        return project

    async def _get_archive_row(
        self, tenant_id: int, project_id: int, deliverable_id: int
    ) -> RdProjectDeliverable:
        row = await RdProjectDeliverable.filter(
            tenant_id=tenant_id,
            id=deliverable_id,
            project_id=project_id,
            deleted_at__isnull=True,
            system_archive_type_code__not_isnull=True,
        ).first()
        if not row:
            raise NotFoundError("体系归档条目不存在")
        return row

    async def ensure_seed_for_project(
        self,
        tenant_id: int,
        project_id: int,
        actor_id: Optional[int] = None,
        actor_name: Optional[str] = None,
    ) -> List[RdProjectDeliverable]:
        """为项目补齐缺失的体系预置交付物行（幂等）。"""
        project = await self._get_project(tenant_id, project_id)
        existing = await RdProjectDeliverable.filter(
            tenant_id=tenant_id,
            project_id=project_id,
            deleted_at__isnull=True,
            system_archive_type_code__not_isnull=True,
        ).all()
        existing_codes = {str(i.system_archive_type_code) for i in existing}
        created: List[RdProjectDeliverable] = []
        for type_def in SYSTEM_ARCHIVE_TYPE_DEFINITIONS:
            code = str(type_def["code"])
            if code in existing_codes:
                continue
            try:
                row = await RdProjectDeliverable.create(
                    tenant_id=tenant_id,
                    project_id=project_id,
                    project_code=project.project_code,
                    name=str(type_def["name"]),
                    deliverable_type=SYSTEM_ARCHIVE_DELIVERABLE_TYPE,
                    system_archive_type_code=code,
                    created_by=actor_id,
                    created_by_name=actor_name,
                    updated_by=actor_id,
                    updated_by_name=actor_name,
                )
            except IntegrityError:
                # 并发首读竞态：另一请求已 seed 该类型，跳过即可
                continue
            created.append(row)
        return created

    async def list_for_project(
        self, tenant_id: int, project_id: int
    ) -> List[RdProjectDeliverable]:
        await self.ensure_seed_for_project(tenant_id, project_id)
        return await RdProjectDeliverable.filter(
            tenant_id=tenant_id,
            project_id=project_id,
            deleted_at__isnull=True,
            system_archive_type_code__not_isnull=True,
        ).order_by("id").all()

    async def summary_for_project(
        self, tenant_id: int, project_id: int
    ) -> Dict[str, Any]:
        items = await self.list_for_project(tenant_id, project_id)
        summary = summarize_archive_deliverables(items)
        summary["capabilities"] = compute_system_archive_capabilities(summary)
        return summary

    async def summaries_for_projects(
        self, tenant_id: int, project_ids: List[int]
    ) -> Dict[int, Dict[str, Any]]:
        """列表页批量归档汇总（只读不 seed：缺失条目按 empty 计）。"""
        if not project_ids:
            return {}
        rows = await RdProjectDeliverable.filter(
            tenant_id=tenant_id,
            project_id__in=[int(p) for p in project_ids],
            deleted_at__isnull=True,
            system_archive_type_code__not_isnull=True,
        ).order_by("project_id", "id").all()
        grouped: Dict[int, List[RdProjectDeliverable]] = {}
        for row in rows:
            grouped.setdefault(int(row.project_id), []).append(row)
        return {
            int(pid): summarize_archive_deliverables(grouped.get(int(pid), []))
            for pid in project_ids
        }

    async def _resolve_link_target(
        self,
        tenant_id: int,
        project: RdProject,
        archive_code: str,
        target_type: str,
        target_id: Optional[int],
        target_uuid: Optional[str],
    ) -> Any:
        meta = _LINK_TARGET_META.get(str(target_type or "").strip())
        if not meta:
            raise ValidationError(f"不支持的关联目标类型: {target_type}")
        model, code_field, _name_field = meta
        qs = model.filter(tenant_id=tenant_id, deleted_at__isnull=True)
        if target_id:
            qs = qs.filter(id=int(target_id))
        elif target_uuid:
            qs = qs.filter(uuid=str(target_uuid).strip())
        else:
            raise ValidationError("缺少关联目标")
        obj = await qs.first()
        if not obj:
            raise NotFoundError("关联目标单据不存在")
        # 归属项目强校验
        if target_type == "kuaioa_form_request":
            ok = _oa_form_request_belongs_to_project(obj, project.id, project.project_code)
        elif target_type == "project_proposal":
            ok = _row_belongs_to_project(obj, project.id, project.project_code)
            if not ok:
                # 建议书下发前 project_id 可空：允许代号匹配
                ok = str(getattr(obj, "project_code", "") or "").strip() == str(
                    project.project_code or ""
                ).strip()
        else:
            ok = _row_belongs_to_project(obj, project.id, project.project_code)
        if not ok:
            raise ValidationError("关联目标单据不属于本研发项目")
        # 样机制作书轮次强校验
        expected_round = ARCHIVE_PROTOTYPE_ROUND_BY_CODE.get(archive_code)
        if target_type == "prototype_build_sheet" and expected_round:
            actual = str(getattr(obj, "round_key", "") or "").strip()
            if actual != expected_round:
                raise ValidationError(
                    f"样机制作书轮次不匹配：需 round={expected_round}，实际 {actual or '空'}"
                )
        return obj

    async def upload_file(
        self,
        tenant_id: int,
        project_id: int,
        deliverable_id: int,
        file_uuid: str,
        file_name: Optional[str],
        file_url: Optional[str],
        notes: Optional[str],
        actor_id: Optional[int],
        actor_name: Optional[str],
    ) -> RdProjectDeliverable:
        row = await self._get_archive_row(tenant_id, project_id, deliverable_id)
        type_def = _type_def(row.system_archive_type_code)
        if "upload" not in (type_def.get("modes") or []):
            raise ValidationError("该归档类型不支持上传")
        row.file_uuid = file_uuid or None
        row.file_name = file_name or None
        row.file_url = file_url or None
        row.linked_target_type = None
        row.linked_target_id = None
        row.linked_target_uuid = None
        row.linked_target_code = None
        row.linked_target_name = None
        if notes:
            row.description = notes
        row.missing_notes = None
        row.missing_marked_at = None
        row.missing_marked_by = None
        row.missing_marked_by_name = None
        row.updated_by = actor_id
        row.updated_by_name = actor_name
        await row.save()
        return row

    async def link_target(
        self,
        tenant_id: int,
        project_id: int,
        deliverable_id: int,
        target_type: Optional[str],
        target_id: Optional[int],
        target_uuid: Optional[str],
        target_code: Optional[str],
        target_name: Optional[str],
        actor_id: Optional[int],
        actor_name: Optional[str],
    ) -> RdProjectDeliverable:
        row = await self._get_archive_row(tenant_id, project_id, deliverable_id)
        archive_code = str(row.system_archive_type_code or "")
        type_def = _type_def(archive_code)
        if "link" not in (type_def.get("modes") or []):
            raise ValidationError("该归档类型不支持关联")
        allowed = [str(x) for x in (type_def.get("link_target_types") or [])]
        resolved_type = str(target_type or "").strip() or (allowed[0] if allowed else "")
        if resolved_type not in allowed:
            raise ValidationError(f"关联目标类型 {resolved_type} 不在该归档类型允许范围")
        if target_id or target_uuid:
            project = await self._get_project(tenant_id, project_id)
            obj = await self._resolve_link_target(
                tenant_id, project, archive_code, resolved_type, target_id, target_uuid
            )
            meta = _LINK_TARGET_META[resolved_type]
            code_field, name_field = meta[1], meta[2]
            row.linked_target_id = obj.id
            row.linked_target_uuid = str(getattr(obj, "uuid", "") or "") or None
            row.linked_target_code = (
                str(getattr(obj, code_field, "") or "") if code_field else None
            ) or None
            row.linked_target_name = (
                str(getattr(obj, name_field, "") or "") if name_field else None
            ) or None
        else:
            row.linked_target_id = None
            row.linked_target_uuid = None
            row.linked_target_code = (target_code or "").strip() or None
            row.linked_target_name = (target_name or "").strip() or None
            if not row.linked_target_code and not row.linked_target_name:
                raise ValidationError("请填写关联单号或名称")
        row.linked_target_type = resolved_type
        row.file_uuid = None
        row.file_name = None
        row.file_url = None
        row.missing_notes = None
        row.missing_marked_at = None
        row.missing_marked_by = None
        row.missing_marked_by_name = None
        row.updated_by = actor_id
        row.updated_by_name = actor_name
        await row.save()
        return row

    async def mark_missing(
        self,
        tenant_id: int,
        project_id: int,
        deliverable_id: int,
        missing_notes: str,
        actor_id: Optional[int],
        actor_name: Optional[str],
    ) -> RdProjectDeliverable:
        row = await self._get_archive_row(tenant_id, project_id, deliverable_id)
        notes = (missing_notes or "").strip()
        if not notes:
            raise ValidationError("缺项说明不能为空")
        row.missing_notes = notes
        row.file_uuid = None
        row.file_name = None
        row.file_url = None
        row.linked_target_type = None
        row.linked_target_id = None
        row.linked_target_uuid = None
        row.linked_target_code = None
        row.linked_target_name = None
        row.missing_marked_at = resolve_business_datetime()
        row.missing_marked_by = actor_id
        row.missing_marked_by_name = actor_name
        row.updated_by = actor_id
        row.updated_by_name = actor_name
        await row.save()
        return row

    async def clear(
        self,
        tenant_id: int,
        project_id: int,
        deliverable_id: int,
        actor_id: Optional[int],
        actor_name: Optional[str],
    ) -> RdProjectDeliverable:
        row = await self._get_archive_row(tenant_id, project_id, deliverable_id)
        row.file_uuid = None
        row.file_name = None
        row.file_url = None
        row.linked_target_type = None
        row.linked_target_id = None
        row.linked_target_uuid = None
        row.linked_target_code = None
        row.linked_target_name = None
        row.missing_notes = None
        row.missing_marked_at = None
        row.missing_marked_by = None
        row.missing_marked_by_name = None
        row.status = "PENDING"
        row.approved_at = None
        row.accepted_at = None
        row.accepted_by = None
        row.accepted_by_name = None
        row.acceptance_notes = None
        row.updated_by = actor_id
        row.updated_by_name = actor_name
        await row.save()
        return row

    async def accept(
        self,
        tenant_id: int,
        project_id: int,
        deliverable_id: int,
        acceptance_notes: Optional[str],
        actor_id: Optional[int],
        actor_name: Optional[str],
    ) -> RdProjectDeliverable:
        row = await self._get_archive_row(tenant_id, project_id, deliverable_id)
        if compute_deliverable_fill_status(row) == RdSystemArchiveFillStatus.EMPTY.value:
            raise ValidationError("归档条目尚未填报，不能验收")
        now = resolve_business_datetime()
        row.status = "APPROVED"
        row.approved_at = now
        row.accepted_at = now
        row.accepted_by = actor_id
        row.accepted_by_name = actor_name
        if acceptance_notes:
            row.acceptance_notes = acceptance_notes
        row.updated_by = actor_id
        row.updated_by_name = actor_name
        await row.save()
        return row

    async def reject(
        self,
        tenant_id: int,
        project_id: int,
        deliverable_id: int,
        acceptance_notes: str,
        actor_id: Optional[int],
        actor_name: Optional[str],
    ) -> RdProjectDeliverable:
        row = await self._get_archive_row(tenant_id, project_id, deliverable_id)
        notes = (acceptance_notes or "").strip()
        if not notes:
            raise ValidationError("驳回意见不能为空")
        row.status = "REJECTED"
        row.approved_at = None
        row.accepted_at = None
        row.accepted_by = None
        row.accepted_by_name = None
        row.acceptance_notes = notes
        row.updated_by = actor_id
        row.updated_by_name = actor_name
        await row.save()
        return row

    async def withdraw_acceptance(
        self,
        tenant_id: int,
        project_id: int,
        deliverable_id: int,
        actor_id: Optional[int],
        actor_name: Optional[str],
    ) -> RdProjectDeliverable:
        row = await self._get_archive_row(tenant_id, project_id, deliverable_id)
        if _deliverable_acceptance_status(row) != RdSystemArchiveAcceptanceStatus.ACCEPTED.value:
            raise ValidationError("该条目未处于已验收状态")
        row.status = "PENDING"
        row.approved_at = None
        row.accepted_at = None
        row.accepted_by = None
        row.accepted_by_name = None
        row.updated_by = actor_id
        row.updated_by_name = actor_name
        await row.save()
        return row

    async def unfinished_names_for_gate(
        self, tenant_id: int, project_id: int, gate_key: str
    ) -> List[str]:
        """过门校验：本阶段归档中非 empty 以外的未完成项名称。"""
        from apps.kuaiplm.constants.rd_project_system_archive import (
            SYSTEM_ARCHIVE_GATE_KEY_BY_CODE,
        )

        gate_key = str(gate_key or "").strip()
        if not gate_key:
            return []
        await self.ensure_seed_for_project(tenant_id, project_id)
        items = await RdProjectDeliverable.filter(
            tenant_id=tenant_id,
            project_id=project_id,
            deleted_at__isnull=True,
            system_archive_type_code__not_isnull=True,
        ).all()
        unfinished: List[str] = []
        for item in items:
            code = str(item.system_archive_type_code or "")
            if SYSTEM_ARCHIVE_GATE_KEY_BY_CODE.get(code) != gate_key:
                continue
            if compute_deliverable_fill_status(item) == RdSystemArchiveFillStatus.EMPTY.value:
                type_def = SYSTEM_ARCHIVE_TYPE_BY_CODE.get(code) or {}
                unfinished.append(str(type_def.get("name") or item.name or code))
        return unfinished

    async def assert_gate_system_archive_ready(
        self, tenant_id: int, project_id: int, gate_key: str
    ) -> None:
        unfinished = await self.unfinished_names_for_gate(tenant_id, project_id, gate_key)
        if unfinished:
            raise ValidationError(
                "本阶段体系归档未完成：" + "、".join(unfinished)
            )

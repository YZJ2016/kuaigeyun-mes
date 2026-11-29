"""
研发项目服务

Author: RiverEdge Team
Date: 2026-05-28
"""

from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from tortoise.transactions import in_transaction

from apps.common.base_service import AppBaseService
from apps.kuaiplm.constants.rd_project import (
    DEFAULT_DELIVERY_DELIVERABLES,
    DEFAULT_DELIVERY_GATES,
    DEFAULT_GATE_DELIVERABLES,
    DEFAULT_NPI_GATES,
    GateMilestoneRole,
    SPAWN_INHERIT_LINK_TYPES,
    RdDeliverableStatus,
    RdGateStatus,
    RdProjectLinkType,
    RdProjectStatus,
    RdProjectType,
    RdTaskStatus,
)
from apps.kuaiplm.models import (
    KbArticle,
    KbArticleLink,
    KbSpace,
    RdDesignReview,
    RdFmeaRecord,
    RdProject,
    RdProjectDeliverable,
    RdProjectGate,
    RdProjectLink,
    RdProjectMember,
    RdProjectTask,
    RdRequirement,
)
from apps.kuaiplm.constants.rd_deliverable_issue import RD_DELIVERABLE_ISSUE_TARGET_TYPES
from apps.kuaiplm.models.rd_project_deliverable_issue import RdProjectDeliverableIssueGrant
from apps.kuaiplm.models.rd_project_deliverable_version import RdProjectDeliverableVersion
from apps.kuaiplm.schemas.rd_project import (
    PushTrialWorkOrderRequest,
    PushTrialWorkOrderResponse,
    SpawnDeliveryProjectRequest,
    SpawnDeliveryProjectResponse,
    ProjectCollaborationSummary,
    RdProjectCreate,
    RdProjectDeliverableCapabilities,
    RdProjectDeliverableCreate,
    RdProjectDeliverableIssueGrantInput,
    RdProjectDeliverableIssueGrantResponse,
    RdProjectDeliverableIssueRequest,
    RdProjectDeliverableRejectRequest,
    RdProjectDeliverableResponse,
    RdProjectDeliverableListResponse,
    RdProjectDeliverableReviseRequest,
    RdProjectDeliverableUpdate,
    RdProjectDeliverableVersionListResponse,
    RdProjectDeliverableVersionResponse,
    RdProjectGateResponse,
    RdProjectGateUpdate,
    RdProjectLinkCreate,
    RdProjectLinkResponse,
    RdProjectMemberInput,
    RdProjectMemberResponse,
    RdProjectResponse,
    RdProjectTaskCreate,
    RdProjectTaskResponse,
    RdProjectTaskUpdate,
    RdProjectUpdate,
    RdProjectWorkbenchResponse,
    RelatedArticleSummary,
)
from apps.kuaiplm.services.plm_list_core import (
    RD_PROJECT_SORT_DB_COLS,
    apply_plm_list_filters,
)
from apps.kuaiplm.utils.deliverable_version import (
    bump_deliverable_version,
    deliverable_version_policy_row,
    head_status_to_version_status,
)
from apps.kuaiplm.utils.gate_template_seed import load_template_gate_defs
from apps.kuaiplm.utils.rd_deliverable_issue_access import (
    compute_deliverable_capabilities,
    deliverable_type_requires_issue_scope,
    load_user_role_ids,
    user_can_view_deliverable_row,
    user_maintains_deliverables,
)
from apps.kuaiplm.utils.rd_project_progress import compute_project_progress
from apps.kuaiplm.utils.rd_project_execution import gates_not_executed
from apps.master_data.models.material import Material
from core.services.authorization.user_permission_service import UserPermissionService
from core.services.file.document_version_policy import (
    can_download_historical_versions,
    can_view_historical_versions,
    filter_version_rows,
    resolve_audience,
)
from infra.exceptions.exceptions import BusinessLogicError, NotFoundError, ValidationError
from infra.models.user import User

RD_DELIVERABLE_AUDIT_NODE = "rd_deliverable"
RD_STRUCTURE_DRAWING_AUDIT_NODE = "rd_structure_drawing"
RD_DELIVERABLE_ENTITY_TYPE = "rd_deliverable"
STRUCTURE_DRAWING_REMINDER_HOURS = 8
from core.utils.timezone_utils import resolve_business_datetime, to_site_date, today_site_str


class RdProjectService(AppBaseService[RdProject]):
    def __init__(self):
        super().__init__(RdProject)

    async def _generate_project_code(self, tenant_id: int, project_type: str = RdProjectType.RD.value) -> str:
        if project_type != RdProjectType.RD.value:
            raise BusinessLogicError("交付项目已迁移至快制造，请在交付项目菜单创建")
        try:
            return await self.generate_code(tenant_id, "RD_PROJECT_CODE", prefix="YFXM")
        except Exception:
            import uuid

            return f"YFXM{today_site_str()}{uuid.uuid4().hex[:6].upper()}"

    async def _generate_delivery_project_code(self, tenant_id: int) -> str:
        try:
            return await self.generate_code(tenant_id, "DELIVERY_PROJECT_CODE", prefix="JFXM")
        except Exception:
            import uuid

            return f"JFXM{today_site_str()}{uuid.uuid4().hex[:6].upper()}"

    async def _get_project_or_404(self, tenant_id: int, project_id: int) -> RdProject:
        project = await RdProject.get_or_none(
            tenant_id=tenant_id, id=project_id, deleted_at__isnull=True
        )
        if not project:
            raise NotFoundError(f"项目不存在: {project_id}")
        return project

    async def _load_source_project_codes(
        self, tenant_id: int, projects: List[RdProject]
    ) -> Dict[int, str]:
        source_ids = {p.source_project_id for p in projects if p.source_project_id}
        if not source_ids:
            return {}
        sources = await RdProject.filter(
            tenant_id=tenant_id, id__in=list(source_ids), deleted_at__isnull=True
        ).all()
        return {s.id: s.project_code for s in sources}

    @staticmethod
    def _resolve_current_gate_name(
        current_gate_key: Optional[str],
        gates: Optional[List[RdProjectGate]] = None,
    ) -> Optional[str]:
        if not gates:
            return current_gate_key
        if current_gate_key:
            for gate in gates:
                if gate.gate_key == current_gate_key:
                    return gate.gate_name or current_gate_key
            return current_gate_key
        first_open = next(
            (g for g in gates if g.status not in ("PASSED", "SKIPPED")),
            None,
        )
        if first_open:
            return first_open.gate_name or first_open.gate_key
        return gates[0].gate_name or gates[0].gate_key

    async def _load_gates_by_project(
        self, tenant_id: int, project_ids: List[int]
    ) -> Dict[int, List[RdProjectGate]]:
        if not project_ids:
            return {}
        gates = await RdProjectGate.filter(
            tenant_id=tenant_id, project_id__in=project_ids
        ).order_by("sort_order", "id").all()
        by_project: Dict[int, List[RdProjectGate]] = {}
        for gate in gates:
            by_project.setdefault(gate.project_id, []).append(gate)
        return by_project

    def _to_project_response(
        self,
        project: RdProject,
        source_codes: Optional[Dict[int, str]] = None,
        gates_by_project: Optional[Dict[int, List[RdProjectGate]]] = None,
        members: Optional[List[RdProjectMemberResponse]] = None,
        not_executed: Optional[bool] = None,
        archive_summaries: Optional[Dict[int, Dict[str, Any]]] = None,
    ) -> RdProjectResponse:
        data = RdProjectResponse.model_validate(project)
        if project.source_project_id and source_codes:
            data.source_project_code = source_codes.get(project.source_project_id)
        gates = (gates_by_project or {}).get(project.id)
        data.current_gate_name = self._resolve_current_gate_name(
            project.current_gate_key, gates
        )
        if gates:
            data.gates = [RdProjectGateResponse.model_validate(g) for g in gates]
            data.progress = compute_project_progress(gates, [], [])
        if members is not None:
            data.members = members
        if not_executed is not None:
            data.not_executed = not_executed
        elif gates is not None and project.status == RdProjectStatus.IN_PROGRESS.value:
            data.not_executed = gates_not_executed(gates)
        if archive_summaries is not None:
            from apps.kuaiplm.schemas.rd_project import RdProjectSystemArchiveSummary

            summary = archive_summaries.get(int(project.id))
            if summary:
                data.system_archive_summary = RdProjectSystemArchiveSummary.model_validate(summary)
        return data

    async def _load_not_executed_flags(
        self, tenant_id: int, project_ids: List[int]
    ) -> Dict[int, bool]:
        if not project_ids:
            return {}
        gates_by_project = await self._load_gates_by_project(tenant_id, project_ids)
        flags: Dict[int, bool] = {}
        for project_id in project_ids:
            if not gates_not_executed(gates_by_project.get(project_id, [])):
                flags[project_id] = False

        pending_ids = [pid for pid in project_ids if flags.get(pid) is not False]
        if not pending_ids:
            return flags

        active_tasks = await RdProjectTask.filter(
            tenant_id=tenant_id,
            project_id__in=pending_ids,
            deleted_at__isnull=True,
            status__in=[RdTaskStatus.IN_PROGRESS.value, RdTaskStatus.DONE.value],
        ).values_list("project_id", flat=True)
        for project_id in set(active_tasks):
            flags[int(project_id)] = False

        pending_ids = [pid for pid in pending_ids if flags.get(pid) is not False]
        if not pending_ids:
            for pid in project_ids:
                flags.setdefault(pid, True)
            return flags

        progressed_deliverables = await RdProjectDeliverable.filter(
            tenant_id=tenant_id,
            project_id__in=pending_ids,
            deleted_at__isnull=True,
            status__in=[
                RdDeliverableStatus.SUBMITTED.value,
                RdDeliverableStatus.APPROVED.value,
            ],
        ).values_list("project_id", flat=True)
        for project_id in set(progressed_deliverables):
            flags[int(project_id)] = False

        pending_ids = [pid for pid in pending_ids if flags.get(pid) is not False]
        if pending_ids:
            linked = await RdProjectLink.filter(
                tenant_id=tenant_id, project_id__in=pending_ids
            ).values_list("project_id", flat=True)
            for project_id in set(linked):
                flags[int(project_id)] = False

        pending_ids = [pid for pid in pending_ids if flags.get(pid) is not False]
        if pending_ids:
            from apps.kuaizhizao.models.delivery_project import DeliveryProject

            delivery_linked = await DeliveryProject.filter(
                tenant_id=tenant_id,
                rd_project_id__in=pending_ids,
                deleted_at__isnull=True,
            ).values_list("rd_project_id", flat=True)
            for project_id in set(delivery_linked):
                if project_id is not None:
                    flags[int(project_id)] = False

        for pid in project_ids:
            flags.setdefault(pid, True)
        return flags

    async def _assert_project_not_executed(self, tenant_id: int, project_id: int) -> None:
        flags = await self._load_not_executed_flags(tenant_id, [project_id])
        if not flags.get(project_id, False):
            raise BusinessLogicError("项目已有实际执行记录，无法撤回或删除")

    async def withdraw_project(
        self, tenant_id: int, project_id: int, updated_by: int
    ) -> RdProjectResponse:
        project = await self._get_project_or_404(tenant_id, project_id)
        if project.status != RdProjectStatus.IN_PROGRESS.value:
            raise BusinessLogicError("仅进行中的项目可撤回")
        await self._assert_project_not_executed(tenant_id, project_id)
        user_info = await self.get_user_info(updated_by)
        gates = await RdProjectGate.filter(
            tenant_id=tenant_id, project_id=project_id
        ).order_by("sort_order", "id").all()
        first_gate_key = gates[0].gate_key if gates else project.current_gate_key
        await project.update_from_dict({
            "status": RdProjectStatus.DRAFT.value,
            "actual_start_date": None,
            "actual_end_date": None,
            "current_gate_key": first_gate_key,
            "updated_by": updated_by,
            "updated_by_name": user_info["name"],
        }).save()
        source_codes = await self._load_source_project_codes(tenant_id, [project])
        gates_by_project = await self._load_gates_by_project(tenant_id, [int(project.id)])
        members = await self._load_project_members(tenant_id, int(project.id))
        return self._to_project_response(
            project,
            source_codes,
            gates_by_project,
            members,
            not_executed=False,
        )

    @staticmethod
    def _parse_task_members(raw) -> List[RdProjectMemberResponse]:
        if not raw:
            return []
        if isinstance(raw, str):
            import json
            raw = json.loads(raw)
        if not isinstance(raw, list):
            raise BusinessLogicError("任务 members_json 格式无效")
        out: List[RdProjectMemberResponse] = []
        for item in raw:
            if not isinstance(item, dict) or item.get("user_id") is None:
                raise BusinessLogicError("任务成员项缺少 user_id")
            out.append(
                RdProjectMemberResponse(
                    user_id=int(item["user_id"]),
                    user_name=str(item.get("user_name") or ""),
                )
            )
        return out

    def _to_task_response(self, task: RdProjectTask) -> RdProjectTaskResponse:
        data = RdProjectTaskResponse.model_validate(task)
        data.members = self._parse_task_members(task.members_json)
        return data

    async def _load_project_members(
        self, tenant_id: int, project_id: int
    ) -> List[RdProjectMemberResponse]:
        rows = await RdProjectMember.filter(
            tenant_id=tenant_id, project_id=project_id, deleted_at__isnull=True
        ).order_by("id")
        return [RdProjectMemberResponse(user_id=r.user_id, user_name=r.user_name) for r in rows]

    async def _replace_project_members(
        self,
        tenant_id: int,
        project_id: int,
        members: List[RdProjectMemberInput],
        *,
        owner_id: Optional[int],
        updated_by: int,
    ) -> None:
        seen = set()
        resolved: List[Tuple[int, str]] = []
        for item in members or []:
            uid = int(item.user_id)
            if owner_id and uid == owner_id:
                continue
            if uid in seen:
                continue
            name = (item.user_name or "").strip() or await self.get_user_name(uid)
            resolved.append((uid, name))
            seen.add(uid)
        await RdProjectMember.filter(
            tenant_id=tenant_id, project_id=project_id, deleted_at__isnull=True
        ).update(deleted_at=resolve_business_datetime())
        for uid, name in resolved:
            row = await RdProjectMember.filter(
                tenant_id=tenant_id, project_id=project_id, user_id=uid
            ).first()
            if row:
                row.user_name = name
                row.deleted_at = None
                row.updated_by = updated_by
                await row.save()
            else:
                await RdProjectMember.create(
                    tenant_id=tenant_id,
                    project_id=project_id,
                    user_id=uid,
                    user_name=name,
                    created_by=updated_by,
                    updated_by=updated_by,
                )

    async def _serialize_task_members(
        self,
        members: List[RdProjectMemberInput],
        *,
        owner_id: Optional[int],
    ) -> List[Dict]:
        seen = set()
        out: List[Dict] = []
        for item in members or []:
            uid = int(item.user_id)
            if owner_id and uid == owner_id:
                continue
            if uid in seen:
                continue
            name = (item.user_name or "").strip() or await self.get_user_name(uid)
            out.append({"user_id": uid, "user_name": name})
            seen.add(uid)
        return out

    async def _resolve_gate_template(
        self,
        tenant_id: int,
        project_type: str,
        gate_template_id: Optional[int] = None,
    ):
        try:
            template, gate_defs, deliverables_map, tasks_map = await load_template_gate_defs(
                tenant_id, project_type, gate_template_id
            )
            if template and gate_defs:
                return template, gate_defs, deliverables_map, tasks_map
        except ValueError as e:
            raise BusinessLogicError(str(e))

        gate_defs = [
            {**g, "milestone_role": GateMilestoneRole.NONE.value}
            for g in DEFAULT_NPI_GATES
        ]
        return None, gate_defs, DEFAULT_GATE_DELIVERABLES, {}

    async def _copy_inherit_links(
        self,
        tenant_id: int,
        source_project_id: int,
        target_project_id: int,
        created_by: int,
    ) -> None:
        links = await RdProjectLink.filter(
            tenant_id=tenant_id, project_id=source_project_id
        ).all()
        for link in links:
            if link.link_type not in SPAWN_INHERIT_LINK_TYPES:
                continue
            await RdProjectLink.create(
                tenant_id=tenant_id,
                project_id=target_project_id,
                link_type=link.link_type,
                target_type=link.target_type,
                target_id=link.target_id,
                target_uuid=link.target_uuid,
                target_code=link.target_code,
                target_name=link.target_name,
                notes=link.notes,
                created_by=created_by,
            )

    async def _create_project_with_gates(
        self,
        tenant_id: int,
        *,
        project_type: str,
        project_code: str,
        project_name: str,
        description: Optional[str],
        material_id: Optional[int],
        material_code: Optional[str],
        material_name: Optional[str],
        owner_id: int,
        owner_name: Optional[str],
        priority: str,
        planned_start_date,
        planned_end_date,
        notes: Optional[str],
        source_project_id: Optional[int],
        created_by: int,
        inherit_links_from: Optional[RdProject] = None,
        gate_template_id: Optional[int] = None,
        source_proposal_id: Optional[int] = None,
    ) -> RdProject:
        template, gate_defs, deliverable_map, tasks_map = await self._resolve_gate_template(
            tenant_id, project_type, gate_template_id
        )
        first_gate = gate_defs[0]["gate_key"] if gate_defs else None
        user_info = await self.get_user_info(created_by)
        project = await RdProject.create(
            tenant_id=tenant_id,
            project_code=project_code,
            project_name=project_name,
            description=description,
            status=RdProjectStatus.DRAFT.value,
            project_type=project_type,
            source_project_id=source_project_id,
            source_proposal_id=source_proposal_id,
            gate_template_id=template.id if template else None,
            material_id=material_id,
            material_code=material_code,
            material_name=material_name,
            current_gate_key=first_gate,
            owner_id=owner_id,
            owner_name=owner_name,
            priority=priority,
            planned_start_date=planned_start_date,
            planned_end_date=planned_end_date,
            notes=notes,
            created_by=created_by,
            created_by_name=user_info["name"],
            updated_by=created_by,
            updated_by_name=user_info["name"],
        )
        created_gates: List[RdProjectGate] = []
        for gate_def in gate_defs:
            gate = await RdProjectGate.create(
                tenant_id=tenant_id,
                project_id=project.id,
                gate_key=gate_def["gate_key"],
                gate_name=gate_def["gate_name"],
                sort_order=gate_def["sort_order"],
                status=RdGateStatus.PENDING.value,
                milestone_role=gate_def.get("milestone_role", GateMilestoneRole.NONE.value),
            )
            created_gates.append(gate)
        await self._seed_gate_deliverables(
            tenant_id, project.id, created_gates, created_by, deliverable_map
        )
        await self._seed_gate_tasks(
            tenant_id, project.id, created_gates, created_by, tasks_map, owner_id=owner_id
        )
        if inherit_links_from:
            await self._copy_inherit_links(
                tenant_id, inherit_links_from.id, project.id, created_by
            )
        from apps.kuaiplm.services.rd_project_deliverable_system_archive_service import (
            RdProjectDeliverableSystemArchiveService,
        )

        await RdProjectDeliverableSystemArchiveService().ensure_seed_for_project(
            tenant_id,
            int(project.id),
            actor_id=created_by,
            actor_name=user_info["name"],
        )
        return project

    async def _seed_gate_tasks(
        self,
        tenant_id: int,
        project_id: int,
        gates: List[RdProjectGate],
        created_by: int,
        tasks_map: Optional[Dict[str, List[Dict]]] = None,
        *,
        owner_id: Optional[int] = None,
    ) -> None:
        if not tasks_map:
            return
        gate_by_key = {g.gate_key: g for g in gates}
        for gate_key, templates in tasks_map.items():
            gate = gate_by_key.get(gate_key)
            if not gate:
                continue
            id_map: Dict[int, int] = {}
            roots = [t for t in templates if not t.get("parent_template_task_id")]
            children = [t for t in templates if t.get("parent_template_task_id")]
            for tpl in roots:
                task = await RdProjectTask.create(
                    tenant_id=tenant_id,
                    project_id=project_id,
                    gate_id=gate.id,
                    task_name=tpl["task_name"],
                    status=RdTaskStatus.TODO.value,
                    assignee_id=owner_id,
                    assignee_name=None,
                    members_json=[],
                    template_task_id=tpl.get("id"),
                    sort_order=tpl.get("sort_order") or 0,
                    created_by=created_by,
                    updated_by=created_by,
                )
                if tpl.get("id"):
                    id_map[int(tpl["id"])] = task.id
            for tpl in children:
                parent_id = id_map.get(int(tpl["parent_template_task_id"]))
                await RdProjectTask.create(
                    tenant_id=tenant_id,
                    project_id=project_id,
                    gate_id=gate.id,
                    parent_task_id=parent_id,
                    task_name=tpl["task_name"],
                    status=RdTaskStatus.TODO.value,
                    assignee_id=owner_id,
                    members_json=[],
                    template_task_id=tpl.get("id"),
                    sort_order=tpl.get("sort_order") or 0,
                    created_by=created_by,
                    updated_by=created_by,
                )

    async def _seed_gate_deliverables(
        self,
        tenant_id: int,
        project_id: int,
        gates: List[RdProjectGate],
        created_by: int,
        deliverable_map: Optional[Dict[str, List[Dict[str, str]]]] = None,
    ) -> None:
        templates_map = deliverable_map or DEFAULT_GATE_DELIVERABLES
        gate_by_key = {g.gate_key: g for g in gates}
        for gate_key, templates in templates_map.items():
            gate = gate_by_key.get(gate_key)
            if not gate:
                continue
            for tpl in templates:
                row = await RdProjectDeliverable.create(
                    tenant_id=tenant_id,
                    project_id=project_id,
                    gate_id=gate.id,
                    name=tpl["name"],
                    deliverable_type=tpl.get("deliverable_type"),
                    status=RdDeliverableStatus.PENDING.value,
                    version="A0",
                    created_by=created_by,
                    updated_by=created_by,
                )
                await self._ensure_deliverable_version_row(row)

    async def _validate_parent_task(
        self,
        tenant_id: int,
        project_id: int,
        parent_task_id: Optional[int],
    ) -> None:
        if parent_task_id is None:
            return
        parent = await RdProjectTask.get_or_none(
            tenant_id=tenant_id,
            id=parent_task_id,
            project_id=project_id,
            deleted_at__isnull=True,
        )
        if not parent:
            raise BusinessLogicError(f"父任务不存在: {parent_task_id}")
        if parent.parent_task_id is not None:
            raise BusinessLogicError("仅支持一级子任务，不可在子任务下再建子任务")

    async def _assert_gate_deliverables_ready(
        self, tenant_id: int, project_id: int, gate_id: int
    ) -> None:
        pending = await RdProjectDeliverable.filter(
            tenant_id=tenant_id,
            project_id=project_id,
            gate_id=gate_id,
            deleted_at__isnull=True,
            system_archive_type_code__isnull=True,
        ).exclude(status=RdDeliverableStatus.APPROVED.value).all()
        if pending:
            names = "、".join(d.name for d in pending[:5])
            extra = f" 等 {len(pending)} 项" if len(pending) > 5 else ""
            raise BusinessLogicError(
                f"阶段门尚有未批准的交付物，无法通过：{names}{extra}"
            )

    async def list_projects(
        self,
        tenant_id: int,
        skip: int = 0,
        limit: int = 20,
        status: Optional[str] = None,
        keyword: Optional[str] = None,
        project_type: Optional[str] = None,
        project_code: Optional[str] = None,
        project_name: Optional[str] = None,
        sort_field: Optional[str] = None,
        sort_order: Optional[str] = None,
        created_start_date: Optional[str] = None,
        created_end_date: Optional[str] = None,
        updated_start_date: Optional[str] = None,
        updated_end_date: Optional[str] = None,
    ) -> Tuple[List[RdProjectResponse], int]:
        qs = RdProject.filter(tenant_id=tenant_id, deleted_at__isnull=True)
        if status:
            qs = qs.filter(status=status)
        if project_type:
            qs = qs.filter(project_type=project_type)
        exact_fields = None
        if not (keyword or "").strip():
            exact_fields = {
                "project_code": project_code,
                "project_name": project_name,
            }
        qs, order_expr = apply_plm_list_filters(
            qs,
            keyword=keyword,
            keyword_fields=["project_code", "project_name", "material_code", "material_name", "owner_name"],
            exact_fields=exact_fields,
            created_start_date=created_start_date,
            created_end_date=created_end_date,
            updated_start_date=updated_start_date,
            updated_end_date=updated_end_date,
            sort_field=sort_field,
            sort_order=sort_order,
            allowed_sort_cols=RD_PROJECT_SORT_DB_COLS,
            default_sort_col="created_at",
        )
        total = await qs.count()
        rows = await qs.order_by(order_expr).offset(skip).limit(limit).all()
        source_codes = await self._load_source_project_codes(tenant_id, rows)
        gates_by_project = await self._load_gates_by_project(
            tenant_id, [int(r.id) for r in rows]
        )
        not_executed_flags = await self._load_not_executed_flags(
            tenant_id, [int(r.id) for r in rows]
        )
        from apps.kuaiplm.services.rd_project_deliverable_system_archive_service import (
            RdProjectDeliverableSystemArchiveService,
        )

        archive_summaries = await RdProjectDeliverableSystemArchiveService().summaries_for_projects(
            tenant_id, [int(r.id) for r in rows]
        )
        return [
            self._to_project_response(
                r,
                source_codes,
                gates_by_project,
                not_executed=not_executed_flags.get(int(r.id), True),
                archive_summaries=archive_summaries,
            )
            for r in rows
        ], total

    async def get_project(self, tenant_id: int, project_id: int) -> RdProjectResponse:
        project = await self._get_project_or_404(tenant_id, project_id)
        source_codes = await self._load_source_project_codes(tenant_id, [project])
        gates_by_project = await self._load_gates_by_project(tenant_id, [int(project.id)])
        members = await self._load_project_members(tenant_id, int(project.id))
        not_executed_flags = await self._load_not_executed_flags(tenant_id, [project_id])
        from apps.kuaiplm.services.rd_project_deliverable_system_archive_service import (
            RdProjectDeliverableSystemArchiveService,
        )

        archive_summaries = await RdProjectDeliverableSystemArchiveService().summaries_for_projects(
            tenant_id, [project_id]
        )
        return self._to_project_response(
            project,
            source_codes,
            gates_by_project,
            members,
            not_executed=not_executed_flags.get(project_id, True),
            archive_summaries=archive_summaries,
        )

    async def get_workbench(self, tenant_id: int, project_id: int) -> RdProjectWorkbenchResponse:
        project = await self._get_project_or_404(tenant_id, project_id)
        gates = await RdProjectGate.filter(tenant_id=tenant_id, project_id=project_id).order_by("sort_order").all()
        tasks = await RdProjectTask.filter(
            tenant_id=tenant_id, project_id=project_id, deleted_at__isnull=True
        ).order_by("sort_order", "id").all()
        deliverables = await RdProjectDeliverable.filter(
            tenant_id=tenant_id, project_id=project_id, deleted_at__isnull=True
        ).order_by("id").all()
        links = await RdProjectLink.filter(tenant_id=tenant_id, project_id=project_id).order_by("-created_at").all()
        article_links = await KbArticleLink.filter(
            tenant_id=tenant_id, target_type="rd_project", target_id=project_id
        ).all()
        related_articles: list[RelatedArticleSummary] = []
        if article_links:
            article_ids = [al.article_id for al in article_links]
            articles = await KbArticle.filter(
                tenant_id=tenant_id, id__in=article_ids, deleted_at__isnull=True
            ).all()
            space_ids = {a.space_id for a in articles}
            spaces = await KbSpace.filter(tenant_id=tenant_id, id__in=list(space_ids)).all()
            space_map = {s.id: s.space_name for s in spaces}
            related_articles = [
                RelatedArticleSummary(
                    id=a.id,
                    title=a.title,
                    space_name=space_map.get(a.space_id),
                    updated_at=a.updated_at,
                )
                for a in articles
            ]
        req_count = await RdRequirement.filter(
            tenant_id=tenant_id, project_id=project_id, deleted_at__isnull=True
        ).count()
        dr_count = await RdDesignReview.filter(
            tenant_id=tenant_id, project_id=project_id, deleted_at__isnull=True
        ).count()
        fmea_count = await RdFmeaRecord.filter(
            tenant_id=tenant_id, project_id=project_id, deleted_at__isnull=True
        ).count()

        from apps.kuaiplm.models.bom_collaboration import BomCollaboration
        from apps.kuaiplm.models.engineering_change import EngineeringChange
        from apps.kuaiplm.models.lab_request import LabRequest
        from apps.kuaiplm.models.material_review import MaterialReview
        from apps.kuaiplm.models.mold_sample_order import MoldSampleOrder
        from apps.kuaiplm.models.product_firmware import ProductFirmware
        from apps.kuaiplm.models.project_proposal import ProjectProposal
        from apps.kuaiplm.models.sample_process import SampleProcessApplication
        from apps.kuaiplm.models.trial_flow import TrialFlow

        product_firmware_count = await ProductFirmware.filter(
            tenant_id=tenant_id, project_id=project_id, deleted_at__isnull=True
        ).count()
        sample_process_count = await SampleProcessApplication.filter(
            tenant_id=tenant_id, project_id=project_id, deleted_at__isnull=True
        ).count()
        material_review_count = await MaterialReview.filter(
            tenant_id=tenant_id, project_id=project_id, deleted_at__isnull=True
        ).count()
        bom_collab_count = await BomCollaboration.filter(
            tenant_id=tenant_id, project_id=project_id, deleted_at__isnull=True
        ).count()
        project_proposal_count = await ProjectProposal.filter(
            tenant_id=tenant_id, project_id=project_id, deleted_at__isnull=True
        ).count()
        mold_sample_count = await MoldSampleOrder.filter(
            tenant_id=tenant_id, project_id=project_id, deleted_at__isnull=True
        ).count()
        trial_flow_count = await TrialFlow.filter(
            tenant_id=tenant_id, project_id=project_id, deleted_at__isnull=True
        ).count()
        engineering_change_count = await EngineeringChange.filter(
            tenant_id=tenant_id, project_id=project_id, deleted_at__isnull=True
        ).count()
        lab_request_count = await LabRequest.filter(
            tenant_id=tenant_id, project_id=project_id, deleted_at__isnull=True
        ).count()

        progress = compute_project_progress(
            gates,
            tasks,
            [d for d in deliverables if not d.system_archive_type_code],
        )
        source_codes = await self._load_source_project_codes(tenant_id, [project])
        members = await self._load_project_members(tenant_id, int(project.id))
        not_executed_flags = await self._load_not_executed_flags(tenant_id, [project_id])
        base = self._to_project_response(
            project,
            source_codes,
            {int(project.id): gates},
            members,
            not_executed=not_executed_flags.get(project_id, True),
        )
        from apps.kuaiplm.services.rd_project_deliverable_system_archive_service import (
            RdProjectDeliverableSystemArchiveService,
            enrich_deliverable_system_archive_fields,
            summarize_archive_deliverables,
        )
        from apps.kuaiplm.utils.system_archive_capabilities import (
            compute_system_archive_capabilities,
        )

        archive_service = RdProjectDeliverableSystemArchiveService()
        archive_items = await archive_service.list_for_project(tenant_id, project_id)
        archive_summary = summarize_archive_deliverables(archive_items)
        archive_summary["capabilities"] = compute_system_archive_capabilities(
            archive_summary
        )

        def _deliverable_payload(d: RdProjectDeliverable) -> dict:
            payload = RdProjectDeliverableResponse.model_validate(d).model_dump()
            if d.system_archive_type_code:
                payload.update(enrich_deliverable_system_archive_fields(d))
            return payload

        return RdProjectWorkbenchResponse.model_validate({
            **base.model_dump(),
            "gates": [RdProjectGateResponse.model_validate(g) for g in gates],
            "tasks": [self._to_task_response(t) for t in tasks],
            "deliverables": [_deliverable_payload(d) for d in deliverables],
            "links": [RdProjectLinkResponse.model_validate(l) for l in links],
            "related_articles": related_articles,
            "progress": progress,
            "system_archive": {
                "items": [_deliverable_payload(d) for d in archive_items],
                "summary": archive_summary,
            },
            "collaboration": ProjectCollaborationSummary(
                requirement_count=req_count,
                design_review_count=dr_count,
                fmea_count=fmea_count,
                product_firmware_count=product_firmware_count,
                sample_process_count=sample_process_count,
                material_review_count=material_review_count,
                bom_collab_count=bom_collab_count,
                project_proposal_count=project_proposal_count,
                mold_sample_count=mold_sample_count,
                trial_flow_count=trial_flow_count,
                engineering_change_count=engineering_change_count,
                lab_request_count=lab_request_count,
            ),
        })

    async def create_project(
        self, tenant_id: int, data: RdProjectCreate, created_by: int
    ) -> RdProjectResponse:
        project_type = data.project_type or RdProjectType.RD.value
        if project_type != RdProjectType.RD.value:
            raise BusinessLogicError("仅支持创建研发项目，交付阶段请使用研发项目后续门禁")

        async with in_transaction():
            if data.source_project_id:
                raise BusinessLogicError("新建研发项目不可指定来源项目")

            code = data.project_code or await self._generate_project_code(tenant_id, project_type)
            owner_id = data.owner_id or created_by
            owner_name = data.owner_name
            if owner_id and not owner_name:
                owner_name = await self.get_user_name(owner_id)

            material_code = data.material_code
            material_name = data.material_name
            material_id = data.material_id
            if material_id and not material_code:
                mat = await Material.get_or_none(tenant_id=tenant_id, id=material_id, deleted_at__isnull=True)
                if mat:
                    material_code = mat.main_code
                    material_name = mat.name

            project = await self._create_project_with_gates(
                tenant_id,
                project_type=project_type,
                project_code=code,
                project_name=data.project_name,
                description=data.description,
                material_id=material_id,
                material_code=material_code,
                material_name=material_name,
                owner_id=owner_id,
                owner_name=owner_name,
                priority=data.priority,
                planned_start_date=data.planned_start_date,
                planned_end_date=data.planned_end_date,
                notes=data.notes,
                source_project_id=None,
                created_by=created_by,
                inherit_links_from=None,
                gate_template_id=data.gate_template_id,
            )
            await self._replace_project_members(
                tenant_id,
                project.id,
                data.members or [],
                owner_id=owner_id,
                updated_by=created_by,
            )
            source_codes = await self._load_source_project_codes(tenant_id, [project])
            gates_by_project = await self._load_gates_by_project(
                tenant_id, [int(project.id)]
            )
            members = await self._load_project_members(tenant_id, int(project.id))
            return self._to_project_response(project, source_codes, gates_by_project, members)

    async def update_project(
        self, tenant_id: int, project_id: int, data: RdProjectUpdate, updated_by: int
    ) -> RdProjectResponse:
        project = await self._get_project_or_404(tenant_id, project_id)
        user_info = await self.get_user_info(updated_by)
        update_fields = {
            "updated_by": updated_by,
            "updated_by_name": user_info["name"],
        }
        for field in (
            "project_name", "description", "status", "material_id", "material_code",
            "material_name", "current_gate_key", "owner_id", "owner_name", "priority",
            "planned_start_date", "planned_end_date", "actual_start_date", "actual_end_date", "notes",
        ):
            val = getattr(data, field, None)
            if val is not None:
                update_fields[field] = val
        await project.update_from_dict(update_fields).save()
        if data.members is not None:
            await self._replace_project_members(
                tenant_id,
                project.id,
                data.members,
                owner_id=project.owner_id,
                updated_by=updated_by,
            )
        source_codes = await self._load_source_project_codes(tenant_id, [project])
        gates_by_project = await self._load_gates_by_project(tenant_id, [int(project.id)])
        members = await self._load_project_members(tenant_id, int(project.id))
        return self._to_project_response(project, source_codes, gates_by_project, members)

    async def delete_project(self, tenant_id: int, project_id: int, deleted_by: int) -> None:
        project = await self._get_project_or_404(tenant_id, project_id)
        if project.status == RdProjectStatus.IN_PROGRESS.value:
            await self._assert_project_not_executed(tenant_id, project_id)
        elif project.status not in (RdProjectStatus.DRAFT.value, RdProjectStatus.CANCELLED.value):
            raise BusinessLogicError("仅草稿、未实际执行的进行中或已取消项目可删除")
        user_info = await self.get_user_info(deleted_by)
        await project.update_from_dict({
            "deleted_at": resolve_business_datetime(),
            "updated_by": deleted_by,
            "updated_by_name": user_info["name"],
        }).save()

    # ---------- Gates ----------

    async def _assert_previous_gate_passed(
        self, tenant_id: int, project_id: int, gate: RdProjectGate
    ) -> None:
        gates = await RdProjectGate.filter(
            tenant_id=tenant_id, project_id=project_id
        ).order_by("sort_order", "id").all()
        for item in gates:
            if item.id == gate.id:
                return
            if item.status not in (
                RdGateStatus.PASSED.value,
                RdGateStatus.SKIPPED.value,
            ):
                raise BusinessLogicError(
                    f"请先完成上一阶段门：{item.gate_name or item.gate_key}"
                )

    async def _resolve_current_gate_key_after_pass(
        self, tenant_id: int, project_id: int
    ) -> Optional[str]:
        gates = await RdProjectGate.filter(
            tenant_id=tenant_id, project_id=project_id
        ).order_by("sort_order", "id").all()
        for item in gates:
            if item.status not in (
                RdGateStatus.PASSED.value,
                RdGateStatus.SKIPPED.value,
            ):
                return item.gate_key
        return gates[-1].gate_key if gates else None

    async def update_gate(
        self, tenant_id: int, project_id: int, gate_id: int, data: RdProjectGateUpdate, user_id: int
    ) -> RdProjectGateResponse:
        await self._get_project_or_404(tenant_id, project_id)
        gate = await RdProjectGate.get_or_none(tenant_id=tenant_id, id=gate_id, project_id=project_id)
        if not gate:
            raise NotFoundError(f"阶段门不存在: {gate_id}")
        if data.status == RdGateStatus.PASSED.value:
            await self._assert_previous_gate_passed(tenant_id, project_id, gate)
            await self._assert_gate_deliverables_ready(tenant_id, project_id, gate_id)
            from apps.kuaiplm.services.rd_project_deliverable_system_archive_service import (
                RdProjectDeliverableSystemArchiveService,
            )

            await RdProjectDeliverableSystemArchiveService().assert_gate_system_archive_ready(
                tenant_id, project_id, gate.gate_key
            )
        update_fields = {}
        for field in (
            "status", "planned_date", "actual_date", "reviewer_id",
            "reviewer_name", "review_notes", "criteria",
        ):
            val = getattr(data, field, None)
            if val is not None:
                update_fields[field] = val
        if data.status == RdGateStatus.PASSED.value and "actual_date" not in update_fields:
            update_fields["actual_date"] = to_site_date(resolve_business_datetime())
        if update_fields:
            await gate.update_from_dict(update_fields).save()
        if data.status == RdGateStatus.PASSED.value:
            project = await RdProject.get(
                tenant_id=tenant_id, id=project_id, deleted_at__isnull=True
            )
            user_info = await self.get_user_info(user_id)
            next_gate_key = await self._resolve_current_gate_key_after_pass(tenant_id, project_id)
            await project.update_from_dict({
                "current_gate_key": next_gate_key,
                "updated_by": user_id,
                "updated_by_name": user_info["name"],
            }).save()
        return RdProjectGateResponse.model_validate(gate)

    # ---------- Tasks ----------

    async def create_task(
        self, tenant_id: int, project_id: int, data: RdProjectTaskCreate, created_by: int
    ) -> RdProjectTaskResponse:
        await self._get_project_or_404(tenant_id, project_id)
        if data.gate_id is None:
            raise BusinessLogicError("任务必须归属某一阶段门")
        gate = await RdProjectGate.get_or_none(
            tenant_id=tenant_id, id=data.gate_id, project_id=project_id
        )
        if not gate:
            raise BusinessLogicError(f"阶段门不存在: {data.gate_id}")
        await self._validate_parent_task(tenant_id, project_id, data.parent_task_id)
        members_json = await self._serialize_task_members(
            data.members or [], owner_id=data.assignee_id
        )
        task = await RdProjectTask.create(
            tenant_id=tenant_id,
            project_id=project_id,
            gate_id=data.gate_id,
            parent_task_id=data.parent_task_id,
            task_name=data.task_name,
            description=data.description,
            status=data.status,
            assignee_id=data.assignee_id,
            assignee_name=data.assignee_name,
            members_json=members_json,
            due_date=data.due_date,
            sort_order=data.sort_order,
            priority=data.priority,
            created_by=created_by,
            updated_by=created_by,
        )
        return self._to_task_response(task)

    async def update_task(
        self, tenant_id: int, project_id: int, task_id: int, data: RdProjectTaskUpdate, updated_by: int
    ) -> RdProjectTaskResponse:
        task = await RdProjectTask.get_or_none(
            tenant_id=tenant_id, id=task_id, project_id=project_id, deleted_at__isnull=True
        )
        if not task:
            raise NotFoundError(f"任务不存在: {task_id}")
        if data.parent_task_id is not None:
            await self._validate_parent_task(tenant_id, project_id, data.parent_task_id)
            if data.parent_task_id == task_id:
                raise BusinessLogicError("任务不能指定自身为父任务")
        if data.gate_id is not None:
            gate = await RdProjectGate.get_or_none(
                tenant_id=tenant_id, id=data.gate_id, project_id=project_id
            )
            if not gate:
                raise BusinessLogicError(f"阶段门不存在: {data.gate_id}")
        update_fields = {"updated_by": updated_by}
        for field in (
            "task_name", "description", "gate_id", "parent_task_id", "status", "assignee_id",
            "assignee_name", "due_date", "sort_order", "priority",
        ):
            val = getattr(data, field, None)
            if val is not None:
                update_fields[field] = val
        if data.members is not None:
            owner_id = update_fields.get("assignee_id", task.assignee_id)
            update_fields["members_json"] = await self._serialize_task_members(
                data.members, owner_id=owner_id
            )
        if data.status == RdTaskStatus.DONE.value:
            update_fields["completed_at"] = resolve_business_datetime()
        await task.update_from_dict(update_fields).save()
        return self._to_task_response(task)

    async def delete_task(self, tenant_id: int, project_id: int, task_id: int, deleted_by: int) -> None:
        task = await RdProjectTask.get_or_none(
            tenant_id=tenant_id, id=task_id, project_id=project_id, deleted_at__isnull=True
        )
        if not task:
            raise NotFoundError(f"任务不存在: {task_id}")
        user_info = await self.get_user_info(deleted_by)
        await task.update_from_dict({
            "deleted_at": resolve_business_datetime(),
            "updated_by": deleted_by,
            "updated_by_name": user_info["name"],
        }).save()

    # ---------- Deliverables ----------

    async def _ensure_deliverable_version_row(
        self,
        row: RdProjectDeliverable,
        *,
        change_summary: Optional[str] = None,
        actor_name: Optional[str] = None,
    ) -> RdProjectDeliverableVersion:
        version = (row.version or "A0").strip() or "A0"
        existing = await RdProjectDeliverableVersion.filter(
            tenant_id=row.tenant_id,
            deliverable_id=row.id,
            version=version,
            deleted_at__isnull=True,
        ).first()
        ver_status = head_status_to_version_status(row.status)
        is_effective = ver_status == "effective"
        if existing:
            existing.status = ver_status
            existing.is_effective = is_effective
            existing.project_id = row.project_id
            existing.name = row.name
            existing.description = row.description
            existing.deliverable_type = row.deliverable_type
            existing.file_url = row.file_url
            existing.file_name = row.file_name
            existing.file_uuid = getattr(row, "file_uuid", None)
            existing.material_code = getattr(row, "material_code", None)
            existing.legacy_material_code = getattr(row, "legacy_material_code", None)
            existing.updated_by = row.updated_by
            existing.updated_by_name = actor_name or getattr(row, "updated_by_name", None)
            if is_effective and not existing.effective_at:
                existing.effective_at = resolve_business_datetime()
            await existing.save()
            return existing
        return await RdProjectDeliverableVersion.create(
            tenant_id=row.tenant_id,
            deliverable_id=row.id,
            project_id=row.project_id,
            version=version,
            status=ver_status,
            is_effective=is_effective,
            name=row.name,
            description=row.description,
            deliverable_type=row.deliverable_type,
            file_url=row.file_url,
            file_name=row.file_name,
            file_uuid=getattr(row, "file_uuid", None),
            material_code=getattr(row, "material_code", None),
            legacy_material_code=getattr(row, "legacy_material_code", None),
            change_summary=change_summary,
            effective_at=resolve_business_datetime() if is_effective else None,
            created_by=row.created_by,
            created_by_name=getattr(row, "created_by_name", None) or actor_name,
            updated_by=row.updated_by,
            updated_by_name=getattr(row, "updated_by_name", None) or actor_name,
        )

    async def _validate_deliverable_write(
        self,
        tenant_id: int,
        *,
        project_code: Optional[str],
        deliverable_type: Optional[str],
        material_code: Optional[str],
        legacy_material_code: Optional[str],
        file_name: Optional[str],
        permission_codes: Optional[List[str]] = None,
    ) -> None:
        from apps.kuaiplm.utils.rd_deliverable_naming import (
            is_part_spec_type,
            validate_deliverable_catalog,
        )
        from core.services.application.industry_extension_runtime_service import (
            IndustryExtensionRuntimeService,
        )

        profile: dict = {}
        try:
            profile = await IndustryExtensionRuntimeService.resolve_profile(
                tenant_id, "kuaiplm.rd_deliverable"
            )
        except Exception:
            profile = {}
        naming_rules = profile.get("naming_rules") if isinstance(profile, dict) else None
        validate_deliverable_catalog(
            deliverable_type=deliverable_type,
            material_code=material_code,
            legacy_material_code=legacy_material_code,
            file_name=file_name,
            project_code=project_code,
            naming_rules=naming_rules if isinstance(naming_rules, dict) else None,
        )
        codes = {str(c or "").strip().lower() for c in (permission_codes or [])}
        has_project_write = bool(
            codes.intersection({"kuaiplm:project:create", "kuaiplm:project:update"})
        )
        has_part_spec_upload = "kuaiplm:project:upload-part-spec" in codes
        if is_part_spec_type(
            deliverable_type,
            naming_rules if isinstance(naming_rules, dict) else None,
        ):
            if not (has_project_write or has_part_spec_upload):
                raise BusinessLogicError(
                    "上传部品规格书须具备研发项目维护或 IQC 部品规格书上传权限"
                )
        elif not has_project_write:
            raise BusinessLogicError("当前权限仅可上传部品规格书，不可维护其它交付物类型")

    async def _get_deliverable_by_id(
        self, tenant_id: int, deliverable_id: int
    ) -> RdProjectDeliverable:
        row = await RdProjectDeliverable.get_or_none(
            tenant_id=tenant_id, id=deliverable_id, deleted_at__isnull=True
        )
        if not row:
            raise NotFoundError(f"交付物不存在: {deliverable_id}")
        return row

    async def _get_scoped_deliverable(
        self,
        tenant_id: int,
        deliverable_id: int,
        scope_project_id: Optional[int],
    ) -> RdProjectDeliverable:
        row = await self._get_deliverable_by_id(tenant_id, deliverable_id)
        if scope_project_id is not None and row.project_id != scope_project_id:
            raise NotFoundError(f"交付物不存在: {deliverable_id}")
        return row

    async def _resolve_deliverable_project_code(
        self, tenant_id: int, row: RdProjectDeliverable
    ) -> Optional[str]:
        snap = (getattr(row, "project_code", None) or "").strip()
        if snap:
            return snap
        if row.project_id is not None:
            project = await RdProject.get_or_none(
                tenant_id=tenant_id, id=row.project_id, deleted_at__isnull=True
            )
            if project and (project.project_code or "").strip():
                return project.project_code.strip()
        return None

    async def _resolve_deliverable_project_context(
        self,
        tenant_id: int,
        data: RdProjectDeliverableCreate,
        *,
        path_project_id: Optional[int] = None,
    ) -> Tuple[Optional[int], Optional[str]]:
        effective_project_id = (
            path_project_id
            if path_project_id is not None
            else getattr(data, "project_id", None)
        )
        if effective_project_id is not None:
            project = await self._get_project_or_404(tenant_id, effective_project_id)
            code = (project.project_code or "").strip() or None
            return effective_project_id, code
        if data.gate_id is not None:
            raise BusinessLogicError("无项目归档的交付物不可关联阶段门")
        code = (getattr(data, "project_code", None) or "").strip() or None
        return None, code

    async def _grants_by_deliverable_ids(
        self, tenant_id: int, deliverable_ids: List[int]
    ) -> dict[int, List[RdProjectDeliverableIssueGrant]]:
        if not deliverable_ids:
            return {}
        rows = await RdProjectDeliverableIssueGrant.filter(
            tenant_id=tenant_id,
            deliverable_id__in=deliverable_ids,
            deleted_at__isnull=True,
        ).all()
        out: dict[int, List[RdProjectDeliverableIssueGrant]] = {}
        for row in rows:
            out.setdefault(int(row.deliverable_id), []).append(row)
        return out

    async def _clear_deliverable_issue(
        self, tenant_id: int, deliverable_id: int, *, now: datetime
    ) -> None:
        await RdProjectDeliverableIssueGrant.filter(
            tenant_id=tenant_id,
            deliverable_id=deliverable_id,
            deleted_at__isnull=True,
        ).update(deleted_at=now)
        await RdProjectDeliverable.filter(tenant_id=tenant_id, id=deliverable_id).update(
            issued_at=None,
            issued_by=None,
            issued_by_name=None,
        )

    def _issue_grant_responses(
        self, grants: List[RdProjectDeliverableIssueGrant]
    ) -> List[RdProjectDeliverableIssueGrantResponse]:
        return [
            RdProjectDeliverableIssueGrantResponse(
                target_type=g.target_type,
                target_id=g.target_id,
                target_label=g.target_label,
            )
            for g in grants
        ]

    async def _to_deliverable_response(
        self,
        row: RdProjectDeliverable,
        *,
        grants: Optional[List[RdProjectDeliverableIssueGrant]] = None,
        current_user_id: Optional[int] = None,
        permission_codes: Optional[List[str]] = None,
        role_ids: Optional[List[int]] = None,
        department_id: Optional[int] = None,
        include_grants: bool = False,
    ) -> RdProjectDeliverableResponse:
        grant_list = grants if grants is not None else []
        if include_grants and not grant_list and row.id is not None:
            grant_list = await RdProjectDeliverableIssueGrant.filter(
                tenant_id=row.tenant_id,
                deliverable_id=row.id,
                deleted_at__isnull=True,
            ).all()
        can_view = await user_can_view_deliverable_row(
            row,
            user_id=current_user_id,
            permission_codes=permission_codes,
            grants=grant_list,
            role_ids=role_ids,
            department_id=department_id,
        )
        caps = compute_deliverable_capabilities(
            row,
            can_view_row=can_view,
            permission_codes=permission_codes,
            user_id=current_user_id,
        )
        base = RdProjectDeliverableResponse.model_validate(row)
        if row.system_archive_type_code:
            from apps.kuaiplm.services.rd_project_deliverable_system_archive_service import (
                enrich_deliverable_system_archive_fields,
            )

            base = base.model_copy(
                update=enrich_deliverable_system_archive_fields(row)
            )
        return base.model_copy(
            update={
                "capabilities": RdProjectDeliverableCapabilities.model_validate(caps),
                "issue_grants": self._issue_grant_responses(grant_list)
                if include_grants
                else None,
            }
        )

    async def issue_deliverable(
        self,
        tenant_id: int,
        deliverable_id: int,
        data: RdProjectDeliverableIssueRequest,
        current_user: User,
        *,
        scope_project_id: Optional[int] = None,
    ) -> RdProjectDeliverableResponse:
        row = await self._get_scoped_deliverable(
            tenant_id, deliverable_id, scope_project_id
        )
        if row.status != RdDeliverableStatus.APPROVED.value:
            raise BusinessLogicError("仅已批准交付物可下发")
        if not deliverable_type_requires_issue_scope(row.deliverable_type):
            raise BusinessLogicError("该交付物类型无需单独下发")
        grant_inputs = data.normalized_grants()
        from core.models.role import Role

        for role_uuid in data.role_uuids:
            ru = (role_uuid or "").strip()
            if not ru:
                continue
            role = await Role.get_or_none(tenant_id=tenant_id, uuid=ru)
            if not role:
                raise ValidationError(f"角色不存在: {role_uuid}")
            grant_inputs.append(
                RdProjectDeliverableIssueGrantInput(
                    target_type="role",
                    target_id=int(role.id),
                    target_label=role.name,
                )
            )
        if not grant_inputs:
            raise ValidationError("须至少选择一个下发对象")
        now = resolve_business_datetime()
        user_info = await self.get_user_info(current_user.id)
        actor_name = user_info["name"]
        async with in_transaction():
            await self._clear_deliverable_issue(tenant_id, deliverable_id, now=now)
            for item in grant_inputs:
                t = (item.target_type or "").strip().lower()
                if t not in RD_DELIVERABLE_ISSUE_TARGET_TYPES:
                    raise ValidationError(f"非法下发对象类型: {item.target_type}")
                label = (item.target_label or "").strip() or None
                if t == "user" and not label:
                    uinfo = await self.get_user_info(int(item.target_id))
                    label = uinfo.get("name")
                await RdProjectDeliverableIssueGrant.create(
                    tenant_id=tenant_id,
                    deliverable_id=deliverable_id,
                    target_type=t,
                    target_id=int(item.target_id),
                    target_label=label,
                )
            row.issued_at = now
            row.issued_by = current_user.id
            row.issued_by_name = actor_name
            row.updated_by = current_user.id
            row.updated_by_name = actor_name
            await row.save()
        grants = await RdProjectDeliverableIssueGrant.filter(
            tenant_id=tenant_id,
            deliverable_id=deliverable_id,
            deleted_at__isnull=True,
        ).all()
        codes = sorted(
            await UserPermissionService.get_user_permissions(
                user_id=current_user.id,
                tenant_id=tenant_id,
            )
        )
        return await self._to_deliverable_response(
            row,
            grants=grants,
            current_user_id=current_user.id,
            permission_codes=codes,
            include_grants=True,
        )

    async def list_deliverables(
        self,
        tenant_id: int,
        *,
        skip: int = 0,
        limit: int = 20,
        keyword: Optional[str] = None,
        deliverable_type: Optional[str] = None,
        deliverable_types: Optional[str] = None,
        material_code: Optional[str] = None,
        project_id: Optional[int] = None,
        unlinked_only: bool = False,
        linked_only: bool = False,
        current_user_id: Optional[int] = None,
        permission_codes: Optional[List[str]] = None,
    ) -> RdProjectDeliverableListResponse:
        qs = RdProjectDeliverable.filter(tenant_id=tenant_id, deleted_at__isnull=True)
        if unlinked_only:
            qs = qs.filter(project_id__isnull=True)
        elif linked_only:
            qs = qs.filter(project_id__isnull=False)
        elif project_id is not None:
            qs = qs.filter(project_id=project_id)
        type_codes: List[str] = []
        multi = (deliverable_types or "").strip()
        if multi:
            type_codes = [c.strip().lower() for c in multi.split(",") if c.strip()]
        dtype = (deliverable_type or "").strip().lower()
        if dtype:
            type_codes = [dtype] if not type_codes else list(dict.fromkeys([*type_codes, dtype]))
        if type_codes:
            qs = qs.filter(deliverable_type__in=type_codes)
        mcode = (material_code or "").strip()
        if mcode:
            qs = qs.filter(material_code=mcode)
        kw = (keyword or "").strip()
        if kw:
            from tortoise.expressions import Q

            qs = qs.filter(
                Q(name__icontains=kw)
                | Q(material_code__icontains=kw)
                | Q(project_code__icontains=kw)
                | Q(file_name__icontains=kw)
            )
        role_ids: Optional[List[int]] = None
        department_id: Optional[int] = None
        if current_user_id is not None:
            role_ids = await load_user_role_ids(current_user_id)
            user_row = await User.get_or_none(id=current_user_id)
            department_id = getattr(user_row, "department_id", None) if user_row else None

        scope_filter = (
            current_user_id is not None
            and not user_maintains_deliverables(permission_codes)
        )
        if scope_filter:
            candidate_rows = await qs.order_by("-updated_at", "-id").limit(500).all()
        else:
            total = await qs.count()
            candidate_rows = await qs.order_by("-updated_at", "-id").offset(skip).limit(limit)

        grant_map = await self._grants_by_deliverable_ids(
            tenant_id, [int(r.id) for r in candidate_rows if r.id is not None]
        )
        visible_rows: List[RdProjectDeliverable] = []
        for row in candidate_rows:
            grants = grant_map.get(int(row.id), [])
            can_view = await user_can_view_deliverable_row(
                row,
                user_id=current_user_id,
                permission_codes=permission_codes,
                grants=grants,
                role_ids=role_ids,
                department_id=department_id,
            )
            if can_view:
                visible_rows.append(row)

        if scope_filter:
            total = len(visible_rows)
            visible_rows = visible_rows[skip : skip + limit]

        items: List[RdProjectDeliverableResponse] = []
        for row in visible_rows:
            grants = grant_map.get(int(row.id), [])
            items.append(
                await self._to_deliverable_response(
                    row,
                    grants=grants,
                    current_user_id=current_user_id,
                    permission_codes=permission_codes,
                    role_ids=role_ids,
                    department_id=department_id,
                )
            )
        return RdProjectDeliverableListResponse(items=items, total=total)

    async def get_deliverable(
        self,
        tenant_id: int,
        deliverable_id: int,
        *,
        scope_project_id: Optional[int] = None,
        current_user_id: Optional[int] = None,
        permission_codes: Optional[List[str]] = None,
    ) -> RdProjectDeliverableResponse:
        row = await self._get_scoped_deliverable(
            tenant_id, deliverable_id, scope_project_id
        )
        grants = await RdProjectDeliverableIssueGrant.filter(
            tenant_id=tenant_id,
            deliverable_id=deliverable_id,
            deleted_at__isnull=True,
        ).all()
        if current_user_id is not None and not await user_can_view_deliverable_row(
            row,
            user_id=current_user_id,
            permission_codes=permission_codes,
            grants=grants,
        ):
            raise NotFoundError(f"交付物不存在: {deliverable_id}")
        return await self._to_deliverable_response(
            row,
            grants=grants,
            current_user_id=current_user_id,
            permission_codes=permission_codes,
            include_grants=True,
        )

    async def create_deliverable(
        self,
        tenant_id: int,
        data: RdProjectDeliverableCreate,
        created_by: int,
        *,
        path_project_id: Optional[int] = None,
        permission_codes: Optional[List[str]] = None,
    ) -> RdProjectDeliverableResponse:
        effective_project_id, project_code = await self._resolve_deliverable_project_context(
            tenant_id, data, path_project_id=path_project_id
        )
        await self._validate_deliverable_write(
            tenant_id,
            project_code=project_code,
            deliverable_type=data.deliverable_type,
            material_code=getattr(data, "material_code", None),
            legacy_material_code=getattr(data, "legacy_material_code", None),
            file_name=data.file_name,
            permission_codes=permission_codes,
        )
        if data.gate_id is not None and effective_project_id is not None:
            gate = await RdProjectGate.get_or_none(
                tenant_id=tenant_id, id=data.gate_id, project_id=effective_project_id
            )
            if not gate:
                raise BusinessLogicError(f"阶段门不存在: {data.gate_id}")
        user_info = await self.get_user_info(created_by)
        version = (getattr(data, "version", None) or "A0").strip() or "A0"
        status = (data.status or RdDeliverableStatus.PENDING.value).strip().upper()
        if status not in {s.value for s in RdDeliverableStatus}:
            raise BusinessLogicError(f"非法交付物状态: {status}")
        row = await RdProjectDeliverable.create(
            tenant_id=tenant_id,
            project_id=effective_project_id,
            project_code=project_code,
            gate_id=data.gate_id if effective_project_id is not None else None,
            name=data.name,
            description=data.description,
            deliverable_type=data.deliverable_type,
            status=status,
            version=version,
            file_url=data.file_url,
            file_name=data.file_name,
            file_uuid=getattr(data, "file_uuid", None),
            material_code=(getattr(data, "material_code", None) or "").strip() or None,
            legacy_material_code=(getattr(data, "legacy_material_code", None) or "").strip() or None,
            created_by=created_by,
            created_by_name=user_info["name"],
            updated_by=created_by,
            updated_by_name=user_info["name"],
        )
        await self._ensure_deliverable_version_row(row, actor_name=user_info["name"])
        return RdProjectDeliverableResponse.model_validate(row)

    async def update_deliverable(
        self,
        tenant_id: int,
        deliverable_id: int,
        data: RdProjectDeliverableUpdate,
        updated_by: int,
        *,
        scope_project_id: Optional[int] = None,
        permission_codes: Optional[List[str]] = None,
    ) -> RdProjectDeliverableResponse:
        row = await self._get_scoped_deliverable(
            tenant_id, deliverable_id, scope_project_id
        )
        patch = data.model_dump(exclude_unset=True)
        if row.system_archive_type_code and any(
            patch.get(f) is not None
            for f in ("project_id", "gate_id", "deliverable_type")
        ):
            raise BusinessLogicError("体系归档条目归属不可通过交付物编辑变更")
        user_info = await self.get_user_info(updated_by)
        update_fields: Dict[str, Any] = {
            "updated_by": updated_by,
            "updated_by_name": user_info["name"],
        }
        for field in (
            "name",
            "description",
            "gate_id",
            "deliverable_type",
            "status",
            "file_url",
            "file_name",
            "file_uuid",
            "material_code",
            "legacy_material_code",
            "project_code",
        ):
            if field not in patch:
                continue
            val = patch[field]
            if val is not None:
                if field in {"material_code", "legacy_material_code", "project_code"}:
                    update_fields[field] = str(val).strip() or None
                else:
                    update_fields[field] = val
            elif field in {"material_code", "legacy_material_code", "project_code", "gate_id"}:
                update_fields[field] = None
        if "project_id" in patch:
            new_project_id = patch["project_id"]
            if new_project_id is None:
                update_fields["project_id"] = None
                update_fields["gate_id"] = None
            else:
                project = await self._get_project_or_404(tenant_id, int(new_project_id))
                update_fields["project_id"] = project.id
                update_fields["project_code"] = (project.project_code or "").strip() or None
                gate_id = update_fields.get("gate_id", row.gate_id)
                if gate_id is not None:
                    gate = await RdProjectGate.get_or_none(
                        tenant_id=tenant_id, id=gate_id, project_id=project.id
                    )
                    if not gate:
                        update_fields["gate_id"] = None
        merged_type = update_fields.get("deliverable_type", row.deliverable_type)
        merged_material = update_fields.get("material_code", row.material_code)
        merged_legacy = update_fields.get("legacy_material_code", row.legacy_material_code)
        merged_file = update_fields.get("file_name", row.file_name)
        effective_project_id = update_fields.get("project_id", row.project_id)
        final_gate_id = update_fields.get("gate_id", row.gate_id)
        if final_gate_id is not None and effective_project_id is None:
            raise BusinessLogicError("无项目归档的交付物不可关联阶段门")
        if final_gate_id is not None and effective_project_id is not None:
            gate = await RdProjectGate.get_or_none(
                tenant_id=tenant_id,
                id=final_gate_id,
                project_id=effective_project_id,
            )
            if not gate:
                raise BusinessLogicError(f"阶段门不存在: {final_gate_id}")
        if effective_project_id is not None:
            if "project_code" in update_fields:
                update_fields.pop("project_code", None)
            naming_code = (update_fields.get("project_code") or "").strip() or None
            if "project_id" in update_fields or not naming_code:
                project = await self._get_project_or_404(tenant_id, int(effective_project_id))
                naming_code = (project.project_code or "").strip() or None
            if not naming_code:
                naming_code = await self._resolve_deliverable_project_code(tenant_id, row)
        else:
            naming_code = update_fields.get("project_code", getattr(row, "project_code", None))
            if naming_code is not None:
                naming_code = str(naming_code).strip() or None
        await self._validate_deliverable_write(
            tenant_id,
            project_code=naming_code,
            deliverable_type=merged_type,
            material_code=merged_material,
            legacy_material_code=merged_legacy,
            file_name=merged_file,
            permission_codes=permission_codes,
        )
        if data.status is not None:
            status = str(data.status).strip().upper()
            if status not in {s.value for s in RdDeliverableStatus}:
                raise BusinessLogicError(f"非法交付物状态: {status}")
            if status in {
                RdDeliverableStatus.SUBMITTED.value,
                RdDeliverableStatus.APPROVED.value,
            }:
                raise BusinessLogicError("提交与批准须走专用接口")
            update_fields["status"] = status

        async with in_transaction():
            await row.update_from_dict(update_fields).save()
            row = await RdProjectDeliverable.get(id=deliverable_id)
            await self._ensure_deliverable_version_row(row, actor_name=user_info["name"])
        return RdProjectDeliverableResponse.model_validate(row)

    async def _apply_deliverable_approved(
        self,
        tenant_id: int,
        row: RdProjectDeliverable,
        *,
        actor_id: int,
        actor_name: str,
    ) -> RdProjectDeliverable:
        async with in_transaction():
            row.status = RdDeliverableStatus.APPROVED.value
            row.approved_at = resolve_business_datetime()
            row.updated_by = actor_id
            row.updated_by_name = actor_name
            await row.save()
            await RdProjectDeliverableVersion.filter(
                tenant_id=tenant_id,
                deliverable_id=row.id,
                is_effective=True,
                deleted_at__isnull=True,
            ).exclude(version=row.version).update(
                is_effective=False,
                status="obsolete",
                obsolete_at=resolve_business_datetime(),
            )
            await self._ensure_deliverable_version_row(row, actor_name=actor_name)
        return row

    async def submit_deliverable(
        self,
        tenant_id: int,
        deliverable_id: int,
        user: User,
        *,
        scope_project_id: Optional[int] = None,
    ) -> RdProjectDeliverableResponse:
        from core.services.approval.approval_instance_service import ApprovalInstanceService
        from core.services.approval.audit_binding_service import AuditBindingService
        from apps.kuaiplm.services.plm_audit_flow_sync import submit_instance_auto_passed
        from apps.kuaiplm.services.plm_pending_approval_reminder_service import (
            ENTITY_RD_DELIVERABLE as REMINDER_ENTITY,
            PlmPendingApprovalReminderService,
        )

        row = await self._get_scoped_deliverable(
            tenant_id, deliverable_id, scope_project_id
        )
        if row.status != RdDeliverableStatus.PENDING.value:
            raise BusinessLogicError("仅待提交交付物可提交审核")
        if not row.file_uuid and not (row.file_url or "").strip():
            raise ValidationError("提交前须上传文件")

        project_code = await self._resolve_deliverable_project_code(tenant_id, row)
        user_info = await self.get_user_info(user.id)
        now = resolve_business_datetime()
        row.status = RdDeliverableStatus.SUBMITTED.value
        row.submitted_at = now
        row.updated_by = user.id
        row.updated_by_name = user_info["name"]
        await row.save()
        await self._ensure_deliverable_version_row(row, actor_name=user_info["name"])

        from apps.kuaiplm.utils.rd_deliverable_naming import (
            deliverable_approval_business_type,
            is_structure_drawing_type,
            skips_deliverable_signoff,
        )

        if skips_deliverable_signoff(row.deliverable_type):
            approved = await self._apply_deliverable_approved(
                tenant_id,
                row,
                actor_id=user.id,
                actor_name=user_info["name"],
            )
            return RdProjectDeliverableResponse.model_validate(approved)

        audit_node = (
            RD_STRUCTURE_DRAWING_AUDIT_NODE
            if is_structure_drawing_type(row.deliverable_type)
            else RD_DELIVERABLE_AUDIT_NODE
        )
        approval_instance = None
        if await AuditBindingService.is_audit_enabled(tenant_id, audit_node):
            approval_instance = await ApprovalInstanceService.start_approval_for_node(
                tenant_id=tenant_id,
                user_id=user.id,
                node_key=audit_node,
                entity_type=RD_DELIVERABLE_ENTITY_TYPE,
                entity_id=row.id,
                entity_uuid=str(row.uuid),
                title=f"研发交付物审核 {row.name} {row.version}",
                content=row.description or row.name,
                business_type=deliverable_approval_business_type(row.deliverable_type),
                send_notification=True,
            )
            if approval_instance is None:
                raise ValidationError(
                    f"审核已开启但未找到可用审批流程，请检查 {audit_node} 绑定"
                )

        await PlmPendingApprovalReminderService.sync_after_submit(
            tenant_id,
            entity_type=REMINDER_ENTITY,
            entity_id=row.id,
            entity_uuid=str(row.uuid),
            submitted_at=row.submitted_at,
            doc_code=row.name,
            title=row.name,
            project_code=project_code,
            doc_label="研发交付物 ",
            delay_hours=(
                STRUCTURE_DRAWING_REMINDER_HOURS
                if is_structure_drawing_type(row.deliverable_type)
                else None
            ),
        )

        if submit_instance_auto_passed(approval_instance):
            approved = await self.approve_deliverable(
                tenant_id, deliverable_id, user, scope_project_id=scope_project_id
            )
            return approved
        return RdProjectDeliverableResponse.model_validate(row)

    async def approve_deliverable(
        self,
        tenant_id: int,
        deliverable_id: int,
        user: User,
        *,
        scope_project_id: Optional[int] = None,
    ) -> RdProjectDeliverableResponse:
        from apps.kuaiplm.services.plm_audit_flow_sync import assert_plm_manual_approval_action
        from apps.kuaiplm.services.plm_pending_approval_reminder_service import (
            ENTITY_RD_DELIVERABLE as REMINDER_ENTITY,
            PlmPendingApprovalReminderService,
        )

        row = await self._get_scoped_deliverable(
            tenant_id, deliverable_id, scope_project_id
        )
        if row.status != RdDeliverableStatus.SUBMITTED.value:
            raise BusinessLogicError("仅待审交付物可通过")
        from apps.kuaiplm.utils.rd_deliverable_naming import is_structure_drawing_type

        audit_node = (
            RD_STRUCTURE_DRAWING_AUDIT_NODE
            if is_structure_drawing_type(row.deliverable_type)
            else RD_DELIVERABLE_AUDIT_NODE
        )
        await assert_plm_manual_approval_action(
            tenant_id,
            audit_node=audit_node,
            entity_type=RD_DELIVERABLE_ENTITY_TYPE,
            entity_id=deliverable_id,
            doc_label="研发交付物",
            verb="审核",
        )
        user_info = await self.get_user_info(user.id)
        row = await self._apply_deliverable_approved(
            tenant_id,
            row,
            actor_id=user.id,
            actor_name=user_info["name"],
        )
        await PlmPendingApprovalReminderService.sync_after_terminal(
            tenant_id,
            entity_type=REMINDER_ENTITY,
            entity_id=deliverable_id,
            reason="审核通过",
        )
        return RdProjectDeliverableResponse.model_validate(row)

    async def approve_deliverable_by_id(
        self, tenant_id: int, deliverable_id: int, user: User
    ) -> RdProjectDeliverableResponse:
        return await self.approve_deliverable(
            tenant_id, deliverable_id, user, scope_project_id=None
        )

    async def list_deliverable_versions(
        self,
        tenant_id: int,
        deliverable_id: int,
        *,
        scope_project_id: Optional[int] = None,
        current_user_id: Optional[int] = None,
        permission_codes: Optional[List[str]] = None,
    ) -> RdProjectDeliverableVersionListResponse:
        row = await self._get_scoped_deliverable(
            tenant_id, deliverable_id, scope_project_id
        )
        grants = await RdProjectDeliverableIssueGrant.filter(
            tenant_id=tenant_id,
            deliverable_id=deliverable_id,
            deleted_at__isnull=True,
        ).all()
        if not await user_can_view_deliverable_row(
            row,
            user_id=current_user_id,
            permission_codes=permission_codes,
            grants=grants,
        ):
            raise NotFoundError(f"交付物不存在: {deliverable_id}")
        versions = await RdProjectDeliverableVersion.filter(
            tenant_id=tenant_id,
            deliverable_id=deliverable_id,
            deleted_at__isnull=True,
        ).order_by("-id")
        policy_rows = [deliverable_version_policy_row(v) for v in versions]
        is_author = bool(
            current_user_id is not None
            and getattr(row, "created_by", None) is not None
            and int(row.created_by) == int(current_user_id)
        )
        audience = resolve_audience(
            permission_codes=permission_codes,
            is_author=is_author,
        )
        visible_policy = filter_version_rows(
            policy_rows,
            audience=audience,
            current_user_id=current_user_id,
        )
        visible_ids = {r.get("id") for r in visible_policy}
        allow_history_download = can_download_historical_versions(audience)
        items: List[RdProjectDeliverableVersionResponse] = []
        for v in versions:
            if v.id not in visible_ids:
                continue
            item = RdProjectDeliverableVersionResponse.model_validate(v)
            is_current_effective = bool(getattr(v, "is_effective", False))
            if not is_current_effective and not allow_history_download:
                item = item.model_copy(
                    update={"file_uuid": None, "file_url": None}
                )
            items.append(item)
        return RdProjectDeliverableVersionListResponse(
            items=items,
            total=len(items),
            audience=audience.value,
            can_view_history=can_view_historical_versions(audience),
            can_download_history=allow_history_download,
        )

    async def revise_deliverable(
        self,
        tenant_id: int,
        deliverable_id: int,
        payload: RdProjectDeliverableReviseRequest,
        *,
        actor_id: int,
        scope_project_id: Optional[int] = None,
        permission_codes: Optional[List[str]] = None,
    ) -> RdProjectDeliverableResponse:
        row = await self._get_scoped_deliverable(
            tenant_id, deliverable_id, scope_project_id
        )
        if row.status != RdDeliverableStatus.APPROVED.value:
            raise BusinessLogicError("仅已批准交付物可升版")
        naming_code = await self._resolve_deliverable_project_code(tenant_id, row)
        next_file_name = (
            payload.file_name if payload.file_name is not None else row.file_name
        )
        await self._validate_deliverable_write(
            tenant_id,
            project_code=naming_code,
            deliverable_type=row.deliverable_type,
            material_code=getattr(row, "material_code", None),
            legacy_material_code=getattr(row, "legacy_material_code", None),
            file_name=next_file_name,
            permission_codes=permission_codes,
        )
        user_info = await self.get_user_info(actor_id)
        new_version = (payload.version or "").strip() or bump_deliverable_version(row.version)
        clash = await RdProjectDeliverableVersion.filter(
            tenant_id=tenant_id,
            deliverable_id=row.id,
            version=new_version,
            deleted_at__isnull=True,
        ).exists()
        if clash:
            raise BusinessLogicError(f"版本号已存在: {new_version}")

        async with in_transaction():
            await RdProjectDeliverableVersion.create(
                tenant_id=tenant_id,
                deliverable_id=row.id,
                project_id=row.project_id,
                version=new_version,
                status="draft",
                is_effective=False,
                name=row.name,
                description=row.description,
                deliverable_type=row.deliverable_type,
                file_url=payload.file_url if payload.file_url is not None else row.file_url,
                file_name=payload.file_name if payload.file_name is not None else row.file_name,
                file_uuid=payload.file_uuid if payload.file_uuid is not None else getattr(row, "file_uuid", None),
                change_summary=(payload.change_summary or None),
                created_by=actor_id,
                created_by_name=user_info["name"],
                updated_by=actor_id,
                updated_by_name=user_info["name"],
            )
            row.version = new_version
            row.status = RdDeliverableStatus.PENDING.value
            if payload.file_url is not None:
                row.file_url = payload.file_url
            if payload.file_name is not None:
                row.file_name = payload.file_name
            if payload.file_uuid is not None:
                row.file_uuid = payload.file_uuid
            row.submitted_at = None
            row.approved_at = None
            row.updated_by = actor_id
            row.updated_by_name = user_info["name"]
            await row.save()
            await self._clear_deliverable_issue(tenant_id, deliverable_id, now=resolve_business_datetime())
        return RdProjectDeliverableResponse.model_validate(row)

    async def reject_deliverable(
        self,
        tenant_id: int,
        deliverable_id: int,
        payload: Optional[RdProjectDeliverableRejectRequest] = None,
        *,
        actor_id: int,
        scope_project_id: Optional[int] = None,
    ) -> RdProjectDeliverableResponse:
        row = await self._get_scoped_deliverable(
            tenant_id, deliverable_id, scope_project_id
        )
        if row.status not in (
            RdDeliverableStatus.PENDING.value,
            RdDeliverableStatus.SUBMITTED.value,
        ):
            raise BusinessLogicError("仅草稿或已提交交付物可驳回")
        if row.status == RdDeliverableStatus.SUBMITTED.value:
            from apps.kuaiplm.services.plm_audit_flow_sync import assert_plm_manual_approval_action

            from apps.kuaiplm.utils.rd_deliverable_naming import is_structure_drawing_type

            audit_node = (
                RD_STRUCTURE_DRAWING_AUDIT_NODE
                if is_structure_drawing_type(row.deliverable_type)
                else RD_DELIVERABLE_AUDIT_NODE
            )
            await assert_plm_manual_approval_action(
                tenant_id,
                audit_node=audit_node,
                entity_type=RD_DELIVERABLE_ENTITY_TYPE,
                entity_id=deliverable_id,
                doc_label="研发交付物",
                verb="驳回",
            )
        user_info = await self.get_user_info(actor_id)
        reason = (payload.reason if payload else None) or None
        was_pending_approval = row.status == RdDeliverableStatus.SUBMITTED.value

        async with in_transaction():
            draft_ver = await RdProjectDeliverableVersion.filter(
                tenant_id=tenant_id,
                deliverable_id=row.id,
                version=row.version,
                deleted_at__isnull=True,
            ).first()
            if draft_ver:
                draft_ver.status = "rejected"
                draft_ver.is_effective = False
                draft_ver.change_summary = reason or draft_ver.change_summary
                draft_ver.updated_by = actor_id
                draft_ver.updated_by_name = user_info["name"]
                await draft_ver.save()

            prev = (
                await RdProjectDeliverableVersion.filter(
                    tenant_id=tenant_id,
                    deliverable_id=row.id,
                    deleted_at__isnull=True,
                    status="effective",
                )
                .order_by("-id")
                .first()
            )
            if prev and draft_ver and prev.id == draft_ver.id:
                prev = None
            if not prev:
                prev = (
                    await RdProjectDeliverableVersion.filter(
                        tenant_id=tenant_id,
                        deliverable_id=row.id,
                        is_effective=True,
                        deleted_at__isnull=True,
                    )
                    .exclude(id=draft_ver.id if draft_ver else -1)
                    .order_by("-id")
                    .first()
                )
            if prev:
                prev.status = "effective"
                prev.is_effective = True
                prev.obsolete_at = None
                await prev.save()
                row.version = prev.version
                row.status = RdDeliverableStatus.APPROVED.value
                row.file_url = prev.file_url
                row.file_name = prev.file_name
                row.file_uuid = prev.file_uuid
                row.approved_at = prev.effective_at or resolve_business_datetime()
            else:
                row.status = RdDeliverableStatus.REJECTED.value
            row.updated_by = actor_id
            row.updated_by_name = user_info["name"]
            await row.save()
        if was_pending_approval:
            from apps.kuaiplm.services.plm_pending_approval_reminder_service import (
                ENTITY_RD_DELIVERABLE as REMINDER_ENTITY,
                PlmPendingApprovalReminderService,
            )

            await PlmPendingApprovalReminderService.sync_after_terminal(
                tenant_id,
                entity_type=REMINDER_ENTITY,
                entity_id=deliverable_id,
                reason="已驳回",
            )
        return RdProjectDeliverableResponse.model_validate(row)

    async def reject_deliverable_by_id(
        self,
        tenant_id: int,
        deliverable_id: int,
        user: User,
        *,
        reason: Optional[str] = None,
    ) -> RdProjectDeliverableResponse:
        from apps.kuaiplm.schemas.rd_project import RdProjectDeliverableRejectRequest

        row = await RdProjectDeliverable.get_or_none(
            tenant_id=tenant_id, id=deliverable_id, deleted_at__isnull=True
        )
        if not row:
            raise NotFoundError(f"交付物不存在: {deliverable_id}")
        payload = RdProjectDeliverableRejectRequest(reason=reason) if reason else None
        return await self.reject_deliverable(
            tenant_id,
            deliverable_id,
            payload,
            actor_id=user.id,
            scope_project_id=None,
        )

    async def delete_deliverable(
        self,
        tenant_id: int,
        deliverable_id: int,
        deleted_by: int,
        *,
        scope_project_id: Optional[int] = None,
    ) -> None:
        row = await self._get_scoped_deliverable(
            tenant_id, deliverable_id, scope_project_id
        )
        if row.system_archive_type_code:
            raise BusinessLogicError("体系归档预置条目不可删除，请使用归档操作")
        status = (row.status or "").strip().upper()
        # PENDING = 待提交草稿；无 DRAFT 枚举。已提交/生效只能升版。
        if status not in {
            RdDeliverableStatus.PENDING.value,
            RdDeliverableStatus.REJECTED.value,
        }:
            raise BusinessLogicError("仅待提交或已驳回交付物可删除；已进入审核或发布的文件只能升版")
        has_published_history = await RdProjectDeliverableVersion.filter(
            tenant_id=tenant_id,
            deliverable_id=deliverable_id,
            deleted_at__isnull=True,
            status__in=["effective", "obsolete"],
        ).exists()
        if has_published_history:
            raise BusinessLogicError("已有发布履历的交付物不可删除，请升版保留历史")
        user_info = await self.get_user_info(deleted_by)
        now = resolve_business_datetime()
        await row.update_from_dict({
            "deleted_at": now,
            "updated_by": deleted_by,
            "updated_by_name": user_info["name"],
        }).save()
        await RdProjectDeliverableVersion.filter(
            tenant_id=tenant_id,
            deliverable_id=deliverable_id,
            deleted_at__isnull=True,
        ).update(deleted_at=now)

    # ---------- Links ----------

    async def create_link(
        self, tenant_id: int, project_id: int, data: RdProjectLinkCreate, created_by: int
    ) -> RdProjectLinkResponse:
        await self._get_project_or_404(tenant_id, project_id)
        link = await RdProjectLink.create(
            tenant_id=tenant_id,
            project_id=project_id,
            link_type=data.link_type,
            target_type=data.target_type,
            target_id=data.target_id,
            target_uuid=data.target_uuid,
            target_code=data.target_code,
            target_name=data.target_name,
            notes=data.notes,
            created_by=created_by,
        )
        return RdProjectLinkResponse.model_validate(link)

    async def delete_link(self, tenant_id: int, project_id: int, link_id: int) -> None:
        link = await RdProjectLink.get_or_none(tenant_id=tenant_id, id=link_id, project_id=project_id)
        if not link:
            raise NotFoundError(f"关联不存在: {link_id}")
        await link.delete()

    # ---------- Push trial work order ----------

    async def push_trial_work_order(
        self,
        tenant_id: int,
        project_id: int,
        data: PushTrialWorkOrderRequest,
        created_by: int,
    ) -> PushTrialWorkOrderResponse:
        from apps.kuaizhizao.schemas.work_order import WorkOrderCreate
        from apps.kuaizhizao.services.work_order_service import WorkOrderService

        project = await self._get_project_or_404(tenant_id, project_id)
        if not project.material_id and not project.material_code:
            raise BusinessLogicError("项目未关联目标物料，无法下推试制工单")

        product_id = project.material_id
        product_code = project.material_code
        product_name = project.material_name
        if product_id and not product_code:
            mat = await Material.get_or_none(tenant_id=tenant_id, id=product_id, deleted_at__isnull=True)
            if not mat:
                raise NotFoundError(f"物料不存在: {product_id}")
            product_code = mat.main_code
            product_name = mat.name
        elif product_code and not product_id:
            mat = await Material.get_or_none(
                tenant_id=tenant_id, main_code=product_code, deleted_at__isnull=True
            )
            if not mat:
                raise NotFoundError(f"物料不存在: {product_code}")
            product_id = mat.id
            product_name = mat.name

        wo_data = WorkOrderCreate(
            code_rule="WORK_ORDER_CODE",
            name=f"试制-{project.project_code}",
            product_id=product_id,
            product_code=product_code,
            product_name=product_name or product_code,
            quantity=data.quantity,
            production_mode="MTS",
            status="draft",
            planned_start_date=data.planned_start_date,
            planned_end_date=data.planned_end_date,
            remarks=data.remarks or f"由研发项目 {project.project_code} 下推试制",
        )
        wo = await WorkOrderService().create_work_order(
            tenant_id=tenant_id, work_order_data=wo_data, created_by=created_by, allow_draft=True
        )
        link = await RdProjectLink.create(
            tenant_id=tenant_id,
            project_id=project_id,
            link_type=RdProjectLinkType.WORK_ORDER.value,
            target_type="work_order",
            target_id=wo.id,
            target_code=wo.code,
            target_name=wo.name or wo.code,
            notes="试制工单",
            created_by=created_by,
        )
        return PushTrialWorkOrderResponse(
            work_order_id=wo.id,
            work_order_code=wo.code,
            project_link_id=link.id,
        )

    async def spawn_delivery_project(
        self,
        tenant_id: int,
        rd_project_id: int,
        current_user: User,
    ) -> SpawnDeliveryProjectResponse:
        from apps.kuaizhizao.constants.delivery_project import DeliveryProjectStatus
        from apps.kuaizhizao.models.delivery_project import DeliveryProject
        from apps.kuaizhizao.schemas.delivery_project import DeliveryProjectCreate
        from apps.kuaizhizao.services.delivery_project_service import DeliveryProjectService

        project = await self._get_project_or_404(tenant_id, rd_project_id)
        if project.project_type != RdProjectType.RD.value:
            raise BusinessLogicError("仅研发项目可生成交付项目")

        existing = await DeliveryProject.filter(
            tenant_id=tenant_id,
            rd_project_id=rd_project_id,
            deleted_at__isnull=True,
        ).exclude(status=DeliveryProjectStatus.CANCELLED.value).first()
        if existing:
            raise BusinessLogicError(f"已存在关联交付项目: {existing.project_code}")

        delivery_svc = DeliveryProjectService()
        default_template = await delivery_svc._template_service.ensure_default_template(
            tenant_id, current_user
        )
        create_body = DeliveryProjectCreate(
            project_name=f"{project.project_name} 交机项目",
            process_template_id=default_template.id,
            owner_id=project.owner_id,
            material_id=project.material_id,
            material_code=project.material_code,
            material_name=project.material_name,
            planned_start_date=project.planned_start_date,
            planned_end_date=project.planned_end_date,
        )
        created = await delivery_svc.create_project(tenant_id, create_body, current_user)
        row = await DeliveryProject.get(id=created.id)
        row.rd_project_id = rd_project_id
        await row.save(update_fields=["rd_project_id", "updated_at"])
        started = await delivery_svc.start_project(tenant_id, created.id, current_user)
        link = await RdProjectLink.create(
            tenant_id=tenant_id,
            project_id=rd_project_id,
            link_type=RdProjectLinkType.OTHER.value,
            target_type="delivery_project",
            target_id=started.id,
            target_code=started.project_code,
            target_name=started.project_name,
            notes="交付项目",
            created_by=current_user.id,
        )
        return SpawnDeliveryProjectResponse(
            delivery_project_id=started.id,
            delivery_project_code=started.project_code,
            project_link_id=link.id,
        )

/**
 * 研发项目 / NPI 工作台 API
 */

import { apiRequest } from '../../../services/api';
import type { EngineeringLinkType } from './master-data-links';

const BASE = '/apps/kuaiplm/rd-projects';

export type ProjectType = 'RD' | 'DELIVERY';

export interface RdProjectMember {
  user_id: number;
  user_name: string;
}

export interface RdProject {
  id?: number;
  uuid?: string;
  project_code?: string;
  project_name?: string;
  project_type?: ProjectType;
  source_project_id?: number | null;
  source_project_code?: string | null;
  source_proposal_id?: number | null;
  status?: string;
  material_id?: number | null;
  material_code?: string | null;
  material_name?: string | null;
  owner_id?: number | null;
  owner_name?: string | null;
  members?: RdProjectMember[];
  planned_start_date?: string | null;
  planned_end_date?: string | null;
  actual_start_date?: string | null;
  actual_end_date?: string | null;
  current_gate_key?: string | null;
  current_gate_name?: string;
  gate_template_id?: number | null;
  gates?: RdProjectGate[];
  progress?: number;
  not_executed?: boolean;
  system_archive_summary?: RdProjectSystemArchiveSummary | null;
  notes?: string | null;
  created_at?: string;
  updated_at?: string;
  created_by_name?: string | null;
  updated_by_name?: string | null;
}

export interface RdProjectGate {
  id?: number;
  project_id?: number;
  gate_key?: string;
  gate_name?: string;
  sort_order?: number;
  status?: string;
  planned_date?: string | null;
  actual_date?: string | null;
  reviewer_id?: number | null;
  reviewer_name?: string | null;
  review_notes?: string | null;
  criteria?: string | null;
  milestone_role?: 'none' | 'spawn_delivery' | null;
}

export interface RdProjectTask {
  id?: number;
  project_id?: number;
  gate_id?: number | null;
  parent_task_id?: number | null;
  task_name?: string;
  description?: string | null;
  assignee_name?: string | null;
  assignee_id?: number | null;
  members?: RdProjectMember[];
  status?: string;
  due_date?: string | null;
  priority?: string | null;
  template_task_id?: number | null;
}

export interface RdProjectDeliverableCapabilities {
  uploaded: boolean;
  approved: boolean;
  issued: boolean;
  can_download: boolean;
}

export interface RdProjectDeliverableIssueGrant {
  target_type: string;
  target_id: number;
  target_label?: string | null;
}

export interface RdProjectDeliverable {
  id?: number;
  project_id?: number | null;
  project_code?: string | null;
  gate_id?: number | null;
  name?: string;
  description?: string | null;
  deliverable_type?: string | null;
  status?: string;
  version?: string | null;
  file_url?: string | null;
  file_name?: string | null;
  file_uuid?: string | null;
  material_code?: string | null;
  legacy_material_code?: string | null;
  issued_at?: string | null;
  issued_by_name?: string | null;
  // 体系归档合并态字段（system_archive_type_code 非空即体系预置条目）
  system_archive_type_code?: string | null;
  linked_target_type?: string | null;
  linked_target_id?: number | null;
  linked_target_uuid?: string | null;
  linked_target_code?: string | null;
  linked_target_name?: string | null;
  missing_notes?: string | null;
  missing_marked_at?: string | null;
  missing_marked_by_name?: string | null;
  acceptance_notes?: string | null;
  accepted_at?: string | null;
  accepted_by_name?: string | null;
  // 归档计算态（后端富化）
  fill_status?: string;
  acceptance_status?: string;
  modes?: string[];
  link_target_types?: string[];
  system_archive_type_name?: string;
  system_archive_sort_order?: number;
  system_archive_type_description?: string | null;
  upload_template?: RdProjectSystemArchiveUploadTemplate | null;
  capabilities?: RdProjectDeliverableCapabilities | null;
  issue_grants?: RdProjectDeliverableIssueGrant[] | null;
}

export interface RdProjectDeliverableVersion {
  id: number;
  deliverable_id: number;
  project_id?: number | null;
  version: string;
  status: string;
  is_effective: boolean;
  name: string;
  description?: string | null;
  deliverable_type?: string | null;
  file_url?: string | null;
  file_name?: string | null;
  file_uuid?: string | null;
  change_summary?: string | null;
  created_by_name?: string | null;
  created_at?: string;
}

export interface RdProjectDeliverableVersionListResponse {
  items: RdProjectDeliverableVersion[];
  total: number;
  audience: string;
  can_view_history: boolean;
  can_download_history?: boolean;
}

export interface RdProjectLink {
  id?: number;
  project_id?: number;
  link_type?: EngineeringLinkType | string;
  target_type?: string;
  target_name?: string | null;
  target_code?: string | null;
  target_uuid?: string | null;
  target_id?: number | null;
  material_id?: number | null;
  version?: string | null;
  notes?: string | null;
}

export interface RdProjectSystemArchiveUploadTemplate {
  title: string;
  columns: string[];
  hint?: string;
}

export interface RdProjectSystemArchiveCapabilities {
  checklist_ready?: boolean;
  upload_link_started?: boolean;
  checklist_complete?: boolean;
  all_accepted?: boolean;
}

export interface RdProjectSystemArchiveSummary {
  total: number;
  filled: number;
  empty: number;
  missing_marked: number;
  accepted: number;
  pending_acceptance: number;
  complete: boolean;
  all_accepted: boolean;
  capabilities?: RdProjectSystemArchiveCapabilities | null;
}

/** 合并态：归档条目即交付物行（富化后） */
export type RdProjectSystemArchiveItem = RdProjectDeliverable;

export interface RdProjectSystemArchiveList {
  items: RdProjectSystemArchiveItem[];
  summary: RdProjectSystemArchiveSummary;
}

export interface ProjectCollaborationSummary {
  requirement_count?: number;
  design_review_count?: number;
  fmea_count?: number;
  product_firmware_count?: number;
  sample_process_count?: number;
  material_review_count?: number;
  bom_collab_count?: number;
  project_proposal_count?: number;
  mold_sample_count?: number;
  trial_flow_count?: number;
  engineering_change_count?: number;
  lab_request_count?: number;
}

const WORKBENCH_NESTED_KEYS = new Set([
  'gates',
  'tasks',
  'links',
  'deliverables',
  'related_articles',
  'progress',
  'collaboration',
  'system_archive',
]);

function normalizeWorkbench(raw: Record<string, unknown>): RdProjectWorkbench {
  if (raw.project && typeof raw.project === 'object') {
    return raw as unknown as RdProjectWorkbench;
  }
  const project: Record<string, unknown> = {};
  const nested: RdProjectWorkbench = {
    gates: [],
    tasks: [],
    links: [],
    deliverables: [],
    related_articles: [],
    progress: 0,
    collaboration: {},
  };
  for (const [key, value] of Object.entries(raw)) {
    if (WORKBENCH_NESTED_KEYS.has(key)) {
      (nested as Record<string, unknown>)[key] = value;
    } else {
      project[key] = value;
    }
  }
  return { project: project as RdProject, ...nested };
}

function normalizeLinkPayload(data: Partial<RdProjectLink> & { link_label?: string; version?: string }) {
  const linkType = data.link_type === 'route' ? 'process_route' : data.link_type;
  const notes = [data.notes, data.version ? `版本: ${data.version}` : null].filter(Boolean).join('; ');
  return {
    link_type: linkType,
    target_type: linkType ?? data.target_type ?? 'other',
    target_id: data.target_id != null ? Number(data.target_id) : undefined,
    target_uuid: data.target_uuid,
    target_code: data.target_code,
    target_name: data.target_name ?? data.link_label,
    notes: notes || undefined,
  };
}

export interface RdProjectWorkbench {
  project?: RdProject;
  gates?: RdProjectGate[];
  tasks?: RdProjectTask[];
  links?: RdProjectLink[];
  deliverables?: RdProjectDeliverable[];
  related_articles?: Array<{
    id: number;
    title?: string;
    space_name?: string;
    updated_at?: string;
  }>;
  progress?: number;
  collaboration?: ProjectCollaborationSummary;
  system_archive?: RdProjectSystemArchiveList | null;
}

export interface RdProjectListParams {
  skip?: number;
  limit?: number;
  status?: string;
  lifecycle_stage?: string;
  keyword?: string;
  project_type?: ProjectType;
  project_code?: string;
  project_name?: string;
  sort_field?: string;
  sort_order?: string;
  created_start_date?: string;
  created_end_date?: string;
  updated_start_date?: string;
  updated_end_date?: string;
}

function unwrapList<T>(res: unknown): { items: T[]; total: number } {
  if (Array.isArray(res)) return { items: res as T[], total: res.length };
  const r = res as Record<string, unknown>;
  const items = (r.items ?? r.data ?? r.results ?? []) as T[];
  const total = Number(r.total ?? (Array.isArray(items) ? items.length : 0));
  return { items: Array.isArray(items) ? items : [], total };
}

export async function listRdProjects(params?: RdProjectListParams) {
  const res = await apiRequest<unknown>(BASE, { method: 'GET', params });
  return unwrapList<RdProject>(res);
}

export async function getRdProject(id: number | string) {
  return apiRequest<RdProject>(`${BASE}/${id}`);
}

export async function getRdProjectWorkbench(id: number | string) {
  const raw = await apiRequest<Record<string, unknown>>(`${BASE}/${id}/workbench`);
  return normalizeWorkbench(raw);
}

export async function createRdProject(data: Partial<RdProject>) {
  return apiRequest<RdProject>(BASE, { method: 'POST', data });
}

export async function updateRdProject(id: number | string, data: Partial<RdProject>) {
  return apiRequest<RdProject>(`${BASE}/${id}`, { method: 'PUT', data });
}

export async function deleteRdProject(id: number | string) {
  return apiRequest<void>(`${BASE}/${id}`, { method: 'DELETE' });
}

export async function withdrawRdProject(id: number | string) {
  return apiRequest<RdProject>(`${BASE}/${id}/withdraw`, { method: 'POST' });
}

export async function pushTrialWorkOrder(
  projectId: number | string,
  data?: { quantity?: number; remarks?: string; notes?: string },
) {
  const { notes, remarks, ...rest } = data ?? {};
  return apiRequest<{ work_order_id?: number; work_order_code?: string }>(
    `${BASE}/${projectId}/push-trial-work-order`,
    { method: 'POST', data: { ...rest, remarks: remarks ?? notes } },
  );
}

export async function createRdProjectTask(projectId: number | string, data: Partial<RdProjectTask>) {
  return apiRequest<RdProjectTask>(`${BASE}/${projectId}/tasks`, { method: 'POST', data });
}

export async function updateRdProjectTask(
  projectId: number | string,
  taskId: number | string,
  data: Partial<RdProjectTask>,
) {
  return apiRequest<RdProjectTask>(`${BASE}/${projectId}/tasks/${taskId}`, { method: 'PUT', data });
}

export async function deleteRdProjectTask(projectId: number | string, taskId: number | string) {
  return apiRequest<void>(`${BASE}/${projectId}/tasks/${taskId}`, { method: 'DELETE' });
}

export async function createRdProjectDeliverable(
  projectId: number | string,
  data: Partial<RdProjectDeliverable>,
) {
  return apiRequest<RdProjectDeliverable>(`${BASE}/${projectId}/deliverables`, { method: 'POST', data });
}

export async function updateRdProjectDeliverable(
  projectId: number | string,
  deliverableId: number | string,
  data: Partial<RdProjectDeliverable>,
) {
  return apiRequest<RdProjectDeliverable>(`${BASE}/${projectId}/deliverables/${deliverableId}`, {
    method: 'PUT',
    data,
  });
}

export async function deleteRdProjectDeliverable(
  projectId: number | string,
  deliverableId: number | string,
) {
  return apiRequest<void>(`${BASE}/${projectId}/deliverables/${deliverableId}`, { method: 'DELETE' });
}

export async function listRdProjectDeliverableVersions(
  projectId: number | string,
  deliverableId: number | string,
) {
  return apiRequest<RdProjectDeliverableVersionListResponse>(
    `${BASE}/${projectId}/deliverables/${deliverableId}/versions`,
    { method: 'GET' },
  );
}

export async function reviseRdProjectDeliverable(
  projectId: number | string,
  deliverableId: number | string,
  data?: {
    version?: string;
    change_summary?: string;
    file_url?: string;
    file_name?: string;
    file_uuid?: string;
  },
) {
  return apiRequest<RdProjectDeliverable>(
    `${BASE}/${projectId}/deliverables/${deliverableId}/revise`,
    { method: 'POST', data: data ?? {} },
  );
}

export async function submitRdProjectDeliverable(
  projectId: number | string,
  deliverableId: number | string,
) {
  return apiRequest<RdProjectDeliverable>(
    `${BASE}/${projectId}/deliverables/${deliverableId}/submit`,
    { method: 'POST' },
  );
}

export async function approveRdProjectDeliverable(
  projectId: number | string,
  deliverableId: number | string,
) {
  return apiRequest<RdProjectDeliverable>(
    `${BASE}/${projectId}/deliverables/${deliverableId}/approve`,
    { method: 'POST' },
  );
}

export async function rejectRdProjectDeliverable(
  projectId: number | string,
  deliverableId: number | string,
  data?: { reason?: string },
) {
  return apiRequest<RdProjectDeliverable>(
    `${BASE}/${projectId}/deliverables/${deliverableId}/reject`,
    { method: 'POST', data: data ?? {} },
  );
}

export async function uploadSystemArchiveFile(
  projectId: number | string,
  deliverableId: number | string,
  data: { file_uuid: string; file_name?: string; file_url?: string; notes?: string },
) {
  return apiRequest<RdProjectDeliverable>(
    `${BASE}/${projectId}/deliverables/${deliverableId}/system-archive/upload`,
    { method: 'POST', data },
  );
}

export async function linkSystemArchiveTarget(
  projectId: number | string,
  deliverableId: number | string,
  data: {
    linked_target_type?: string;
    linked_target_id?: number;
    linked_target_uuid?: string;
    linked_target_code?: string;
    linked_target_name?: string;
    notes?: string;
  },
) {
  return apiRequest<RdProjectDeliverable>(
    `${BASE}/${projectId}/deliverables/${deliverableId}/system-archive/link`,
    { method: 'POST', data },
  );
}

export async function markSystemArchiveMissing(
  projectId: number | string,
  deliverableId: number | string,
  data: { missing_notes: string },
) {
  return apiRequest<RdProjectDeliverable>(
    `${BASE}/${projectId}/deliverables/${deliverableId}/system-archive/mark-missing`,
    { method: 'POST', data },
  );
}

export async function clearSystemArchiveItem(projectId: number | string, deliverableId: number | string) {
  return apiRequest<RdProjectDeliverable>(
    `${BASE}/${projectId}/deliverables/${deliverableId}/system-archive/clear`,
    { method: 'POST' },
  );
}

export async function acceptSystemArchiveItem(
  projectId: number | string,
  deliverableId: number | string,
  data?: { acceptance_notes?: string },
) {
  return apiRequest<RdProjectDeliverable>(
    `${BASE}/${projectId}/deliverables/${deliverableId}/system-archive/accept`,
    { method: 'POST', data: data ?? {} },
  );
}

export async function rejectSystemArchiveItem(
  projectId: number | string,
  deliverableId: number | string,
  data: { acceptance_notes: string },
) {
  return apiRequest<RdProjectDeliverable>(
    `${BASE}/${projectId}/deliverables/${deliverableId}/system-archive/reject`,
    { method: 'POST', data },
  );
}

export async function withdrawSystemArchiveAcceptance(
  projectId: number | string,
  deliverableId: number | string,
) {
  return apiRequest<RdProjectDeliverable>(
    `${BASE}/${projectId}/deliverables/${deliverableId}/system-archive/withdraw-acceptance`,
    { method: 'POST' },
  );
}

export async function createRdProjectLink(
  projectId: number | string,
  data: Partial<RdProjectLink> & { link_label?: string; version?: string },
) {
  return apiRequest<RdProjectLink>(`${BASE}/${projectId}/links`, {
    method: 'POST',
    data: normalizeLinkPayload(data),
  });
}

export async function deleteRdProjectLink(projectId: number | string, linkId: number | string) {
  return apiRequest<void>(`${BASE}/${projectId}/links/${linkId}`, { method: 'DELETE' });
}

export async function updateRdProjectGate(
  projectId: number | string,
  gateId: number | string,
  data: Partial<RdProjectGate>,
) {
  return apiRequest<RdProjectGate>(`${BASE}/${projectId}/gates/${gateId}`, { method: 'PUT', data });
}

export interface SpawnDeliveryProjectResponse {
  delivery_project_id: number;
  delivery_project_code: string;
  project_link_id: number;
}

export async function spawnDeliveryProject(projectId: number | string) {
  return apiRequest<SpawnDeliveryProjectResponse>(`${BASE}/${projectId}/spawn-delivery-project`, {
    method: 'POST',
  });
}

export const PROJECT_TYPE_LABELS: Record<ProjectType, string> = {
  RD: '研发项目',
  DELIVERY: '交付项目',
};

export const PROJECT_STATUS_LABELS: Record<string, string> = {
  DRAFT: '草稿',
  IN_PROGRESS: '进行中',
  ON_HOLD: '已暂停',
  COMPLETED: '已结案',
  CANCELLED: '已取消',
};

export function buildProjectStatusValueEnum(): Record<string, { text: string; status?: string }> {
  const antStatus: Record<string, string> = {
    DRAFT: 'Default',
    IN_PROGRESS: 'Processing',
    ON_HOLD: 'Warning',
    COMPLETED: 'Success',
    CANCELLED: 'Default',
  };
  return Object.fromEntries(
    Object.entries(PROJECT_STATUS_LABELS).map(([key, text]) => [
      key,
      { text, status: antStatus[key] ?? 'Default' },
    ]),
  );
}

export const TASK_STATUS_LABELS: Record<string, string> = {
  TODO: '待办',
  IN_PROGRESS: '进行中',
  DONE: '已完成',
  CANCELLED: '已取消',
};

export const DELIVERABLE_STATUS_LABELS: Record<string, string> = {
  PENDING: '待提交',
  SUBMITTED: '已提交',
  APPROVED: '已批准',
  REJECTED: '已驳回',
};

export const GATE_STATUS_LABELS: Record<string, string> = {
  PENDING: '待开始',
  IN_PROGRESS: '进行中',
  PASSED: '已通过',
  FAILED: '未通过',
  SKIPPED: '已跳过',
};

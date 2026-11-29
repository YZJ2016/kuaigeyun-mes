/**
 * 体系归档关联弹窗：9 类单据可检索下拉（消灭手填 ID）。
 */

import type { RdProjectDeliverable } from '../services/rd-project';
import { projectProposalApi } from '../services/project-proposal';
import { prototypeBuildSheetApi } from '../services/prototype-build-sheet';
import { labRequestApi } from '../services/lab-request';
import { bomCollabApi } from '../services/bom-collaboration';
import { trialFlowApi } from '../services/trial-flow';
import { moldSampleOrderApi } from '../services/mold-sample-order';
import { listDesignReviews } from '../services/phase2';
import { listFormRequests } from '../../kuaioa/services/forms';

/** 归档类型 → 样机制作书轮次（与后端 ARCHIVE_PROTOTYPE_ROUND_BY_CODE 对齐） */
export const ARCHIVE_PROTOTYPE_ROUND_BY_CODE: Record<string, string> = {
  handboard_prototype_build: 'handboard',
  t1_prototype_build: 't1',
  t2_prototype_build: 't2',
  t3_prototype_build: 't3',
};

export interface LinkTargetOption {
  value: number;
  label: string;
  uuid?: string;
  code?: string;
  name?: string;
}

const trim = (v: unknown) => String(v ?? '').trim();

function opt(row: Record<string, unknown>, code?: unknown, name?: unknown): LinkTargetOption {
  const c = trim(code);
  const n = trim(name);
  return {
    value: Number(row.id),
    uuid: trim(row.uuid) || undefined,
    code: c || undefined,
    name: n || undefined,
    label: c && n && n !== c ? `${c} - ${n}` : c || n || String(row.id),
  };
}

const OA_PROJECT_ID_KEYS = ['project_id', 'projectId', 'rd_project_id', 'rdProjectId'];
const OA_PROJECT_CODE_KEYS = ['project_code', 'projectCode', 'rd_project_code', 'rdProjectCode'];

function oaRequestBelongsToProject(
  formData: Record<string, unknown> | undefined,
  projectId: number,
  projectCode: string,
): boolean {
  const data = formData ?? {};
  for (const key of OA_PROJECT_ID_KEYS) {
    const val = Number(data[key]);
    if (Number.isFinite(val) && val > 0 && val === projectId) return true;
  }
  const code = trim(projectCode);
  if (code) {
    for (const key of OA_PROJECT_CODE_KEYS) {
      if (trim(data[key]) === code) return true;
    }
  }
  return false;
}

export async function loadLinkTargetOptions(
  targetType: string,
  ctx: {
    projectId: number;
    projectCode?: string;
    archiveTypeCode?: string;
    projectDeliverables?: RdProjectDeliverable[];
  },
): Promise<LinkTargetOption[]> {
  const { projectId, projectDeliverables } = ctx;
  const projectCode = trim(ctx.projectCode);
  switch (targetType) {
    case 'project_proposal': {
      const res = await projectProposalApi.list({ project_id: projectId, limit: 100 });
      return ((res.items ?? []) as unknown as Record<string, unknown>[]).map((r) => opt(r, r.proposal_code, r.title));
    }
    case 'design_review': {
      const res = await listDesignReviews({ project_id: projectId, limit: 100 });
      return ((res.items ?? []) as unknown as Record<string, unknown>[]).map((r) => opt(r, r.review_code, r.title));
    }
    case 'kuaioa_form_request': {
      const res = (await listFormRequests({ limit: 200 })) as unknown as { items?: Record<string, unknown>[] };
      return (res.items ?? [])
        .filter((r) =>
          oaRequestBelongsToProject(
            r.form_data as Record<string, unknown> | undefined,
            projectId,
            projectCode,
          ),
        )
        .map((r) => opt(r, r.request_code, r.title));
    }
    case 'prototype_build_sheet': {
      const round = ARCHIVE_PROTOTYPE_ROUND_BY_CODE[trim(ctx.archiveTypeCode)];
      const res = await prototypeBuildSheetApi.list({
        project_id: projectId,
        ...(round ? { round_key: round } : {}),
        limit: 100,
      } as Record<string, unknown>);
      return ((res.items ?? []) as unknown as Record<string, unknown>[]).map((r) => opt(r, r.sheet_code, r.title));
    }
    case 'lab_request': {
      const res = await labRequestApi.list({ project_id: projectId, limit: 100 });
      return ((res.items ?? []) as unknown as Record<string, unknown>[]).map((r) => opt(r, r.code, r.title));
    }
    case 'rd_deliverable': {
      return (projectDeliverables ?? [])
        .filter((d) => d.id && !d.system_archive_type_code)
        .map((d) => opt(d as Record<string, unknown>, d.version, d.name));
    }
    case 'bom_collaboration': {
      const res = await bomCollabApi.list({ project_id: projectId, limit: 100 } as never);
      return ((res.items ?? []) as unknown as Record<string, unknown>[]).map((r) => opt(r, r.collab_code, r.title));
    }
    case 'trial_flow': {
      const res = await trialFlowApi.list({ project_id: projectId, limit: 100 } as never);
      return ((res.items ?? []) as unknown as Record<string, unknown>[]).map((r) => opt(r, r.trial_code, r.title));
    }
    case 'mold_sample_order': {
      const res = await moldSampleOrderApi.list({ project_id: projectId, limit: 100 } as never);
      return ((res.items ?? []) as unknown as Record<string, unknown>[]).map((r) => opt(r, r.order_code, r.title));
    }
    default:
      return [];
  }
}

/** 表单值 → 后端 link payload（_linked_target_pick 驱动 id/uuid/code/name） */
export function buildSystemArchiveLinkPayload(values: Record<string, unknown>): {
  linked_target_type?: string;
  linked_target_id?: number;
  linked_target_uuid?: string;
  linked_target_code?: string;
  linked_target_name?: string;
} {
  const payload: Record<string, unknown> = {};
  const type = trim(values.linked_target_type);
  if (type) payload.linked_target_type = type;
  const pick = values._linked_target_pick;
  if (pick && typeof pick === 'object') {
    const row = pick as { value?: number; uuid?: string; code?: string; name?: string };
    if (row.value != null) payload.linked_target_id = Number(row.value);
    if (row.uuid) payload.linked_target_uuid = row.uuid;
    if (row.code) payload.linked_target_code = row.code;
    if (row.name) payload.linked_target_name = row.name;
  } else if (pick != null && pick !== '') {
    payload.linked_target_id = Number(pick);
    if (trim(values.linked_target_code)) payload.linked_target_code = trim(values.linked_target_code);
    if (trim(values.linked_target_name)) payload.linked_target_name = trim(values.linked_target_name);
  }
  if (payload.linked_target_id == null) {
    if (trim(values.linked_target_uuid)) payload.linked_target_uuid = trim(values.linked_target_uuid);
    if (trim(values.linked_target_code)) payload.linked_target_code = trim(values.linked_target_code);
    if (trim(values.linked_target_name)) payload.linked_target_name = trim(values.linked_target_name);
  }
  return payload as ReturnType<typeof buildSystemArchiveLinkPayload>;
}

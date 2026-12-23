/**
 * 集团分配统一前端服务（spec 527/528/529/530 共享层）。
 *
 * 三组后端契约异构：
 * - 主数据（material/customer/supplier）：/apps/master-data/group-data-distribution，
 *   请求体 camelCase，distribute/sync/release/cancel 均按 sourceRecordUuids；响应为结果数组。
 * - 系统账户：/core/users/group-assignments，请求体 snake_case（source_record_uuids），
 *   响应为批量对象。
 * - OA 员工：/apps/kuaioa/employees/group-assignments，请求体 snake_case
 *   （source_record_ids，员工档案数值 id），响应包一层 data/success（apiRequest 解包）。
 *
 * 响应键在序列化层可能是 camelCase 或 snake_case，统一在此归一化为 camelCase。
 */

import { apiRequest } from './api';

export type GroupAssignmentObjectType =
  | 'material'
  | 'customer'
  | 'supplier'
  | 'system_account'
  | 'employee';

export type GroupSameCodeStrategy = 'claim' | 'skip';

export interface GroupAssignmentRecordLite {
  id?: number;
  uuid?: string;
  code?: string;
  name?: string;
}

export interface GroupAssignmentTargetOption {
  id: number;
  uuid?: string;
  name: string;
  organizationType?: string;
}

export interface GroupAssignmentResultItem {
  objectType?: string;
  sourceRecordId?: number;
  sourceRecordUuid?: string;
  sourceRecordCode?: string;
  targetTenantId?: number;
  targetTenantName?: string;
  targetRecordId?: number;
  targetRecordUuid?: string;
  assignmentId?: number;
  assignmentStatus?: string;
  status: string;
  message?: string;
}

export interface GroupAssignmentBatchResult {
  totalCount: number;
  successCount: number;
  failureCount: number;
  skippedCount: number;
  results: GroupAssignmentResultItem[];
}

export interface GroupAssignmentRelationItem {
  assignmentId?: number;
  objectType?: string;
  sourceTenantId?: number;
  sourceTenantName?: string;
  targetTenantId?: number;
  targetTenantName?: string;
  sourceRecordId?: number;
  sourceRecordUuid?: string;
  sourceRecordCode?: string;
  targetRecordId?: number;
  targetRecordUuid?: string;
  status?: string;
  lockedFields?: string[];
  createdAt?: string;
  updatedAt?: string;
}

export interface GroupAssignmentActionInput {
  sourceUuids?: string[];
  sourceIds?: number[];
  targetTenantIds?: number[];
  sameCodeStrategy?: GroupSameCodeStrategy;
}

const MASTER_DATA_BASE = '/apps/master-data/group-data-distribution';
const SYSTEM_ACCOUNT_BASE = '/core/users/group-assignments';
const EMPLOYEE_BASE = '/apps/kuaioa/employees/group-assignments';

function isMasterDataObject(objectType: GroupAssignmentObjectType): boolean {
  return objectType === 'material' || objectType === 'customer' || objectType === 'supplier';
}

function toSnakeKey(camel: string): string {
  return camel.replace(/[A-Z]/g, (c) => `_${c.toLowerCase()}`);
}

/** 同时兼容 camelCase / snake_case 响应键。 */
function pick<T = unknown>(raw: Record<string, unknown> | null | undefined, camel: string): T | undefined {
  if (!raw || typeof raw !== 'object') return undefined;
  if (raw[camel] !== undefined && raw[camel] !== null) return raw[camel] as T;
  const snake = toSnakeKey(camel);
  if (raw[snake] !== undefined && raw[snake] !== null) return raw[snake] as T;
  return undefined;
}

function asArray<T = Record<string, unknown>>(value: unknown): T[] {
  return Array.isArray(value) ? (value as T[]) : [];
}

const SKIPPED_STATUSES = new Set(['skipped', 'already_assigned']);

function isFailureStatus(status: string): boolean {
  return status.startsWith('fail') || status === 'error';
}

function isSkippedStatus(status: string): boolean {
  return SKIPPED_STATUSES.has(status);
}

export function normalizeGroupAssignmentResultItem(
  raw: Record<string, unknown>,
): GroupAssignmentResultItem {
  const status =
    pick<string>(raw, 'status') ?? pick<string>(raw, 'actionStatus') ?? '';
  return {
    objectType: pick<string>(raw, 'objectType'),
    sourceRecordId: pick<number>(raw, 'sourceRecordId'),
    sourceRecordUuid: pick<string>(raw, 'sourceRecordUuid'),
    sourceRecordCode: pick<string>(raw, 'sourceRecordCode'),
    targetTenantId: pick<number>(raw, 'targetTenantId'),
    targetTenantName: pick<string>(raw, 'targetTenantName'),
    targetRecordId: pick<number>(raw, 'targetRecordId'),
    targetRecordUuid: pick<string>(raw, 'targetRecordUuid'),
    assignmentId: pick<number>(raw, 'assignmentId'),
    assignmentStatus: pick<string>(raw, 'assignmentStatus'),
    status,
    message: pick<string>(raw, 'message'),
  };
}

function countBatch(results: GroupAssignmentResultItem[]): Omit<GroupAssignmentBatchResult, 'results'> {
  let successCount = 0;
  let failureCount = 0;
  let skippedCount = 0;
  for (const item of results) {
    const status = String(item.status || '').toLowerCase();
    if (isFailureStatus(status)) failureCount += 1;
    else if (isSkippedStatus(status)) skippedCount += 1;
    else successCount += 1;
  }
  return {
    totalCount: results.length,
    successCount,
    failureCount,
    skippedCount,
  };
}

/**
 * 归一化批量响应：
 * - 数组（主数据 distribute/sync/release/cancel）→ 逐项归一化并自行计数
 * - 批量对象（系统账户 / 员工）→ 读取 results 与计数，缺失时按 results 重新计数
 */
export function normalizeGroupAssignmentBatch(payload: unknown): GroupAssignmentBatchResult {
  if (Array.isArray(payload)) {
    const results = payload.map((item) =>
      normalizeGroupAssignmentResultItem(item as Record<string, unknown>),
    );
    return { ...countBatch(results), results };
  }
  const raw = (payload ?? {}) as Record<string, unknown>;
  const results = asArray<Record<string, unknown>>(pick(raw, 'results')).map((item) =>
    normalizeGroupAssignmentResultItem(item),
  );
  const counted = countBatch(results);
  const totalCount = pick<number>(raw, 'totalCount') ?? counted.totalCount;
  return {
    totalCount,
    successCount: pick<number>(raw, 'successCount') ?? counted.successCount,
    failureCount: pick<number>(raw, 'failureCount') ?? counted.failureCount,
    skippedCount: pick<number>(raw, 'skippedCount') ?? counted.skippedCount,
    results,
  };
}

function normalizeRelationItem(raw: Record<string, unknown>): GroupAssignmentRelationItem {
  return {
    assignmentId: pick<number>(raw, 'assignmentId') ?? pick<number>(raw, 'id'),
    objectType: pick<string>(raw, 'objectType'),
    sourceTenantId: pick<number>(raw, 'sourceTenantId'),
    sourceTenantName: pick<string>(raw, 'sourceTenantName'),
    targetTenantId: pick<number>(raw, 'targetTenantId'),
    targetTenantName: pick<string>(raw, 'targetTenantName'),
    sourceRecordId: pick<number>(raw, 'sourceRecordId'),
    sourceRecordUuid: pick<string>(raw, 'sourceRecordUuid'),
    sourceRecordCode: pick<string>(raw, 'sourceRecordCode'),
    targetRecordId: pick<number>(raw, 'targetRecordId'),
    targetRecordUuid: pick<string>(raw, 'targetRecordUuid'),
    status: pick<string>(raw, 'status'),
    lockedFields: asArray<string>(pick(raw, 'lockedFields')),
    createdAt: pick<string>(raw, 'createdAt'),
    updatedAt: pick<string>(raw, 'updatedAt'),
  };
}

function normalizeTarget(raw: Record<string, unknown>): GroupAssignmentTargetOption | null {
  const id = pick<number>(raw, 'id') ?? pick<number>(raw, 'tenantId');
  const name = pick<string>(raw, 'name') ?? pick<string>(raw, 'tenantName');
  if (id == null || !name) return null;
  return {
    id,
    uuid: pick<string>(raw, 'uuid') ?? pick<string>(raw, 'tenantUuid'),
    name,
    organizationType: pick<string>(raw, 'organizationType'),
  };
}

/** 解出 {items: [...]} / 数组 / 包一层 data 的目标列表载荷。 */
function unwrapItemsPayload(payload: unknown): Record<string, unknown>[] {
  if (Array.isArray(payload)) return payload as Record<string, unknown>[];
  const raw = (payload ?? {}) as Record<string, unknown>;
  const items = pick<unknown>(raw, 'items');
  if (Array.isArray(items)) return items as Record<string, unknown>[];
  const data = raw.data;
  if (data && typeof data === 'object' && Array.isArray((data as Record<string, unknown>).items)) {
    return (data as Record<string, unknown>).items as Record<string, unknown>[];
  }
  return [];
}

/**
 * 查询当前管控集团可分配的直属子公司。
 * 三类后端字段形状不同（主数据 id/name、账户与员工 tenantId/tenantName），统一映射。
 */
export async function listGroupAssignmentTargets(
  objectType: GroupAssignmentObjectType,
): Promise<GroupAssignmentTargetOption[]> {
  let payload: unknown;
  if (isMasterDataObject(objectType)) {
    payload = await apiRequest(`${MASTER_DATA_BASE}/targets`, { params: { objectType } });
  } else if (objectType === 'system_account') {
    payload = await apiRequest(`${SYSTEM_ACCOUNT_BASE}/targets`);
  } else {
    payload = await apiRequest(`${EMPLOYEE_BASE}/targets`);
  }
  return unwrapItemsPayload(payload)
    .map((item) => normalizeTarget(item))
    .filter((item): item is GroupAssignmentTargetOption => item != null);
}

function resolveSourceUuids(input: GroupAssignmentActionInput): string[] {
  return Array.from(new Set((input.sourceUuids ?? []).map((v) => String(v).trim()).filter(Boolean)));
}

function resolveSourceIds(input: GroupAssignmentActionInput): number[] {
  return Array.from(new Set((input.sourceIds ?? []).filter((v) => Number.isFinite(v))));
}

async function postBatch(url: string, body: Record<string, unknown>): Promise<GroupAssignmentBatchResult> {
  const payload = await apiRequest(url, { method: 'POST', data: body });
  return normalizeGroupAssignmentBatch(payload);
}

/** 分配到子公司（主数据 distribute / 账户 assign / 员工 assign）。 */
export async function distributeGroupRecords(
  objectType: GroupAssignmentObjectType,
  input: GroupAssignmentActionInput,
): Promise<GroupAssignmentBatchResult> {
  const targetTenantIds = input.targetTenantIds ?? [];
  if (isMasterDataObject(objectType)) {
    return postBatch(`${MASTER_DATA_BASE}/${objectType}/distribute`, {
      sourceRecordUuids: resolveSourceUuids(input),
      targetTenantIds,
      sameCodeStrategy: input.sameCodeStrategy ?? 'skip',
    });
  }
  if (objectType === 'system_account') {
    return postBatch(`${SYSTEM_ACCOUNT_BASE}/assign`, {
      source_record_uuids: resolveSourceUuids(input),
      target_tenant_ids: targetTenantIds,
      same_code_strategy: input.sameCodeStrategy ?? 'skip',
    });
  }
  return postBatch(`${EMPLOYEE_BASE}/assign`, {
    source_record_ids: resolveSourceIds(input),
    target_tenant_ids: targetTenantIds,
    same_code_strategy: input.sameCodeStrategy ?? 'skip',
  });
}

/** 同步变更（锁定字段同步到已分配子公司）。 */
export async function syncGroupRecords(
  objectType: GroupAssignmentObjectType,
  input: GroupAssignmentActionInput,
): Promise<GroupAssignmentBatchResult> {
  const targetTenantIds = input.targetTenantIds;
  if (isMasterDataObject(objectType)) {
    return postBatch(`${MASTER_DATA_BASE}/${objectType}/sync`, {
      sourceRecordUuids: resolveSourceUuids(input),
      ...(targetTenantIds?.length ? { targetTenantIds } : {}),
    });
  }
  if (objectType === 'system_account') {
    return postBatch(`${SYSTEM_ACCOUNT_BASE}/sync`, {
      source_record_uuids: resolveSourceUuids(input),
      ...(targetTenantIds?.length ? { target_tenant_ids: targetTenantIds } : {}),
    });
  }
  return postBatch(`${EMPLOYEE_BASE}/sync`, {
    source_record_ids: resolveSourceIds(input),
    ...(targetTenantIds?.length ? { target_tenant_ids: targetTenantIds } : {}),
  });
}

/** 脱离集团管控（保留子公司本地记录）。 */
export async function releaseGroupRecords(
  objectType: GroupAssignmentObjectType,
  input: GroupAssignmentActionInput,
): Promise<GroupAssignmentBatchResult> {
  const targetTenantIds = input.targetTenantIds;
  if (isMasterDataObject(objectType)) {
    return postBatch(`${MASTER_DATA_BASE}/${objectType}/release`, {
      sourceRecordUuids: resolveSourceUuids(input),
      ...(targetTenantIds?.length ? { targetTenantIds } : {}),
    });
  }
  if (objectType === 'system_account') {
    return postBatch(`${SYSTEM_ACCOUNT_BASE}/release`, {
      source_record_uuids: resolveSourceUuids(input),
      ...(targetTenantIds?.length ? { target_tenant_ids: targetTenantIds } : {}),
    });
  }
  return postBatch(`${EMPLOYEE_BASE}/release`, {
    source_record_ids: resolveSourceIds(input),
    ...(targetTenantIds?.length ? { target_tenant_ids: targetTenantIds } : {}),
  });
}

/** 取消分配关系。 */
export async function cancelGroupRecords(
  objectType: GroupAssignmentObjectType,
  input: GroupAssignmentActionInput,
): Promise<GroupAssignmentBatchResult> {
  const targetTenantIds = input.targetTenantIds;
  if (isMasterDataObject(objectType)) {
    return postBatch(`${MASTER_DATA_BASE}/${objectType}/cancel`, {
      sourceRecordUuids: resolveSourceUuids(input),
      ...(targetTenantIds?.length ? { targetTenantIds } : {}),
    });
  }
  if (objectType === 'system_account') {
    return postBatch(`${SYSTEM_ACCOUNT_BASE}/cancel`, {
      source_record_uuids: resolveSourceUuids(input),
      ...(targetTenantIds?.length ? { target_tenant_ids: targetTenantIds } : {}),
    });
  }
  return postBatch(`${EMPLOYEE_BASE}/cancel`, {
    source_record_ids: resolveSourceIds(input),
    ...(targetTenantIds?.length ? { target_tenant_ids: targetTenantIds } : {}),
  });
}

/** 查询单个来源记录的集团分配关系。系统账户传 uuid，员工传档案数值 id。 */
export async function listGroupRecordAssignments(
  objectType: GroupAssignmentObjectType,
  sourceKey: string | number,
): Promise<GroupAssignmentRelationItem[]> {
  let payload: unknown;
  if (isMasterDataObject(objectType)) {
    payload = await apiRequest(`${MASTER_DATA_BASE}/${objectType}/assignments`, {
      params: { sourceRecordUuids: String(sourceKey) },
    });
    return asArray<Record<string, unknown>>(payload).map(normalizeRelationItem);
  }
  if (objectType === 'system_account') {
    payload = await apiRequest(
      `${SYSTEM_ACCOUNT_BASE}/by-source/${encodeURIComponent(String(sourceKey))}`,
    );
  } else {
    payload = await apiRequest(
      `${EMPLOYEE_BASE}/by-source/${encodeURIComponent(String(sourceKey))}`,
    );
  }
  return unwrapItemsPayload(payload).map(normalizeRelationItem);
}

/**
 * UniTable 列表返回状态 sessionStorage 唯一真源。
 *
 * 边界：
 * - querySnapshot：页码 + 已提交搜索条件；重置只清这一通道。
 * - groupPreference：页面自己的分组偏好（如物料左树）；重置查询时不得触碰。
 * - 视图类型、列显隐、列宽仍归既有账号偏好（ui.tables.*），本模块不读不写。
 */

import {
  getTenantId,
  getTokenSubjectUserId,
  getTokenTenantId,
  getUserInfo,
  isInfraSuperAdminFromToken,
} from '../../utils/auth'

export type UniTableListReturnChannel = 'querySnapshot' | 'groupPreference'

export const UNI_TABLE_LIST_RETURN_PREFERENCE_OWNERSHIP = {
  querySnapshot: 'sessionStorage:uniTable.listReturn.querySnapshot',
  groupPreference: 'sessionStorage:uniTable.listReturn.groupPreference',
  viewPreference: 'accountPreference:ui.tables.{columnPersistenceId}.viewType',
  columnPreference: 'accountPreference:ui.tables.{columnPersistenceId}.columns/columnsWidth',
} as const

export type UniTableListReturnQuerySnapshot = {
  page: number
  query?: Record<string, unknown>
}

export type UniTableListReturnIdentity = {
  tenantScope: string
  organizationScope: string
  userScope: string
  pageKey: string
}

export type UniTableListReturnStorageOperation = 'read' | 'write' | 'clear'

export class UniTableListReturnStateStorageError extends Error {
  readonly operation: UniTableListReturnStorageOperation
  readonly channel: UniTableListReturnChannel
  readonly pageKey: string
  readonly reason: unknown

  constructor(
    operation: UniTableListReturnStorageOperation,
    channel: UniTableListReturnChannel,
    pageKey: string,
    reason: unknown,
  ) {
    super(`uni-table-list-return-${operation}-failed`)
    this.name = 'UniTableListReturnStateStorageError'
    this.operation = operation
    this.channel = channel
    this.pageKey = pageKey
    this.reason = reason
  }
}

export function normalizeUniTableListPage(value: unknown): number | undefined {
  const n =
    typeof value === 'number'
      ? value
      : typeof value === 'string' && value.trim() !== ''
        ? Number(value)
        : NaN
  if (!Number.isInteger(n) || n < 1) return undefined
  return n
}

function sanitizeQueryValue(value: unknown): unknown {
  if (value == null || value === '') return undefined
  if (typeof value === 'string' || typeof value === 'boolean') return value
  if (typeof value === 'number') return Number.isFinite(value) ? value : undefined
  if (Array.isArray(value)) {
    const items = value
      .map((item) => sanitizeQueryValue(item))
      .filter((item) => item !== undefined)
    return items.length > 0 ? items : undefined
  }
  if (typeof value === 'object') {
    const record = value as { format?: (pattern: string) => string }
    if (typeof record.format === 'function') {
      const text = record.format('YYYY-MM-DD')
      return text || undefined
    }
  }
  return undefined
}

/** 查询条件只保留可再次交给列表请求的纯值。 */
export function sanitizeUniTableListQuery(value: unknown): Record<string, unknown> | undefined {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return undefined
  const out: Record<string, unknown> = {}
  for (const [key, raw] of Object.entries(value as Record<string, unknown>)) {
    const next = sanitizeQueryValue(raw)
    if (next !== undefined) out[key] = next
  }
  return Object.keys(out).length > 0 ? out : undefined
}

export function uniTableListReturnKeyword(query: Record<string, unknown> | undefined): string {
  const raw = query?.keyword
  return typeof raw === 'string' ? raw.trim() : ''
}

function positiveIdText(value: unknown): string | null {
  const n = Number(value)
  if (!Number.isFinite(n) || n <= 0) return null
  return String(n)
}

/**
 * 会话身份三元组：
 * - tenantScope：JWT 里的租户主体；平台超管票无租户时记为 infra。
 * - organizationScope：当前选中的组织（localStorage tenant_id）。
 * - userScope：JWT sub；仅票据异常缺 sub 时才用已存用户 id/uuid。
 */
export function resolveUniTableListReturnIdentity(pageKey: string): UniTableListReturnIdentity {
  const trimmedPageKey = pageKey.trim()
  if (!trimmedPageKey) {
    throw new Error('UniTable 列表返回状态缺少页面身份 pageKey')
  }

  const userInfo = getUserInfo()
  const tokenUserId = getTokenSubjectUserId()
  const fallbackUserId = userInfo?.id ?? userInfo?.user_id ?? userInfo?.uuid
  const userId = tokenUserId ?? fallbackUserId
  if (userId == null || String(userId).trim() === '') {
    throw new Error('UniTable 列表返回状态无法解析用户身份')
  }

  const tokenTenantId = getTokenTenantId()
  const userTenantId = positiveIdText(userInfo?.tenant_id)
  let tenantIdText: string
  if (tokenTenantId != null) {
    tenantIdText = String(tokenTenantId)
  } else if (isInfraSuperAdminFromToken()) {
    tenantIdText = 'infra'
  } else if (userTenantId) {
    tenantIdText = userTenantId
  } else {
    throw new Error('UniTable 列表返回状态无法解析租户身份')
  }

  const storedOrganizationId = positiveIdText(getTenantId())
  const organizationIdText = storedOrganizationId ?? userTenantId ?? (tokenTenantId != null ? String(tokenTenantId) : 'none')

  return {
    tenantScope: `tenant:${tenantIdText}`,
    organizationScope: `org:${organizationIdText}`,
    userScope: `user:${String(userId)}`,
    pageKey: trimmedPageKey,
  }
}

function encodeKeyPart(value: string): string {
  return encodeURIComponent(value)
}

export function buildUniTableListReturnStorageKey(
  identity: UniTableListReturnIdentity,
  channel: UniTableListReturnChannel,
): string {
  return [
    'uniTable.listReturn.v1',
    channel,
    encodeKeyPart(identity.tenantScope),
    encodeKeyPart(identity.organizationScope),
    encodeKeyPart(identity.userScope),
    encodeKeyPart(identity.pageKey),
  ].join('.')
}

function resolveIdentityForOperation(
  pageKey: string,
  channel: UniTableListReturnChannel,
  operation: UniTableListReturnStorageOperation,
): UniTableListReturnIdentity {
  try {
    return resolveUniTableListReturnIdentity(pageKey)
  } catch (reason) {
    throw new UniTableListReturnStateStorageError(operation, channel, pageKey, reason)
  }
}

function storageKeyForOperation(
  pageKey: string,
  channel: UniTableListReturnChannel,
  operation: UniTableListReturnStorageOperation,
): string {
  return buildUniTableListReturnStorageKey(
    resolveIdentityForOperation(pageKey, channel, operation),
    channel,
  )
}

export type UniTableListPageSessionRead<T> =
  | { found: false }
  | { found: true; value: T }

export function readUniTableListPageSessionValue<T = unknown>(
  pageKey: string,
  channel: UniTableListReturnChannel,
): UniTableListPageSessionRead<T> {
  const key = storageKeyForOperation(pageKey, channel, 'read')
  let raw: string | null
  try {
    raw = sessionStorage.getItem(key)
  } catch (reason) {
    throw new UniTableListReturnStateStorageError('read', channel, pageKey, reason)
  }
  if (raw == null || raw === '') return { found: false }
  try {
    return { found: true, value: JSON.parse(raw) as T }
  } catch (reason) {
    throw new UniTableListReturnStateStorageError('read', channel, pageKey, reason)
  }
}

export function writeUniTableListPageSessionValue(
  pageKey: string,
  channel: UniTableListReturnChannel,
  value: unknown,
): void {
  const key = storageKeyForOperation(pageKey, channel, 'write')
  let text: string | undefined
  try {
    text = JSON.stringify(value)
  } catch (reason) {
    throw new UniTableListReturnStateStorageError('write', channel, pageKey, reason)
  }
  if (text === undefined) {
    throw new UniTableListReturnStateStorageError(
      'write',
      channel,
      pageKey,
      new Error('UniTable 列表返回状态不能序列化 undefined'),
    )
  }
  try {
    sessionStorage.setItem(key, text)
  } catch (reason) {
    throw new UniTableListReturnStateStorageError('write', channel, pageKey, reason)
  }
}

export function clearUniTableListPageSessionValue(
  pageKey: string,
  channel: UniTableListReturnChannel,
): void {
  const key = storageKeyForOperation(pageKey, channel, 'clear')
  try {
    sessionStorage.removeItem(key)
  } catch (reason) {
    throw new UniTableListReturnStateStorageError('clear', channel, pageKey, reason)
  }
}

export function readUniTableListQuerySnapshot(
  pageKey: string,
): UniTableListReturnQuerySnapshot | undefined {
  const stored = readUniTableListPageSessionValue<unknown>(pageKey, 'querySnapshot')
  if (!stored.found) return undefined
  const value = stored.value
  const invalid = (detail: string) => new UniTableListReturnStateStorageError(
    'read',
    'querySnapshot',
    pageKey,
    new Error(`UniTable 列表返回查询快照无效: ${detail}`),
  )
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw invalid('root')
  const record = value as Record<string, unknown>
  if (record.version !== 1) throw invalid(`version=${String(record.version)}`)
  const page = normalizeUniTableListPage(record.page)
  if (page == null) throw invalid(`page=${String(record.page)}`)
  return {
    page,
    query: sanitizeUniTableListQuery(record.query),
  }
}

export function writeUniTableListQuerySnapshot(
  pageKey: string,
  page: unknown,
  query: unknown,
): void {
  const payload: Record<string, unknown> = {
    version: 1,
    page: normalizeUniTableListPage(page) ?? 1,
  }
  const sanitizedQuery = sanitizeUniTableListQuery(query)
  if (sanitizedQuery) payload.query = sanitizedQuery
  writeUniTableListPageSessionValue(pageKey, 'querySnapshot', payload)
}

export function clearUniTableListQuerySnapshot(pageKey: string): void {
  clearUniTableListPageSessionValue(pageKey, 'querySnapshot')
}

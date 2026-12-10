/**
 * 物料管理列表返回状态：左侧分组、页码、查询条件写在同一条 session 记录。
 * 进入新建/编辑后列表会卸载；location.state 可能被页签剥离，返回时与 session 合成一份再读。
 */

export type MaterialListGroupFilterId = number | null

export const MATERIAL_LIST_GROUP_FILTER_STORAGE_KEY =
  'apps.master-data.materials.listGroupFilter'

export function normalizeMaterialListGroupFilterId(
  value: unknown,
): MaterialListGroupFilterId | undefined {
  if (value === undefined) return undefined
  if (value === null || value === 'all') return null
  if (value === 'no-group') return -1
  const n = Number(value)
  if (!Number.isFinite(n)) return undefined
  if (n === -1) return -1
  if (n > 0) return n
  return undefined
}

/** 与分组写在同一条 session 记录里的列表页码和查询，返回时一起读回。 */
export type MaterialListBrowseSnapshot = {
  groupId: MaterialListGroupFilterId
  page: number
  query?: Record<string, unknown>
}

export function normalizeListPage(value: unknown): number | undefined {
  const n = typeof value === 'number' ? value : typeof value === 'string' && value.trim() !== '' ? Number(value) : NaN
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
export function sanitizeListQuery(value: unknown): Record<string, unknown> | undefined {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return undefined
  const out: Record<string, unknown> = {}
  for (const [key, raw] of Object.entries(value as Record<string, unknown>)) {
    const next = sanitizeQueryValue(raw)
    if (next !== undefined) out[key] = next
  }
  return Object.keys(out).length > 0 ? out : undefined
}

export function listReturnKeyword(query: Record<string, unknown> | undefined): string {
  const raw = query?.keyword
  return typeof raw === 'string' ? raw.trim() : ''
}

/**
 * 模糊搜索框只从地址栏 keyword 初始化。
 * 已对齐时返回 null；否则返回应 replace 的列表地址（保留其它 query）。
 */
export function nextListKeywordLocation(pathname: string, search: string, keyword: string): string | null {
  const params = new URLSearchParams(search.startsWith('?') ? search.slice(1) : search)
  const current = (params.get('keyword') || '').trim()
  if (current === keyword) return null
  if (keyword) params.set('keyword', keyword)
  else params.delete('keyword')
  const next = params.toString()
  return next ? `${pathname}?${next}` : pathname
}

function snapshotFromStoredRecord(record: Record<string, unknown>): MaterialListBrowseSnapshot | undefined {
  const groupSource = record.groupId === 'all' ? null : record.groupId
  const groupId = normalizeMaterialListGroupFilterId(groupSource)
  if (groupId === undefined) return undefined
  return {
    groupId,
    page: normalizeListPage(record.page) ?? 1,
    query: sanitizeListQuery(record.query),
  }
}

export class MaterialListBrowseStorageError extends Error {
  readonly operation: 'read' | 'write'
  readonly reason: unknown

  constructor(operation: 'read' | 'write', reason: unknown) {
    super(
      operation === 'write'
        ? 'material-list-browse-storage-write-failed'
        : 'material-list-browse-storage-read-failed',
    )
    this.name = 'MaterialListBrowseStorageError'
    this.operation = operation
    this.reason = reason
  }
}

/** 同一 key：历史纯分组记号，或带页码和查询的记录。 */
export function parseMaterialListBrowseRaw(raw: string): MaterialListBrowseSnapshot | undefined {
  const text = raw.trim()
  if (!text) return undefined
  if (text.startsWith('{')) {
    let parsed: unknown
    try {
      parsed = JSON.parse(text) as unknown
    } catch (error) {
      throw new MaterialListBrowseStorageError('read', error)
    }
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return undefined
    return snapshotFromStoredRecord(parsed as Record<string, unknown>)
  }
  const groupId = normalizeMaterialListGroupFilterId(text === 'all' ? null : text)
  if (groupId === undefined) return undefined
  return { groupId, page: 1 }
}

export function readMaterialListBrowseSnapshot(): MaterialListBrowseSnapshot | undefined {
  let raw: string | null
  try {
    raw = sessionStorage.getItem(MATERIAL_LIST_GROUP_FILTER_STORAGE_KEY)
  } catch (error) {
    throw new MaterialListBrowseStorageError('read', error)
  }
  if (raw == null || raw === '') return undefined
  return parseMaterialListBrowseRaw(raw)
}

export function persistMaterialListBrowseSnapshot(snapshot: MaterialListBrowseSnapshot): void {
  const payload: Record<string, unknown> = {
    groupId: snapshot.groupId == null ? 'all' : snapshot.groupId,
  }
  if (snapshot.page > 1) payload.page = snapshot.page
  if (snapshot.query) payload.query = snapshot.query
  try {
    sessionStorage.setItem(MATERIAL_LIST_GROUP_FILTER_STORAGE_KEY, JSON.stringify(payload))
  } catch (error) {
    throw new MaterialListBrowseStorageError('write', error)
  }
}

export function persistMaterialListGroupFilter(groupId: MaterialListGroupFilterId): void {
  const current = readMaterialListBrowseSnapshot()
  persistMaterialListBrowseSnapshot({
    groupId,
    page: current?.page ?? 1,
    query: current?.query,
  })
}

export function readPersistedMaterialListGroupFilter(): MaterialListGroupFilterId | undefined {
  const snapshot = readMaterialListBrowseSnapshot()
  if (!snapshot) return undefined
  return snapshot.groupId
}

export type MaterialListReturnPayload = {
  restoreGroupId?: unknown
  restorePage?: unknown
  restoreQuery?: unknown
  reloadMaterials?: boolean
}

/** 导航 state 与 session 合成一份快照，分组、页码、查询一起恢复。 */
export function resolveMaterialListBrowseSnapshot(
  state: MaterialListReturnPayload | null | undefined,
): MaterialListBrowseSnapshot {
  const stored = readMaterialListBrowseSnapshot()
  const hasReturn = !!state && (
    state.restoreGroupId !== undefined
    || state.restorePage !== undefined
    || state.restoreQuery !== undefined
    || state.reloadMaterials === true
  )
  if (!state || !hasReturn) {
    return stored ?? { groupId: null, page: 1 }
  }
  const stateGroup = normalizeMaterialListGroupFilterId(state.restoreGroupId)
  const groupId = state.restoreGroupId === undefined
    ? (stored?.groupId ?? null)
    : (stateGroup !== undefined ? stateGroup : (stored?.groupId ?? null))
  const statePage = normalizeListPage(state.restorePage)
  const page = state.restorePage !== undefined
    ? (statePage ?? stored?.page ?? 1)
    : (stored?.page ?? 1)
  const query = state.restoreQuery !== undefined
    ? sanitizeListQuery(state.restoreQuery)
    : stored?.query
  return { groupId, page, query }
}

/**
 * 保存物料后应恢复的左侧分组。
 * - 新建：优先保存后所属分组，否则进入页时的分组
 * - 编辑且改了所属分组：定位到新分组
 * - 否则：保持进入页时的分组（含「全部」null）
 */
export function resolveRestoreGroupIdAfterMaterialSave(params: {
  isCreatePage: boolean
  entryGroupId: MaterialListGroupFilterId | undefined
  previousGroupId?: number | null
  savedGroupId?: number | null
}): MaterialListGroupFilterId {
  const saved =
    params.savedGroupId != null && params.savedGroupId > 0 ? params.savedGroupId : null
  const prev =
    params.previousGroupId != null && params.previousGroupId > 0
      ? params.previousGroupId
      : null

  if (params.isCreatePage) {
    return saved ?? params.entryGroupId ?? null
  }
  if (saved != null && saved !== prev) {
    return saved
  }
  return params.entryGroupId !== undefined ? params.entryGroupId : null
}

/**
 * 是否应用 restore 到树选中。
 * null（全部）不得覆盖组件内存里仍保留的分组选中——那是上次「修复」仍复现的根因。
 */
export function shouldApplyRestoredGroupSelection(
  restoreGroupId: MaterialListGroupFilterId | undefined,
): restoreGroupId is number {
  return restoreGroupId != null && (restoreGroupId === -1 || restoreGroupId > 0)
}

/**
 * 物料管理列表分组与返回状态的领域适配。
 *
 * 查询快照（页码 + 搜索）和左侧分组偏好使用 UniTable 共享身份键分开存储：
 * 搜索重置只清 querySnapshot，不清 groupPreference；列/视图偏好不在本模块。
 */

import {
  UniTableListReturnStateStorageError,
  normalizeUniTableListPage,
  readUniTableListPageSessionValue,
  readUniTableListQuerySnapshot,
  sanitizeUniTableListQuery,
  writeUniTableListPageSessionValue,
  writeUniTableListQuerySnapshot,
} from '../../../../components/uni-table/listReturnStateStorage'

export const MATERIAL_LIST_RETURN_PAGE_KEY =
  'apps.master-data.pages.materials.management.list-v5'

export type MaterialListGroupFilterId = number | null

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

export function normalizeListPage(value: unknown): number | undefined {
  return normalizeUniTableListPage(value)
}

/** 查询条件只保留可再次交给列表请求的纯值。 */
export function sanitizeListQuery(value: unknown): Record<string, unknown> | undefined {
  return sanitizeUniTableListQuery(value)
}

/** 分组与查询快照分离后，返回恢复仍按页面需要合成一份读取。 */
export type MaterialListBrowseSnapshot = {
  groupId: MaterialListGroupFilterId
  page: number
  query?: Record<string, unknown>
}

function invalidGroupPreferenceError(value: unknown): UniTableListReturnStateStorageError {
  return new UniTableListReturnStateStorageError(
    'read',
    'groupPreference',
    MATERIAL_LIST_RETURN_PAGE_KEY,
    new Error(`物料分组偏好内容无效: ${String(value)}`),
  )
}

function serializeMaterialGroupPreference(groupId: MaterialListGroupFilterId): 'all' | number {
  return groupId == null ? 'all' : groupId
}

function readStoredMaterialGroupPreference(): MaterialListGroupFilterId | undefined {
  const stored = readUniTableListPageSessionValue<unknown>(
    MATERIAL_LIST_RETURN_PAGE_KEY,
    'groupPreference',
  )
  if (!stored.found) return undefined
  const groupId = normalizeMaterialListGroupFilterId(stored.value)
  if (groupId === undefined) {
    throw invalidGroupPreferenceError(stored.value)
  }
  return groupId
}

export function readMaterialListBrowseSnapshot(): MaterialListBrowseSnapshot | undefined {
  const querySnapshot = readUniTableListQuerySnapshot(MATERIAL_LIST_RETURN_PAGE_KEY)
  const groupStored = readUniTableListPageSessionValue<unknown>(
    MATERIAL_LIST_RETURN_PAGE_KEY,
    'groupPreference',
  )
  if (!querySnapshot && !groupStored.found) return undefined

  let groupId: MaterialListGroupFilterId = null
  if (groupStored.found) {
    const normalized = normalizeMaterialListGroupFilterId(groupStored.value)
    if (normalized === undefined) {
      throw invalidGroupPreferenceError(groupStored.value)
    }
    groupId = normalized
  }

  return {
    groupId,
    page: querySnapshot?.page ?? 1,
    query: querySnapshot?.query,
  }
}

/**
 * 表单返回等场景需要一次性落分组 + 查询快照；失败时抛错，由调用方阻止继续导航。
 * 页面内调用时传入共享 controller 的 writeQuerySnapshot，保证同文件表单页未卸载时
 * controller 当前快照也同步；测试/纯存储场景缺省直接写共享 session。
 */
export function persistMaterialListBrowseSnapshot(
  snapshot: MaterialListBrowseSnapshot,
  writeQuerySnapshot?: (page: unknown, query: unknown) => void,
): void {
  const writeQuery = writeQuerySnapshot ?? ((page: unknown, query: unknown) => {
    writeUniTableListQuerySnapshot(
      MATERIAL_LIST_RETURN_PAGE_KEY,
      page,
      query,
    )
  })
  writeQuery(snapshot.page, snapshot.query)
  writeUniTableListPageSessionValue(
    MATERIAL_LIST_RETURN_PAGE_KEY,
    'groupPreference',
    serializeMaterialGroupPreference(snapshot.groupId),
  )
}

/** 只写分组偏好；不得顺带重写或清空查询快照。 */
export function persistMaterialListGroupFilter(groupId: MaterialListGroupFilterId): void {
  writeUniTableListPageSessionValue(
    MATERIAL_LIST_RETURN_PAGE_KEY,
    'groupPreference',
    serializeMaterialGroupPreference(groupId),
  )
}

export function readPersistedMaterialListGroupFilter(): MaterialListGroupFilterId | undefined {
  return readStoredMaterialGroupPreference()
}

export type MaterialListReturnPayload = {
  restoreGroupId?: unknown
  restorePage?: unknown
  restoreQuery?: unknown
  reloadMaterials?: boolean
}

/** 导航 state 与共享 session 合成一份快照，分组、页码、查询一起恢复。 */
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

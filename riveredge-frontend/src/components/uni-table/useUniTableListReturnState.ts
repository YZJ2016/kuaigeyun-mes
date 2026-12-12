/**
 * 列表返回状态共享 hook。
 *
 * 标准列表只需要传入稳定 pageKey（通常与 columnPersistenceId 相同）并把返回值传给
 * `UniTable.listReturnState`；非标页面可通过 initialState 提供已合成的首帧快照，
 * 但读写、身份隔离、重置与失败提示仍统一走本 hook。
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import i18n from 'i18next'
import { getAntdMessage } from '../../utils/antdAppApis'
import {
  UNI_TABLE_LIST_RETURN_PREFERENCE_OWNERSHIP,
  UniTableListReturnStateStorageError,
  clearUniTableListPageSessionValue,
  clearUniTableListQuerySnapshot,
  normalizeUniTableListPage,
  readUniTableListPageSessionValue,
  readUniTableListQuerySnapshot,
  sanitizeUniTableListQuery,
  uniTableListReturnKeyword,
  writeUniTableListPageSessionValue,
  writeUniTableListQuerySnapshot,
  type UniTableListPageSessionRead,
  type UniTableListReturnQuerySnapshot,
} from './listReturnStateStorage'

export type UniTableListReturnInitialState = {
  snapshot?: UniTableListReturnQuerySnapshot
  error?: unknown
}

export type UseUniTableListReturnStateOptions = {
  /** 页面身份。多表/多 Tab 同文件须像 columnPersistenceId 一样使用 :2 等后缀。 */
  pageKey: string
  /** 表单页同文件复用时可关闭；关闭后读写均为 no-op。 */
  enabled?: boolean
  /**
   * 非标页面已把 navigation state 与存储合成首帧快照时传入。
   * 传入后 hook 不再重复做首帧读取；后续写/清仍由共享存储完成。
   */
  initialState?: UniTableListReturnInitialState
  /** 页面需要文案定制时接管错误展示；默认使用 UniTable 通用中文提示。 */
  onError?: (error: unknown) => void
}

export type UniTableListReturnStateController = {
  pageKey: string
  enabled: boolean
  /** 首帧读取结果（调试用）；UniTable 恢复时必须用 getSnapshot 读当前值。 */
  initialSnapshot?: UniTableListReturnQuerySnapshot
  initialError?: unknown
  /** 当前快照：写入成功后同步更新，覆盖同文件表单页导致 UniTable 重挂的场景。 */
  getSnapshot: () => UniTableListReturnQuerySnapshot | undefined
  getPage: () => number
  getKeyword: () => string
  preferenceOwnership: typeof UNI_TABLE_LIST_RETURN_PREFERENCE_OWNERSHIP
  hasReadError: () => boolean
  /** 报告共享存储错误；返回 true 表示已展示并可由调用方安全中止当前操作。 */
  reportError: (error: unknown) => boolean
  readQuerySnapshot: () => UniTableListReturnQuerySnapshot | undefined
  writeQuerySnapshot: (page: unknown, query: unknown) => void
  clearQuerySnapshot: () => void
  readGroupPreference: <T = unknown>() => UniTableListPageSessionRead<T>
  writeGroupPreference: (value: unknown) => void
  clearGroupPreference: () => void
}

function errorMessageKey(error: unknown): string {
  if (
    error instanceof UniTableListReturnStateStorageError &&
    error.operation === 'read'
  ) {
    return 'components.uniTable.listReturnStateReadFailed'
  }
  if (
    error instanceof UniTableListReturnStateStorageError &&
    error.operation === 'clear'
  ) {
    return 'components.uniTable.listReturnStateClearFailed'
  }
  return 'components.uniTable.listReturnStateWriteFailed'
}

export function useUniTableListReturnState(
  options: UseUniTableListReturnStateOptions,
): UniTableListReturnStateController {
  const pageKey = options.pageKey.trim()
  const enabled = options.enabled !== false && pageKey.length > 0
  const onErrorRef = useRef(options.onError)
  onErrorRef.current = options.onError

  const [initialRead] = useState<{ snapshot?: UniTableListReturnQuerySnapshot; error?: unknown }>(() => {
    if (!enabled) return {}
    if (options.initialState) {
      return {
        snapshot: options.initialState.snapshot,
        error: options.initialState.error,
      }
    }
    try {
      return { snapshot: readUniTableListQuerySnapshot(pageKey) }
    } catch (error) {
      return { error }
    }
  })

  const readErrorRef = useRef<unknown>(initialRead.error)
  const currentSnapshotRef = useRef<UniTableListReturnQuerySnapshot | undefined>(initialRead.snapshot)
  const initialErrorReportedRef = useRef(false)
  /**
   * 动态 pageKey（如 columnPersistenceId 随 Tab 变化且表格不重挂）防串：
   * currentSnapshotRef 记录的是哪个 key 的快照；key 不匹配时 getSnapshot 一律视为无快照，
   * 由下方 effect 重读当前 key，禁止把上一 Tab 的查询/页码灌进新身份。
   */
  const pageKeyRef = useRef(pageKey)
  pageKeyRef.current = pageKey
  const snapshotKeyRef = useRef<string | null>(enabled ? pageKey : null)

  const reportError = useCallback((error: unknown) => {
    if (!(error instanceof UniTableListReturnStateStorageError)) return false
    const custom = onErrorRef.current
    if (custom) {
      custom(error)
      return true
    }
    getAntdMessage().error(i18n.t(errorMessageKey(error)))
    return true
  }, [])

  useEffect(() => {
    if (!enabled || initialErrorReportedRef.current || initialRead.error == null) return
    initialErrorReportedRef.current = true
    reportError(initialRead.error)
  }, [enabled, initialRead.error, reportError])

  /**
   * pageKey / enabled 变化后重读当前身份的快照。
   * 挂载时与 useState 首帧读取重复一次同值读取，换取 key 切换后的正确性；
   * 只在 commit 后运行，不会覆盖任何已完成的写入（写入也同步更新两个 ref）。
   */
  useEffect(() => {
    if (!enabled) {
      snapshotKeyRef.current = null
      currentSnapshotRef.current = undefined
      return
    }
    if (snapshotKeyRef.current === pageKey) return
    try {
      currentSnapshotRef.current = readUniTableListQuerySnapshot(pageKey)
      readErrorRef.current = null
    } catch (error) {
      currentSnapshotRef.current = undefined
      readErrorRef.current = error
      reportError(error)
    }
    snapshotKeyRef.current = pageKey
  }, [enabled, pageKey, reportError])

  const readQuerySnapshot = useCallback(() => {
    if (!enabled) return undefined
    try {
      const snapshot = readUniTableListQuerySnapshot(pageKey)
      readErrorRef.current = null
      currentSnapshotRef.current = snapshot
      snapshotKeyRef.current = pageKey
      return snapshot
    } catch (error) {
      readErrorRef.current = error
      throw error
    }
  }, [enabled, pageKey])

  const writeQuerySnapshot = useCallback(
    (page: unknown, query: unknown) => {
      if (!enabled) return
      writeUniTableListQuerySnapshot(pageKey, page, query)
      readErrorRef.current = null
      currentSnapshotRef.current = {
        page: normalizeUniTableListPage(page) ?? 1,
        query: sanitizeUniTableListQuery(query),
      }
      snapshotKeyRef.current = pageKey
    },
    [enabled, pageKey],
  )

  const clearQuerySnapshot = useCallback(() => {
    if (!enabled) return
    clearUniTableListQuerySnapshot(pageKey)
    readErrorRef.current = null
    currentSnapshotRef.current = undefined
    snapshotKeyRef.current = pageKey
  }, [enabled, pageKey])

  const readGroupPreference = useCallback(<T = unknown>() => {
    if (!enabled) return { found: false as const }
    return readUniTableListPageSessionValue<T>(pageKey, 'groupPreference')
  }, [enabled, pageKey])

  const writeGroupPreference = useCallback(
    (value: unknown) => {
      if (!enabled) return
      writeUniTableListPageSessionValue(pageKey, 'groupPreference', value)
    },
    [enabled, pageKey],
  )

  const clearGroupPreference = useCallback(() => {
    if (!enabled) return
    clearUniTableListPageSessionValue(pageKey, 'groupPreference')
  }, [enabled, pageKey])

  const getSnapshot = useCallback(() => {
    // key 不匹配说明 pageKey 刚切换、effect 尚未重读：宁可不恢复，也不得串用上一身份的快照
    if (snapshotKeyRef.current !== pageKeyRef.current) return undefined
    return currentSnapshotRef.current
  }, [])
  const getPage = useCallback(
    () => normalizeUniTableListPage(
      snapshotKeyRef.current === pageKeyRef.current ? currentSnapshotRef.current?.page : undefined,
    ) ?? 1,
    [],
  )
  const getKeyword = useCallback(
    () =>
      uniTableListReturnKeyword(
        snapshotKeyRef.current === pageKeyRef.current ? currentSnapshotRef.current?.query : undefined,
      ),
    [],
  )
  const hasReadError = useCallback(() => readErrorRef.current != null, [])

  return useMemo(() => {
    return {
      pageKey,
      enabled,
      initialSnapshot: initialRead.snapshot,
      initialError: initialRead.error,
      getSnapshot,
      getPage,
      getKeyword,
      preferenceOwnership: UNI_TABLE_LIST_RETURN_PREFERENCE_OWNERSHIP,
      hasReadError,
      reportError,
      readQuerySnapshot,
      writeQuerySnapshot,
      clearQuerySnapshot,
      readGroupPreference,
      writeGroupPreference,
      clearGroupPreference,
    }
  }, [
    pageKey,
    enabled,
    initialRead.snapshot,
    initialRead.error,
    getSnapshot,
    getPage,
    getKeyword,
    hasReadError,
    reportError,
    readQuerySnapshot,
    writeQuerySnapshot,
    clearQuerySnapshot,
    readGroupPreference,
    writeGroupPreference,
    clearGroupPreference,
  ])
}

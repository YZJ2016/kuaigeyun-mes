/**
 * 工单列表与 UniTable + TanStack 共用的请求与 queryKey（预取与表格缓存键一致）
 */
import type { QueryClient } from '@tanstack/react-query'
import type { ReactText } from 'react'
import dayjs from 'dayjs'
import {
  stableJsonForQueryKey,
  extractProTableSort,
  pickListSearchKeyword,
  pickSearchRaw,
  pickSearchString,
} from '../../../../../utils/tableQueryKey'
import { parseSalesReportDateRange } from '../../../services/reports'
import { swallowRequestCancellation } from '../../../../../utils/requestCancellation'
import {
  resolveWorkOrderListStatusFilter,
  resolveWorkOrderListStatusInFilter,
} from '../../../utils/workOrderLifecycle'
import { workOrderApi } from '../../../services/production'
import type { WorkOrderListRow } from './workOrderListTreeTypes'

export const WORK_ORDER_LIST_TANSTACK_PREFIX = ['kuaizhizao', 'work-orders', 'list'] as const

/** UniTable TanStack 完整前缀（invalidate 须带 uniTable，否则打不中缓存） */
export const WORK_ORDER_LIST_UNITABLE_QUERY_KEY = [
  'uniTable',
  ...WORK_ORDER_LIST_TANSTACK_PREFIX,
] as const

/** 列表缓存时效；齐套率/下推进度由业务操作后的主动 reload 或工具栏同步刷新 */
export const WORK_ORDER_LIST_STALE_MS = 15_000

/** 从列表 rowKey 解析工单组 ID（组父行：work_order_group-123 或负数 id） */
export function parseWorkOrderGroupIdFromListRowKey(key: React.Key): number | null {
  const keyStr = String(key)
  const match = /^work_order_group-(\d+)$/.exec(keyStr)
  if (match) {
    const gid = Number(match[1])
    return Number.isFinite(gid) && gid > 0 ? gid : null
  }
  if (typeof key === 'number' && Number.isFinite(key) && key < 0) {
    return -key
  }
  const n = Number(keyStr)
  if (Number.isFinite(n) && n < 0) return -n
  return null
}

/** 从列表 rowKey 解析生产工单 ID（支持数字或 work_order-123） */
export function resolveWorkOrderIdFromListRowKey(key: React.Key): number | null {
  if (typeof key === 'number' && Number.isFinite(key) && key > 0) return key
  const s = String(key)
  const match = /^(?:work_order|split)-(\d+)$/.exec(s)
  if (match) return Number(match[1])
  const n = Number(s)
  return Number.isFinite(n) && n > 0 ? n : null
}

/** 列表打印 / 条码：主工单与拆分子工单（独立单据 ID） */
export function isWorkOrderListRowPrintTarget(row: WorkOrderListRow): boolean {
  const kind = row.row_kind ?? 'work_order'
  return kind === 'work_order' || kind === 'split'
}

/** 批量操作：从列表 rowKey 解析可调用工单 API 的 ID（排除组行、返工、委外） */
export function resolveWorkOrderIdsFromListRowKeys(
  keys: React.Key[],
  rowByKey?: Map<string, WorkOrderListRow>
): number[] {
  const ids: number[] = []
  const seen = new Set<number>()
  for (const key of keys) {
    if (parseWorkOrderGroupIdFromListRowKey(key) != null) continue
    const rowKey = String(key)
    const row = rowByKey?.get(rowKey)
    const kind =
      row?.row_kind ??
      (rowKey.startsWith('split-')
        ? 'split'
        : rowKey.startsWith('work_order_group-')
          ? 'work_order_group'
          : 'work_order')
    if (kind === 'work_order_group' || kind === 'rework' || kind === 'outsource') continue
    if (kind !== 'work_order' && kind !== 'split') continue
    const id = row?.id != null ? Number(row.id) : resolveWorkOrderIdFromListRowKey(key)
    if (id == null || id < 1 || seen.has(id)) continue
    seen.add(id)
    ids.push(id)
  }
  return ids
}

/** 批量操作：仅保留可编入组的主工单（排除组节点、拆分子行等） */
export function resolveMergeableWorkOrderIdsFromRowKeys(
  keys: React.Key[],
  rowByKey?: Map<string, WorkOrderListRow>
): number[] {
  const ids: number[] = []
  const seen = new Set<number>()
  for (const key of keys) {
    const rowKey = String(key)
    if (parseWorkOrderGroupIdFromListRowKey(key) != null) continue
    const row = rowByKey?.get(rowKey)
    if (row?.row_kind === 'work_order_group') continue
    const kind = row?.row_kind ?? (rowKey.startsWith('split-') ? 'split' : 'work_order')
    if (kind !== 'work_order') continue
    const id = row?.id != null ? Number(row.id) : resolveWorkOrderIdFromListRowKey(key)
    if (id == null || id < 1 || seen.has(id)) continue
    seen.add(id)
    ids.push(id)
  }
  return ids
}

/** 从列表行解析工单组 ID（组父行或组内成员行） */
export function resolveWorkOrderGroupIdFromListRow(row: WorkOrderListRow): number | null {
  if (row.row_kind === 'work_order_group') {
    if (row.work_order_group_id != null) {
      const gid = Number(row.work_order_group_id)
      return Number.isFinite(gid) && gid > 0 ? gid : null
    }
    const id = row.id != null ? Number(row.id) : null
    if (id != null && id < 0) return -id
    return null
  }
  if (row.work_order_group_id != null) {
    const gid = Number(row.work_order_group_id)
    return Number.isFinite(gid) && gid > 0 ? gid : null
  }
  return null
}

/** 批量解除编组：仅从勾选的「工单组」父行收集组 ID（不含组内成员行） */
export function resolveDissolvableWorkOrderGroupIdsFromRowKeys(
  keys: React.Key[],
  rowByKey?: Map<string, WorkOrderListRow>
): number[] {
  const ids: number[] = []
  const seen = new Set<number>()
  for (const key of keys) {
    const rowKey = String(key)
    const row = rowByKey?.get(rowKey)
    const isGroupRow =
      row?.row_kind === 'work_order_group' || parseWorkOrderGroupIdFromListRowKey(key) != null
    if (!isGroupRow) continue
    let gid = parseWorkOrderGroupIdFromListRowKey(key)
    if (gid == null && row) gid = resolveWorkOrderGroupIdFromListRow(row)
    if (gid == null || seen.has(gid)) continue
    seen.add(gid)
    ids.push(gid)
  }
  return ids
}

export type WorkOrderListTableResult = {
  data: any[]
  success: boolean
  total: number
}

/** 与 UniTable handleRequest 中 tanstack 分支的 queryKey 完全一致 */
export function buildWorkOrderListUniTableQueryKey(
  current: number,
  pageSize: number,
  sort: Record<string, 'ascend' | 'descend' | null>,
  filter: Record<string, ReactText[] | null>,
  searchFormValues: Record<string, any> | undefined
) {
  return [
    'uniTable',
    ...WORK_ORDER_LIST_TANSTACK_PREFIX,
    stableJsonForQueryKey({ current, pageSize }),
    stableJsonForQueryKey(sort),
    stableJsonForQueryKey(filter),
    stableJsonForQueryKey(searchFormValues ?? {}),
  ] as const
}

/**
 * 首屏 ProTable 尚未点击列排序时传入空 sort；API 侧由 extractProTableSort 落到创建时间倒序。
 * 这里必须保留空对象，否则手动预取/快照键与 UniTable 实际请求键错位，首屏会重复拉数。
 */
export const WORK_ORDER_LIST_DEFAULT_SORT: Record<string, 'ascend' | 'descend' | null> = {}
const emptyFilter: Record<string, ReactText[] | null> = {}

function tenantIdForSnapshot(): string {
  if (typeof window === 'undefined') return '0'
  try {
    return localStorage.getItem('tenant_id')?.trim() || '0'
  } catch {
    return '0'
  }
}

/** 列表树由后端组好：工单组、BOM、拆分、返工、委外。 */
export function normalizeWorkOrderListTreeData(rows: WorkOrderListRow[]): WorkOrderListRow[] {
  return rows?.length ? rows : []
}

/**
 * 齐套分析接口已经只按当前工单重算并返回 kitting_rate；这里把该单精确写回所有
 * 工单列表 TanStack 缓存（含拆分树嵌套行），避免关闭弹窗后整页带 include_readiness 重算。
 */
export function patchWorkOrderReadinessInListCaches(
  queryClient: QueryClient,
  workOrderId: number,
  readinessRate: number,
): boolean {
  if (!Number.isFinite(workOrderId) || workOrderId <= 0 || !Number.isFinite(readinessRate)) return false
  let patched = false
  queryClient.setQueriesData(
    { queryKey: [...WORK_ORDER_LIST_UNITABLE_QUERY_KEY], exact: false },
    (old: unknown) => {
      if (!old || typeof old !== 'object' || !Array.isArray((old as { data?: unknown }).data)) {
        return old
      }
      const patchRows = (rows: WorkOrderListRow[]): WorkOrderListRow[] => {
        let rowsChanged = false
        const nextRows = rows.map((row) => {
          let nextRow = row
          const kind = row.row_kind ?? 'work_order'
          if (
            Number(row.id) === workOrderId &&
            (kind === 'work_order' || kind === 'split') &&
            Number(row.readiness_rate) !== readinessRate
          ) {
            nextRow = { ...nextRow, readiness_rate: readinessRate }
            rowsChanged = true
          }
          if (Array.isArray(row.children) && row.children.length > 0) {
            const nextChildren = patchRows(row.children)
            if (nextChildren !== row.children) {
              nextRow = { ...nextRow, children: nextChildren }
              rowsChanged = true
            }
          }
          return nextRow
        })
        return rowsChanged ? nextRows : rows
      }
      const oldRows = (old as { data: WorkOrderListRow[] }).data
      const nextRows = patchRows(oldRows)
      if (nextRows === oldRows) return old
      patched = true
      return { ...(old as Record<string, unknown>), data: nextRows }
    },
  )
  return patched
}

function listSnapshotStoragePrefix(): string {
  /* v18：预取/快照 queryKey 与 UniTable tanstack 序列化对齐，废弃旧错位键快照 */
  return `riveredge.woList.v18:${tenantIdForSnapshot()}:`
}

function listSnapshotStorageKey(queryKey: readonly unknown[]): string {
  return `${listSnapshotStoragePrefix()}${stableJsonForQueryKey(queryKey)}`
}

/** 只保留当前默认首屏这一把快照；翻页/筛选产生的历史 key 会把 sessionStorage 和主线程 JSON 拖死 */
function evictOtherWorkOrderListSnapshots(keepKey: string): void {
  if (typeof window === 'undefined') return
  const prefix = listSnapshotStoragePrefix()
  const toRemove: string[] = []
  try {
    for (let i = 0; i < sessionStorage.length; i += 1) {
      const k = sessionStorage.key(i)
      if (k && k.startsWith(prefix) && k !== keepKey) toRemove.push(k)
    }
    for (const k of toRemove) sessionStorage.removeItem(k)
  } catch {
    /* 隐私模式 */
  }
}

function isDefaultWorkOrderListSnapshotQuery(
  params: { current: number; pageSize: number },
  sort: Record<string, 'ascend' | 'descend' | null>,
  filter: Record<string, ReactText[] | null>,
  searchFormValues: Record<string, any> | undefined,
): boolean {
  if (params.current !== 1) return false
  if (stableJsonForQueryKey(sort) !== stableJsonForQueryKey(WORK_ORDER_LIST_DEFAULT_SORT)) return false
  if (stableJsonForQueryKey(filter ?? {}) !== stableJsonForQueryKey(emptyFilter)) return false
  if (stableJsonForQueryKey(searchFormValues ?? {}) !== stableJsonForQueryKey({})) return false
  return true
}

/** 将默认首屏列表写入 sessionStorage，下次进页可瞬时 hydrate；禁止按筛选/翻页各写一把 */
export function persistWorkOrderListSnapshot(
  queryKey: readonly unknown[],
  result: WorkOrderListTableResult
): void {
  if (typeof window === 'undefined' || !result?.success || !Array.isArray(result.data)) return
  const key = listSnapshotStorageKey(queryKey)
  try {
    evictOtherWorkOrderListSnapshots(key)
    sessionStorage.setItem(
      key,
      JSON.stringify({
        data: result.data,
        total: result.total,
        success: result.success,
        savedAt: Date.now(),
      })
    )
  } catch {
    /* 配额或隐私模式 */
  }
}

/**
 * 从 sessionStorage 灌入 QueryClient。updatedAt 标为过期，避免把昨日快照当 fresh 挡住首屏网络请求。
 */
export function hydrateWorkOrderListQueryFromSession(
  queryClient: QueryClient,
  queryKey: readonly unknown[],
  staleTimeMs: number
): void {
  if (typeof window === 'undefined') return
  try {
    const raw = sessionStorage.getItem(listSnapshotStorageKey(queryKey))
    if (!raw) return
    const parsed = JSON.parse(raw) as Partial<WorkOrderListTableResult> & { savedAt?: number }
    if (!Array.isArray(parsed.data) || typeof parsed.total !== 'number') return
    const maxAge = 24 * 60 * 60 * 1000
    if (parsed.savedAt != null && Date.now() - parsed.savedAt > maxAge) return
    queryClient.setQueryData(
      [...queryKey],
      {
        data: parsed.data,
        total: parsed.total,
        success: parsed.success !== false,
      },
      { updatedAt: Date.now() - staleTimeMs - 1 }
    )
  } catch {
    /* ignore */
  }
}

/** 首屏常用：第 1 页、无排序/筛选/搜索，与默认进入工单列表一致 */
export function hydrateDefaultWorkOrderListPageFromSession(
  queryClient: QueryClient,
  pageSize: number,
  staleTimeMs: number
): void {
  const key = buildWorkOrderListUniTableQueryKey(1, pageSize, WORK_ORDER_LIST_DEFAULT_SORT, emptyFilter, {})
  evictOtherWorkOrderListSnapshots(listSnapshotStorageKey(key))
  hydrateWorkOrderListQueryFromSession(queryClient, key, staleTimeMs)
}

function normalizeListResponse(response: unknown): WorkOrderListTableResult {
  if (Array.isArray(response)) {
    return {
      data: response,
      success: true,
      total: response.length,
    }
  }
  if (response && typeof response === 'object') {
    const r = response as Record<string, any>
    const rows = r.data || r.items || []
    return {
      data: rows,
      success: r.success !== false,
      total: r.total ?? rows.length,
    }
  }
  return { data: [], success: false, total: 0 }
}

function buildWorkOrderListApiParams(
  params: { current: number; pageSize: number },
  sort: Record<string, 'ascend' | 'descend' | null>,
  searchFormValues: Record<string, any> | undefined,
  options: {
    include_readiness: boolean
    include_scores: boolean
    include_operation_steps: boolean
    include_downstream_push_progress: boolean
  }
): Record<string, any> {
  const apiParams: Record<string, any> = {
    skip: (params.current - 1) * params.pageSize,
    limit: params.pageSize,
    include_readiness: options.include_readiness,
    include_scores: options.include_scores,
    include_operation_steps: options.include_operation_steps,
    include_downstream_push_progress: options.include_downstream_push_progress,
  }
  const code = pickSearchString(searchFormValues, 'code')
  const name = pickSearchString(searchFormValues, 'name')
  const productName = pickSearchString(searchFormValues, 'product_name')
  const productionMode = pickSearchString(searchFormValues, 'production_mode')
  const keyword = pickListSearchKeyword(searchFormValues)
  const salesOrderCode = pickSearchString(searchFormValues, 'sales_order_code')
  const customerName = pickSearchString(searchFormValues, 'customer_name')
  if (code) apiParams.code = code
  if (name) apiParams.name = name
  if (productName) apiParams.product_name = productName
  if (productionMode) apiParams.production_mode = productionMode
  const statusInFilter = resolveWorkOrderListStatusInFilter(searchFormValues)
  if (statusInFilter) {
    apiParams.status_in = statusInFilter
  } else {
    const statusFilter = resolveWorkOrderListStatusFilter(searchFormValues)
    if (statusFilter) apiParams.status = statusFilter
  }
  if (keyword) apiParams.keyword = keyword
  if (salesOrderCode) apiParams.sales_order_code = salesOrderCode
  if (customerName) apiParams.customer_name = customerName
  const plannedStart = parseSalesReportDateRange(searchFormValues ?? {}, ['planned_start_date'])
  if (plannedStart.date_start) {
    apiParams.planned_start_from = plannedStart.date_start
    if (plannedStart.date_end) apiParams.planned_start_to = plannedStart.date_end
  }
  const plannedEnd = parseSalesReportDateRange(searchFormValues ?? {}, ['planned_end_date'])
  if (plannedEnd.date_start) {
    apiParams.planned_end_from = plannedEnd.date_start
    if (plannedEnd.date_end) apiParams.planned_end_to = plannedEnd.date_end
  }
  const columnFilters = pickSearchRaw(searchFormValues, 'column_filters')
  if (typeof columnFilters === 'string' && columnFilters.trim()) {
    apiParams.column_filters = columnFilters.trim()
  }
  if (sort && Object.keys(sort).length > 0) {
    const { sortBy, sortOrder } = extractProTableSort(sort)
    if (sortBy && sortOrder) {
      apiParams.order_by = sortOrder === 'desc' ? `-${sortBy}` : sortBy
    }
  }
  if (!apiParams.order_by) {
    apiParams.order_by = '-code'
  }
  return apiParams
}

/** 在制产品/在制订单自定义视图共享的独立未完结树查询键 */
export const WORK_ORDER_IN_PROGRESS_TREE_QUERY_KEY = [
  'kuaizhizao',
  'work-orders',
  'in-progress-tree',
] as const

export function getWorkOrderInProgressTreeQueryKey(): readonly [string, string, string, string] {
  let tenantScope = 'anonymous'
  try {
    const tenantId = typeof localStorage !== 'undefined' ? localStorage.getItem('tenant_id') : null
    if (tenantId && tenantId.trim()) {
      tenantScope = tenantId.trim()
    } else if (typeof localStorage !== 'undefined') {
      const rawUser = localStorage.getItem('user_info')
      if (rawUser) {
        const parsed = JSON.parse(rawUser) as { tenant_id?: number | string }
        if (parsed?.tenant_id != null && String(parsed.tenant_id).trim()) {
          tenantScope = String(parsed.tenant_id).trim()
        }
      }
    }
  } catch {
    tenantScope = 'anonymous'
  }
  return [...WORK_ORDER_IN_PROGRESS_TREE_QUERY_KEY, tenantScope] as const
}

function collectNodeIds(nodes: WorkOrderListRow[], target: Set<string>): void {
  for (const node of nodes) {
    if (node.id != null) {
      target.add(String(node.id))
    }
    if (Array.isArray(node.children) && node.children.length > 0) {
      collectNodeIds(node.children as WorkOrderListRow[], target)
    }
  }
}

function dedupeTreeNodes(
  nodes: WorkOrderListRow[],
  seenIds: Set<string>,
): WorkOrderListRow[] {
  const out: WorkOrderListRow[] = []
  for (const node of nodes) {
    const key = node.id != null ? String(node.id) : null
    if (key && seenIds.has(key)) {
      continue
    }
    if (key) {
      seenIds.add(key)
    }
    const nextChildren = Array.isArray(node.children)
      ? dedupeTreeNodes(node.children as WorkOrderListRow[], seenIds)
      : undefined
    out.push(nextChildren ? { ...node, children: nextChildren } : node)
  }
  return out
}

/**
 * 独立拉取全部未完结工单树，供在制产品/在制订单视图使用。
 * 与普通列表分页解耦；id 倒序保证翻页扫描稳定，limit 遵循后端 1000 上限。
 * 后端按扁平工单行计数 total，响应经树折叠后顶层行数可能小于 pageSize，
 * 因此以 skip < total 且本页非空为续翻条件，并按节点 id 跨页去重。
 */
export async function fetchAllUnfinishedWorkOrderTree(): Promise<WorkOrderListRow[]> {
  const pageSize = 1000
  const rows: WorkOrderListRow[] = []
  const seenIds = new Set<string>()
  let skip = 0
  let total = Number.POSITIVE_INFINITY
  while (skip < total) {
    const response = await workOrderApi.list({
      skip,
      limit: pageSize,
      order_by: '-id',
      unfinished_only: true,
      include_readiness: false,
      include_scores: false,
      include_operation_steps: false,
      include_downstream_push_progress: false,
    })
    const result = normalizeListResponse(response)
    if (!result.success) break
    const pageRows = normalizeWorkOrderListTreeData(result.data as WorkOrderListRow[])
    if (pageRows.length === 0) break
    const pageFlatIds = new Set<string>()
    collectNodeIds(pageRows, pageFlatIds)
    const uniquePageRows = dedupeTreeNodes(pageRows, seenIds)
    rows.push(...uniquePageRows)
    total = Number.isFinite(result.total) ? result.total : rows.length
    skip += pageSize
    if (!Number.isFinite(result.total) && pageFlatIds.size < pageSize) break
  }
  return rows
}

export type WorkOrderListFetchOptions = {
  /** 强制重算齐套率（较重；定时刷新时开启） */
  include_readiness?: boolean
  /** 计算完工下推进度；prefetch 缓存可成为展示页，须与展示请求同口径 */
  include_downstream_push_progress?: boolean
  /** 工序列步骤摘要；prefetch 缓存可成为展示页，须与展示请求同口径 */
  include_operation_steps?: boolean
  /** 仅默认首屏展示请求可写 session 快照；prefetch / 翻页 / 筛选禁止 */
  persistSnapshot?: boolean
}

/**
 * 列表请求（无 UI 提示，供预取与表格共用；失败时 throw 避免写入坏缓存）
 */
export async function fetchWorkOrderListForTable(
  params: { current: number; pageSize: number },
  sort: Record<string, 'ascend' | 'descend' | null>,
  filter: Record<string, ReactText[] | null>,
  searchFormValues: Record<string, any> | undefined,
  options?: WorkOrderListFetchOptions,
): Promise<WorkOrderListTableResult> {
  const apiParams = buildWorkOrderListApiParams(params, sort, searchFormValues, {
    /** 首屏/翻页读库内持久化齐套率；仅定时刷新重算 */
    include_readiness: options?.include_readiness ?? false,
    /** 列表首屏关闭；避免 batch_ensure_scores 触发大量快照计算 */
    include_scores: false,
    /** 工序列：与运营看板同口径的步骤摘要（只读，不在列表内回写完成态） */
    include_operation_steps: options?.include_operation_steps ?? true,
    include_downstream_push_progress: options?.include_downstream_push_progress ?? true,
  })
  const response = await workOrderApi.list(apiParams)
  const result = normalizeListResponse(response)
  if (result.success && Array.isArray(result.data)) {
    result.data = normalizeWorkOrderListTreeData(result.data)
  }
  if (
    result.success &&
    options?.persistSnapshot !== false &&
    isDefaultWorkOrderListSnapshotQuery(params, sort, filter, searchFormValues)
  ) {
    const qk = buildWorkOrderListUniTableQueryKey(
      params.current,
      params.pageSize,
      sort,
      filter,
      searchFormValues
    )
    persistWorkOrderListSnapshot(qk, result)
  }
  return result
}

/** 默认第一页 + 空条件，与刚进页时 ProTable 首次请求一致（pageSize 与偏好不一致时会再拉一次，仍暖一部分缓存） */
export function prefetchDefaultWorkOrderList(queryClient: QueryClient, pageSize: number): void {
  const key = buildWorkOrderListUniTableQueryKey(1, pageSize, WORK_ORDER_LIST_DEFAULT_SORT, emptyFilter, {})
  void queryClient.prefetchQuery({
    queryKey: [...key],
    queryFn: () =>
      fetchWorkOrderListForTable({ current: 1, pageSize }, WORK_ORDER_LIST_DEFAULT_SORT, emptyFilter, {}, {
        include_readiness: false,
        include_downstream_push_progress: true,
        persistSnapshot: false,
      }),
    staleTime: WORK_ORDER_LIST_STALE_MS,
  }).catch(swallowRequestCancellation)
}

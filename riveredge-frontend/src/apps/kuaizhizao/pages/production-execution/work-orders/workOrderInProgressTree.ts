/**
 * 在制产品/在制订单视图的未完结工单树投影。
 * 只过滤/标注后端 compose_list_forest 已组好的树，不按编码、BOM 或组别重新挂接。
 * 工单组与 BOM 容器在这两个视图中只作透明层级展开；拆分父子关系保留嵌套，
 * 避免拆分主行原计划数量与子行重复计数。
 */
import type { WorkOrderListRow } from './workOrderListTreeTypes'

const UNFINISHED_WORK_ORDER_STATUSES = new Set([
  'draft',
  '草稿',
  'DRAFT',
  'released',
  '已下达',
  'RELEASED',
  'in_progress',
  '进行中',
  '执行中',
  '生产中',
  'IN_PROGRESS',
])

const SPLIT_WORK_ORDER_STATUSES = new Set(['split', '已拆分', 'SPLIT'])

function isProjectableWorkOrderKind(row: WorkOrderListRow): boolean {
  const kind = row.row_kind ?? 'work_order'
  return kind === 'work_order' || kind === 'split'
}

function isSplitHierarchyChild(row: WorkOrderListRow, parent: WorkOrderListRow): boolean {
  if ((row.row_kind ?? '') === 'split') return true
  return row.parent_work_order_id != null && row.parent_work_order_id === parent.id
}

export function isUnfinishedWorkOrderStatus(status: unknown): boolean {
  return UNFINISHED_WORK_ORDER_STATUSES.has(String(status ?? '').trim())
}

export function isSplitContainerWorkOrderStatus(status: unknown): boolean {
  return SPLIT_WORK_ORDER_STATUSES.has(String(status ?? '').trim())
}

function positiveSplitRemainingQuantity(row: WorkOrderListRow): number {
  const value = Number(row.split_remaining_quantity)
  return Number.isFinite(value) && value > 0 ? value : 0
}

type ProjectedNode = {
  node: WorkOrderListRow | null
  lifted: WorkOrderListRow[]
}

/**
 * 投影单个生产工单/拆分行。
 * - split 子行继续挂在父行下；
 * - BOM 子工单不属于拆分族，提升到调用方作为独立工单参与产品/订单分组；
 * - 返工、委外等辅助行不是生产工单本体，连同其下可投影后代一起按透明层级处理。
 */
function projectWorkOrderNode(row: WorkOrderListRow): ProjectedNode {
  const splitChildren: WorkOrderListRow[] = []
  const lifted: WorkOrderListRow[] = []

  const projectAny = (child: WorkOrderListRow): WorkOrderListRow[] => {
    if (!isProjectableWorkOrderKind(child)) {
      return (child.children ?? []).flatMap(projectAny)
    }
    const projected = projectWorkOrderNode(child)
    return [
      ...(projected.node ? [projected.node] : []),
      ...projected.lifted,
    ]
  }

  ;(row.children ?? []).forEach((child) => {
    if (isProjectableWorkOrderKind(child) && isSplitHierarchyChild(child, row)) {
      const projected = projectWorkOrderNode(child)
      if (projected.node) splitChildren.push(projected.node)
      lifted.push(...projected.lifted)
      return
    }
    lifted.push(...projectAny(child))
  })

  const active = isUnfinishedWorkOrderStatus(row.status)
  const splitContainer = isSplitContainerWorkOrderStatus(row.status)
  const remainder = splitContainer ? positiveSplitRemainingQuantity(row) : 0
  if (!active && remainder <= 0 && splitChildren.length === 0) {
    // 异常/历史数据中若容器状态不是 split 但仍有未完结拆分子行，子行提升，绝不静默丢行。
    return { node: null, lifted: [...splitChildren, ...lifted] }
  }
  return {
    node: {
      ...row,
      children: splitChildren.length > 0 ? splitChildren : undefined,
    },
    lifted,
  }
}

/**
 * 过滤掉已完成/已取消以及返工、委外等非生产工单行；保留拆分主行作为子单容器。
 * 工单组/BOM 容器透明展开，不把组标题当作一张工单参与在制产品或在制订单分组。
 * 返回新对象，不改写后端列表缓存中的行引用。
 */
export function projectUnfinishedWorkOrderTree(rows: WorkOrderListRow[]): WorkOrderListRow[] {
  const projectAny = (row: WorkOrderListRow): WorkOrderListRow[] => {
    if (!isProjectableWorkOrderKind(row)) {
      return (row.children ?? []).flatMap(projectAny)
    }
    const projected = projectWorkOrderNode(row)
    return [
      ...(projected.node ? [projected.node] : []),
      ...projected.lifted,
    ]
  }
  return (rows ?? []).flatMap(projectAny)
}

/**
 * 汇总在制数量时避免拆分主行原计划数量与子行重复计数：
 * split 容器只计未拆分余量，叶子/普通未完结工单计自身计划数量。
 */
export function unfinishedWorkOrderTreeQuantity(row: WorkOrderListRow): number {
  const childTotal = (row.children ?? []).reduce(
    (sum, child) => sum + unfinishedWorkOrderTreeQuantity(child),
    0,
  )
  if (isSplitContainerWorkOrderStatus(row.status)) {
    return childTotal + positiveSplitRemainingQuantity(row)
  }
  if (!isUnfinishedWorkOrderStatus(row.status)) return childTotal
  const quantity = Number(row.quantity)
  return childTotal + (Number.isFinite(quantity) ? quantity : 0)
}

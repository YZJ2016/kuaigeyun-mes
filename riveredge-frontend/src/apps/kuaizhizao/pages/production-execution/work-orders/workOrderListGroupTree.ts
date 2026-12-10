/**
 * 工单列表树的展示判断。树本身由后端组好。
 */
import type { WorkOrderListRow } from './workOrderListTreeTypes'

export const WORK_ORDER_GROUP_ROW_KIND = 'work_order_group'

export type WorkOrderGroupLayout = 'bom_tree' | 'peer'

export function isBomTreeWorkOrderGroup(groupRow: WorkOrderListRow): boolean {
  if ((groupRow.row_kind || '') !== WORK_ORDER_GROUP_ROW_KIND) return false
  if (groupRow.group_layout === 'peer') return false
  if (groupRow.group_layout === 'bom_tree') return true
  const childRoots = groupRow.children ?? []
  if (childRoots.some((c) => c.group_role === 'root')) return true
  const workOrders = childRoots.filter((c) => (c.row_kind || 'work_order') === 'work_order')
  if (workOrders.length > 1 && !workOrders.some((c) => c.group_role === 'root')) return false
  return workOrders.some((wo) =>
    (wo.children ?? []).some((c) => (c.row_kind || 'work_order') === 'work_order'),
  )
}

/** 树形组默认展开：组节点 + BOM 父行；多级拆分时展开有孙拆分的祖先与带 children 的拆分行 */
export function collectDefaultExpandedWorkOrderTreeKeys(
  rows: WorkOrderListRow[],
  getRowKey: (row: WorkOrderListRow) => string | number,
): Array<string | number> {
  const keys: Array<string | number> = []

  const walk = (row: WorkOrderListRow, insideBomTreeGroup: boolean) => {
    const kind = row.row_kind || 'work_order'
    const children = row.children ?? []
    const hasChildren = children.length > 0
    const hasNestedSplitTree = children.some(
      (c) => (c.row_kind || '') === 'split' && (c.children?.length ?? 0) > 0,
    )
    const isSplitWithChildren = kind === 'split' && hasChildren

    if (kind === WORK_ORDER_GROUP_ROW_KIND) {
      const expandGroup = isBomTreeWorkOrderGroup(row)
      if (expandGroup) keys.push(getRowKey(row))
      if (hasChildren) {
        for (const child of children) walk(child, expandGroup)
      }
      return
    }

    if (insideBomTreeGroup && kind === 'work_order' && hasChildren) {
      const hasBomChild = children.some((c) => (c.row_kind || 'work_order') === 'work_order')
      if (hasBomChild) keys.push(getRowKey(row))
    }

    if (hasNestedSplitTree || isSplitWithChildren) {
      keys.push(getRowKey(row))
    }

    if (hasChildren) {
      for (const child of children) walk(child, insideBomTreeGroup)
    }
  }

  for (const row of rows) walk(row, false)
  return keys
}

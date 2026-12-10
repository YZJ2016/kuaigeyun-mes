/**
 * 同一父节点下的兄弟序号。菜单拖拽落库与部门列排序共用这一规则：
 * 只在传入的兄弟列表内编号，不跨父节点。
 * `pinned` 行固定为 `pinnedOrder`，不占兄弟序号。
 */
export function siblingSortOrder<T extends { uuid: string; sort_order: number }>(
  item: T,
  siblings: T[],
  pinned?: (row: T) => boolean,
  pinnedOrder = 999,
): number {
  if (pinned?.(item)) return pinnedOrder;
  const movable = pinned ? siblings.filter((row) => !pinned(row)) : siblings;
  const movableIdx = movable.findIndex((row) => row.uuid === item.uuid);
  return movableIdx >= 0 ? movableIdx * 10 : item.sort_order;
}

/**
 * 列排序只比较同一父节点下的兄弟。父节点不同时返回 0，稳定排序保持原相对位置，子节点不换父。
 * 不写回 sort_order。
 */
export function compareSiblingRows<T>(
  a: T,
  b: T,
  parentKey: (row: T) => string | null | undefined,
  compare: (a: T, b: T) => number,
): number {
  const parentA = parentKey(a) ?? null;
  const parentB = parentKey(b) ?? null;
  if (parentA !== parentB) return 0;
  return compare(a, b);
}

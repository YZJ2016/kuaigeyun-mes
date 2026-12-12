/**
 * UniTable 列表返回状态中央下沉的纯判定逻辑（与 React 解耦，便于单测）。
 *
 * 契约（spec 273 D9 中央下沉）：
 * - 传入稳定 `columnPersistenceId` 且页面未显式传 `listReturnState` 时，UniTable 自动
 *   创建共享 `useUniTableListReturnState`，pageKey 默认等于 trim 后的 columnPersistenceId。
 * - 显式传入的 controller 优先（保留已接 9 页与非标 initialState/group 场景）。
 * - `disableListReturnState` 是唯一 opt-out：嵌入表 / 按父记录过滤的子表 / 管理弹窗内表格。
 * - 无稳定 columnPersistenceId 的表一律不启用，不猜页面身份。
 */

import type { UniTableListReturnStateController } from './useUniTableListReturnState'

/** pageKey 唯一来源：trim 后的 columnPersistenceId；空串 / 非字符串一律视为无身份。 */
export function resolveUniTableAutoListReturnPageKey(columnPersistenceId: unknown): string {
  if (typeof columnPersistenceId !== 'string') return ''
  return columnPersistenceId.trim()
}

export type ShouldAutoEnableUniTableListReturnStateArgs = {
  pageKey: string
  hasExplicitController: boolean
  disableListReturnState?: boolean
}

/**
 * 自动启用判定：三个条件缺一不可——
 * 1. 有稳定 pageKey；2. 页面未显式接线（显式 controller 优先，禁止双重写快照）；
 * 3. 页面未显式 opt-out。
 */
export function shouldAutoEnableUniTableListReturnState(
  args: ShouldAutoEnableUniTableListReturnStateArgs,
): boolean {
  if (args.disableListReturnState === true) return false
  if (args.hasExplicitController) return false
  return args.pageKey.length > 0
}

export type ResolveUniTableEffectiveListReturnStateArgs = {
  explicitController: UniTableListReturnStateController | undefined
  autoController: UniTableListReturnStateController
  autoEnabled: boolean
}

/**
 * 生效 controller 唯一出口：显式优先；未显式时仅当自动启用才用内部 controller，
 * 否则返回 undefined（组件内所有读写/恢复/重置对该返回值判空，天然 no-op）。
 */
export function resolveUniTableEffectiveListReturnState(
  args: ResolveUniTableEffectiveListReturnStateArgs,
): UniTableListReturnStateController | undefined {
  if (args.explicitController != null) return args.explicitController
  if (args.autoEnabled) return args.autoController
  return undefined
}

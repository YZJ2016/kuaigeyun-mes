/**
 * 列表返回状态「中央视觉回填」纯函数（spec 273）。
 *
 * 中央返回状态机制恢复的高级搜索请求参数已随请求生效，但高级搜索弹窗的
 * ProForm 是懒挂载的新表单实例，视觉上不回填，用户会误以为条件丢失。
 * 本模块把快照查询映射为可安全 setFieldsValue 的表单值：
 *
 * 契约：
 * - 只回填确属搜索表单的字段（字符串 dataIndex、未 hideInSearch、非 option 列）；
 *   keyword / column_filters / _filterConfig 等请求级参数天然被排除，
 *   除非该字段本身就叫 keyword 且属于搜索表单。
 * - date / dateRange 快照里是 'YYYY-MM-DD' 字符串（snapshot sanitize 已格式化），
 *   必须还原为 dayjs picker 才能展示；非法值整体丢弃，不得脏填。
 * - 其余 valueType（text/select 等）原样拷贝——弹窗 renderFormItem 对它们渲染
 *   文本/选择输入，不得套用日期转换。
 * - 返回 undefined 表示无可填字段，调用方据此跳过 setFieldsValue。
 */

import dayjs from 'dayjs'

export type RestoreSearchableColumnShape = {
  dataIndex?: unknown
  hideInSearch?: unknown
  valueType?: unknown
}

function isEmptyFormValue(value: unknown): boolean {
  return value === undefined || value === null || value === ''
}

function toValidDayjs(value: unknown): dayjs.Dayjs | undefined {
  if (dayjs.isDayjs(value)) return value.isValid() ? value : undefined
  if (typeof value !== 'string' || value.trim() === '') return undefined
  const parsed = dayjs(value)
  return parsed.isValid() ? parsed : undefined
}

/**
 * 与弹窗 getSearchableColumns 同一判定：排除 hideInSearch 与 option 列；
 * 只认字符串 dataIndex（数组 dataIndex 在弹窗里本就无法稳定命名）。
 */
export function resolveSearchableColumnValueTypes(
  columns: ReadonlyArray<RestoreSearchableColumnShape>,
): Map<string, unknown> {
  const fields = new Map<string, unknown>()
  for (const column of columns) {
    if (!column || typeof column !== 'object') continue
    if (column.hideInSearch === true) continue
    if (column.valueType === 'option') continue
    if (typeof column.dataIndex !== 'string' || column.dataIndex === '') continue
    if (!fields.has(column.dataIndex)) {
      fields.set(column.dataIndex, column.valueType)
    }
  }
  return fields
}

export function resolveRestoredSearchFormValues(
  query: Record<string, unknown> | undefined,
  columns: ReadonlyArray<RestoreSearchableColumnShape>,
): Record<string, unknown> | undefined {
  if (!query || typeof query !== 'object' || Array.isArray(query)) return undefined
  const fieldTypes = resolveSearchableColumnValueTypes(columns)
  if (fieldTypes.size === 0) return undefined

  const out: Record<string, unknown> = {}
  for (const [key, value] of Object.entries(query)) {
    if (!fieldTypes.has(key)) continue
    if (isEmptyFormValue(value)) continue
    const valueType = fieldTypes.get(key)

    if (valueType === 'date') {
      const parsed = toValidDayjs(value)
      if (parsed) out[key] = parsed
      continue
    }
    if (valueType === 'dateRange') {
      if (!Array.isArray(value) || value.length !== 2) continue
      const start = toValidDayjs(value[0])
      const end = toValidDayjs(value[1])
      if (start && end) out[key] = [start, end]
      continue
    }
    out[key] = value
  }
  return Object.keys(out).length > 0 ? out : undefined
}

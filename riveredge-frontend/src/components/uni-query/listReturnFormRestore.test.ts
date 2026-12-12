/**
 * spec 273 中央视觉回填聚焦测试：
 * 1. 纯函数 resolveRestoredSearchFormValues：
 *    - 只回填确属搜索表单的字段（hideInSearch / option / 非字符串 dataIndex 一律排除）；
 *    - keyword / column_filters / _filterConfig 等非表单字段不得落入高级表单，
 *      除非该字段本身就叫 keyword 且属于搜索表单；
 *    - date / dateRange 快照字符串还原为 dayjs，非法值丢弃不脏填；
 *    - 无快照或无可填字段时返回 undefined（调用方据此前置跳过）。
 * 2. 静态接线：UniTable 把身份守卫后的 listReturnInitialQuery 经 UniSearch 透传到
 *    QuerySearchModal，弹窗表单 onInit 一次性 setFieldsValue（不得用 initialValues，
 *    否则 resetFields 会把已清空的恢复值重新填回，重置行为倒退）。
 */

import { describe, expect, test } from 'vitest'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import dayjs from 'dayjs'
import { resolveRestoredSearchFormValues } from './listReturnFormRestore'

const COLUMNS = [
  { dataIndex: 'bill_no', valueType: 'text' },
  { dataIndex: 'status', valueType: 'select' },
  { dataIndex: 'biz_date', valueType: 'date' },
  { dataIndex: 'created_at', valueType: 'dateRange' },
  { dataIndex: 'secret_field', valueType: 'text', hideInSearch: true },
  { dataIndex: 'action', valueType: 'option' },
  { dataIndex: ['nested', 'field'], valueType: 'text' },
]

describe('resolveRestoredSearchFormValues 字段归属', () => {
  test('无快照 / 空快照 / 非对象一律不回填', () => {
    expect(resolveRestoredSearchFormValues(undefined, COLUMNS)).toBeUndefined()
    expect(resolveRestoredSearchFormValues({}, COLUMNS)).toBeUndefined()
  })

  test('只回填搜索表单字段：keyword / column_filters / _filterConfig 不落入表单', () => {
    const restored = resolveRestoredSearchFormValues(
      {
        keyword: '模糊词',
        column_filters: '{"status":["draft"]}',
        _filterConfig: { groups: [] },
        bill_no: 'PO001',
        status: 'draft',
      },
      COLUMNS,
    )
    expect(restored).toBeDefined()
    expect(restored?.bill_no).toBe('PO001')
    expect(restored?.status).toBe('draft')
    expect(restored).not.toHaveProperty('keyword')
    expect(restored).not.toHaveProperty('column_filters')
    expect(restored).not.toHaveProperty('_filterConfig')
  })

  test('列本身就叫 keyword 且属于搜索表单时允许回填', () => {
    const restored = resolveRestoredSearchFormValues(
      { keyword: 'abc' },
      [{ dataIndex: 'keyword', valueType: 'text' }],
    )
    expect(restored).toEqual({ keyword: 'abc' })
  })

  test('hideInSearch / option / 非字符串 dataIndex 列排除', () => {
    const restored = resolveRestoredSearchFormValues(
      { secret_field: 'x', action: 'y', bill_no: 'PO001' },
      COLUMNS,
    )
    expect(restored).toEqual({ bill_no: 'PO001' })
  })

  test('空值不进表单（null / undefined / 空串）', () => {
    const restored = resolveRestoredSearchFormValues(
      { bill_no: '', status: null },
      COLUMNS,
    )
    expect(restored).toBeUndefined()
  })
})

describe('resolveRestoredSearchFormValues 日期还原', () => {
  test('date 快照字符串还原为 dayjs 且可展示', () => {
    const restored = resolveRestoredSearchFormValues(
      { biz_date: '2026-03-08' },
      COLUMNS,
    )
    const value = restored?.biz_date
    expect(dayjs.isDayjs(value)).toBe(true)
    expect((value as dayjs.Dayjs).format('YYYY-MM-DD')).toBe('2026-03-08')
  })

  test('dateRange 双端合法才回填；非法或缺端整体丢弃', () => {
    const ok = resolveRestoredSearchFormValues(
      { created_at: ['2026-03-01', '2026-03-31'] },
      COLUMNS,
    )
    const range = ok?.created_at as dayjs.Dayjs[]
    expect(Array.isArray(range)).toBe(true)
    expect(range.map((d) => d.format('YYYY-MM-DD'))).toEqual(['2026-03-01', '2026-03-31'])

    expect(
      resolveRestoredSearchFormValues({ created_at: ['2026-03-01'] }, COLUMNS),
    ).toBeUndefined()
    expect(
      resolveRestoredSearchFormValues({ created_at: ['not-a-date', '2026-03-31'] }, COLUMNS),
    ).toBeUndefined()
    // 单个字符串不是范围，不得塞进范围选择器
    expect(
      resolveRestoredSearchFormValues({ created_at: '2026-03-01' }, COLUMNS),
    ).toBeUndefined()
  })

  test('date 非法字符串丢弃，不脏填 picker', () => {
    expect(
      resolveRestoredSearchFormValues({ biz_date: 'not-a-date' }, COLUMNS),
    ).toBeUndefined()
  })

  test('已是 dayjs 的值原样保留（防御非快照来源）', () => {
    const d = dayjs('2026-01-01')
    const restored = resolveRestoredSearchFormValues({ biz_date: d }, COLUMNS)
    expect(restored?.biz_date).toBe(d)
  })

  test('text/select 等普通字段值原样拷贝，不做日期转换', () => {
    const restored = resolveRestoredSearchFormValues(
      { status: ['draft', 'confirmed'], bill_no: '2026-03-08' },
      COLUMNS,
    )
    expect(restored?.status).toEqual(['draft', 'confirmed'])
    // 文本字段即使内容像日期也不得转成 dayjs
    expect(restored?.bill_no).toBe('2026-03-08')
  })
})

describe('中央视觉回填静态接线', () => {
  const uniTableSource = readFileSync(
    fileURLToPath(new URL('../uni-table/index.tsx', import.meta.url)),
    'utf8',
  )
  const uniSearchSource = readFileSync(
    fileURLToPath(new URL('../uni-search/index.tsx', import.meta.url)),
    'utf8',
  )
  const uniQuerySource = readFileSync(
    fileURLToPath(new URL('./index.tsx', import.meta.url)),
    'utf8',
  )

  test('UniTable 传给高级搜索的是身份守卫后的 listReturnInitialQuery（非裸 searchParamsRef）', () => {
    expect(uniTableSource).toContain('listReturnRestoreQuery: listReturnInitialQuery')
    // 回填值必须来自快照恢复链路，禁止绕过身份守卫直接读 searchParamsRef
    expect(uniTableSource).not.toContain('listReturnRestoreQuery: searchParamsRef.current')
  })

  test('UniSearch 把恢复查询透传进 QuerySearchButton', () => {
    expect(uniSearchSource).toContain('listReturnRestoreQuery')
  })

  test('QuerySearchButton 把恢复查询透传进 QuerySearchModal', () => {
    // 注意避开类型标注 React.FC<QuerySearchModalProps> 的误匹配
    const modalJsxIdx = uniQuerySource.indexOf('<QuerySearchModal\n')
    expect(modalJsxIdx).toBeGreaterThan(-1)
    const modalJsx = uniQuerySource.slice(modalJsxIdx, modalJsxIdx + 800)
    expect(modalJsx).toContain('listReturnRestoreQuery={listReturnRestoreQuery}')
  })

  test('弹窗表单只在 onInit 一次性回填，且不走 initialValues（防 resetFields 复活）', () => {
    expect(uniQuerySource).toContain('resolveRestoredSearchFormValues')
    expect(uniQuerySource).toContain('restoreAppliedRef')
    // ProForm initialValues 会被 resetFields 复原，违背重置契约，禁止使用
    // 注意避开 <ProFormInstance / <ProForm.Item 的误匹配
    const proFormIdx = uniQuerySource.indexOf('<ProForm\n')
    expect(proFormIdx).toBeGreaterThan(-1)
    const proFormOpenTag = uniQuerySource.slice(proFormIdx, uniQuerySource.indexOf('>', proFormIdx) + 1)
    expect(proFormOpenTag).not.toContain('initialValues')
    expect(proFormOpenTag).toContain('onInit=')
  })
})

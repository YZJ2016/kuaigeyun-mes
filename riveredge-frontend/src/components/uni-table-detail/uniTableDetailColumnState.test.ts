import { describe, expect, test } from 'vitest'
import { applyColumnsStateToAntdColumns } from './uniTableDetailColumnState'

describe('applyColumnsStateToAntdColumns', () => {
  test('只有 dataIndex、没有显式 key 的明细列取消勾选后隐藏', () => {
    const columns = [
      { title: '物料', dataIndex: 'material' },
      { title: '规格', dataIndex: 'specification' },
      { title: '备注', dataIndex: 'line_notes' },
    ] as any

    const visible = applyColumnsStateToAntdColumns(columns, {
      specification: { show: false },
    })

    expect(visible.map((col: any) => col.dataIndex)).toEqual(['material', 'line_notes'])
  })

  test('数组 dataIndex 与 ProTable 列设置 key 规则一致', () => {
    const columns = [
      { title: '物料', dataIndex: ['material', 'name'] },
      { title: '数量', dataIndex: 'quantity' },
    ] as any

    const visible = applyColumnsStateToAntdColumns(columns, {
      'material-name': { show: false },
    })

    expect(visible.map((col: any) => col.dataIndex)).toEqual(['quantity'])
  })
})

import { describe, expect, it } from 'vitest'
import {
  projectUnfinishedWorkOrderTree,
  unfinishedWorkOrderTreeQuantity,
} from './workOrderInProgressTree'

describe('projectUnfinishedWorkOrderTree', () => {
  it('preserves the backend split hierarchy and filters terminal leaf rows without duplication', () => {
    const tree = [
      {
        id: 1,
        code: 'WO-1',
        row_kind: 'work_order',
        status: 'split',
        quantity: 100,
        split_remaining_quantity: 20,
        children: [
          { id: 2, code: 'WO-1-001', row_kind: 'split', status: 'in_progress', quantity: 40 },
          { id: 3, code: 'WO-1-002', row_kind: 'split', status: 'completed', quantity: 40 },
        ],
      },
    ]

    const projected = projectUnfinishedWorkOrderTree(tree)

    expect(projected).toHaveLength(1)
    expect(projected[0].id).toBe(1)
    expect((projected[0].children ?? []).map((row) => row.id)).toEqual([2])
    expect(unfinishedWorkOrderTreeQuantity(projected[0])).toBe(60)
  })

  it('keeps a split container when it only has unfinished descendants and drops empty terminal containers', () => {
    const withLeaf = projectUnfinishedWorkOrderTree([
      {
        id: 1,
        row_kind: 'work_order',
        status: 'split',
        quantity: 100,
        split_remaining_quantity: 0,
        children: [{ id: 2, row_kind: 'split', status: 'released', quantity: 100 }],
      },
    ])
    const terminal = projectUnfinishedWorkOrderTree([
      {
        id: 3,
        row_kind: 'work_order',
        status: 'split',
        quantity: 100,
        split_remaining_quantity: 0,
        children: [{ id: 4, row_kind: 'split', status: 'cancelled', quantity: 100 }],
      },
    ])

    expect(withLeaf).toHaveLength(1)
    expect(withLeaf[0].children?.map((row) => row.id)).toEqual([2])
    expect(unfinishedWorkOrderTreeQuantity(withLeaf[0])).toBe(100)
    expect(terminal).toEqual([])
  })

  it('transparently lifts grouped work orders instead of dropping the group subtree', () => {
    const projected = projectUnfinishedWorkOrderTree([
      {
        id: -9,
        row_kind: 'work_order_group',
        status: '',
        children: [
          {
            id: 10,
            row_kind: 'work_order',
            status: 'released',
            quantity: 5,
            children: [{ id: 11, row_kind: 'split', status: 'in_progress', quantity: 2 }],
          },
        ],
      },
    ] as any)

    expect(projected.map((row) => row.id)).toEqual([10])
    expect(projected[0].children?.map((row) => row.id)).toEqual([11])
  })

  it('lifts BOM child work orders out of the parent so product and order grouping use their own row', () => {
    const projected = projectUnfinishedWorkOrderTree([
      {
        id: 20,
        row_kind: 'work_order',
        status: 'in_progress',
        quantity: 8,
        children: [
          {
            id: 21,
            row_kind: 'work_order',
            status: 'released',
            quantity: 3,
            bom_parent_work_order_id: 20,
          },
        ],
      },
    ] as any)

    expect(projected.map((row) => row.id)).toEqual([20, 21])
    expect(projected[0].children).toBeUndefined()
  })
})

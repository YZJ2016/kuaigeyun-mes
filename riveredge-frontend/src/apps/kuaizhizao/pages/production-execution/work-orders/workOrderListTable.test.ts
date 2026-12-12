import { QueryClient } from '@tanstack/react-query'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { workOrderApi } from '../../../services/production'
import {
  buildWorkOrderListUniTableQueryKey,
  fetchAllUnfinishedWorkOrderTree,
  fetchWorkOrderListForTable,
  patchWorkOrderReadinessInListCaches,
  WORK_ORDER_LIST_DEFAULT_SORT,
  WORK_ORDER_LIST_UNITABLE_QUERY_KEY,
} from './workOrderListTable'

afterEach(() => {
  vi.restoreAllMocks()
})

describe('buildWorkOrderListUniTableQueryKey', () => {
  it('matches the UniTable TanStack serialized request key shape', () => {
    expect(buildWorkOrderListUniTableQueryKey(1, 20, WORK_ORDER_LIST_DEFAULT_SORT, {}, {})).toEqual([
      'uniTable',
      'kuaizhizao',
      'work-orders',
      'list',
      '{"current":1,"pageSize":20}',
      '{}',
      '{}',
      '{}',
    ])
  })
})

describe('patchWorkOrderReadinessInListCaches', () => {
  it('patches only the exact work-order row inside nested list cache trees', () => {
    const queryClient = new QueryClient()
    const queryKey = [
      ...WORK_ORDER_LIST_UNITABLE_QUERY_KEY,
      '{"current":1,"pageSize":20}',
      '{}',
      '{}',
      '{}',
    ]
    queryClient.setQueryData(queryKey, {
      success: true,
      total: 1,
      data: [
        {
          id: 1,
          row_kind: 'work_order',
          readiness_rate: 20,
          children: [
            { id: 2, row_kind: 'split', readiness_rate: 30 },
            { id: 3, row_kind: 'rework', readiness_rate: 40 },
          ],
        },
      ],
    })

    expect(patchWorkOrderReadinessInListCaches(queryClient, 2, 88)).toBe(true)

    const cached = queryClient.getQueryData(queryKey) as any
    expect(cached.data[0].readiness_rate).toBe(20)
    expect(cached.data[0].children[0].readiness_rate).toBe(88)
    expect(cached.data[0].children[1].readiness_rate).toBe(40)
    expect(patchWorkOrderReadinessInListCaches(queryClient, 999, 50)).toBe(false)
  })
})

describe('fetchAllUnfinishedWorkOrderTree', () => {
  it('uses the unfinished server filter and continues through the terminal page', async () => {
    const firstPage = Array.from({ length: 1000 }, (_, index) => ({ id: index + 1 }))
    const listSpy = vi
      .spyOn(workOrderApi, 'list')
      .mockResolvedValueOnce({ data: firstPage, total: 1001, success: true })
      .mockResolvedValueOnce({ data: [{ id: 1001 }], total: 1001, success: true })

    const rows = await fetchAllUnfinishedWorkOrderTree()

    expect(rows).toHaveLength(1001)
    expect(listSpy).toHaveBeenCalledTimes(2)
    expect(listSpy.mock.calls[0][0]).toMatchObject({
      skip: 0,
      limit: 1000,
      unfinished_only: true,
      include_readiness: false,
      include_scores: false,
      include_operation_steps: false,
      include_downstream_push_progress: false,
    })
    expect(listSpy.mock.calls[1][0]).toMatchObject({ skip: 1000, limit: 1000 })
  })
})

describe('fetchWorkOrderListForTable', () => {
  it('keeps display and prefetch field flags explicit in the list API request', async () => {
    const listSpy = vi.spyOn(workOrderApi, 'list').mockResolvedValue({
      data: [],
      total: 0,
      success: true,
    })

    await fetchWorkOrderListForTable(
      { current: 2, pageSize: 20 },
      WORK_ORDER_LIST_DEFAULT_SORT,
      {},
      {},
      {
        include_readiness: true,
        include_downstream_push_progress: true,
        include_operation_steps: true,
        persistSnapshot: false,
      },
    )

    expect(listSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        skip: 20,
        limit: 20,
        include_readiness: true,
        include_scores: false,
        include_operation_steps: true,
        include_downstream_push_progress: true,
      }),
    )
  })
})

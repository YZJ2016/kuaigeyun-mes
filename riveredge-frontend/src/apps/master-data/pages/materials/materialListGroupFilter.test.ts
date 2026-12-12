import { beforeEach, describe, expect, test } from 'vitest'
import {
  MATERIAL_LIST_RETURN_PAGE_KEY,
  normalizeMaterialListGroupFilterId,
  persistMaterialListBrowseSnapshot,
  persistMaterialListGroupFilter,
  readMaterialListBrowseSnapshot,
  readPersistedMaterialListGroupFilter,
  resolveRestoreGroupIdAfterMaterialSave,
  shouldApplyRestoredGroupSelection,
} from './materialListGroupFilter'
import { clearUniTableListQuerySnapshot } from '../../../../components/uni-table/listReturnStateStorage'

class MemoryStorage {
  private values = new Map<string, string>()

  getItem(key: string): string | null {
    return this.values.get(key) ?? null
  }

  setItem(key: string, value: string): void {
    this.values.set(key, String(value))
  }

  removeItem(key: string): void {
    this.values.delete(key)
  }

  clear(): void {
    this.values.clear()
  }

  key(index: number): string | null {
    return Array.from(this.values.keys())[index] ?? null
  }

  get length(): number {
    return this.values.size
  }
}

function makeToken(payload: Record<string, unknown>): string {
  const body = Buffer.from(JSON.stringify(payload), 'utf8').toString('base64url')
  return `header.${body}.signature`
}

beforeEach(() => {
  const local = new MemoryStorage()
  const session = new MemoryStorage()
  Object.defineProperty(globalThis, 'localStorage', { value: local, configurable: true })
  Object.defineProperty(globalThis, 'sessionStorage', { value: session, configurable: true })
  localStorage.setItem('token', makeToken({ sub: 42, tenant_id: 7 }))
  localStorage.setItem('tenant_id', '7')
})

describe('materialListGroupFilter 纯函数', () => {
  test('分组 ID 归一化', () => {
    expect(normalizeMaterialListGroupFilterId(undefined)).toBeUndefined()
    expect(normalizeMaterialListGroupFilterId(null)).toBeNull()
    expect(normalizeMaterialListGroupFilterId('all')).toBeNull()
    expect(normalizeMaterialListGroupFilterId('no-group')).toBe(-1)
    expect(normalizeMaterialListGroupFilterId(12)).toBe(12)
    expect(normalizeMaterialListGroupFilterId('0')).toBeUndefined()
  })

  test('保存后恢复分组规则', () => {
    expect(
      resolveRestoreGroupIdAfterMaterialSave({
        isCreatePage: false,
        entryGroupId: 5,
        previousGroupId: 5,
        savedGroupId: 5,
      }),
    ).toBe(5)
    expect(
      resolveRestoreGroupIdAfterMaterialSave({
        isCreatePage: false,
        entryGroupId: 5,
        previousGroupId: 5,
        savedGroupId: 9,
      }),
    ).toBe(9)
    expect(
      resolveRestoreGroupIdAfterMaterialSave({
        isCreatePage: true,
        entryGroupId: 5,
        savedGroupId: null,
      }),
    ).toBe(5)
    expect(
      resolveRestoreGroupIdAfterMaterialSave({
        isCreatePage: false,
        entryGroupId: undefined,
        previousGroupId: 1,
        savedGroupId: 1,
      }),
    ).toBeNull()
  })

  test('只有具体分组可覆盖树选中', () => {
    expect(shouldApplyRestoredGroupSelection(undefined)).toBe(false)
    expect(shouldApplyRestoredGroupSelection(null)).toBe(false)
    expect(shouldApplyRestoredGroupSelection(-1)).toBe(true)
    expect(shouldApplyRestoredGroupSelection(8)).toBe(true)
  })
})

describe('materialListGroupFilter 共享存储适配', () => {
  test('查询快照与分组偏好分别读写并可合成返回快照', () => {
    persistMaterialListBrowseSnapshot({
      groupId: 8,
      page: 3,
      query: { keyword: 'abc', empty: '' },
    })

    expect(readPersistedMaterialListGroupFilter()).toBe(8)
    expect(readMaterialListBrowseSnapshot()).toEqual({
      groupId: 8,
      page: 3,
      query: { keyword: 'abc' },
    })
  })

  test('清除查询快照不会清除分组偏好', () => {
    persistMaterialListBrowseSnapshot({
      groupId: -1,
      page: 2,
      query: { keyword: 'abc' },
    })

    clearUniTableListQuerySnapshot(MATERIAL_LIST_RETURN_PAGE_KEY)

    expect(readPersistedMaterialListGroupFilter()).toBe(-1)
    expect(readMaterialListBrowseSnapshot()).toEqual({
      groupId: -1,
      page: 1,
      query: undefined,
    })
  })

  test('单独写分组偏好不重写查询快照', () => {
    persistMaterialListBrowseSnapshot({
      groupId: 8,
      page: 3,
      query: { keyword: 'abc' },
    })
    persistMaterialListGroupFilter(9)

    expect(readMaterialListBrowseSnapshot()).toEqual({
      groupId: 9,
      page: 3,
      query: { keyword: 'abc' },
    })
  })
})

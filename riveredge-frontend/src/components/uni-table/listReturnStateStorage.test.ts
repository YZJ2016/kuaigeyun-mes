import { beforeEach, describe, expect, test } from 'vitest'
import {
  UniTableListReturnStateStorageError,
  buildUniTableListReturnStorageKey,
  clearUniTableListQuerySnapshot,
  readUniTableListQuerySnapshot,
  resolveUniTableListReturnIdentity,
  sanitizeUniTableListQuery,
  writeUniTableListQuerySnapshot,
} from './listReturnStateStorage'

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

function installStorage() {
  const local = new MemoryStorage()
  const session = new MemoryStorage()
  Object.defineProperty(globalThis, 'localStorage', { value: local, configurable: true })
  Object.defineProperty(globalThis, 'sessionStorage', { value: session, configurable: true })
  return { local, session }
}

function signIn(userId: number, tenantId: number, organizationId = tenantId) {
  localStorage.setItem('token', makeToken({ sub: userId, tenant_id: tenantId }))
  localStorage.setItem('tenant_id', String(organizationId))
}

let localStorageMock: MemoryStorage
let sessionStorageMock: MemoryStorage

beforeEach(() => {
  const storage = installStorage()
  localStorageMock = storage.local
  sessionStorageMock = storage.session
})

describe('sanitizeUniTableListQuery', () => {
  test('只保留可序列化的查询纯值', () => {
    expect(
      sanitizeUniTableListQuery({
        keyword: 'abc',
        empty: '',
        zero: 0,
        enabled: false,
        range: [{ format: () => '2026-01-01' }, { format: () => '2026-01-31' }],
        plainObject: { nested: true },
        list: [1, '', null, 'x'],
      }),
    ).toEqual({
      keyword: 'abc',
      zero: 0,
      enabled: false,
      range: ['2026-01-01', '2026-01-31'],
      list: [1, 'x'],
    })
  })
})

describe('UniTable list return storage', () => {
  test('查询快照可写入并读回', () => {
    signIn(42, 7)
    writeUniTableListQuerySnapshot('apps.demo.list', 2, {
      keyword: 'abc',
      status: 'draft',
    })

    expect(readUniTableListQuerySnapshot('apps.demo.list')).toEqual({
      page: 2,
      query: { keyword: 'abc', status: 'draft' },
    })
  })

  test('租户、组织、用户和页面身份共同隔离', () => {
    signIn(42, 7)
    const baseIdentity = resolveUniTableListReturnIdentity('apps.demo.list')
    const baseKey = buildUniTableListReturnStorageKey(baseIdentity, 'querySnapshot')

    expect(baseKey).toContain('tenant%3A7')
    expect(baseKey).toContain('org%3A7')
    expect(baseKey).toContain('user%3A42')
    expect(baseKey).toContain('apps.demo.list')

    writeUniTableListQuerySnapshot('apps.demo.list', 3, { keyword: 'abc' })

    signIn(42, 8)
    expect(readUniTableListQuerySnapshot('apps.demo.list')).toBeUndefined()

    signIn(43, 7)
    expect(readUniTableListQuerySnapshot('apps.demo.list')).toBeUndefined()

    signIn(42, 7, 8)
    expect(readUniTableListQuerySnapshot('apps.demo.list')).toBeUndefined()

    signIn(42, 7)
    expect(readUniTableListQuerySnapshot('apps.demo.list:2')).toBeUndefined()
    expect(readUniTableListQuerySnapshot('apps.demo.list')).toEqual({
      page: 3,
      query: { keyword: 'abc' },
    })
  })

  test('损坏 JSON 或无效结构作为读失败抛出，不静默当作无快照', () => {
    signIn(42, 7)
    const key = buildUniTableListReturnStorageKey(
      resolveUniTableListReturnIdentity('apps.demo.list'),
      'querySnapshot',
    )
    sessionStorageMock.setItem(key, '{broken')
    expect(() => readUniTableListQuerySnapshot('apps.demo.list')).toThrow(
      UniTableListReturnStateStorageError,
    )

    sessionStorageMock.setItem(key, JSON.stringify({ version: 1, page: 0, query: {} }))
    expect(() => readUniTableListQuerySnapshot('apps.demo.list')).toThrow(
      UniTableListReturnStateStorageError,
    )
  })

  test('清除只移除查询快照通道', () => {
    signIn(42, 7)
    writeUniTableListQuerySnapshot('apps.demo.list', 2, { keyword: 'abc' })
    clearUniTableListQuerySnapshot('apps.demo.list')
    expect(readUniTableListQuerySnapshot('apps.demo.list')).toBeUndefined()
    expect(localStorageMock.getItem('token')).toBeTruthy()
    expect(sessionStorageMock.length).toBe(0)
  })

  test('缺少用户身份时拒绝读写，不落共享键', () => {
    localStorage.setItem('tenant_id', '7')
    expect(() => writeUniTableListQuerySnapshot('apps.demo.list', 1, {})).toThrow(
      UniTableListReturnStateStorageError,
    )
    expect(sessionStorageMock.length).toBe(0)
  })

  test('底层写入失败包装为带 operation 的存储错误', () => {
    signIn(42, 7)
    sessionStorageMock.setItem = () => {
      throw new Error('quota')
    }

    try {
      writeUniTableListQuerySnapshot('apps.demo.list', 1, {})
      expect.unreachable()
    } catch (error) {
      expect(error).toBeInstanceOf(UniTableListReturnStateStorageError)
      expect((error as UniTableListReturnStateStorageError).operation).toBe('write')
    }
  })
})

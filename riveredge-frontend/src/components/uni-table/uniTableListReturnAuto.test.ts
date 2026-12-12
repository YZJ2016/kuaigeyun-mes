/**
 * spec 273 中央下沉聚焦测试：
 * 1. 纯判定：显式优先 / opt-out / 无身份不启用 / pageKey=trim(cpid)。
 * 2. hook 行为（react-dom/server 渲染捕获 controller）：自动 controller 的首帧读、
 *    写快照、clearQuerySnapshot 只清查询通道；enabled=false 时读写全 no-op。
 * 3. index.tsx 静态接线：hook 无条件调用、requestRuntimeRef 与 reset 全部走
 *    effective controller、裸 prop 不再被消费。
 */

import { beforeEach, describe, expect, test } from 'vitest'
import React from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import {
  resolveUniTableAutoListReturnPageKey,
  resolveUniTableEffectiveListReturnState,
  shouldAutoEnableUniTableListReturnState,
} from './uniTableListReturnAuto'
import {
  useUniTableListReturnState,
  type UniTableListReturnStateController,
} from './useUniTableListReturnState'
import {
  buildUniTableListReturnStorageKey,
  readUniTableListQuerySnapshot,
  resolveUniTableListReturnIdentity,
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

let sessionStorageMock: MemoryStorage

beforeEach(() => {
  const storage = installStorage()
  sessionStorageMock = storage.session
  signIn(42, 7)
})

/** 用 react-dom/server 执行一次函数组件，捕获 hook 返回的 controller（useState 初始化在 SSR 中会执行） */
function captureController(options: {
  pageKey: string
  enabled?: boolean
}): UniTableListReturnStateController {
  const box: { controller?: UniTableListReturnStateController } = {}
  function Probe() {
    box.controller = useUniTableListReturnState(options)
    return null
  }
  renderToStaticMarkup(React.createElement(Probe))
  if (!box.controller) throw new Error('controller 未被捕获')
  return box.controller
}

const CPID = 'apps.kuaizhizao.pages.demo.auto-list'

describe('uniTableListReturnAuto 纯判定', () => {
  test('pageKey 等于 trim 后的 columnPersistenceId；非字符串/空白一律无身份', () => {
    expect(resolveUniTableAutoListReturnPageKey('  apps.demo.list  ')).toBe('apps.demo.list')
    expect(resolveUniTableAutoListReturnPageKey('apps.demo.list')).toBe('apps.demo.list')
    expect(resolveUniTableAutoListReturnPageKey('')).toBe('')
    expect(resolveUniTableAutoListReturnPageKey('   ')).toBe('')
    expect(resolveUniTableAutoListReturnPageKey(undefined)).toBe('')
    expect(resolveUniTableAutoListReturnPageKey(null)).toBe('')
    expect(resolveUniTableAutoListReturnPageKey(123)).toBe('')
  })

  test('有稳定身份且未显式接线、未 opt-out 时自动启用', () => {
    expect(
      shouldAutoEnableUniTableListReturnState({
        pageKey: CPID,
        hasExplicitController: false,
        disableListReturnState: false,
      }),
    ).toBe(true)
  })

  test('显式 controller 存在时自动启用被抑制（禁止双重写快照）', () => {
    expect(
      shouldAutoEnableUniTableListReturnState({
        pageKey: CPID,
        hasExplicitController: true,
        disableListReturnState: false,
      }),
    ).toBe(false)
  })

  test('disableListReturnState opt-out 时自动启用被抑制', () => {
    expect(
      shouldAutoEnableUniTableListReturnState({
        pageKey: CPID,
        hasExplicitController: false,
        disableListReturnState: true,
      }),
    ).toBe(false)
  })

  test('无稳定身份（空 pageKey）不启用', () => {
    expect(
      shouldAutoEnableUniTableListReturnState({
        pageKey: '',
        hasExplicitController: false,
        disableListReturnState: false,
      }),
    ).toBe(false)
  })

  test('生效 controller：显式优先，自动兜底，两者皆无则 undefined', () => {
    const explicit = { pageKey: 'explicit' } as UniTableListReturnStateController
    const auto = { pageKey: 'auto' } as UniTableListReturnStateController
    expect(
      resolveUniTableEffectiveListReturnState({
        explicitController: explicit,
        autoController: auto,
        autoEnabled: true,
      }),
    ).toBe(explicit)
    expect(
      resolveUniTableEffectiveListReturnState({
        explicitController: undefined,
        autoController: auto,
        autoEnabled: true,
      }),
    ).toBe(auto)
    expect(
      resolveUniTableEffectiveListReturnState({
        explicitController: undefined,
        autoController: auto,
        autoEnabled: false,
      }),
    ).toBeUndefined()
  })
})

describe('自动创建的 controller（与 UniTable 中央下沉同一 hook）', () => {
  test('首帧挂载读取快照：页码与 keyword 可直接用于恢复', () => {
    writeUniTableListQuerySnapshot(CPID, 3, { keyword: 'abc', status: 'draft' })
    const controller = captureController({ pageKey: CPID, enabled: true })

    expect(controller.enabled).toBe(true)
    expect(controller.getPage()).toBe(3)
    expect(controller.getKeyword()).toBe('abc')
    expect(controller.getSnapshot()).toEqual({
      page: 3,
      query: { keyword: 'abc', status: 'draft' },
    })
  })

  test('写快照后 getSnapshot 同步更新（表不重挂时返回恢复仍能读到最新值）', () => {
    const controller = captureController({ pageKey: CPID, enabled: true })
    expect(controller.getSnapshot()).toBeUndefined()

    controller.writeQuerySnapshot(2, { keyword: 'x' })
    expect(controller.getPage()).toBe(2)
    expect(controller.getKeyword()).toBe('x')
    expect(readUniTableListQuerySnapshot(CPID)).toEqual({ page: 2, query: { keyword: 'x' } })
  })

  test('clearQuerySnapshot 只清查询通道：groupPreference 不随搜索重置被清', () => {
    writeUniTableListQuerySnapshot(CPID, 4, { keyword: 'abc' })
    const controller = captureController({ pageKey: CPID, enabled: true })
    controller.writeGroupPreference({ groupKey: 'materials-tree' })

    controller.clearQuerySnapshot()

    expect(readUniTableListQuerySnapshot(CPID)).toBeUndefined()
    expect(controller.getSnapshot()).toBeUndefined()
    const group = controller.readGroupPreference<{ groupKey: string }>()
    expect(group).toEqual({ found: true, value: { groupKey: 'materials-tree' } })
    // 存储层仅剩 groupPreference 一条
    expect(sessionStorageMock.length).toBe(1)
  })

  test('opt-out（enabled=false）：不读首帧、不写、不清，全 no-op', () => {
    writeUniTableListQuerySnapshot(CPID, 5, { keyword: 'abc' })
    const before = sessionStorageMock.length
    const controller = captureController({ pageKey: CPID, enabled: false })

    expect(controller.enabled).toBe(false)
    expect(controller.getSnapshot()).toBeUndefined()
    expect(controller.getPage()).toBe(1)
    expect(controller.getKeyword()).toBe('')

    controller.writeQuerySnapshot(9, { keyword: 'should-not-write' })
    controller.writeGroupPreference({ x: 1 })
    controller.clearQuerySnapshot()
    controller.clearGroupPreference()

    // 既有快照原样保留，长度不变：没有任何读写发生
    expect(sessionStorageMock.length).toBe(before)
    expect(readUniTableListQuerySnapshot(CPID)).toEqual({ page: 5, query: { keyword: 'abc' } })
    expect(controller.readGroupPreference().found).toBe(false)
  })

  test('空 pageKey：即使 enabled=true 也全 no-op（无身份不启用）', () => {
    const controller = captureController({ pageKey: '', enabled: true })
    expect(controller.enabled).toBe(false)
    controller.writeQuerySnapshot(2, { keyword: 'x' })
    expect(sessionStorageMock.length).toBe(0)
  })

  test('快照身份键包含页面身份：cpid trim 后与存储键一致', () => {
    const identity = resolveUniTableListReturnIdentity(CPID)
    const key = buildUniTableListReturnStorageKey(identity, 'querySnapshot')
    expect(key).toContain(encodeURIComponent(CPID))
  })
})

describe('index.tsx 中央下沉静态接线', () => {
  const source = readFileSync(
    fileURLToPath(new URL('./index.tsx', import.meta.url)),
    'utf8',
  )

  test('hook 无条件调用且位于组件顶层流程（不在 if/三元/&& 内）', () => {
    const callIdx = source.indexOf('useUniTableListReturnState({')
    expect(callIdx).toBeGreaterThan(-1)
    // 截取调用前 300 字符：不得出现未闭合的条件分支把调用包进去
    const before = source.slice(Math.max(0, callIdx - 300), callIdx)
    expect(before).not.toMatch(/if\s*\([^)]*\)\s*\{\s*$/)
    expect(before).not.toMatch(/&&\s*$/)
    expect(before).not.toMatch(/\?\s*$/)
    // 自动启用判定三项输入齐备
    expect(source).toContain('hasExplicitController: listReturnState != null')
    expect(source).toContain('disableListReturnState,')
    expect(source).toContain('resolveUniTableAutoListReturnPageKey(columnPersistenceId)')
  })

  test('生效 controller 由纯函数出口唯一解析', () => {
    expect(source).toContain('resolveUniTableEffectiveListReturnState({')
    expect(source).toContain('explicitController: listReturnState')
    expect(source).toContain('autoEnabled: autoListReturnEnabled')
  })

  test('requestRuntimeRef 同步携带 effective controller（useRef 初始化 + 每帧赋值两处）', () => {
    const occurrences = source.split('listReturnState: effectiveListReturnState').length - 1
    expect(occurrences).toBe(2)
  })

  test('reset 清空逻辑走 effective controller 且依赖数组同步', () => {
    expect(source).toContain('if (effectiveListReturnState?.enabled)')
    expect(source).toContain('effectiveListReturnState.clearQuerySnapshot()')
    expect(source).toContain('effectiveListReturnState.reportError(error)')
    expect(source).toContain(
      '[effectiveListReturnState, onSearchReset, reloadAndRestWithTanstackCacheBust, searchResetSeed]',
    )
  })

  test('首帧恢复（查询/keyword）走 effective controller', () => {
    expect(source).toContain('effectiveListReturnState.getSnapshot()')
    expect(source).toContain('effectiveListReturnState.getKeyword()')
  })

  test('裸 prop listReturnState 不再被直接消费（除身份解析输入外）', () => {
    // 直接对裸 prop 的方法调用一律禁止；effective/live 结尾的同名后缀不算违规
    const bareCall = source.match(/(?<![A-Za-z0-9_])listReturnState\.(getSnapshot|getKeyword|getPage|clearQuerySnapshot|writeQuerySnapshot|readQuerySnapshot|reportError|writeGroupPreference|readGroupPreference|clearGroupPreference)/)
    expect(bareCall).toBeNull()
    const bareOptional = source.match(/(?<![A-Za-z0-9_])listReturnState\?\./)
    expect(bareOptional).toBeNull()
  })

  test('disableListReturnState 已声明为公开 prop 并参与自动启用判定', () => {
    expect(source).toContain('disableListReturnState?: boolean')
    expect(source).toContain('disableListReturnState = false')
  })

  test('动态 columnPersistenceId 变化时 UniTable 以外层 key 重挂核心表格', () => {
    expect(source).toContain('function UniTableCore<')
    expect(source).toContain('export function UniTable<')
    expect(source).toContain('const listIdentityKey = resolveUniTableAutoListReturnPageKey(props.columnPersistenceId)')
    expect(source).toContain('<UniTableCore key={listIdentityKey || undefined} {...props} />')
  })
})

describe('useUniTableListReturnState 动态 pageKey 防串（静态接线）', () => {
  const hookSource = readFileSync(
    fileURLToPath(new URL('./useUniTableListReturnState.ts', import.meta.url)),
    'utf8',
  )

  test('getSnapshot/getPage/getKeyword 在 key 不匹配时不得提供上一身份快照', () => {
    expect(hookSource).toContain('snapshotKeyRef.current !== pageKeyRef.current')
    // 三个读取口全部带 key 一致性判断
    const guards = hookSource.split('snapshotKeyRef.current === pageKeyRef.current').length - 1
    expect(guards).toBeGreaterThanOrEqual(2)
  })

  test('pageKey 切换后由 effect 重读当前身份；写/清/读均同步 snapshotKeyRef', () => {
    expect(hookSource).toContain('useEffect(')
    expect(hookSource).toContain('snapshotKeyRef.current = pageKey')
    const writes = hookSource.split('snapshotKeyRef.current = pageKey').length - 1
    // effect 重读 + readQuerySnapshot + writeQuerySnapshot + clearQuerySnapshot
    expect(writes).toBeGreaterThanOrEqual(4)
  })
})

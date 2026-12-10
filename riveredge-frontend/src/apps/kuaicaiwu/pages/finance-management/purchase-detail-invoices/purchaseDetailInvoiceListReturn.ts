/**
 * 采购明细发票列表返回：页码和查询条件写在 sessionStorage。
 * 详情是另一路由，列表会卸载；详情返回不带 location.state，所以不能只靠 lastListParamsRef。
 */

const STORAGE_KEY = 'apps.kuaicaiwu.purchase-detail-invoices.listReturn'

export type PurchaseDetailInvoiceListReturn = {
  page: number
  query?: Record<string, unknown>
}

export function normalizeListPage(value: unknown): number | undefined {
  const n = typeof value === 'number' ? value : typeof value === 'string' && value.trim() !== '' ? Number(value) : NaN
  if (!Number.isInteger(n) || n < 1) return undefined
  return n
}

function sanitizeQueryValue(value: unknown): unknown {
  if (value == null || value === '') return undefined
  if (typeof value === 'string' || typeof value === 'boolean') return value
  if (typeof value === 'number') return Number.isFinite(value) ? value : undefined
  if (Array.isArray(value)) {
    const items = value
      .map((item) => sanitizeQueryValue(item))
      .filter((item) => item !== undefined)
    return items.length > 0 ? items : undefined
  }
  if (typeof value === 'object') {
    const record = value as { format?: (pattern: string) => string }
    if (typeof record.format === 'function') {
      const text = record.format('YYYY-MM-DD')
      return text || undefined
    }
  }
  return undefined
}

export function sanitizeListQuery(value: unknown): Record<string, unknown> | undefined {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return undefined
  const out: Record<string, unknown> = {}
  for (const [key, raw] of Object.entries(value as Record<string, unknown>)) {
    const next = sanitizeQueryValue(raw)
    if (next !== undefined) out[key] = next
  }
  return Object.keys(out).length > 0 ? out : undefined
}

export function listReturnKeyword(query: Record<string, unknown> | undefined): string {
  const raw = query?.keyword
  return typeof raw === 'string' ? raw.trim() : ''
}

/** 已对齐返回 null；否则返回应 replace 的地址，模糊搜索框才能读到 keyword。 */
export function nextListKeywordLocation(pathname: string, search: string, keyword: string): string | null {
  const params = new URLSearchParams(search.startsWith('?') ? search.slice(1) : search)
  const current = (params.get('keyword') || '').trim()
  if (current === keyword) return null
  if (keyword) params.set('keyword', keyword)
  else params.delete('keyword')
  const next = params.toString()
  return next ? `${pathname}?${next}` : pathname
}

export class PurchaseDetailInvoiceListReturnStorageError extends Error {
  readonly operation: 'read' | 'write'
  readonly reason: unknown

  constructor(operation: 'read' | 'write', reason: unknown) {
    super(
      operation === 'write'
        ? 'purchase-detail-invoice-list-return-write-failed'
        : 'purchase-detail-invoice-list-return-read-failed',
    )
    this.name = 'PurchaseDetailInvoiceListReturnStorageError'
    this.operation = operation
    this.reason = reason
  }
}

export function readPurchaseDetailInvoiceListReturn(): PurchaseDetailInvoiceListReturn | undefined {
  let raw: string | null
  try {
    raw = sessionStorage.getItem(STORAGE_KEY)
  } catch (error) {
    throw new PurchaseDetailInvoiceListReturnStorageError('read', error)
  }
  if (raw == null || raw === '') return undefined
  let parsed: unknown
  try {
    parsed = JSON.parse(raw) as unknown
  } catch (error) {
    throw new PurchaseDetailInvoiceListReturnStorageError('read', error)
  }
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return undefined
  const record = parsed as Record<string, unknown>
  return {
    page: normalizeListPage(record.page) ?? 1,
    query: sanitizeListQuery(record.query),
  }
}

export function persistPurchaseDetailInvoiceListReturn(page: number, query: unknown): void {
  const payload: Record<string, unknown> = {
    page: normalizeListPage(page) ?? 1,
  }
  const sanitized = sanitizeListQuery(query)
  if (sanitized) payload.query = sanitized
  try {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(payload))
  } catch (error) {
    throw new PurchaseDetailInvoiceListReturnStorageError('write', error)
  }
}

/** 系统配置与个人中心列表：不超过该条数时排序已加载全量，超过则只排当前页。 */
export const LIST_SORT_FULL_SET_MAX = 200;

export type ColumnSortOrder = 'ascend' | 'descend';

export function shouldSortFullLoadedSet(total: number): boolean {
  return total <= LIST_SORT_FULL_SET_MAX;
}

export function activeColumnSort(
  sort: Record<string, ColumnSortOrder | null | undefined> | null | undefined,
): { columnKey: string; order: ColumnSortOrder } | null {
  if (!sort) return null;
  for (const [columnKey, order] of Object.entries(sort)) {
    if (order === 'ascend' || order === 'descend') {
      return { columnKey, order };
    }
  }
  return null;
}

/** 只有 null 和 undefined 是缺失值。0、false、录入的空字符串都是已有值。 */
function isMissingSortValue(value: unknown): boolean {
  return value === null || value === undefined;
}

/**
 * 升序比较：两个缺失值相等，缺失值排在全部已有值之后。
 * 降序由 sortLoadedRows 或表格对这个结果取反，不在这里再写一套方向。
 */
function compareWithMissingLast(
  a: unknown,
  b: unknown,
  comparePresent: (left: unknown, right: unknown) => number,
): number {
  const aMissing = isMissingSortValue(a);
  const bMissing = isMissingSortValue(b);
  if (aMissing && bMissing) return 0;
  if (aMissing) return 1;
  if (bMissing) return -1;
  return comparePresent(a, b);
}

export function compareText(a: unknown, b: unknown): number {
  return compareWithMissingLast(a, b, (left, right) =>
    String(left).localeCompare(String(right), 'zh-CN', { numeric: true, sensitivity: 'base' }),
  );
}

/** 空白字符串不是数值，不能经 Number('') 变成 0。 */
function finiteNumber(value: unknown): number | undefined {
  if (typeof value === 'number') {
    return Number.isFinite(value) ? value : undefined;
  }
  if (typeof value === 'string') {
    if (value.trim() === '') return undefined;
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : undefined;
  }
  return undefined;
}

export function compareNumber(a: unknown, b: unknown): number {
  return compareWithMissingLast(a, b, (left, right) => {
    const leftNumber = finiteNumber(left);
    const rightNumber = finiteNumber(right);
    if (leftNumber !== undefined && rightNumber !== undefined) return leftNumber - rightNumber;
    if (leftNumber !== undefined) return -1;
    if (rightNumber !== undefined) return 1;
    return 0;
  });
}

function finiteTime(value: unknown): number | undefined {
  if (value === '') return undefined;
  const parsed = Date.parse(String(value));
  return Number.isFinite(parsed) ? parsed : undefined;
}

export function compareTime(a: unknown, b: unknown): number {
  return compareWithMissingLast(a, b, (left, right) => {
    const leftTime = finiteTime(left);
    const rightTime = finiteTime(right);
    if (leftTime !== undefined && rightTime !== undefined) return leftTime - rightTime;
    if (leftTime !== undefined) return -1;
    if (rightTime !== undefined) return 1;
    return 0;
  });
}

export function compareBoolean(a: unknown, b: unknown): number {
  return compareWithMissingLast(
    a,
    b,
    (left, right) => Number(Boolean(left)) - Number(Boolean(right)),
  );
}

/**
 * `rows` 必须已经是本次允许排序的集合：total<=200 时为已加载全量，total>200 时为当前页。
 * 升序比较由调用方传入；降序在这里取反。
 */
export function sortLoadedRows<T>(
  rows: T[],
  order: ColumnSortOrder,
  compare: (a: T, b: T) => number,
): T[] {
  const factor = order === 'descend' ? -1 : 1;
  return [...rows].sort((a, b) => compare(a, b) * factor);
}

export function pageSlice<T>(rows: T[], page: number, pageSize: number): T[] {
  const size = pageSize > 0 ? pageSize : rows.length || 1;
  const start = Math.max(0, (Math.max(page, 1) - 1) * size);
  return rows.slice(start, start + size);
}

/**
 * 从第 1 页起按 pageSize 取满 ceil(total / pageSize) 页。
 * 取回行数必须等于 total，否则抛错。pageSize 是单次请求条数，不是第二条数分界。
 */
export async function loadPagesUntilTotal<T>(
  total: number,
  pageSize: number,
  fetchPage: (page: number, pageSize: number) => Promise<readonly T[]>,
): Promise<T[]> {
  if (!Number.isInteger(total) || total < 0 || !Number.isInteger(pageSize) || pageSize < 1) {
    throw new Error();
  }
  const loaded: T[] = [];
  const pageCount = Math.ceil(total / pageSize);
  for (let page = 1; page <= pageCount; page += 1) {
    const items = await fetchPage(page, pageSize);
    if (!Array.isArray(items)) {
      throw new Error();
    }
    loaded.push(...items);
  }
  if (loaded.length !== total) {
    throw new Error();
  }
  return loaded;
}

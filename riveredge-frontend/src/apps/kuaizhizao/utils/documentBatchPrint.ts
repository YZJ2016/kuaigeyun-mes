/** 单据列表批量打印：勾选优先，无勾选取当前筛选全集，最多 100 张。 */

export const DOCUMENT_BATCH_PRINT_MAX = 100;

export function capDocumentBatchPrintRows<T>(rows: T[]): {
  rows: T[];
  truncated: boolean;
} {
  if (rows.length <= DOCUMENT_BATCH_PRINT_MAX) {
    return { rows, truncated: false };
  }
  return { rows: rows.slice(0, DOCUMENT_BATCH_PRINT_MAX), truncated: true };
}

export function uniquePrintDocumentTypes(types: Array<string | null | undefined>): string[] {
  const out: string[] = [];
  for (const type of types) {
    const key = String(type ?? '').trim();
    if (!key || out.includes(key)) continue;
    out.push(key);
  }
  return out;
}

/** 混合单据类型拆成多次既有预览会话，每种类型一组 id。 */
export function groupPrintIdsByDocumentType<T>(
  rows: T[],
  resolveType: (row: T) => string | null | undefined,
  resolveId: (row: T) => number,
): Array<{ documentType: string; documentIds: number[] }> {
  const groups: Array<{ documentType: string; documentIds: number[] }> = [];
  for (const row of rows) {
    const documentType = String(resolveType(row) ?? '').trim();
    const id = resolveId(row);
    if (!documentType || !(id > 0)) continue;
    const existing = groups.find((item) => item.documentType === documentType);
    if (existing) {
      existing.documentIds.push(id);
    } else {
      groups.push({ documentType, documentIds: [id] });
    }
  }
  return groups;
}

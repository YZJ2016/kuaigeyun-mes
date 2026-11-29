/**
 * BOM 协同明细：Excel 模板列与解析（按 form-profile line_columns）。
 */

import type { ExportXlsxColumn } from '../../../utils/exportRecordsXlsx';
import {
  buildEmptyLineRecord,
  isDecimalLineColumn,
  type BomCollabProfileColumn,
} from './bomCollabFormProfile';

const MATERIAL_CODE_ALIASES = [
  '物料编码',
  '物料编码/12位代码',
  '子项物料代码',
  '料号',
  '12位代码',
  'material_code',
  'MaterialCode',
];

const MATERIAL_NAME_ALIASES = [
  '物料名称',
  '物料名称/描述',
  '描述',
  'material_name',
  'MaterialName',
];

/** 行字段 key → 额外列别名（ERP/金蝶多级展开导出的列头） */
const COLUMN_EXTRA_ALIASES: Record<string, string[]> = {
  bom_level: ['BOM层次', '层次'],
  designator: ['位号/位置号', '位置号', '位号'],
  material_code: MATERIAL_CODE_ALIASES,
  material_name: MATERIAL_NAME_ALIASES,
  specification: ['规格型号'],
  qty: ['单位用量', '基本单位用量', '用量', '常用用量'],
  unit: ['单位', '基本单位', '常用单位'],
  brand_name: ['品牌名称'],
  odm_material_code: ['ODM厂家物料编号', '客户料号', 'ODM料号'],
  odm_vendor_name: ['ODM厂家名称'],
  category_name: ['品类名称', '子项类型'],
  purchase_type: ['采购类型', '物料属性'],
  footprint: ['封装'],
  remarks: ['备注', '备注1'],
};

/** 多级展开工作表名标记（优先于首张工作表） */
const MULTILEVEL_SHEET_MARKERS = ['BOM多级展开', 'bom多级展开'];

/** 归电子分区的父项名称标记（含该词的父项整棵子树归电子） */
const ELECTRONICS_PARENT_NAME_MARKERS = ['线路板'];

function cellRaw(row: Record<string, unknown>, keys: string[]): unknown {
  for (const key of keys) {
    if (Object.prototype.hasOwnProperty.call(row, key)) {
      return row[key];
    }
  }
  const lowered = new Map(
    Object.keys(row).map((k) => [k.trim().toLowerCase(), k] as const),
  );
  for (const key of keys) {
    const hit = lowered.get(key.trim().toLowerCase());
    if (hit != null) return row[hit];
  }
  return undefined;
}

function cellText(row: Record<string, unknown>, keys: string[]): string {
  const raw = cellRaw(row, keys);
  if (raw == null) return '';
  return String(raw).trim();
}

function parseQty(raw: unknown): number | null {
  if (raw == null || raw === '') return null;
  if (typeof raw === 'number' && Number.isFinite(raw)) return raw;
  const text = String(raw).trim().replace(/,/g, '');
  if (!text) return null;
  const n = Number(text);
  return Number.isFinite(n) ? n : null;
}

export function buildBomLineTemplateColumns(
  columns: BomCollabProfileColumn[],
): ExportXlsxColumn[] {
  return columns.map((c) => ({ key: c.key, title: c.label }));
}

export function buildBomLineTemplateSample(
  columns: BomCollabProfileColumn[],
): Record<string, unknown> {
  const row = buildEmptyLineRecord(columns);
  for (const col of columns) {
    if (col.key === 'material_code') {
      row[col.key] = 'MAT-001';
    } else if (col.key === 'material_name') {
      row[col.key] = '示例物料';
    } else if (isDecimalLineColumn(col)) {
      row[col.key] = 1;
    } else if (col.key === 'unit') {
      row[col.key] = 'PCS';
    }
  }
  return row;
}

export type ParseBomLinesResult =
  | { ok: true; lines: Record<string, unknown>[] }
  | { ok: false; error: 'empty' | 'row_invalid'; code?: string };

export function parseBomCollabLinesFromRows(
  rows: Record<string, unknown>[],
  columns: BomCollabProfileColumn[],
): ParseBomLinesResult {
  const lines: Record<string, unknown>[] = [];
  for (const row of rows) {
    const line = buildEmptyLineRecord(columns);
    for (const col of columns) {
      const aliases = [col.label, col.key, ...(COLUMN_EXTRA_ALIASES[col.key] ?? [])];
      if (isDecimalLineColumn(col)) {
        line[col.key] = parseQty(cellRaw(row, aliases));
      } else {
        line[col.key] = cellText(row, aliases);
      }
    }
    const code = String(line.material_code ?? '').trim();
    const name = String(line.material_name ?? '').trim();
    if (!code && !name) continue;
    if (!code || !name) {
      return { ok: false, error: 'row_invalid', code: code || '-' };
    }
    lines.push(line);
  }
  if (!lines.length) {
    return { ok: false, error: 'empty' };
  }
  return { ok: true, lines };
}

// ---------- ERP/金蝶多级 BOM 展开解析 ----------

/** 金蝶多级展开表头特征：首列「层次」+ 次列「子项物料代码」 */
function isKingdeeMultilevelHeaderRow(row: unknown[]): boolean {
  return (
    String(row?.[0] ?? '').trim() === '层次' &&
    String(row?.[1] ?? '').trim() === '子项物料代码'
  );
}

/** 层次值形如 '.1' / '..1'：按前导点数换算层级（非点前缀记 0） */
function leadingDotLevel(raw: unknown): number {
  const text = String(raw ?? '').trim();
  if (!text.startsWith('.')) return 0;
  let dots = 0;
  for (const ch of text) {
    if (ch !== '.') break;
    dots += 1;
  }
  return dots;
}

function columnIndexMap(headerRow: unknown[]): Map<string, number> {
  const map = new Map<string, number>();
  headerRow.forEach((cell, idx) => {
    const text = String(cell ?? '').trim();
    if (text) map.set(text, idx);
  });
  return map;
}

function pickCell(row: unknown[], indexMap: Map<string, number>, keys: string[]) {
  for (const key of keys) {
    const idx = indexMap.get(key);
    if (idx != null && idx < row.length) return row[idx];
  }
  return undefined;
}

function isElectronicsParentName(name: string): boolean {
  const text = name.trim();
  return !!text && ELECTRONICS_PARENT_NAME_MARKERS.some((m) => text.includes(m));
}

/** 在多级展开 AoA 中定位表头行（限前 40 行），随后逐行拆电子/结构分区 */
export function parseKingdeeMultilevelLines(
  aoa: unknown[][],
  columns: BomCollabProfileColumn[],
): { ok: true; lines: Record<string, unknown>[]; split: Record<string, unknown>[] } | { ok: false; error: 'empty' | 'row_invalid'; code?: string } {
  let headerIdx = -1;
  for (let i = 0; i < Math.min(aoa.length, 40); i += 1) {
    const row = aoa[i];
    if (row && isKingdeeMultilevelHeaderRow(row)) {
      headerIdx = i;
      break;
    }
  }
  if (headerIdx < 0) return { ok: false, error: 'empty' };

  const indexMap = columnIndexMap(aoa[headerIdx] ?? []);
  const collected: Record<string, unknown>[] = [];
  let electronicsParentLevel: number | null = null;

  for (let i = headerIdx + 1; i < aoa.length; i += 1) {
    const row = aoa[i];
    if (!row) continue;
    const levelRaw = pickCell(row, indexMap, ['层次', 'BOM层次']);
    const code = String(
      pickCell(row, indexMap, ['子项物料代码', '物料代码', '物料编码']) ?? '',
    ).trim();
    const name = String(pickCell(row, indexMap, ['物料名称', '物料名称/描述']) ?? '').trim();
    if (!code && !name) continue;
    if (!code || !name) {
      return { ok: false, error: 'row_invalid', code: code || '-' };
    }
    const level = leadingDotLevel(levelRaw);
    if (isElectronicsParentName(name)) {
      electronicsParentLevel = level > 0 ? level : electronicsParentLevel;
    } else if (electronicsParentLevel != null && level > 0 && level <= electronicsParentLevel) {
      electronicsParentLevel = null;
    }
    const insideElectronicsSubtree =
      electronicsParentLevel != null && level > electronicsParentLevel;

    const normalized = {
      层次: levelRaw,
      BOM层次: levelRaw,
      子项物料代码: code,
      物料代码: code,
      物料名称: name,
      规格型号: pickCell(row, indexMap, ['规格型号']),
      基本单位用量: pickCell(row, indexMap, ['基本单位用量']),
      用量: pickCell(row, indexMap, ['用量', '常用用量']),
      基本单位: pickCell(row, indexMap, ['基本单位', '常用单位', '单位']),
      位置号: pickCell(row, indexMap, ['位置号', '位号']),
      品牌名称: pickCell(row, indexMap, ['品牌名称']),
      客户料号: pickCell(row, indexMap, ['客户料号', 'ODM料号']),
      ODM厂家物料编号: pickCell(row, indexMap, ['ODM厂家物料编号']),
      ODM厂家名称: pickCell(row, indexMap, ['ODM厂家名称']),
      封装: pickCell(row, indexMap, ['封装']),
      物料属性: pickCell(row, indexMap, ['物料属性']),
      子项类型: pickCell(row, indexMap, ['子项类型']),
      备注: pickCell(row, indexMap, ['备注']),
    };
    const parsed = parseBomCollabLinesFromRows([normalized], columns);
    if (!parsed.ok) {
      return { ok: false, error: parsed.error, code: parsed.code };
    }
    const line = parsed.lines[0];
    const designator =
      cellText(line, ['designator']) ||
      cellText(normalized, ['位置号', '位号']);
    const section =
      designator || isElectronicsParentName(name) || insideElectronicsSubtree || level >= 3
        ? 'electronics'
        : 'structure';
    collected.push({ ...line, _section: section });
  }
  if (!collected.length) return { ok: false, error: 'empty' };
  return {
    ok: true,
    lines: collected.map(({ _section, ...rest }) => rest),
    split: collected,
  };
}

/** 多级展开首行块：按「物料代码/物料名称」列取父项产品代号/名称 */
export function extractKingdeeProductHint(
  aoa: unknown[][],
): { code: string; name: string } | undefined {
  if (!aoa.length) return undefined;
  const header = aoa[0];
  if (!header) return undefined;
  const indexMap = columnIndexMap(header);
  const codeIdx = indexMap.get('物料代码');
  const nameIdx = indexMap.get('物料名称');
  if (codeIdx == null || nameIdx == null) return undefined;
  const row = aoa[1];
  if (!row) return undefined;
  const code = String(row[codeIdx] ?? '').trim();
  const name = String(row[nameIdx] ?? '').trim();
  if (!code && !name) return undefined;
  return { code, name };
}

export function pickMultilevelSheetName(sheetNames: string[]): string | undefined {
  return (
    sheetNames.find((name) =>
      MULTILEVEL_SHEET_MARKERS.some(
        (m) => name.trim().toLowerCase() === m.toLowerCase(),
      ),
    ) ?? sheetNames[0]
  );
}

export type BomCollabImportTarget = 'electronics' | 'structure' | 'both';

export type ParseBomCollabWorkbookResult =
  | {
      ok: true;
      format: 'flat' | 'kingdee_multilevel';
      lines?: Record<string, unknown>[];
      electronics?: Record<string, unknown>[];
      structure?: Record<string, unknown>[];
      productHint?: { code: string; name: string };
    }
  | { ok: false; error: 'empty' | 'row_invalid'; code?: string };

interface SheetToJsonUtils {
  sheet_to_json: (sheet: unknown, opts?: Record<string, unknown>) => unknown[];
}

/**
 * 工作簿统一入口：优先「BOM多级展开」工作表并识别金蝶多级格式自动拆分区；
 * 否则按单列模板解析（target='both' 时全部归电子分区）。
 */
export function parseBomCollabWorkbook(
  workbook: { SheetNames: string[]; Sheets: Record<string, unknown> },
  columns: BomCollabProfileColumn[],
  xlsxUtils: SheetToJsonUtils,
  opts: { target: BomCollabImportTarget; sheetName?: string },
): ParseBomCollabWorkbookResult {
  const sheetName = opts.sheetName ?? pickMultilevelSheetName(workbook.SheetNames);
  if (!sheetName) return { ok: false, error: 'empty' };
  const sheet = workbook.Sheets[sheetName] as { '!ref'?: string } | undefined;
  if (!sheet?.['!ref']) return { ok: false, error: 'empty' };

  const aoa = xlsxUtils.sheet_to_json(sheet, { header: 1, defval: '' }) as unknown[][];
  if (aoa.slice(0, 40).some((row) => row && isKingdeeMultilevelHeaderRow(row))) {
    const parsed = parseKingdeeMultilevelLines(aoa, columns);
    if (!parsed.ok) {
      return { ok: false, error: parsed.error, code: parsed.code };
    }
    const productHint = extractKingdeeProductHint(aoa);
    const split = parsed.split ?? [];
    const electronics = split
      .filter((l) => l._section === 'electronics')
      .map(({ _section, ...rest }) => rest);
    const structure = split
      .filter((l) => l._section === 'structure')
      .map(({ _section, ...rest }) => rest);
    if (opts.target === 'both') {
      if (!electronics.length && !structure.length) return { ok: false, error: 'empty' };
      return {
        ok: true,
        format: 'kingdee_multilevel',
        electronics,
        structure,
        productHint,
      };
    }
    const lines = opts.target === 'electronics' ? electronics : structure;
    if (!lines.length) return { ok: false, error: 'empty' };
    return { ok: true, format: 'kingdee_multilevel', lines, productHint };
  }

  const rows = xlsxUtils.sheet_to_json(sheet, { defval: '' }) as Record<string, unknown>[];
  const parsed = parseBomCollabLinesFromRows(rows, columns);
  if (!parsed.ok) {
    return { ok: false, error: parsed.error, code: parsed.code };
  }
  if (opts.target === 'both') {
    return { ok: true, format: 'flat', electronics: parsed.lines, structure: [] };
  }
  return { ok: true, format: 'flat', lines: parsed.lines };
}

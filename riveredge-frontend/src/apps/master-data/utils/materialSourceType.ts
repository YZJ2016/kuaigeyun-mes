import type { TFunction } from 'i18next';

/** 物料来源类型可选值（不含已废弃的 Configure）；顺序：自制→采购→委外→虚拟→客供→赠品→服务 */
export const MATERIAL_SOURCE_TYPE_VALUES = [
  'Make',
  'Buy',
  'Outsource',
  'Phantom',
  'CustomerProvided',
  'Gift',
  'Service',
] as const;

export type MaterialSourceTypeValue = (typeof MATERIAL_SOURCE_TYPE_VALUES)[number];

const SOURCE_TYPE_I18N_KEY: Record<string, string> = {
  Make: 'app.master-data.materialForm.sourceMake',
  Buy: 'app.master-data.materialForm.sourceBuy',
  Outsource: 'app.master-data.materialForm.sourceOutsource',
  Phantom: 'app.master-data.materialForm.sourcePhantom',
  CustomerProvided: 'app.master-data.materialForm.sourceCustomerProvided',
  Gift: 'app.master-data.materialForm.sourceGift',
  Service: 'app.master-data.materialForm.sourceService',
};

/** Ant Design Tag 颜色（与 BOM 设计器 SOURCE_TYPE_COLORS 一致） */
export const MATERIAL_SOURCE_TYPE_TAG_COLORS: Record<string, string> = {
  Make: 'blue',
  Buy: 'green',
  Phantom: 'default',
  Outsource: 'orange',
  CustomerProvided: 'purple',
  Gift: 'gold',
  Service: 'cyan',
};

export function getMaterialSourceTypeTagColor(raw?: string | null): string {
  const normalized = normalizeMaterialSourceType(raw);
  return MATERIAL_SOURCE_TYPE_TAG_COLORS[normalized] ?? 'default';
}

/** 导入常见中文/别名 → 存库值（不依赖当前 UI 语言） */
const SOURCE_TYPE_IMPORT_ALIASES: Record<string, MaterialSourceTypeValue> = {
  自制件: 'Make',
  自制: 'Make',
  采购件: 'Buy',
  采购: 'Buy',
  採購件: 'Buy',
  委外件: 'Outsource',
  外协: 'Outsource',
  外協: 'Outsource',
  虚拟件: 'Phantom',
  虛擬件: 'Phantom',
  客供料: 'CustomerProvided',
  客供: 'CustomerProvided',
  客户供料: 'CustomerProvided',
  赠品: 'Gift',
  贈品: 'Gift',
  供应商赠品: 'Gift',
  供應商贈品: 'Gift',
  服務: 'Service',
  服务: 'Service',
};

/** Configure 已废弃，展示与业务逻辑归并为 Buy */
export function normalizeMaterialSourceType(raw?: string | null): string {
  const v = String(raw ?? '').trim();
  if (v === 'Configure') return 'Buy';
  return v;
}

/**
 * 导入单元格中的单个来源 token → 存库来源类型。支持英文存库值、大小写变体、中文别名，以及当前语言文案。
 * 未识别值返回 undefined，由导入解析器给出行号与字段错误，禁止把未知文本当作来源类型写入。
 */
export function parseMaterialSourceTypeImport(
  raw?: string | null,
  t?: TFunction,
): string | undefined {
  const v = String(raw ?? '').trim();
  if (!v) return undefined;
  if (v === 'Configure') return 'Buy';

  if ((MATERIAL_SOURCE_TYPE_VALUES as readonly string[]).includes(v)) {
    return v;
  }
  const byLower = MATERIAL_SOURCE_TYPE_VALUES.find((x) => x.toLowerCase() === v.toLowerCase());
  if (byLower) return byLower;

  const alias = SOURCE_TYPE_IMPORT_ALIASES[v];
  if (alias) return alias;

  if (t) {
    for (const value of MATERIAL_SOURCE_TYPE_VALUES) {
      if (t(SOURCE_TYPE_I18N_KEY[value]) === v) return value;
    }
  }

  return undefined;
}

export interface MaterialSourceTypeImportParseResult {
  /** 按单元格顺序去重后的规范来源值 */
  values: string[];
  /** 与普通表单一致：按固定来源顺序选择主来源，而不是按填写顺序 */
  primary?: string;
  /** 去重后的未识别原文 */
  unknownValues: string[];
}

/**
 * 文件导入物料来源单元格：同一单元格可用英文/中文逗号或顿号填写多个来源。
 * 分隔符旁空白无意义；重复值按普通表单归一化去重。
 */
export function parseMaterialSourceTypeImportMulti(
  raw?: string | null,
  t?: TFunction,
): MaterialSourceTypeImportParseResult {
  const tokens = String(raw ?? '')
    .split(/[,，、]/)
    .map((token) => token.trim())
    .filter(Boolean);
  const values: string[] = [];
  const unknownValues: string[] = [];
  for (const token of tokens) {
    const parsed = parseMaterialSourceTypeImport(token, t);
    if (parsed) {
      if (!values.includes(parsed)) values.push(parsed);
    } else if (!unknownValues.includes(token)) {
      unknownValues.push(token);
    }
  }
  const primary = MATERIAL_SOURCE_TYPE_VALUES.find((value) => values.includes(value));
  return { values, primary, unknownValues };
}

/** 导入下拉展示文案（与表单 Dictionary/Select 一致，随当前语言） */
export function buildMaterialSourceTypeImportOptions(t: TFunction): string[] {
  return MATERIAL_SOURCE_TYPE_VALUES.map((value) => t(SOURCE_TYPE_I18N_KEY[value]));
}

export function getMaterialSourceTypeLabel(raw: string | null | undefined, t: TFunction): string {
  const normalized = normalizeMaterialSourceType(raw);
  const key = SOURCE_TYPE_I18N_KEY[normalized];
  if (key) return t(key);
  return normalized || '-';
}

export function buildMaterialSourceTypeOptions(t: TFunction): Array<{ label: string; value: string }> {
  return MATERIAL_SOURCE_TYPE_VALUES.map((value) => ({
    value,
    label: t(SOURCE_TYPE_I18N_KEY[value]),
  }));
}

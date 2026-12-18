/** 物料字段管理（扩展字段显示名、显隐与排序；租户级，后端 infra_tenant_configs） */

import { api } from '../../../services/api';

export type MaterialConfigurableFieldCode =
  | 'specification'
  | 'model'
  | 'brand'
  | 'weight'
  | 'barcode'
  | 'extField1'
  | 'extField2'
  | 'extField3'
  | 'extField4'
  | 'extField5';

/** 后端固定编码 ↔ 前端字段 key */
export type MaterialFieldStorageCode =
  | 'specification'
  | 'model'
  | 'brand'
  | 'weight'
  | 'barcode'
  | 'ext_field1'
  | 'ext_field2'
  | 'ext_field3'
  | 'ext_field4'
  | 'ext_field5';

export interface MaterialFieldLayout {
  extNames: Record<string, string>;
  direct: MaterialFieldStorageCode[];
  more: MaterialFieldStorageCode[];
}

export const MATERIAL_EXT_FIELD_CODES = [
  'ext_field1',
  'ext_field2',
  'ext_field3',
  'ext_field4',
  'ext_field5',
] as const;

export const MATERIAL_CONFIGURABLE_FIELD_CODES: MaterialFieldStorageCode[] = [
  'specification',
  'model',
  'brand',
  'weight',
  'barcode',
  ...MATERIAL_EXT_FIELD_CODES,
];

const CODE_TO_FORM_FIELD: Record<MaterialFieldStorageCode, MaterialConfigurableFieldCode> = {
  specification: 'specification',
  model: 'model',
  brand: 'brand',
  weight: 'weight',
  barcode: 'barcode',
  ext_field1: 'extField1',
  ext_field2: 'extField2',
  ext_field3: 'extField3',
  ext_field4: 'extField4',
  ext_field5: 'extField5',
};

export function storageCodeToFormField(code: MaterialFieldStorageCode): MaterialConfigurableFieldCode {
  return CODE_TO_FORM_FIELD[code];
}

const DEFAULT_EXT_NAMES: Record<string, string> = {
  ext_field1: '扩展字段1',
  ext_field2: '扩展字段2',
  ext_field3: '扩展字段3',
  ext_field4: '扩展字段4',
  ext_field5: '扩展字段5',
};

export const DEFAULT_MATERIAL_FIELD_LAYOUT: MaterialFieldLayout = {
  extNames: { ...DEFAULT_EXT_NAMES },
  direct: ['specification', 'model', 'brand'],
  more: ['weight', 'barcode', ...MATERIAL_EXT_FIELD_CODES],
};

export function extFieldDisplayName(
  layout: MaterialFieldLayout | null | undefined,
  code: (typeof MATERIAL_EXT_FIELD_CODES)[number],
): string {
  const name = layout?.extNames?.[code];
  return name && name.trim() ? name : DEFAULT_EXT_NAMES[code];
}

export async function getMaterialFieldLayout(): Promise<MaterialFieldLayout> {
  const res = await api.get<MaterialFieldLayout>('/apps/master-data/materials/field-layout');
  const direct = Array.isArray(res?.direct) ? res.direct : [];
  const more = Array.isArray(res?.more) ? res.more : [];
  if (!direct.length && !more.length) {
    return DEFAULT_MATERIAL_FIELD_LAYOUT;
  }
  return {
    extNames: { ...DEFAULT_EXT_NAMES, ...(res?.extNames || {}) },
    direct: direct as MaterialFieldStorageCode[],
    more: more as MaterialFieldStorageCode[],
  };
}

export async function saveMaterialFieldLayout(
  layout: MaterialFieldLayout,
): Promise<MaterialFieldLayout> {
  const res = await api.put<MaterialFieldLayout>('/apps/master-data/materials/field-layout', {
    extNames: layout.extNames,
    direct: layout.direct,
    more: layout.more,
  });
  return {
    extNames: { ...DEFAULT_EXT_NAMES, ...(res?.extNames || {}) },
    direct: (res?.direct ?? []) as MaterialFieldStorageCode[],
    more: (res?.more ?? []) as MaterialFieldStorageCode[],
  };
}

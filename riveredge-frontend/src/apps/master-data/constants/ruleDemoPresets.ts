/**
 * 序列号/批号示范库预置。
 * 身份只认保留编码，不按显示名称匹配，也不覆盖同名的用户自建规则。
 */

import type { CodeRuleComponent } from '../../../types/codeRuleComponent';
import {
  createDefaultAutoCounterComponent,
  createDefaultDateComponent,
} from '../../../types/codeRuleComponent';
import { batchRuleApi, serialRuleApi } from '../services/batchSerialRules';

export const SERIAL_DEMO_BLADE_CODE = 'SERIAL_DEMO_BLADE';
export const SERIAL_DEMO_RAW_BATCH_CODE = 'SERIAL_DEMO_RAW_BATCH';
export const BATCH_DEMO_RAW_CODE = 'BATCH_DEMO_RAW';

export const SERIAL_DEMO_RESERVED_CODES = [
  SERIAL_DEMO_BLADE_CODE,
  SERIAL_DEMO_RAW_BATCH_CODE,
] as const;

export const BATCH_DEMO_RESERVED_CODES = [BATCH_DEMO_RAW_CODE] as const;

export type RuleDemoLibraryKind = 'serial' | 'batch';

export type RuleDemoPreset = {
  key: string;
  name: string;
  format: string;
  code: string;
  ruleKind: RuleDemoLibraryKind;
  seqResetRule: 'never' | 'daily' | 'monthly' | 'yearly';
  components: CodeRuleComponent[];
};

const BLADE_SERIAL_COMPONENTS: CodeRuleComponent[] = [
  createDefaultDateComponent(0, 'YYYYMMDD'),
  { type: 'form_field', order: 1, field_name: 'drawing_number' },
  { type: 'form_field', order: 2, field_name: 'texture_code' },
  { type: 'form_field', order: 3, field_name: 'supplier_serial_identifier' },
  createDefaultAutoCounterComponent(4, 4, 'daily'),
];

const RAW_BATCH_SERIAL_COMPONENTS: CodeRuleComponent[] = [
  { type: 'form_field', order: 0, field_name: 'raw_material_batch' },
  createDefaultAutoCounterComponent(1, 4, 'never'),
];

const RAW_BATCH_NUMBER_COMPONENTS: CodeRuleComponent[] = [
  { type: 'form_field', order: 0, field_name: 'texture_code' },
  { type: 'form_field', order: 1, field_name: 'supplier_serial_identifier' },
  createDefaultAutoCounterComponent(2, 4, 'never'),
];

export const SERIAL_DEMOS: RuleDemoPreset[] = [
  {
    key: 'blade-serial',
    name: '刀片序列号',
    format: '年月日 + 图号 + 材质编码 + 供应商序列号标识码 + 4位当日流水',
    code: SERIAL_DEMO_BLADE_CODE,
    ruleKind: 'serial',
    seqResetRule: 'daily',
    components: BLADE_SERIAL_COMPONENTS,
  },
  {
    key: 'raw-batch-serial',
    name: '原材料批次序列号',
    format: '本工单原材料批次 + 4位流水（多原料时在组件上填写物料编码）',
    code: SERIAL_DEMO_RAW_BATCH_CODE,
    ruleKind: 'serial',
    seqResetRule: 'never',
    components: RAW_BATCH_SERIAL_COMPONENTS,
  },
  {
    key: 'raw-batch',
    name: '原材料批次号',
    format: '材质编码 + 供应商序列号标识码 + 4位流水',
    code: BATCH_DEMO_RAW_CODE,
    ruleKind: 'batch',
    seqResetRule: 'never',
    components: RAW_BATCH_NUMBER_COMPONENTS,
  },
];

export const BATCH_DEMOS: RuleDemoPreset[] = [
  {
    key: 'raw-batch',
    name: '原材料批次号',
    format: '材质编码 + 供应商序列号标识码 + 4位流水',
    code: BATCH_DEMO_RAW_CODE,
    ruleKind: 'batch',
    seqResetRule: 'never',
    components: RAW_BATCH_NUMBER_COMPONENTS,
  },
];

export function isReservedDemoRuleCode(
  kind: RuleDemoLibraryKind,
  code: string,
): boolean {
  const normalized = String(code ?? '').trim();
  const reserved = kind === 'serial' ? SERIAL_DEMO_RESERVED_CODES : BATCH_DEMO_RESERVED_CODES;
  return (reserved as readonly string[]).includes(normalized);
}

type RuleListApi = {
  list: (params?: {
    page?: number;
    pageSize?: number;
    code?: string;
  }) => Promise<{ items: Array<{ uuid: string; code: string }>; total: number }>;
  create: (data: {
    name: string;
    code: string;
    ruleComponents?: Record<string, unknown>[];
    seqStart?: number;
    seqStep?: number;
    seqResetRule?: string;
    isActive?: boolean;
  }) => Promise<unknown>;
  update: (
    uuid: string,
    data: {
      name?: string;
      ruleComponents?: Record<string, unknown>[];
      seqResetRule?: string;
      isActive?: boolean;
    },
  ) => Promise<unknown>;
};

async function findRuleByExactCode(api: RuleListApi, code: string) {
  const pageSize = 200;
  let page = 1;
  while (true) {
    const res = await api.list({ page, pageSize, code });
    const hit = res.items.find((item) => item.code === code);
    if (hit) {
      return hit;
    }
    if (res.items.length === 0 || page * pageSize >= res.total) {
      return null;
    }
    page += 1;
  }
}

export async function applyRuleDemoPreset(
  demo: RuleDemoPreset,
): Promise<'created' | 'updated'> {
  const api: RuleListApi = demo.ruleKind === 'serial' ? serialRuleApi : batchRuleApi;
  const existing = await findRuleByExactCode(api, demo.code);
  const components = demo.components as unknown as Record<string, unknown>[];
  if (existing) {
    await api.update(existing.uuid, {
      name: demo.name,
      ruleComponents: components,
      seqResetRule: demo.seqResetRule,
      isActive: true,
    });
    return 'updated';
  }
  await api.create({
    name: demo.name,
    code: demo.code,
    ruleComponents: components,
    seqStart: 1,
    seqStep: 1,
    seqResetRule: demo.seqResetRule,
    isActive: true,
  });
  return 'created';
}

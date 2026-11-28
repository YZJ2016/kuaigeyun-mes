import {
  formatReferenceDisplayLabel,
  searchReferenceDisplayAll,
  type ReferenceDisplayItem,
} from '../../../utils/referenceDisplay';
import { KUAIOA_DEFAULT_HOST_RESOURCE } from './oaWorkshopOptions';

export const KUAIOA_EMPLOYEE_REF = 'kuaioa:employee';

export type OaEmployeeOption = {
  label: string;
  value: number;
  employee_code?: string | null;
  full_name?: string | null;
  workshop_name?: string | null;
  production_line_name?: string | null;
  department_name?: string | null;
  bank_name?: string | null;
  bank_account?: string | null;
  living_allowance?: number | null;
  status?: string | null;
  employment_type?: string | null;
};

function extraText(row: ReferenceDisplayItem, key: string): string | null {
  const raw = row.extra?.[key];
  return raw == null ? null : String(raw).trim() || null;
}

function extraNumber(row: ReferenceDisplayItem, key: string): number | null {
  const raw = row.extra?.[key];
  if (raw == null || raw === '') return null;
  const n = Number(raw);
  return Number.isFinite(n) ? n : null;
}

function mapDisplayItems(items: ReferenceDisplayItem[]): OaEmployeeOption[] {
  return items
    .map((item) => {
      const id = item.id != null ? Number(item.id) : NaN;
      if (!Number.isFinite(id) || id <= 0) return null;
      const code = (item.code ?? '').trim() || null;
      const name = (item.name ?? '').trim() || null;
      return {
        label:
          formatReferenceDisplayLabel(item) ||
          [code, name].filter(Boolean).join(' ').trim() ||
          String(id),
        value: id,
        employee_code: code,
        full_name: name,
        workshop_name: extraText(item, 'workshop_name'),
        production_line_name: extraText(item, 'production_line_name'),
        department_name: extraText(item, 'department_name'),
        bank_name: extraText(item, 'bank_name'),
        bank_account: extraText(item, 'bank_account'),
        living_allowance: extraNumber(item, 'living_allowance'),
        status: extraText(item, 'status'),
        employment_type: extraText(item, 'employment_type'),
      } as OaEmployeeOption;
    })
    .filter((row): row is OaEmployeeOption => row !== null);
}

/**
 * 员工下拉选项（含收款账户等 extra 字段，供财务付款对象解析使用）。
 * 走引用回显接口，免 employee:read。
 */
export async function loadOaEmployeeOptions(options?: {
  activeOnly?: boolean;
  hostResource?: string;
}): Promise<OaEmployeeOption[]> {
  const hostResource = options?.hostResource ?? KUAIOA_DEFAULT_HOST_RESOURCE;
  const activeOnly = options?.activeOnly !== false;
  try {
    const pages = activeOnly
      ? [
          await searchReferenceDisplayAll(
            { resource: KUAIOA_EMPLOYEE_REF, hostResource, isActive: true },
            1000,
          ),
        ]
      : await Promise.all([
          searchReferenceDisplayAll(
            { resource: KUAIOA_EMPLOYEE_REF, hostResource, isActive: true },
            1000,
          ),
          searchReferenceDisplayAll(
            { resource: KUAIOA_EMPLOYEE_REF, hostResource, isActive: false },
            1000,
          ),
        ]);
    const byId = new Map<number, OaEmployeeOption>();
    for (const row of mapDisplayItems(pages.flat())) {
      byId.set(row.value, row);
    }
    return Array.from(byId.values()).sort((a, b) =>
      String(a.employee_code || a.label).localeCompare(
        String(b.employee_code || b.label),
        'zh-CN',
      ),
    );
  } catch {
    return [];
  }
}

/** 供导入解析使用的精简员工行（id + 编号 + 姓名） */
export function toOaEmployeeImportRows(
  options: OaEmployeeOption[],
): Array<{ id: number; employee_code?: string | null; full_name?: string | null }> {
  return options.map((o) => ({
    id: o.value,
    employee_code: o.employee_code,
    full_name: o.full_name,
  }));
}

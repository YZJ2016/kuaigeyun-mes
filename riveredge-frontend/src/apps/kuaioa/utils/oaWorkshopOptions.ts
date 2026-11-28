import {
  formatReferenceDisplayLabel,
  searchReferenceDisplayAll,
} from '../../../utils/referenceDisplay';

/** 引用回显 host_resource：轻办公选人/车间/产线默认按考勤宿主裁决 */
export const KUAIOA_DEFAULT_HOST_RESOURCE = 'kuaioa:attendance';

const WORKSHOP_REF = 'master-data:factory:workshop';
const PRODUCTION_LINE_REF = 'master-data:factory:production-line';

/** 车间下拉（存 workshop_name）；走引用回显接口，免主数据 read 权限。 */
export async function loadOaWorkshopNameOptions(
  hostResource: string = KUAIOA_DEFAULT_HOST_RESOURCE,
): Promise<Array<{ label: string; value: string }>> {
  try {
    const items = await searchReferenceDisplayAll(
      { resource: WORKSHOP_REF, hostResource, isActive: true },
      1000,
    );
    const byName = new Map<string, { code: string; name: string }>();
    for (const w of items) {
      const name = String(w.name ?? '').trim();
      if (!name || byName.has(name)) continue;
      byName.set(name, { code: String(w.code ?? '').trim(), name });
    }
    return Array.from(byName.values())
      .sort((a, b) => a.name.localeCompare(b.name, 'zh-CN'))
      .map(({ code, name }) => ({
        label: code ? `${code} ${name}` : name,
        value: name,
      }));
  } catch {
    return [];
  }
}

export type OaProductionLineNameOption = {
  label: string;
  value: string;
  workshopName?: string;
};

/** 产线下拉（存 production_line_name）；走引用回显接口。 */
export async function loadOaProductionLineNameOptions(
  hostResource: string = KUAIOA_DEFAULT_HOST_RESOURCE,
): Promise<OaProductionLineNameOption[]> {
  try {
    const items = await searchReferenceDisplayAll(
      { resource: PRODUCTION_LINE_REF, hostResource, isActive: true },
      1000,
    );
    const byName = new Map<string, OaProductionLineNameOption>();
    for (const row of items) {
      const name = String(row.name ?? '').trim();
      if (!name || byName.has(name)) continue;
      const code = String(row.code ?? '').trim();
      const extra = row.extra ?? {};
      const workshopName =
        String(extra.workshop_name ?? extra.workshopName ?? '').trim() || undefined;
      byName.set(name, {
        label: code ? `${code} ${name}` : formatReferenceDisplayLabel(row) || name,
        value: name,
        workshopName,
      });
    }
    return Array.from(byName.values()).sort((a, b) =>
      a.value.localeCompare(b.value, 'zh-CN'),
    );
  } catch {
    return [];
  }
}

/** 按所属车间过滤产线选项；未选车间时返回全部。 */
export function filterOaProductionLineOptions(
  all: OaProductionLineNameOption[],
  workshopName?: string | null,
): Array<{ label: string; value: string }> {
  const ws = String(workshopName ?? '').trim();
  const filtered = ws
    ? all.filter((o) => !o.workshopName || o.workshopName === ws)
    : all;
  return filtered.map(({ label, value }) => ({ label, value }));
}

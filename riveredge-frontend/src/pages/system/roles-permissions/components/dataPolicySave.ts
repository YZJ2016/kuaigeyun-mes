import type { DataPermissionPolicy } from '../../../../services/role';
import { normalizeResourceKey } from './roleGrantedResourceScope';

export function defaultCustomPayloadForResource(
  resource: string
): Record<string, unknown> | undefined {
  if (/outsource-maintenance|outsource-complete/.test(resource)) {
    return { resolver: 'outsourced_unit' };
  }
  if (/molds-documents-trial|molds-reports-trial-record/.test(resource)) {
    return { resolver: 'partner', dimension: 'supplier', code_field: 'supplier_code' };
  }
  if (/equipment-documents-acceptance|injection-documents-acceptance/.test(resource)) {
    return { resolver: 'partner', dimension: 'manufacturer', code_field: 'manufacturer_code' };
  }
  if (/finance-equipment-contracts|finance-equipment-payables|finance-reports-equipment-payable/.test(resource)) {
    return { resolver: 'partner', dimension: 'manufacturer', code_field: 'manufacturer_code' };
  }
  return undefined;
}

export type DataPolicySaveItem = Pick<
  DataPermissionPolicy,
  'resource' | 'scope_type' | 'scope_payload'
>;

/**
 * 组装数据权限保存载荷。
 * 只提交功能区内已经应用到列表上的策略，保存时不再按勾选或批量范围改写。
 * 「全部」须落库：外协角色的默认范围是「按绑定合作方」，缺这一行后端会当成未配置继续收敛。
 */
export function buildDataPolicySavePayload(params: {
  dataPolicies: DataPermissionPolicy[];
  grantedKeys: Set<string>;
}): DataPolicySaveItem[] {
  const { dataPolicies, grantedKeys } = params;
  const map = new Map<string, DataPolicySaveItem>();

  for (const p of dataPolicies) {
    const nk = normalizeResourceKey(p.resource);
    if (!nk || !grantedKeys.has(nk)) continue;
    map.set(nk, {
      resource: nk,
      scope_type: p.scope_type,
      scope_payload: p.scope_type === 'scope_custom' ? p.scope_payload : undefined,
    });
  }

  return Array.from(map.values());
}

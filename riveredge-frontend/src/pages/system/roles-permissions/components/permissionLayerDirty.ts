import type { DataPermissionPolicy, FieldPermissionPolicy } from '../../../../services/role';
import { canonicalizeFieldName } from '../../../../utils/fieldMaskPermission.ts';

function normalizeResourceKey(resource: string): string {
  return String(resource ?? '').trim().toLowerCase();
}

function normalizedCodes(codes: string[]): Set<string> {
  return new Set(codes.map((c) => String(c ?? '').trim().toLowerCase()).filter(Boolean));
}

export function functionGrantsDirty(live: string[], saved: string[]): boolean {
  const current = normalizedCodes(live);
  const persisted = normalizedCodes(saved);
  if (current.size !== persisted.size) return true;
  for (const code of current) {
    if (!persisted.has(code)) return true;
  }
  return false;
}

function dataPolicySignature(policies: DataPermissionPolicy[]): string {
  return policies
    .map((policy) => {
      const resource = normalizeResourceKey(policy.resource);
      const payload =
        policy.scope_type === 'scope_custom' ? JSON.stringify(policy.scope_payload ?? null) : '';
      return `${resource}|${policy.scope_type}|${payload}`;
    })
    .sort()
    .join('\n');
}

export function dataPoliciesDirty(
  current: DataPermissionPolicy[],
  baseline: DataPermissionPolicy[],
): boolean {
  return dataPolicySignature(current) !== dataPolicySignature(baseline);
}

function fieldPolicySignature(policies: FieldPermissionPolicy[]): string {
  return policies
    .map((policy) => {
      const resource = normalizeResourceKey(policy.resource);
      const fieldName = canonicalizeFieldName(policy.field_name);
      return `${resource}|${fieldName}|${policy.mask_level}`;
    })
    .sort()
    .join('\n');
}

export function fieldPoliciesDirty(
  current: FieldPermissionPolicy[],
  baseline: FieldPermissionPolicy[],
): boolean {
  return fieldPolicySignature(current) !== fieldPolicySignature(baseline);
}

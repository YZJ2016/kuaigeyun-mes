import type { ResourcePermissionGates } from '../../../hooks/useResourcePermissions';

export type PartnerStatementKind = 'Customer' | 'Supplier' | 'Outsource';

export const LEGACY_PARTNER_STATEMENT_RESOURCE = 'kuaicaiwu:partner-statement';

export const PARTNER_STATEMENT_KIND_RESOURCE: Record<PartnerStatementKind, string> = {
  Customer: 'kuaicaiwu:customer-statement',
  Supplier: 'kuaicaiwu:supplier-statement',
  Outsource: 'kuaicaiwu:outsource-statement',
};

export function lockedPartnerStatementKind(pathname: string): PartnerStatementKind | null {
  if (pathname.includes('/customer-statements')) return 'Customer';
  if (pathname.includes('/outsource-statements')) return 'Outsource';
  if (pathname.includes('/supplier-statements')) return 'Supplier';
  return null;
}

export function partnerStatementListPath(kind: PartnerStatementKind): string {
  if (kind === 'Customer') return '/apps/kuaicaiwu/finance-management/customer-statements';
  if (kind === 'Outsource') return '/apps/kuaicaiwu/finance-management/outsource-statements';
  return '/apps/kuaicaiwu/finance-management/supplier-statements';
}

export function mergeStatementPermissionGates(
  typeGates: ResourcePermissionGates,
  legacyGates: ResourcePermissionGates,
): ResourcePermissionGates {
  if (!typeGates.enabled && !legacyGates.enabled) {
    return typeGates;
  }
  const canAction = (action: string) =>
    Boolean(typeGates.canAction?.(action) || legacyGates.canAction?.(action));
  return {
    enabled: true,
    resource: typeGates.resource || legacyGates.resource,
    canRead: typeGates.canRead || legacyGates.canRead,
    canCreate: typeGates.canCreate || legacyGates.canCreate,
    canUpdate: typeGates.canUpdate || legacyGates.canUpdate,
    canDelete: typeGates.canDelete || legacyGates.canDelete,
    canImport: typeGates.canImport || legacyGates.canImport,
    canExport: typeGates.canExport || legacyGates.canExport,
    canPrint: typeGates.canPrint || legacyGates.canPrint,
    canAction,
  };
}

export const INTERNAL_AUDIT_LIST_PATH = '/apps/kuaizhizao/quality-management/internal-audits';

export const internalAuditCreatePath = () => `${INTERNAL_AUDIT_LIST_PATH}/new`;

export const internalAuditEditPath = (id: number) =>
  `${INTERNAL_AUDIT_LIST_PATH}/${Number(id)}/edit`;

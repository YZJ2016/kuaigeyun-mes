export const EXTERNAL_AUDIT_LIST_PATH = '/apps/kuaizhizao/quality-management/external-audits';

export const externalAuditCreatePath = () => `${EXTERNAL_AUDIT_LIST_PATH}/new`;

export const externalAuditEditPath = (id: number) =>
  `${EXTERNAL_AUDIT_LIST_PATH}/${Number(id)}/edit`;

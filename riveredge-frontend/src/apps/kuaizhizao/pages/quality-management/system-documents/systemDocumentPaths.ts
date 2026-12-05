export const SYSTEM_DOCUMENT_LIST_PATH = '/apps/kuaizhizao/quality-management/system-documents';

export const systemDocumentCreatePath = () => `${SYSTEM_DOCUMENT_LIST_PATH}/new`;

export const systemDocumentEditPath = (id: number) =>
  `${SYSTEM_DOCUMENT_LIST_PATH}/${Number(id)}/edit`;

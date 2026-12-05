import type { NavigateFunction } from 'react-router-dom';
import { normalizeLinkedDocumentType } from '../../apps/kuaizhizao/utils/linkedDocumentDetail';

export const SALES_ORDER_LIST_PATH = '/apps/kuaizhizao/sales-management/sales-orders';

export function salesOrderDetailPath(id: number): string {
  return `${SALES_ORDER_LIST_PATH}/${id}`;
}

export function salesOrderEditPath(id: number): string {
  return `${SALES_ORDER_LIST_PATH}/${id}/edit`;
}

/** 详情走 UniTab 的单据。试点只登记销售订单。 */
const DETAIL_TAB_PATH: Record<string, (id: number) => string> = {
  sales_order: salesOrderDetailPath,
};

export function documentDetailTabPath(documentType: string, documentId: number): string | null {
  const type = normalizeLinkedDocumentType(documentType);
  const id = Number(documentId);
  const build = DETAIL_TAB_PATH[type];
  if (!build || !Number.isFinite(id) || id <= 0) return null;
  return build(id);
}

export function openDocumentDetail(
  navigate: NavigateFunction,
  openLinked: (documentType: string, documentId: number) => boolean,
  documentType: string,
  documentId: number,
): boolean {
  const tabPath = documentDetailTabPath(documentType, documentId);
  if (tabPath) {
    navigate(tabPath);
    return true;
  }
  return openLinked(documentType, documentId);
}

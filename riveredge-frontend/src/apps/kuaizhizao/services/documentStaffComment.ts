import { apiRequest } from '../../../services/api';

export interface DocumentStaffComment {
  id: number;
  body: string;
  created_by?: number | null;
  created_by_name?: string | null;
  created_at: string;
}

export function listSalesOrderStaffComments(salesOrderId: number): Promise<DocumentStaffComment[]> {
  return apiRequest<DocumentStaffComment[]>(
    `/apps/kuaizhizao/sales-orders/${salesOrderId}/staff-comments`,
    { method: 'GET' },
  );
}

export function createSalesOrderStaffComment(
  salesOrderId: number,
  body: string,
  mentionUserIds: number[],
): Promise<DocumentStaffComment> {
  return apiRequest<DocumentStaffComment>(
    `/apps/kuaizhizao/sales-orders/${salesOrderId}/staff-comments`,
    { method: 'POST', data: { body, mention_user_ids: mentionUserIds } },
  );
}

export function deleteSalesOrderStaffComment(
  salesOrderId: number,
  commentId: number,
): Promise<void> {
  return apiRequest<void>(
    `/apps/kuaizhizao/sales-orders/${salesOrderId}/staff-comments/${commentId}`,
    { method: 'DELETE' },
  );
}

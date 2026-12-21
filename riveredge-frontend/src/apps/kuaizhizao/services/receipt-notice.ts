/**
 * 收货通知单 API
 */

import { apiRequest } from '../../../services/api';

export interface ActionCapability {
  allowed: boolean;
  reason?: string | null;
}

export interface ReceiptNoticeCapabilities {
  update?: ActionCapability;
  delete?: ActionCapability;
  notify?: ActionCapability;
  withdraw?: ActionCapability;
  print?: ActionCapability;
  submit?: ActionCapability;
  withdraw_submit?: ActionCapability;
  approve?: ActionCapability;
  revoke_approval?: ActionCapability;
}

export interface ReceiptNoticeItem {
  id?: number;
  line_no?: number | null;
  material_id?: number;
  material_code?: string;
  material_name?: string;
  material_spec?: string | null;
  material_model?: string | null;
  partner_material_code?: string | null;
  partner_material_name?: string | null;
  material_unit?: string;
  notice_quantity?: number;
  /** 未税单价（通知行单价固定未税口径） */
  unit_price?: number;
  /** 含税录入单价（承接采购订单行；为空表示行单价即录入价） */
  display_unit_price?: number | null;
  /** 行税率（%），承接采购订单行 */
  tax_rate?: number | null;
  total_amount?: number;
  purchase_order_item_id?: number | null;
  warehouse_id?: number | null;
  warehouse_name?: string | null;
  inspection_required?: boolean | null;
  quality_requirements?: string | null;
  /** 行要求到货日期（承接采购订单行；没有来源行时取表头计划收货日期） */
  required_date?: string | null;
  notes?: string | null;
  attachments?: Array<{ uid?: string; name?: string; url?: string }> | null;
  aux_quantity?: number | null;
  aux_unit?: string | null;
  unit_conversion_rate?: number | null;
}

export interface ReceiptNotice {
  id?: number;
  notice_code?: string;
  /** 通知日期（单据日期） */
  notice_date?: string;
  purchase_order_id?: number;
  purchase_order_code?: string;
  supplier_id?: number;
  supplier_name?: string;
  supplier_contact?: string;
  supplier_phone?: string;
  department_id?: number | null;
  department_name?: string | null;
  warehouse_id?: number;
  warehouse_name?: string;
  planned_receipt_date?: string;
  /** 币种、汇率：与来源采购订单一致 */
  currency?: string;
  exchange_rate?: number;
  status?: string;
  review_status?: string;
  audit?: { phase?: string; allowed_actions?: string[] };
  notified_at?: string;
  purchase_receipt_id?: number;
  purchase_receipt_code?: string;
  total_quantity?: number;
  total_amount?: number;
  notes?: string;
  attachments?: Array<{ uid?: string; name?: string; url?: string }>;
  created_at?: string;
  updated_at?: string;
  lifecycle?: Record<string, unknown>;
  capabilities?: ReceiptNoticeCapabilities;
  /** include_items=true 时附带 */
  items?: ReceiptNoticeItem[];
}

export interface ReceiptNoticeNotifyPreviewResponse {
  target_type: string;
  summary: string;
  notice_code?: string;
  warehouse_required?: boolean;
  warehouse_id?: number | null;
  items: Array<{
    item_id?: number;
    purchase_order_item_id?: number | null;
    material_code: string;
    material_name: string;
    quantity: number;
    pushed_quantity?: number;
    max_push_quantity?: number;
    notice_quantity?: number;
  }>;
  tip?: string;
  has_blocking_issues?: boolean;
  blocking_reason?: string | null;
  line_blocking_issues?: string[];
}

const RECEIPT_NOTICE_LIMIT_MAX = 1000;

export interface ReceiptNoticeListParams {
  skip?: number;
  limit?: number;
  status?: string;
  status_in?: string;
  purchase_order_id?: number;
  supplier_id?: number;
  warehouse_id?: number;
  keyword?: string;
  notice_code?: string;
  purchase_order_code?: string;
  planned_start_date?: string;
  planned_end_date?: string;
  created_start_date?: string;
  created_end_date?: string;
  order_by?: string;
  /** 明细表格视图：附带通知明细 */
  include_items?: boolean;
}

export interface ReceiptNoticeListResult {
  data: ReceiptNotice[];
  total: number;
  success: boolean;
}

function clampReceiptNoticeLimit(limit: unknown): number | undefined {
  if (typeof limit !== 'number' || Number.isNaN(limit)) return undefined;
  return Math.max(1, Math.min(RECEIPT_NOTICE_LIMIT_MAX, Math.trunc(limit)));
}

export const receiptNoticeApi = {
  list: async (params?: ReceiptNoticeListParams): Promise<ReceiptNoticeListResult> => {
    const limit = clampReceiptNoticeLimit(params?.limit);
    const safeParams = limit != null ? { ...params, limit } : params;
    return apiRequest('/apps/kuaizhizao/receipt-notices', { method: 'GET', params: safeParams });
  },
  create: async (data: any) => apiRequest('/apps/kuaizhizao/receipt-notices', { method: 'POST', data }),
  update: async (id: string, data: any) =>
    apiRequest(`/apps/kuaizhizao/receipt-notices/${id}`, { method: 'PUT', data }),
  delete: async (id: string) => apiRequest(`/apps/kuaizhizao/receipt-notices/${id}`, { method: 'DELETE' }),
  get: async (id: string) => apiRequest(`/apps/kuaizhizao/receipt-notices/${id}`, { method: 'GET' }),
  previewNotify: async (id: string) =>
    apiRequest<ReceiptNoticeNotifyPreviewResponse>(`/apps/kuaizhizao/receipt-notices/${id}/notify/preview`, {
      method: 'GET',
    }),
  notify: async (id: string) =>
    apiRequest(`/apps/kuaizhizao/receipt-notices/${id}/notify`, { method: 'POST' }),
  statistics: async () =>
    apiRequest<{ total: number; pending: number; notified: number; received: number }>(
      '/apps/kuaizhizao/receipt-notices/statistics',
      { method: 'GET' },
    ),
  withdraw: async (id: string) =>
    apiRequest(`/apps/kuaizhizao/receipt-notices/${id}/withdraw`, { method: 'POST' }),
  commit: async (id: number) =>
    apiRequest(`/core/uni-audit/receipt_notice/${id}/submit`, { method: 'POST' }),
  submitForReview: async (id: number) =>
    apiRequest(`/core/uni-audit/receipt_notice/${id}/submit_review`, { method: 'POST' }),
  withdrawSubmit: async (id: number) =>
    apiRequest(`/core/uni-audit/receipt_notice/${id}/withdraw`, { method: 'POST' }),
  approve: async (id: number) =>
    apiRequest(`/core/uni-audit/receipt_notice/${id}/approve`, { method: 'POST' }),
  revokeApproval: async (id: number) =>
    apiRequest(`/core/uni-audit/receipt_notice/${id}/revoke`, { method: 'POST' }),
};

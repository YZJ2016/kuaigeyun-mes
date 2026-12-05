/**
 * 销售退货单类型（API 见 warehouse-execution / production warehouseApi）
 */

import { apiRequest } from '../../../services/api';

export interface ActionCapability {
  allowed: boolean;
  reason?: string | null;
}

export interface SalesReturnCapabilities {
  update: ActionCapability;
  delete: ActionCapability;
  confirm: ActionCapability;
  withdraw: ActionCapability;
  print: ActionCapability;
  submit?: ActionCapability;
  submit_review?: ActionCapability;
  withdraw_submit?: ActionCapability;
  approve?: ActionCapability;
  revoke_approval?: ActionCapability;
}

export interface SalesReturn {
  id?: number;
  return_code?: string;
  sales_delivery_id?: number;
  sales_delivery_code?: string;
  sales_order_id?: number;
  sales_order_code?: string;
  customer_id?: number;
  customer_name?: string;
  warehouse_id?: number;
  warehouse_name?: string;
  return_time?: string;
  return_reason?: string;
  return_type?: string;
  status?: string;
  review_status?: string;
  total_quantity?: number;
  total_amount?: number;
  currency_code?: string;
  exchange_rate?: number;
  /** 价格类型：含税 tax_inclusive / 不含税 tax_exclusive，建单时从来源出库单/订单带来 */
  price_type?: string | null;
  notes?: string;
  attachments?: Array<{ uid?: string; name?: string; url?: string }>;
  lifecycle?: Record<string, unknown>;
  capabilities?: SalesReturnCapabilities;
  audit?: {
    phase?: string;
    enabled?: boolean;
    mode?: string;
  } | null;
  items?: SalesReturnItem[];
}

export interface SalesReturnListParams {
  skip?: number;
  limit?: number;
  status?: string;
  sales_delivery_id?: number;
  customer_id?: number;
  warehouse_id?: number;
  keyword?: string;
  return_code?: string;
  sales_delivery_code?: string;
  sales_order_code?: string;
  return_start_date?: string;
  return_end_date?: string;
  created_start_date?: string;
  created_end_date?: string;
  order_by?: string;
  include_items?: boolean;
}

export interface SalesReturnListResult {
  data: SalesReturn[];
  total: number;
  success?: boolean;
}

export interface SalesReturnItem {
  id?: number;
  line_no?: number | null;
  material_id?: number;
  material_code?: string;
  material_name?: string;
  material_spec?: string;
  material_unit?: string;
  return_quantity?: number;
  unit_price?: number;
  /** 税率（%），来源销售出库行；没填时后端按来源行带过来落在行上 */
  tax_rate?: number | string | null;
  total_amount?: number;
  /** 行退货入库仓（确认入库按这个仓过账；表头仓只作新建行的默认值） */
  warehouse_id?: number | null;
  warehouse_name?: string | null;
  batch_number?: string;
  location_code?: string;
  sales_delivery_item_id?: number;
  notes?: string;
}

export function commitSalesReturn(id: number) {
  return apiRequest(`/core/uni-audit/sales_return/${id}/submit`, { method: 'POST' });
}

export function submitSalesReturnForReview(id: number) {
  return apiRequest(`/core/uni-audit/sales_return/${id}/submit_review`, { method: 'POST' });
}

export function withdrawSalesReturnSubmit(id: number) {
  return apiRequest(`/core/uni-audit/sales_return/${id}/withdraw`, { method: 'POST' });
}

export function approveSalesReturn(id: number) {
  return apiRequest(`/core/uni-audit/sales_return/${id}/approve`, { method: 'POST' });
}

export function revokeSalesReturn(id: number) {
  return apiRequest(`/core/uni-audit/sales_return/${id}/revoke`, { method: 'POST' });
}

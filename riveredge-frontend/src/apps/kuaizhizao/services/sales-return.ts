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
  /** 客户联系人 / 电话 / 客户订单号：建单时从来源出库单（其次订单）带入并落库 */
  customer_contact?: string | null;
  customer_phone?: string | null;
  customer_order_no?: string | null;
  warehouse_id?: number;
  warehouse_name?: string;
  return_time?: string;
  return_reason?: string;
  return_type?: string;
  status?: string;
  review_status?: string;
  total_quantity?: number;
  total_amount?: number;
  /** 未税金额 / 税额：退货行金额按行税率拆分汇总，后端派生 */
  untaxed_amount?: number | null;
  tax_amount?: number | null;
  currency_code?: string;
  exchange_rate?: number;
  /** 价格类型：含税 tax_inclusive / 不含税 tax_exclusive，建单时从来源出库单/订单带来 */
  price_type?: string | null;
  /** 立账策略（应收确认时点），建单时按客户 / 来源单据解析 */
  revenue_recognition?: string | null;
  /** 退货方式 / 退货地址：建单时没填则从来源出库单（其次订单）带入 */
  shipping_method?: string | null;
  tracking_number?: string | null;
  shipping_address?: string | null;
  /** 业务员 / 部门快照：建单时从来源出库单（其次订单）带入 */
  salesman_id?: number | null;
  salesman_name?: string | null;
  department_id?: number | null;
  department_name?: string | null;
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
  status_in?: string;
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
  material_model?: string;
  partner_material_code?: string;
  partner_material_name?: string;
  material_unit?: string;
  aux_quantity?: number | string | null;
  aux_unit?: string | null;
  unit_conversion_rate?: number | string | null;
  return_quantity?: number;
  unit_price?: number;
  /** 税率（%），来源销售出库行；没填时后端按来源行带过来落在行上 */
  tax_rate?: number | string | null;
  total_amount?: number;
  /** 赠品退回：建单时从来源出库行 / 订单行带入；赠品行金额为 0 */
  is_gift?: boolean;
  /** 属性（配置件专用）：随来源出库行 / 订单行带入 */
  variant_attributes?: Record<string, unknown> | string | null;
  /** 行退货入库仓（确认入库按这个仓过账；表头仓只作新建行的默认值） */
  warehouse_id?: number | null;
  warehouse_name?: string | null;
  batch_number?: string;
  location_code?: string;
  sales_delivery_item_id?: number;
  sales_order_item_id?: number | null;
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

/**
 * 发货通知单 API
 */

import { apiRequest } from '../../../services/api';

export interface ShipmentNoticeListParams {
  skip?: number;
  limit?: number;
  status?: string;
  sales_order_id?: number;
  customer_id?: number;
  warehouse_id?: number;
  keyword?: string;
  notice_code?: string;
  sales_order_code?: string;
  planned_start_date?: string;
  planned_end_date?: string;
  created_start_date?: string;
  created_end_date?: string;
  order_by?: string;
  /** 明细表格视图：附带通知明细 */
  include_items?: boolean;
}

export interface ShipmentNoticeListResult {
  data: ShipmentNotice[];
  total: number;
  success?: boolean;
}

export interface ActionCapability {
  allowed: boolean;
  reason?: string | null;
}

export interface ShipmentNoticeCapabilities {
  update: ActionCapability;
  delete: ActionCapability;
  notify: ActionCapability;
  withdraw: ActionCapability;
  print: ActionCapability;
  submit?: ActionCapability;
  withdraw_submit?: ActionCapability;
  approve?: ActionCapability;
  revoke_approval?: ActionCapability;
}

export interface ShipmentNotice {
  id?: number;
  notice_code?: string;
  sales_order_id?: number;
  sales_order_code?: string;
  customer_id?: number;
  customer_name?: string;
  customer_contact?: string;
  customer_phone?: string;
  /** 来源销售订单的客户订单号：建通知单时带入并落库 */
  customer_order_no?: string | null;
  warehouse_id?: number;
  warehouse_name?: string;
  planned_ship_date?: string;
  shipping_address?: string;
  /** 发货方式（字典 SHIPPING_METHOD 的存库值）：随来源销售订单带入 */
  shipping_method?: string | null;
  status?: string;
  review_status?: string;
  notified_at?: string;
  sales_delivery_id?: number;
  sales_delivery_code?: string;
  total_quantity?: number;
  total_amount?: number;
  /** 未税金额 / 税额：通知行金额按行税率拆分汇总，后端派生 */
  untaxed_amount?: number | null;
  tax_amount?: number | null;
  currency_code?: string;
  exchange_rate?: number;
  /** 价格类型：含税 tax_inclusive / 不含税 tax_exclusive，建单时从销售订单带来 */
  price_type?: string | null;
  /** 业务员 / 部门快照：建单时从销售订单带入 */
  salesman_id?: number | null;
  salesman_name?: string | null;
  department_id?: number | null;
  department_name?: string | null;
  notes?: string;
  attachments?: Array<{ uid?: string; name?: string; url?: string }>;
  created_at?: string;
  lifecycle?: Record<string, unknown>;
  capabilities?: ShipmentNoticeCapabilities;
  items?: ShipmentNoticeItem[];
}

export interface ShipmentNoticeItem {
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
  notice_quantity?: number;
  unit_price?: number;
  /** 税率（%），建单时从销售订单行带来；通知仓库生成出库时只读行上这个值 */
  tax_rate?: number | string | null;
  total_amount?: number;
  /** 赠品行：建单时从销售订单行带来，金额为 0；通知仓库生成出库时只读行上这个值 */
  is_gift?: boolean;
  /** 属性（配置件专用）：随来源销售订单行带来，通知仓库生成出库时只读行上这个值 */
  variant_attributes?: Record<string, unknown> | string | null;
  sales_order_item_id?: number;
  notes?: string;
}

export interface ShipmentNoticeNotifyPayload {
  /** 整单默认仓（兼容）；优先传 line_warehouses */
  warehouse_id?: number;
  warehouse_name?: string;
  /** 明细行出库仓库 {shipment_notice_item_id: warehouse_id} */
  line_warehouses?: Record<string, number>;
  line_warehouse_names?: Record<string, string>;
  /** 明细行库位 */
  line_location_ids?: Record<string, number>;
  line_location_codes?: Record<string, string>;
  /** draft=保存为草稿；confirm=提交审核（免审则已通过） */
  push_mode?: 'draft' | 'confirm';
}

export interface ShipmentNoticeNotifyPreviewPayload {
  warehouse_id?: number;
  line_warehouses?: Record<string, number>;
}

export interface ShipmentNoticePushPreviewResponse {
  target_type: string;
  summary: string;
  items: {
    item_id?: number;
    material_code: string;
    material_name: string;
    quantity: number;
    pushed_quantity?: number;
    max_push_quantity?: number;
    delivery_date?: string;
    suggested_action?: string;
  }[];
  tip?: string;
  has_blocking_issues?: boolean;
  blocking_reason?: string | null;
}

export interface ShipmentNoticeNotifyPreviewResponse {
  target_type: string;
  summary: string;
  notice_code?: string;
  warehouse_required?: boolean;
  line_warehouse_required?: boolean;
  warehouse_id?: number | null;
  items: {
    item_id?: number;
    sales_order_item_id?: number | null;
    material_id?: number | null;
    material_code: string;
    material_name: string;
    quantity: number;
    pushed_quantity?: number;
    max_push_quantity?: number;
    notice_quantity?: number;
    warehouse_id?: number | null;
    warehouse_name?: string | null;
  }[];
  tip?: string;
  has_blocking_issues?: boolean;
  blocking_reason?: string | null;
  line_blocking_issues?: string[];
}

export const shipmentNoticeApi = {
  list: async (params?: ShipmentNoticeListParams) =>
    apiRequest<ShipmentNoticeListResult>('/apps/kuaizhizao/shipment-notices', { method: 'GET', params }),
  create: async (data: any) => apiRequest('/apps/kuaizhizao/shipment-notices', { method: 'POST', data }),
  update: async (id: string, data: any) =>
    apiRequest(`/apps/kuaizhizao/shipment-notices/${id}`, { method: 'PUT', data }),
  delete: async (id: string) => apiRequest(`/apps/kuaizhizao/shipment-notices/${id}`, { method: 'DELETE' }),
  get: async (id: string) => apiRequest(`/apps/kuaizhizao/shipment-notices/${id}`, { method: 'GET' }),
  notify: async (id: string, data?: ShipmentNoticeNotifyPayload) =>
    apiRequest(`/apps/kuaizhizao/shipment-notices/${id}/notify`, { method: 'POST', data: data ?? {} }),
  previewNotify: async (id: string, data?: ShipmentNoticeNotifyPreviewPayload) =>
    apiRequest<ShipmentNoticeNotifyPreviewResponse>(`/apps/kuaizhizao/shipment-notices/${id}/notify/preview`, {
      method: 'POST',
      data: data ?? {},
    }),
  withdraw: async (id: string) =>
    apiRequest(`/apps/kuaizhizao/shipment-notices/${id}/withdraw`, { method: 'POST' }),
  commit: async (id: number) =>
    apiRequest(`/core/uni-audit/shipment_notice/${id}/submit`, { method: 'POST' }),
  submitForReview: async (id: number) =>
    apiRequest(`/core/uni-audit/shipment_notice/${id}/submit_review`, { method: 'POST' }),
  withdrawSubmit: async (id: number) =>
    apiRequest(`/core/uni-audit/shipment_notice/${id}/withdraw`, { method: 'POST' }),
  approve: async (id: number) =>
    apiRequest(`/core/uni-audit/shipment_notice/${id}/approve`, { method: 'POST' }),
  revokeApproval: async (id: number) =>
    apiRequest(`/core/uni-audit/shipment_notice/${id}/revoke`, { method: 'POST' }),
};

import { apiRequest } from '../../../services/api';
import type { DocumentAttachmentFile } from '../utils/documentAttachments';

export interface OrderChangeItem {
  id?: number;
  line_no?: number;
  source_item_id?: number;
  change_type?: string;
  material_id?: number;
  material_code?: string;
  material_name?: string;
  material_spec?: string;
  material_model?: string | null;
  partner_material_code?: string | null;
  partner_material_name?: string | null;
  material_unit?: string;
  before_quantity?: number;
  after_quantity?: number;
  before_aux_quantity?: number | null;
  after_aux_quantity?: number | null;
  after_aux_unit?: string | null;
  /** 变更后行换算率（采购变更新增行生效时落到订单行） */
  after_unit_conversion_rate?: number | string | null;
  /** 新增行是否赠品：生效时落到订单行，赠品行金额为 0；改行沿用原订单行的值 */
  after_is_gift?: boolean | null;
  /** 新增行属性（配置件专用）：生效时落到订单行 */
  after_variant_attributes?: Record<string, unknown> | null;
  before_unit_price?: number;
  after_unit_price?: number;
  /** 税率（%）：改单没传沿用原订单行；新增行必填，生效时写入订单行 */
  tax_rate?: number | string | null;
  /** 变更前 / 变更后行税率（%）（采购变更单落库并回显） */
  before_tax_rate?: number | string | null;
  after_tax_rate?: number | string | null;
  /** 变更后质量要求 / 是否检验（采购变更新增行生效时落到订单行） */
  after_quality_requirements?: string | null;
  after_inspection_required?: boolean | null;
  before_delivery_date?: string;
  after_delivery_date?: string;
  before_excl_amount?: number | string | null;
  before_tax_amount?: number | string | null;
  before_incl_amount?: number | string | null;
  after_excl_amount?: number | string | null;
  after_tax_amount?: number | string | null;
  after_incl_amount?: number | string | null;
  incl_delta_amount?: number | string | null;
  before_amount?: number;
  after_amount?: number;
  delta_amount?: number;
  notes?: string;
  /** 行附件（采购变更新增行生效时落到订单行） */
  attachments?: DocumentAttachmentFile[];
}

export interface SalesOrderChange {
  id?: number;
  change_code?: string;
  source_order_id?: number;
  source_order_code?: string;
  change_version?: number;
  customer_id?: number;
  customer_name?: string;
  partner_name?: string;
  /** 来源销售订单的业务员 / 部门快照（建变更单时带入） */
  salesman_id?: number | null;
  salesman_name?: string | null;
  department_id?: number | null;
  department_name?: string | null;
  change_category?: string;
  change_reason?: string;
  /** 变更申请日期（不传取当天） */
  change_date?: string | null;
  effective_date?: string | null;
  status?: string;
  review_status?: string;
  before_total_quantity?: number;
  after_total_quantity?: number;
  before_total_amount?: number;
  after_total_amount?: number;
  delta_amount?: number;
  applied_at?: string;
  created_at?: string;
  items?: OrderChangeItem[];
  lifecycle?: Record<string, unknown>;
  /** 表头变更 patch；没有表头变更时后端存 null */
  header_changes?: Record<string, unknown> | null;
  notes?: string;
  attachments?: Array<{ uid?: string; name?: string; url?: string }>;
  capabilities?: SalesOrderChangeCapabilities;
  audit?: { phase?: string; allowed_actions?: string[] };
  /** 单据头附件（上传字段 attachments） */
  attachments?: import('../utils/documentAttachments').DocumentAttachmentFile[];
}

export interface ActionCapability {
  allowed: boolean;
  reason?: string | null;
}

export interface SalesOrderChangeCapabilities {
  update?: ActionCapability;
  delete?: ActionCapability;
  submit?: ActionCapability;
  withdraw_submit?: ActionCapability;
  approve?: ActionCapability;
  apply?: ActionCapability;
  preview_impact?: ActionCapability;
  print?: ActionCapability;
  reopen?: ActionCapability;
}

export interface ChangeImpactPreview {
  blocking_errors?: string[];
  warnings?: string[];
  affected_demands?: Array<Record<string, unknown>>;
  affected_computations?: Array<Record<string, unknown>>;
  affected_plans?: Array<Record<string, unknown>>;
  affected_work_orders?: Array<Record<string, unknown>>;
  affected_receipt_notices?: Array<Record<string, unknown>>;
  affected_inbounds?: Array<Record<string, unknown>>;
  recommended_actions?: string[];
}

export interface SalesOrderChangeListParams {
  skip?: number;
  limit?: number;
  source_order_id?: number;
  status?: string;
  lifecycle_stage?: string;
  lifecycle_stage_in?: string;
  customer_id?: number;
  change_category?: string;
  keyword?: string;
  change_code?: string;
  source_order_code?: string;
  start_date?: string;
  end_date?: string;
  order_by?: string;
  /** 列表附带明细预览 */
  include_items?: boolean;
}

export interface SalesOrderChangeListResult {
  items: SalesOrderChange[];
  total: number;
}

export async function listSalesOrderChanges(
  params: SalesOrderChangeListParams = {},
): Promise<SalesOrderChangeListResult> {
  return apiRequest('/apps/kuaizhizao/sales-order-change-orders', { method: 'GET', params });
}

export async function listSalesOrderChangesByOrder(orderId: number): Promise<SalesOrderChange[]> {
  return apiRequest(`/apps/kuaizhizao/sales-order-change-orders/by-order/${orderId}`);
}

export async function getSalesOrderChange(id: number): Promise<SalesOrderChange> {
  return apiRequest(`/apps/kuaizhizao/sales-order-change-orders/${id}`);
}

export async function createSalesOrderChangeFromOrder(
  orderId: number,
  changeReason = '订单变更',
  changeCode?: string,
): Promise<SalesOrderChange> {
  return apiRequest(`/apps/kuaizhizao/sales-order-change-orders/from-order/${orderId}`, {
    method: 'POST',
    params: { change_reason: changeReason, change_code: changeCode || undefined },
  });
}

export async function updateSalesOrderChange(id: number, data: Partial<SalesOrderChange>): Promise<SalesOrderChange> {
  return apiRequest(`/apps/kuaizhizao/sales-order-change-orders/${id}`, { method: 'PUT', data });
}

export async function deleteSalesOrderChange(id: number): Promise<void> {
  return apiRequest(`/apps/kuaizhizao/sales-order-change-orders/${id}`, { method: 'DELETE' });
}

export async function submitSalesOrderChange(id: number): Promise<SalesOrderChange> {
  return apiRequest(`/apps/kuaizhizao/sales-order-change-orders/${id}/submit`, { method: 'POST' });
}

export async function submitSalesOrderChangeForReview(id: number): Promise<SalesOrderChange> {
  return apiRequest(`/core/uni-audit/sales_order_change/${id}/submit_review`, { method: 'POST' });
}

export async function revokeSalesOrderChange(id: number): Promise<SalesOrderChange> {
  return apiRequest(`/core/uni-audit/sales_order_change/${id}/revoke`, { method: 'POST' });
}

export async function approveSalesOrderChange(id: number, approved: boolean, reviewRemarks?: string): Promise<SalesOrderChange> {
  return apiRequest(`/apps/kuaizhizao/sales-order-change-orders/${id}/approve`, {
    method: 'POST',
    data: { approved, review_remarks: reviewRemarks },
  });
}

export async function withdrawSalesOrderChange(id: number): Promise<SalesOrderChange> {
  return apiRequest(`/apps/kuaizhizao/sales-order-change-orders/${id}/withdraw`, { method: 'POST' });
}

export async function applySalesOrderChange(id: number): Promise<SalesOrderChange> {
  return apiRequest(`/apps/kuaizhizao/sales-order-change-orders/${id}/apply`, { method: 'POST' });
}

export async function previewSalesOrderChangeImpact(id: number): Promise<ChangeImpactPreview> {
  return apiRequest(`/apps/kuaizhizao/sales-order-change-orders/${id}/preview-impact`, { method: 'POST' });
}

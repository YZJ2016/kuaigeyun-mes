/**
 * 生产入库通知 API
 */

import { apiRequest } from '../../../services/api';
import type { ActionCapability } from './receipt-notice';
import type { AuditPhaseRecord } from '../../../components/uni-audit/AuditPhaseBadge';

export interface ProductionInboundNoticeCapabilities {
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

export interface ProductionInboundNoticeItem {
  id?: number;
  notice_id?: number;
  /** 行号：通知仓库时沿用到入库明细行 */
  line_no?: number;
  material_id?: number;
  material_code?: string;
  material_name?: string;
  material_spec?: string | null;
  material_model?: string | null;
  /** 客户料号 / 客户品名快照（工单关联销售订单的客户） */
  partner_material_code?: string | null;
  partner_material_name?: string | null;
  material_unit?: string;
  /** 副数量 / 副单位 / 换算率（物料启用双计量时随行） */
  aux_quantity?: number | string | null;
  aux_unit?: string | null;
  unit_conversion_rate?: number | string | null;
  notice_quantity?: number;
  receipt_kind?: string;
  /** 行仓库 / 库位：建单时跟随表头仓库，通知仓库后原样带到入库明细行 */
  warehouse_id?: number;
  warehouse_name?: string;
  location_id?: number | null;
  location_code?: string | null;
  batch_number?: string | null;
  production_date?: string | null;
  expiry_date?: string | null;
  /** 来源报工记录（行上的工单是表头工单） */
  work_order_reporting_id?: number | null;
  /** 回链的入库明细行（FG / SF 入库单） */
  production_inbound_notice_item_id?: number | null;
  notes?: string | null;
  /** 已入库 / 待入库数量（按回链本行的已入库明细合计派生） */
  received_quantity?: number;
  remaining_quantity?: number;
}

export interface ProductionInboundNotice extends AuditPhaseRecord {
  id?: number;
  notice_code?: string;
  work_order_id?: number;
  work_order_code?: string;
  /** 表头产品是工单产品的快照（只读） */
  product_id?: number;
  product_code?: string | null;
  product_name?: string;
  /** 工单所在车间（随工单带出，只读） */
  workshop_id?: number | null;
  workshop_name?: string | null;
  /** 经办部门（id + 名称快照） */
  department_id?: number | null;
  department_name?: string | null;
  warehouse_id?: number;
  warehouse_name?: string;
  planned_inbound_date?: string;
  status?: string;
  review_status?: string;
  /** 通知仓库时间（系统在通知仓库时落） */
  notified_at?: string;
  finished_goods_receipt_id?: number | null;
  finished_goods_receipt_code?: string;
  semi_finished_goods_receipt_id?: number | null;
  semi_finished_goods_receipt_code?: string;
  related_receipt_ids?: number[] | null;
  total_quantity?: number;
  notes?: string;
  attachments?: Array<Record<string, unknown>> | null;
  created_by_name?: string | null;
  created_at?: string;
  updated_at?: string;
  capabilities?: ProductionInboundNoticeCapabilities;
  items?: ProductionInboundNoticeItem[];
}

export const productionInboundNoticeApi = {
  list: async (params?: Record<string, unknown>) =>
    apiRequest('/apps/kuaizhizao/production-inbound-notices', { method: 'GET', params }),
  create: async (data: unknown) =>
    apiRequest('/apps/kuaizhizao/production-inbound-notices', { method: 'POST', data }),
  createFromWorkOrder: async (data: Record<string, unknown>) =>
    apiRequest('/apps/kuaizhizao/production-inbound-notices/from-work-order', {
      method: 'POST',
      data,
    }),
  update: async (id: number, data: unknown) =>
    apiRequest(`/apps/kuaizhizao/production-inbound-notices/${id}`, { method: 'PUT', data }),
  delete: async (id: number) =>
    apiRequest(`/apps/kuaizhizao/production-inbound-notices/${id}`, { method: 'DELETE' }),
  get: async (id: number) =>
    apiRequest(`/apps/kuaizhizao/production-inbound-notices/${id}`, { method: 'GET' }),
  /** 工单可通知入库剩余量（取单预填：生产数量 - 已入占用 - 已通知占用） */
  getWorkOrderRemaining: async (workOrderId: number) =>
    apiRequest('/apps/kuaizhizao/production-inbound-notices/work-order-remaining', {
      method: 'GET',
      params: { work_order_id: workOrderId },
    }) as Promise<{
      work_order_id: number;
      planned_quantity: number;
      inbound_occupied_quantity: number;
      notice_occupied_quantity: number;
      remaining_quantity: number;
    }>,
  previewNotify: async (id: number) =>
    apiRequest(`/apps/kuaizhizao/production-inbound-notices/${id}/notify/preview`, { method: 'GET' }),
  notify: async (id: number) =>
    apiRequest(`/apps/kuaizhizao/production-inbound-notices/${id}/notify`, { method: 'POST' }),
  submit: async (id: number) =>
    apiRequest(`/core/uni-audit/production_inbound_notice/${id}/submit`, { method: 'POST' }),
  submitForReview: async (id: number) =>
    apiRequest(`/core/uni-audit/production_inbound_notice/${id}/submit_review`, { method: 'POST' }),
  approve: async (id: number) =>
    apiRequest(`/core/uni-audit/production_inbound_notice/${id}/approve`, { method: 'POST' }),
  reject: async (id: number, reason?: string) =>
    apiRequest(`/core/uni-audit/production_inbound_notice/${id}/reject`, {
      method: 'POST',
      data: { reason },
    }),
  withdrawSubmit: async (id: number) =>
    apiRequest(`/core/uni-audit/production_inbound_notice/${id}/withdraw`, { method: 'POST' }),
  revokeApproval: async (id: number) =>
    apiRequest(`/core/uni-audit/production_inbound_notice/${id}/revoke`, { method: 'POST' }),
};
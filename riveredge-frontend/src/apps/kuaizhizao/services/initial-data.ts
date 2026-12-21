/**
 * 期初数据导入服务
 *
 * 提供期初数据导入相关的API调用接口
 *
 * @author Luigi Lu
 * @date 2026-01-15
 */

import { apiRequest } from '../../../services/api';

/**
 * 期初库存导入请求
 */
export interface InitialInventoryImportRequest {
  /** 二维数组数据（从 uni_import 组件传递） */
  data: any[][];
  /** 快照时间点（可选） */
  snapshot_time?: string;
}

/**
 * 期初库存导入响应
 */
export interface InitialInventoryImportResponse {
  /** 成功数量 */
  success_count: number;
  /** 失败数量 */
  failure_count: number;
  /** 错误列表 */
  errors: Array<{
    row: number;
    error: string;
  }>;
  /** 总数 */
  total: number;
}

/**
 * 导入期初库存
 */
export async function importInitialInventory(
  data: any[][],
  snapshotTime?: string
): Promise<InitialInventoryImportResponse> {
  return apiRequest<InitialInventoryImportResponse>('/apps/kuaizhizao/initial-data/inventory/import', {
    method: 'POST',
    data: {
      data,
      snapshot_time: snapshotTime,
    },
  });
}

/**
 * 导入期初在制品
 */
export async function importInitialWIP(
  data: any[][],
  snapshotTime?: string
): Promise<InitialInventoryImportResponse> {
  return apiRequest<InitialInventoryImportResponse>('/apps/kuaizhizao/initial-data/wip/import', {
    method: 'POST',
    data: {
      data,
      snapshot_time: snapshotTime,
    },
  });
}

/**
 * 导入期初应收应付
 */
export async function importInitialReceivablesPayables(
  data: any[][],
  snapshotTime?: string
): Promise<InitialInventoryImportResponse> {
  return apiRequest<InitialInventoryImportResponse>(
    '/apps/kuaizhizao/initial-data/receivables-payables/import',
    {
      method: 'POST',
      data: {
        data,
        snapshot_time: snapshotTime,
      },
    }
  );
}

/**
 * 期初单据页签
 */
export type InitialDocumentStage = 'inventory' | 'wip' | 'receivables_payables';

/**
 * 期初单据列表行（不同页签字段不同，公共字段：id/code/name/status）
 */
export interface InitialDocumentItem {
  id: number | string;
  doc_id?: number;
  code: string;
  name?: string | null;
  status?: string | null;
  /** 期初库存：即时库存是否已记满 */
  stock_posted?: boolean;
  item_count?: number;
  posted_count?: number;
  warehouse_name?: string | null;
  total_quantity?: string;
  total_amount?: string;
  remaining_amount?: string;
  receipt_time?: string | null;
  type?: string;
  partner_name?: string | null;
  business_date?: string | null;
  due_date?: string | null;
  product_code?: string | null;
  product_name?: string | null;
  quantity?: string;
  workshop_name?: string | null;
  actual_start_date?: string | null;
}

export interface InitialDocumentListResponse {
  items: InitialDocumentItem[];
  total: number;
}

/**
 * 期初数据三个页签的已导入单据列表（按单号、名称搜索）
 */
export async function listInitialDocuments(
  stage: InitialDocumentStage,
  keyword?: string,
  current: number = 1,
  pageSize: number = 20
): Promise<InitialDocumentListResponse> {
  return apiRequest<InitialDocumentListResponse>(
    '/apps/kuaizhizao/initial-data/documents',
    {
      method: 'GET',
      params: {
        stage,
        keyword: keyword || undefined,
        skip: (current - 1) * pageSize,
        limit: pageSize,
      },
    }
  );
}

/**
 * 期初库存重新过账响应
 */
export interface InitialInventoryRepostResponse {
  receipt_id: number;
  posted_count: number;
  skipped_count: number;
  stock_posted: boolean;
}

/**
 * 期初库存重新过账：只补未记入即时库存的行，已记行跳过
 */
export async function repostInitialInventoryDocument(
  receiptId: number
): Promise<InitialInventoryRepostResponse> {
  return apiRequest<InitialInventoryRepostResponse>(
    `/apps/kuaizhizao/initial-data/inventory/documents/${receiptId}/repost`,
    {
      method: 'POST',
    }
  );
}

/**
 * 上线倒计时
 */
export interface LaunchCountdown {
  id: number;
  tenant_id: number;
  launch_date: string;
  snapshot_time?: string;
  status: string;
  progress?: Record<string, any>;
  notes?: string;
  created_at: string;
  updated_at: string;
}

/**
 * 创建或更新上线倒计时
 */
export async function createOrUpdateCountdown(
  launchDate: string,
  snapshotTime?: string
): Promise<LaunchCountdown> {
  return apiRequest<LaunchCountdown>('/apps/kuaizhizao/initial-data/countdown', {
    method: 'POST',
    data: {
      launch_date: launchDate,
      snapshot_time: snapshotTime,
    },
  });
}

/**
 * 获取上线倒计时
 */
export async function getCountdown(): Promise<LaunchCountdown | null> {
  return apiRequest<LaunchCountdown | null>('/apps/kuaizhizao/initial-data/countdown', {
    method: 'GET',
  });
}

export interface WizardCountdownPatch {
  snapshot_time?: string | null;
  wizard_step?: number;
  stage?: 'inventory' | 'wip' | 'receivables_payables';
  stage_status?: 'pending' | 'in_progress' | 'completed' | 'skipped';
}

/**
 * 持久化向导快照、当前步骤及各阶段完成/跳过状态
 */
export async function patchWizardCountdown(body: WizardCountdownPatch): Promise<LaunchCountdown> {
  return apiRequest<LaunchCountdown>('/apps/kuaizhizao/initial-data/countdown/wizard', {
    method: 'PATCH',
    data: body,
  });
}

/**
 * 完成上线倒计时
 */
export async function completeCountdown(): Promise<LaunchCountdown> {
  return apiRequest<LaunchCountdown>('/apps/kuaizhizao/initial-data/countdown/complete', {
    method: 'POST',
  });
}

/**
 * 动态数据补偿请求
 */
export interface DataCompensationRequest {
  snapshot_time: string;
  launch_date: string;
}

/**
 * 动态数据补偿响应
 */
export interface DataCompensationResponse {
  inventory_compensation: {
    success_count: number;
    failure_count: number;
    errors: any[];
  };
  wip_compensation: {
    success_count: number;
    failure_count: number;
    errors: any[];
  };
  receivables_payables_compensation: {
    success_count: number;
    failure_count: number;
    errors: any[];
  };
  total_compensation_count: number;
}

/**
 * 计算动态数据补偿
 */
export async function calculateCompensation(
  snapshotTime: string,
  launchDate: string
): Promise<DataCompensationResponse> {
  return apiRequest<DataCompensationResponse>('/apps/kuaizhizao/initial-data/compensation', {
    method: 'POST',
    data: {
      snapshot_time: snapshotTime,
      launch_date: launchDate,
    },
  });
}


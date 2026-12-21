/**
 * 库存调拨相关服务
 */

import { apiRequest } from '../../../services/api';

export const inventoryTransferApi = {
  // 获取调拨单列表
  list: async (params?: any) => {
    return apiRequest('/apps/kuaizhizao/inventory-transfers', { method: 'GET', params });
  },

  // 获取库内移位单列表
  listBinTransfers: async (params?: any) => {
    return apiRequest('/apps/kuaizhizao/bin-transfers', { method: 'GET', params });
  },

  // 创建调拨单
  create: async (data: any) => {
    return apiRequest('/apps/kuaizhizao/inventory-transfers', { method: 'POST', data });
  },

  // 创建库内移位单
  createBinTransfer: async (data: any) => {
    return apiRequest('/apps/kuaizhizao/bin-transfers', { method: 'POST', data });
  },

  // 更新调拨单
  update: async (id: string, data: any) => {
    return apiRequest(`/apps/kuaizhizao/inventory-transfers/${id}`, { method: 'PUT', data });
  },

  // 获取调拨单详情
  get: async (id: string) => {
    return apiRequest(`/apps/kuaizhizao/inventory-transfers/${id}`, { method: 'GET' });
  },

  // 添加调拨明细
  createItem: async (transferId: string, data: any) => {
    return apiRequest(`/apps/kuaizhizao/inventory-transfers/${transferId}/items`, { method: 'POST', data });
  },

  // 更新调拨明细
  updateItem: async (transferId: string, itemId: string, data: any) => {
    return apiRequest(`/apps/kuaizhizao/inventory-transfers/${transferId}/items/${itemId}`, { method: 'PUT', data });
  },

  // 删除调拨明细
  deleteItem: async (transferId: string, itemId: string) => {
    return apiRequest(`/apps/kuaizhizao/inventory-transfers/${transferId}/items/${itemId}`, { method: 'DELETE' });
  },

  // 执行调拨（更新库存）
  execute: async (id: string) => {
    return apiRequest(`/apps/kuaizhizao/inventory-transfers/${id}/execute`, { method: 'POST' });
  },

  // 数据互通：读取调拨出站目标
  getPushBinding: async () =>
    apiRequest<{
      targets?: Array<{
        target_profile: string;
        connection_code?: string;
        save_api_uuid?: string;
        push_mode?: 'auto' | 'manual';
        trigger_actions?: string[];
        action_apis?: Record<string, string>;
        destination_kind?: 'api' | 'data_source';
        data_source_uuid?: string;
        dataset_uuid?: string;
        user_saved?: boolean;
        push_enabled?: boolean;
      }>;
      trigger_actions?: string[];
      connection_code?: string;
      save_api_uuid?: string;
      sync_mode?: string;
      schedule_interval_minutes?: number;
      targets_configured?: boolean;
    }>('/apps/kuaizhizao/inventory-transfers/push-binding'),

  // 数据互通：保存调拨出站目标
  savePushBinding: async (payload: {
    targets?: Array<{
      target_profile: string;
      connection_code?: string;
      save_api_uuid?: string;
      push_mode?: 'auto' | 'manual';
      trigger_actions?: string[];
      action_apis?: Record<string, string>;
      destination_kind?: 'api' | 'data_source';
      data_source_uuid?: string;
      dataset_uuid?: string;
      user_saved?: boolean;
      push_enabled?: boolean;
    }>;
    trigger_actions?: string[];
    connection_code?: string;
    save_api_uuid?: string;
    sync_mode?: string;
    schedule_interval_minutes?: number;
  }) =>
    apiRequest('/apps/kuaizhizao/inventory-transfers/push-binding', {
      method: 'PUT',
      data: payload,
    }),

  // 删除调拨单
  delete: async (id: string) => {
    return apiRequest(`/apps/kuaizhizao/inventory-transfers/${id}`, { method: 'DELETE' });
  },
};

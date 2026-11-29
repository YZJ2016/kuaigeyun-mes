import { apiRequest } from '../../../../services/api';

const base = '/apps/kuaireport/distribution';

export type ResourceType = 'report' | 'dashboard';

export interface GrantRow {
  id: number;
  resource_type: string;
  resource_id: number;
  role_id: number;
  permission: string;
}

export function grantShare(data: {
  resource_type: ResourceType;
  resource_id: number;
  role_id: number;
  permission?: string;
}) {
  return apiRequest(`${base}/grants`, { method: 'POST', data });
}

/** 已授权列表：按资源查 apps_kuaireport_share_grants */
export function listGrants(resourceType: ResourceType, resourceId: number) {
  return apiRequest<GrantRow[]>(`${base}/grants`, {
    method: 'GET',
    params: { resource_type: resourceType, resource_id: resourceId },
  });
}

export function canView(resourceType: ResourceType, resourceId: number) {
  return apiRequest<{ allowed: boolean }>(`${base}/grants/can-view`, {
    method: 'GET',
    params: { resource_type: resourceType, resource_id: resourceId },
  });
}

export function createSubscription(data: {
  report_id: number;
  name: string;
  recipient_user_ids: number[];
  cron?: string;
  channel?: 'inbox';
  filters?: Record<string, unknown>;
  attach_excel?: boolean;
  is_active?: boolean;
}) {
  return apiRequest(`${base}/subscriptions`, { method: 'POST', data });
}

export function listReportVersions(reportId: number) {
  return apiRequest(`${base}/reports/${reportId}/versions`, { method: 'GET' });
}

export function restoreReportVersion(reportId: number, versionNo: number) {
  return apiRequest(`${base}/reports/${reportId}/versions/${versionNo}/restore`, {
    method: 'POST',
  });
}

export function backfillDashboards() {
  return apiRequest(`${base}/dashboards/backfill-versions`, { method: 'POST' });
}

export function listDashboardVersions(dashboardId: number) {
  return apiRequest(`${base}/dashboards/${dashboardId}/versions`, { method: 'GET' });
}

export function restoreDashboardVersion(dashboardId: number, versionNo: number) {
  return apiRequest(`${base}/dashboards/${dashboardId}/versions/${versionNo}/restore`, {
    method: 'POST',
  });
}

export interface SubscriptionRow {
  id: number;
  report_id: number;
  name: string;
  cron: string;
  channel: string;
  recipient_user_ids: number[];
  filters?: Record<string, unknown> | null;
  attach_excel: boolean;
  is_active: boolean;
  scheduled_task_uuid?: string;
  last_run_at?: string | null;
  last_run_status?: string | null;
  last_run_error?: string | null;
}

export interface ShareAccessLogRow {
  id: number;
  resource_type: string;
  resource_id: number;
  share_token?: string;
  action: string;
  client_ip?: string;
  user_agent?: string;
  success: boolean;
  detail?: string;
  created_at?: string;
}

const appBase = '/apps/kuaireport';

export function listSubscriptions(reportId?: number) {
  return apiRequest<SubscriptionRow[]>(`${appBase}/reports/subscriptions`, {
    method: 'GET',
    params: reportId ? { report_id: reportId } : undefined,
  });
}

export function updateSubscription(
  id: number,
  data: {
    name: string;
    recipient_user_ids: number[];
    cron?: string;
    filters?: Record<string, unknown>;
    attach_excel?: boolean;
    is_active?: boolean;
  },
) {
  return apiRequest<SubscriptionRow>(`${appBase}/reports/subscriptions/${id}`, {
    method: 'PUT',
    data,
  });
}

export function deleteSubscription(id: number) {
  return apiRequest(`${appBase}/reports/subscriptions/${id}`, { method: 'DELETE' });
}

export function runSubscription(id: number) {
  return apiRequest<{ success: boolean; error?: string }>(
    `${appBase}/reports/subscriptions/${id}/run`,
    { method: 'POST' },
  );
}

export function listShareAccessLogs(params: {
  resource_type?: ResourceType;
  resource_id?: number;
  limit?: number;
  offset?: number;
}) {
  return apiRequest<{ items: ShareAccessLogRow[]; total: number }>(
    `${appBase}/share-access-logs`,
    { method: 'GET', params },
  );
}

export function updateShareSettings(
  resourceType: 'reports' | 'dashboards',
  resourceId: number,
  data: { expires_at: string; password?: string; allow_ip_cidrs?: string[] },
) {
  return apiRequest<{ is_shared: boolean; share_path: string; expires_at: string }>(
    `${appBase}/${resourceType}/${resourceId}/share-settings`,
    { method: 'PUT', data },
  );
}

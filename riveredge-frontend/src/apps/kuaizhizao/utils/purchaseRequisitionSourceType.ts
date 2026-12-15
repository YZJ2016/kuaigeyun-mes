/**
 * 采购申请头 source_type（后端多为 PascalCase，如 DemandComputation）→ 用户可见文案
 * 与 components.documentTrackingPanel.docType.* 对齐，避免界面出现内部类型码。
 */

import type { TFunction } from 'i18next';

/** 后端写入值 → docType i18n 后缀（蛇形，与 locales 键一致） */
const SOURCE_TYPE_TO_DOC_SUFFIX: Record<string, string> = {
  DemandComputation: 'demand_computation',
  demand_computation: 'demand_computation',
  ReplenishmentSuggestion: 'replenishment_suggestion',
  replenishment_suggestion: 'replenishment_suggestion',
  SalesOrder: 'sales_order',
  sales_order: 'sales_order',
  SalesForecast: 'sales_forecast',
  sales_forecast: 'sales_forecast',
  WorkOrder: 'work_order',
  work_order: 'work_order',
  MaterialCall: 'material_call_request',
  material_call: 'material_call_request',
  MaterialCallRequest: 'material_call_request',
  material_call_request: 'material_call_request',
};

/** 六种来源徽章色，彼此不同。主动申请没有来源单号，用 default。 */
const SOURCE_SUFFIX_MARKER_COLOR: Record<string, string> = {
  demand_computation: 'purple',
  work_order: 'green',
  sales_order: 'blue',
  sales_forecast: 'orange',
  replenishment_suggestion: 'gold',
  material_call_request: 'cyan',
};

export const PURCHASE_REQUISITION_ACTIVE_SOURCE_MARKER_COLOR = 'default';

export function purchaseRequisitionSourceMarkerColor(raw: string | undefined | null): string {
  const norm = String(raw ?? '').trim();
  if (!norm) return PURCHASE_REQUISITION_ACTIVE_SOURCE_MARKER_COLOR;
  const suffix = SOURCE_TYPE_TO_DOC_SUFFIX[norm] ?? pascalToSnakeCase(norm);
  return SOURCE_SUFFIX_MARKER_COLOR[suffix] ?? 'magenta';
}

function pascalToSnakeCase(s: string): string {
  return s
    .replace(/([a-z\d])([A-Z])/g, '$1_$2')
    .replace(/([A-Z]+)([A-Z][a-z])/g, '$1_$2')
    .toLowerCase();
}

export function formatPurchaseRequisitionSourceType(
  raw: string | undefined | null,
  t: TFunction
): string {
  if (raw == null || !String(raw).trim()) return '-';
  const norm = String(raw).trim();
  const suffix = SOURCE_TYPE_TO_DOC_SUFFIX[norm] ?? pascalToSnakeCase(norm);
  return t(`components.documentTrackingPanel.docType.${suffix}`, { defaultValue: norm });
}

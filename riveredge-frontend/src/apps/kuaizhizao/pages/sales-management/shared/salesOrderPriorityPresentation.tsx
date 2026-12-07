/**
 * 销售订单优先级展示（表单选项与列表徽章唯一路径）。
 * 取值与工单 / 叫料单 / 委外工单同一套四档 low / normal / high / urgent；
 * 订单评审下推时按档带来（评审紧急程度存 low / normal / high，早期另有 urgent）。
 */

import React from 'react';
import type { TFunction } from 'i18next';
import { MarkerTag } from '../../../../../constants/statusBadges';

export function buildSalesOrderPriorityOptions(t: TFunction) {
  return [
    { label: t('field.document.priorityLow'), value: 'low' },
    { label: t('field.document.priorityNormal'), value: 'normal' },
    { label: t('field.document.priorityHigh'), value: 'high' },
    { label: t('field.document.priorityUrgent'), value: 'urgent' },
  ];
}

export function translateSalesOrderPriority(t: TFunction, value?: string | null): string {
  const key = String(value ?? 'normal').trim().toLowerCase();
  const option = buildSalesOrderPriorityOptions(t).find((o) => o.value === key);
  return option?.label ?? String(value ?? '');
}

/** 优先级徽章颜色：低灰 → 正常蓝 → 高橙 → 紧急红（非流程状态，用 MarkerTag） */
export function salesOrderPriorityMarkerColor(value?: string | null): string {
  switch (String(value ?? 'normal').trim().toLowerCase()) {
    case 'low':
      return 'default';
    case 'high':
      return 'warning';
    case 'urgent':
      return 'error';
    default:
      return 'processing';
  }
}

export function renderSalesOrderPriorityMarkerTag(
  t: TFunction,
  value?: string | null,
): React.ReactNode {
  return (
    <MarkerTag color={salesOrderPriorityMarkerColor(value)}>
      {translateSalesOrderPriority(t, value)}
    </MarkerTag>
  );
}

/**
 * 集团分配批量结果展示：逐条区分成功 / 跳过 / 失败，部分失败不得显示为全部成功。
 */

import React, { useMemo } from 'react';
import { Alert, List, Tag, Typography } from 'antd';
import { useTranslation } from 'react-i18next';
import type {
  GroupAssignmentBatchResult,
  GroupAssignmentResultItem,
} from '../../services/groupAssignment';

const FAILURE_PREFIX = /^fail|^error/;
const SKIPPED_STATUSES = new Set(['skipped', 'already_assigned']);

export type GroupAssignmentItemTone = 'success' | 'skipped' | 'failed';

export function resolveResultItemTone(item: GroupAssignmentResultItem): GroupAssignmentItemTone {
  const status = String(item.status || '').toLowerCase();
  if (FAILURE_PREFIX.test(status)) return 'failed';
  if (SKIPPED_STATUSES.has(status)) return 'skipped';
  return 'success';
}

const TONE_TAG_COLOR: Record<GroupAssignmentItemTone, string> = {
  success: 'success',
  skipped: 'warning',
  failed: 'error',
};

function recordLabel(item: GroupAssignmentResultItem): string {
  return item.sourceRecordCode || item.sourceRecordUuid || String(item.sourceRecordId ?? '');
}

export const GroupAssignmentResultView: React.FC<{ result: GroupAssignmentBatchResult }> = ({
  result,
}) => {
  const { t } = useTranslation();

  const toneLabel: Record<GroupAssignmentItemTone, string> = useMemo(
    () => ({
      success: t('components.groupAssignment.statusSuccess', { defaultValue: '成功' }),
      skipped: t('components.groupAssignment.statusSkipped', { defaultValue: '跳过' }),
      failed: t('components.groupAssignment.statusFailed', { defaultValue: '失败' }),
    }),
    [t],
  );

  const fallbackMessage: Record<GroupAssignmentItemTone, string> = useMemo(
    () => ({
      success: '',
      skipped: t('components.groupAssignment.noActiveRelations', {
        defaultValue: '未找到可操作的分配关系',
      }),
      failed: t('components.groupAssignment.unknownFailure', { defaultValue: '操作失败' }),
    }),
    [t],
  );

  const alertType = result.failureCount > 0 ? 'warning' : 'success';
  const summary =
    result.failureCount > 0
      ? t('components.groupAssignment.resultPartial', {
          defaultValue: '部分完成：成功 {{success}} 条，跳过 {{skipped}} 条，失败 {{failure}} 条',
          success: result.successCount,
          skipped: result.skippedCount,
          failure: result.failureCount,
        })
      : result.skippedCount > 0
        ? t('components.groupAssignment.resultWithSkipped', {
            defaultValue: '已完成：成功 {{success}} 条，跳过 {{skipped}} 条',
            success: result.successCount,
            skipped: result.skippedCount,
          })
        : t('components.groupAssignment.resultSuccess', {
            defaultValue: '已全部成功，共 {{count}} 条',
            count: result.successCount,
          });

  return (
    <div>
      <Alert type={alertType} showIcon message={summary} style={{ marginBottom: 12 }} />
      <List
        size="small"
        dataSource={result.results}
        locale={{
          emptyText: t('components.groupAssignment.resultEmpty', { defaultValue: '无结果明细' }),
        }}
        renderItem={(item, index) => {
          const tone = resolveResultItemTone(item);
          return (
            <List.Item key={`${item.assignmentId ?? item.sourceRecordUuid ?? item.sourceRecordId ?? index}-${index}`}>
              <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 8, width: '100%' }}>
                <Typography.Text strong style={{ minWidth: 120 }}>
                  {recordLabel(item) || '—'}
                </Typography.Text>
                {item.targetTenantName ? (
                  <Typography.Text type="secondary">{item.targetTenantName}</Typography.Text>
                ) : null}
                <Tag color={TONE_TAG_COLOR[tone]} style={{ marginInlineEnd: 0 }}>
                  {toneLabel[tone]}
                </Tag>
                {item.message || fallbackMessage[tone] ? (
                  <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                    {item.message || fallbackMessage[tone]}
                  </Typography.Text>
                ) : null}
              </div>
            </List.Item>
          );
        }}
      />
    </div>
  );
};

export default GroupAssignmentResultView;

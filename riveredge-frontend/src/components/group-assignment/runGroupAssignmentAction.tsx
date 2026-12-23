/**
 * 列表「分配」下拉中脱离集团管控 / 同步变更 / 取消分配的统一执行入口：
 * 调用对应服务动作，按结果逐条展示成功 / 跳过 / 失败（部分失败不得报为全成功）。
 */

import React from 'react';
import type { TFunction } from 'i18next';
import { getAntdMessage, getAntdModal } from '../../utils/antdAppApis';
import {
  cancelGroupRecords,
  releaseGroupRecords,
  syncGroupRecords,
  type GroupAssignmentActionInput,
  type GroupAssignmentBatchResult,
  type GroupAssignmentObjectType,
} from '../../services/groupAssignment';
import { GroupAssignmentResultView } from './GroupAssignmentResultView';

export type GroupAssignmentListAction = 'release' | 'sync' | 'cancel';

const ACTION_FN = {
  release: releaseGroupRecords,
  sync: syncGroupRecords,
  cancel: cancelGroupRecords,
} as const;

/**
 * 执行分配动作并展示结果。成功返回批量结果；请求级失败已 toast，返回 null。
 * 调用方负责刷新列表与清理选择。
 */
export async function runGroupAssignmentAction(
  action: GroupAssignmentListAction,
  objectType: GroupAssignmentObjectType,
  input: GroupAssignmentActionInput,
  t: TFunction,
): Promise<GroupAssignmentBatchResult | null> {
  let result: GroupAssignmentBatchResult;
  try {
    result = await ACTION_FN[action](objectType, input);
  } catch (error) {
    getAntdMessage().error(
      (error as Error)?.message ||
        t('components.groupAssignment.actionFailed', { defaultValue: '操作失败' }),
    );
    return null;
  }

  if (result.failureCount === 0 && result.results.length <= 3) {
    if (result.failureCount === 0 && result.skippedCount === 0) {
      getAntdMessage().success(
        t('components.groupAssignment.resultSuccess', {
          defaultValue: '已全部成功，共 {{count}} 条',
          count: result.successCount,
        }),
      );
    } else {
      getAntdMessage().warning(
        t('components.groupAssignment.resultWithSkipped', {
          defaultValue: '已完成：成功 {{success}} 条，跳过 {{skipped}} 条',
          success: result.successCount,
          skipped: result.skippedCount,
        }),
      );
    }
    return result;
  }

  getAntdModal().info({
    title: t('components.groupAssignment.resultTitle', { defaultValue: '分配结果' }),
    width: 640,
    content: <GroupAssignmentResultView result={result} />,
    okText: t('common.close', { defaultValue: '关闭' }),
  });
  return result;
}

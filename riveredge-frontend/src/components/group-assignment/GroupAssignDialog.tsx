/**
 * 集团分配弹窗（spec 529）。
 *
 * 布局按 20-05 收敛：三栏上方独占一行，依次放「同编码处理」标题、
 * 按文字宽度的认领/跳过分段控件与说明；下方三栏为待分配数据、
 * 待分配使用组织、已选。确认前必须选至少一个目标，提交防重复；
 * 取消不写数据，重开不串对象。
 */

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { App, Button, List, Modal, Typography } from 'antd';
import { CloseOutlined } from '@ant-design/icons';
import { useTranslation } from 'react-i18next';
import { ThemedSegmented } from '../themed-segmented';
import {
  distributeGroupRecords,
  listGroupAssignmentTargets,
  type GroupAssignmentBatchResult,
  type GroupAssignmentObjectType,
  type GroupAssignmentRecordLite,
  type GroupAssignmentTargetOption,
  type GroupSameCodeStrategy,
} from '../../services/groupAssignment';
import { GroupAssignmentResultView } from './GroupAssignmentResultView';

export interface GroupAssignDialogProps {
  open: boolean;
  objectType: GroupAssignmentObjectType;
  records: GroupAssignmentRecordLite[];
  onCancel: () => void;
  onSuccess: (result: GroupAssignmentBatchResult) => void;
}

const columnBoxStyle: React.CSSProperties = {
  flex: 1,
  minWidth: 0,
  border: '1px solid rgba(5, 5, 5, 0.08)',
  borderRadius: 8,
  padding: 8,
  display: 'flex',
  flexDirection: 'column',
  maxHeight: 320,
};

const columnBodyStyle: React.CSSProperties = {
  overflowY: 'auto',
  flex: 1,
  minHeight: 120,
};

function recordKey(record: GroupAssignmentRecordLite, index: number): string {
  return String(record.uuid ?? record.id ?? index);
}

function recordLabel(record: GroupAssignmentRecordLite): string {
  const code = record.code?.trim();
  const name = record.name?.trim();
  if (code && name && code !== name) return `${code} ${name}`;
  return code || name || String(record.uuid ?? record.id ?? '');
}

export const GroupAssignDialog: React.FC<GroupAssignDialogProps> = ({
  open,
  objectType,
  records,
  onCancel,
  onSuccess,
}) => {
  const { t } = useTranslation();
  const { message: messageApi } = App.useApp();
  const [strategy, setStrategy] = useState<GroupSameCodeStrategy>('skip');
  const [targets, setTargets] = useState<GroupAssignmentTargetOption[]>([]);
  const [targetsLoading, setTargetsLoading] = useState(false);
  const [selectedTargetIds, setSelectedTargetIds] = useState<number[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [result, setResult] = useState<GroupAssignmentBatchResult | null>(null);

  // 重开不串对象：打开时重置全部本地状态
  useEffect(() => {
    if (!open) return;
    setStrategy('skip');
    setSelectedTargetIds([]);
    setResult(null);
    setSubmitting(false);
    setTargets([]);
    setTargetsLoading(true);
    let cancelled = false;
    listGroupAssignmentTargets(objectType)
      .then((items) => {
        if (!cancelled) setTargets(items);
      })
      .catch(() => {
        if (!cancelled) setTargets([]);
      })
      .finally(() => {
        if (!cancelled) setTargetsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, objectType]);

  const selectedTargets = useMemo(
    () =>
      selectedTargetIds
        .map((id) => targets.find((item) => item.id === id))
        .filter((item): item is GroupAssignmentTargetOption => item != null),
    [selectedTargetIds, targets],
  );

  const availableTargets = useMemo(
    () => targets.filter((item) => !selectedTargetIds.includes(item.id)),
    [targets, selectedTargetIds],
  );

  const handleConfirm = useCallback(async () => {
    if (submitting || result) return;
    if (selectedTargetIds.length === 0) {
      messageApi.warning(
        t('components.groupAssignment.confirmRequireTarget', {
          defaultValue: '请至少选择一个使用组织',
        }),
      );
      return;
    }
    const sourceUuids = records.map((item) => item.uuid).filter((v): v is string => !!v);
    const sourceIds = records
      .map((item) => item.id)
      .filter((v): v is number => typeof v === 'number' && Number.isFinite(v));
    setSubmitting(true);
    try {
      const batch = await distributeGroupRecords(objectType, {
        sourceUuids,
        sourceIds,
        targetTenantIds: selectedTargetIds,
        sameCodeStrategy: strategy,
      });
      setResult(batch);
      onSuccess(batch);
    } catch (error) {
      messageApi.error(
        (error as Error)?.message ||
          t('components.groupAssignment.submitFailed', { defaultValue: '分配提交失败' }),
      );
    } finally {
      setSubmitting(false);
    }
  }, [submitting, result, selectedTargetIds, records, objectType, strategy, messageApi, onSuccess, t]);

  const finished = result != null;

  return (
    <Modal
      title={t('components.groupAssignment.dialogTitle', { defaultValue: '分配到子公司' })}
      open={open}
      width={920}
      onCancel={onCancel}
      destroyOnHidden
      footer={
        finished ? (
          <Button type="primary" onClick={onCancel}>
            {t('common.close', { defaultValue: '关闭' })}
          </Button>
        ) : (
          <>
            <Button onClick={onCancel}>{t('common.cancel', { defaultValue: '取消' })}</Button>
            <Button
              type="primary"
              loading={submitting}
              disabled={selectedTargetIds.length === 0 || records.length === 0}
              onClick={() => void handleConfirm()}
            >
              {t('components.groupAssignment.confirmText', { defaultValue: '确认分配' })}
            </Button>
          </>
        )
      }
    >
      {finished ? (
        <GroupAssignmentResultView result={result} />
      ) : (
        <>
          {/* 20-05：同编码处理独占三栏上方一行，标题 + 分段控件 + 说明同一行 */}
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: 12,
              marginBottom: 12,
            }}
          >
            <Typography.Text strong style={{ flexShrink: 0 }}>
              {t('components.groupAssignment.sameCodeTitle', { defaultValue: '同编码处理' })}
            </Typography.Text>
            <ThemedSegmented<GroupSameCodeStrategy>
              value={strategy}
              onChange={(value) => setStrategy(value)}
              options={[
                {
                  label: t('components.groupAssignment.strategyClaim', { defaultValue: '认领' }),
                  value: 'claim',
                },
                {
                  label: t('components.groupAssignment.strategySkip', { defaultValue: '跳过' }),
                  value: 'skip',
                },
              ]}
            />
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {t('components.groupAssignment.strategyHint', {
                defaultValue:
                  '目标组织已存在相同编码的数据时，认领将其纳入集团管控，跳过则不分配该条数据',
              })}
            </Typography.Text>
          </div>

          <div style={{ display: 'flex', gap: 12 }}>
            <div style={columnBoxStyle}>
              <Typography.Text strong style={{ marginBottom: 8 }}>
                {t('components.groupAssignment.columnRecords', { defaultValue: '待分配数据' })}
                {records.length > 0 ? `（${records.length}）` : ''}
              </Typography.Text>
              <div style={columnBodyStyle}>
                <List
                  size="small"
                  dataSource={records}
                  locale={{
                    emptyText: t('components.groupAssignment.recordsEmpty', {
                      defaultValue: '无待分配数据',
                    }),
                  }}
                  renderItem={(record, index) => (
                    <List.Item key={recordKey(record, index)}>
                      <Typography.Text ellipsis style={{ width: '100%' }}>
                        {recordLabel(record)}
                      </Typography.Text>
                    </List.Item>
                  )}
                />
              </div>
            </div>

            <div style={columnBoxStyle}>
              <Typography.Text strong style={{ marginBottom: 8 }}>
                {t('components.groupAssignment.columnTargets', { defaultValue: '待分配使用组织' })}
              </Typography.Text>
              <div style={columnBodyStyle}>
                <List
                  size="small"
                  loading={targetsLoading}
                  dataSource={availableTargets}
                  locale={{
                    emptyText: targetsLoading
                      ? ' '
                      : t('components.groupAssignment.targetsEmpty', {
                          defaultValue: '暂无可分配的子公司',
                        }),
                  }}
                  renderItem={(item) => (
                    <List.Item
                      key={item.id}
                      style={{ cursor: 'pointer' }}
                      onClick={() =>
                        setSelectedTargetIds((prev) => (prev.includes(item.id) ? prev : [...prev, item.id]))
                      }
                    >
                      <Typography.Text ellipsis style={{ width: '100%' }}>
                        {item.name}
                      </Typography.Text>
                    </List.Item>
                  )}
                />
              </div>
            </div>

            <div style={columnBoxStyle}>
              <Typography.Text strong style={{ marginBottom: 8 }}>
                {t('components.groupAssignment.columnSelected', { defaultValue: '已选' })}
                {selectedTargets.length > 0 ? `（${selectedTargets.length}）` : ''}
              </Typography.Text>
              <div style={columnBodyStyle}>
                <List
                  size="small"
                  dataSource={selectedTargets}
                  locale={{
                    emptyText: t('components.groupAssignment.selectedEmpty', {
                      defaultValue: '尚未选择使用组织',
                    }),
                  }}
                  renderItem={(item) => (
                    <List.Item
                      key={item.id}
                      actions={[
                        <Button
                          key="remove"
                          type="text"
                          size="small"
                          icon={<CloseOutlined />}
                          onClick={() =>
                            setSelectedTargetIds((prev) => prev.filter((id) => id !== item.id))
                          }
                        />,
                      ]}
                    >
                      <Typography.Text ellipsis style={{ width: '100%' }}>
                        {item.name}
                      </Typography.Text>
                    </List.Item>
                  )}
                />
              </div>
            </div>
          </div>
        </>
      )}
    </Modal>
  );
};

export default GroupAssignDialog;

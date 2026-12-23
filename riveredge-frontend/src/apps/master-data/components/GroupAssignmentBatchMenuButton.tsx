import React, { useCallback, useMemo, useState } from 'react';
import { App } from 'antd';
import { useTranslation } from 'react-i18next';
import { UniBatchMenuButton, type UniBatchMenuItem } from '../../../components/uni-batch';
import type { GroupAssignmentRecordLite } from '../../../services/groupAssignment';
import {
  GroupAssignDialog,
  runGroupAssignmentAction,
} from '../../../components/group-assignment';

type MasterDataGroupAssignmentObjectType = 'material' | 'customer' | 'supplier';
type AssignmentActionKind = 'release' | 'sync' | 'cancel';
type GroupAssignmentRow = {
  id?: number;
  uuid?: string;
  code?: string;
  mainCode?: string;
  main_code?: string;
  name?: string;
};

const flattenRows = <T extends GroupAssignmentRow & { children?: T[] }>(rows: T[]): T[] => {
  const flattened: T[] = [];
  const walk = (items: T[]) => {
    items.forEach((item) => {
      flattened.push(item);
      if (Array.isArray(item.children) && item.children.length > 0) walk(item.children);
    });
  };
  walk(rows);
  return flattened;
};

export type GroupAssignmentBatchMenuButtonProps<
  T extends GroupAssignmentRow & { children?: T[] },
> = {
  objectType: MasterDataGroupAssignmentObjectType;
  rows: T[];
  selectedRowKeys: React.Key[];
  disabled?: boolean;
  onCompleted?: () => void;
};

/** 主数据三类列表共用的集团分配下拉；服务与分配弹窗为跨切片共享契约。 */
export const GroupAssignmentBatchMenuButton = <
  T extends GroupAssignmentRow & { children?: T[] },
>({
  objectType,
  rows,
  selectedRowKeys,
  disabled = false,
  onCompleted,
}: GroupAssignmentBatchMenuButtonProps<T>) => {
  const { t } = useTranslation();
  const { message: messageApi } = App.useApp();
  const [dialogOpen, setDialogOpen] = useState(false);
  const [runningAction, setRunningAction] = useState<AssignmentActionKind | null>(null);

  const selectedRecords = useMemo(() => {
    const rowsByUuid = new Map<string, T>();
    flattenRows(rows).forEach((row) => {
      if (row.uuid) rowsByUuid.set(String(row.uuid), row);
    });
    const seen = new Set<string>();
    return selectedRowKeys
      .map((key) => rowsByUuid.get(String(key)))
      .filter((row): row is T => Boolean(row?.uuid))
      .filter((row) => {
        const uuid = String(row.uuid);
        if (seen.has(uuid)) return false;
        seen.add(uuid);
        return true;
      })
      .map((row): GroupAssignmentRecordLite => ({
        id: row.id,
        uuid: row.uuid,
        code: row.code ?? row.mainCode ?? row.main_code,
        name: row.name,
      }));
  }, [rows, selectedRowKeys]);

  const sourceUuids = useMemo(
    () => selectedRecords.map((record) => record.uuid).filter((uuid): uuid is string => Boolean(uuid)),
    [selectedRecords],
  );

  const resolveSelectedUuids = useCallback((): string[] | null => {
    if (sourceUuids.length === 0) {
      messageApi.warning(t('app.master-data.groupAssignment.selectedRecordsUnavailable'));
      return null;
    }
    return sourceUuids;
  }, [messageApi, sourceUuids, t]);

  const runAction = useCallback(
    async (actionKind: AssignmentActionKind) => {
      const uuids = resolveSelectedUuids();
      if (!uuids) return;
      setRunningAction(actionKind);
      try {
        const result = await runGroupAssignmentAction(actionKind, objectType, { sourceUuids: uuids }, t);
        if (result) onCompleted?.();
      } finally {
        setRunningAction(null);
      }
    },
    [objectType, onCompleted, resolveSelectedUuids, t],
  );

  const openDistributeDialog = useCallback(() => {
    if (!resolveSelectedUuids()) return;
    setDialogOpen(true);
  }, [resolveSelectedUuids]);

  const menuItems = useMemo<UniBatchMenuItem[]>(
    () => [
      {
        key: 'distribute',
        label: t('components.groupAssignment.actionDistribute'),
        disabled: runningAction != null,
        onClick: openDistributeDialog,
      },
      {
        key: 'release',
        label: t('components.groupAssignment.actionRelease'),
        disabled: runningAction != null,
        requireConfirm: true,
        confirmTitle: (count) =>
          t('components.groupAssignment.confirmReleaseTitle', { count }),
        confirmDescription: (count) =>
          t('components.groupAssignment.confirmReleaseDescription', { count }),
        onClick: () => runAction('release'),
      },
      {
        key: 'sync',
        label: t('components.groupAssignment.actionSync'),
        disabled: runningAction != null,
        requireConfirm: true,
        confirmTitle: (count) => t('components.groupAssignment.confirmSyncTitle', { count }),
        confirmDescription: (count) =>
          t('components.groupAssignment.confirmSyncDescription', { count }),
        onClick: () => runAction('sync'),
      },
      {
        key: 'cancel',
        label: t('components.groupAssignment.actionCancel'),
        disabled: runningAction != null,
        requireConfirm: true,
        confirmTitle: (count) =>
          t('components.groupAssignment.confirmCancelTitle', { count }),
        confirmDescription: (count) =>
          t('components.groupAssignment.confirmCancelDescription', { count }),
        onClick: () => runAction('cancel'),
      },
    ],
    [openDistributeDialog, runAction, runningAction, t],
  );

  return (
    <>
      <UniBatchMenuButton
        selectedRowKeys={selectedRowKeys}
        menuItems={menuItems}
        buttonText={t('components.groupAssignment.actionAssign')}
        disabled={(disabled || runningAction != null) ? true : undefined}
        appendAuditDetail={false}
      />
      <GroupAssignDialog
        open={dialogOpen}
        objectType={objectType}
        records={dialogOpen ? selectedRecords : []}
        onCancel={() => setDialogOpen(false)}
        onSuccess={() => {
          onCompleted?.();
        }}
      />
    </>
  );
};

export default GroupAssignmentBatchMenuButton;

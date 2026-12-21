/**
 * 库存调拨外推：DocumentPushBatchPanel
 * （source=inventory_transfer → kingdee_im_transdirbill 直接调拨单）。
 */
import React, { useCallback, useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import type { ApplicationConnection } from '../../../../../services/applicationConnection';
import type { API } from '../../../../../services/apiManagement';
import {
  DocumentPushBatchPanel,
  type DocumentPushBindActionOption,
} from '../../../components/DocumentPushBatchPanel';
import { inventoryTransferApi } from '../../../services/inventory-transfer';
import { normalizeWarehouseListResponse } from '../../../utils/warehouseListCore';
import { renderDocumentStatusTag } from '../../../../../utils/documentLifecycleStatusTag';

export interface InventoryTransferPushCandidate {
  id: number;
  code?: string;
  from_warehouse_name?: string;
  to_warehouse_name?: string;
  status?: string;
  transfer_date?: string;
}

export interface InventoryTransferDocumentPushPanelProps {
  open: boolean;
  onClose: () => void;
  transferIds?: number[];
  onComplete?: () => void;
  embedded?: boolean;
}

const IT_DEFAULT_PROFILES: string[] = [];
const IT_KINGDEE_PROFILES = ['kingdee_im_transdirbill'];
const IT_SAVE_API_HINTS = [
  'transdirbill',
  '直接调拨',
  'im_transdirbill',
  'batch_add_im_transdirbill',
];

const PUSHABLE_STATUSES = new Set(['completed', 'COMPLETED', '已完成']);

function isKingdeeImTransdirbillBatchAddApi(
  api: API,
  connection: ApplicationConnection | undefined,
): boolean {
  if (!connection) return false;
  if (api.connection_uuid && api.connection_uuid !== connection.uuid) return false;
  const code = String(api.code || '').toLowerCase();
  const path = String(api.path || '').toLowerCase();
  const name = String(api.name || '').toLowerCase();
  const hay = `${code} ${path} ${name}`;
  if (
    code.includes('batch_add_im_transdirbill') ||
    code.includes('push_im_transdirbill')
  ) {
    return true;
  }
  const isBatchAdd =
    path.includes('/batchadd') || hay.includes('batchadd') || hay.includes('batch_add');
  const isTransdir =
    hay.includes('transdirbill') || hay.includes('im_transdirbill') || name.includes('直接调拨');
  return isBatchAdd && isTransdir;
}

function preferTransdirbillApiUuid(items: API[]): string | undefined {
  const preferred =
    items.find((api) =>
      String(api.code || '').toLowerCase().includes('batch_add_im_transdirbill'),
    ) ||
    items.find((api) => String(api.path || '').toLowerCase().includes('im_transdirbill')) ||
    items.find((api) => String(api.name || '').includes('直接调拨')) ||
    items[0];
  return preferred?.uuid;
}

function isPushableTransfer(row: { status?: string }): boolean {
  const status = String(row.status || '').trim();
  return PUSHABLE_STATUSES.has(status) || PUSHABLE_STATUSES.has(status.toUpperCase());
}

function toCandidate(row: Record<string, unknown>): InventoryTransferPushCandidate | null {
  const id = Number(row.id);
  if (!Number.isFinite(id) || id <= 0) return null;
  if (!isPushableTransfer({ status: String(row.status || '') })) return null;
  return {
    id,
    code: row.code != null ? String(row.code) : undefined,
    from_warehouse_name:
      row.from_warehouse_name != null ? String(row.from_warehouse_name) : undefined,
    to_warehouse_name: row.to_warehouse_name != null ? String(row.to_warehouse_name) : undefined,
    status: row.status != null ? String(row.status) : undefined,
    transfer_date: row.transfer_date != null ? String(row.transfer_date) : undefined,
  };
}

export const InventoryTransferDocumentPushPanel: React.FC<
  InventoryTransferDocumentPushPanelProps
> = ({ open, onClose, transferIds, onComplete, embedded = false }) => {
  const { t } = useTranslation();

  const columns = useMemo(
    () => [
      {
        title: t('app.kuaizhizao.inventoryTransfer.documentPush.colCode'),
        dataIndex: 'code',
        width: 160,
        ellipsis: true,
      },
      {
        title: t('app.kuaizhizao.inventoryTransfer.documentPush.colFromWarehouse'),
        dataIndex: 'from_warehouse_name',
        width: 120,
        ellipsis: true,
      },
      {
        title: t('app.kuaizhizao.inventoryTransfer.documentPush.colToWarehouse'),
        dataIndex: 'to_warehouse_name',
        width: 120,
        ellipsis: true,
      },
      {
        title: t('app.kuaizhizao.warehouseOutbound.col.lifecycle'),
        dataIndex: 'status',
        width: 100,
        render: (v: string | undefined) => renderDocumentStatusTag(v),
      },
    ],
    [t],
  );

  const bindActionOptions = useMemo<DocumentPushBindActionOption[]>(
    () => [
      {
        label: t('app.kuaizhizao.inventoryTransfer.documentPush.bindExecute'),
        value: 'execute',
      },
    ],
    [t],
  );

  const loadCandidates = useCallback(
    async ({
      keyword,
      page,
      pageSize,
      preferIds,
    }: {
      keyword: string;
      page: number;
      pageSize: number;
      preferIds: number[];
    }) => {
      const res = await inventoryTransferApi.list({
        keyword: keyword || undefined,
        status: 'completed',
        skip: Math.max(0, (page - 1) * pageSize),
        limit: pageSize,
      });
      const { data: rows, total } = normalizeWarehouseListResponse(res);
      let data = (rows as Record<string, unknown>[])
        .map(toCandidate)
        .filter((row): row is InventoryTransferPushCandidate => !!row);

      if (preferIds.length && page === 1) {
        const preferSet = new Set(preferIds);
        const preferred = data.filter((row) => preferSet.has(row.id));
        const rest = data.filter((row) => !preferSet.has(row.id));
        data = [...preferred, ...rest];
      }

      return { data, total: total || data.length };
    },
    [],
  );

  const loadBinding = useCallback(() => inventoryTransferApi.getPushBinding(), []);
  const saveBinding = useCallback(
    (payload: Parameters<typeof inventoryTransferApi.savePushBinding>[0]) =>
      inventoryTransferApi.savePushBinding(payload),
    [],
  );

  if (!open) return null;

  return (
    <DocumentPushBatchPanel<InventoryTransferPushCandidate>
      open={open}
      onClose={onClose}
      onComplete={onComplete}
      embedded={embedded}
      preferIds={transferIds}
      sourceType="inventory_transfer"
      defaultProfiles={IT_DEFAULT_PROFILES}
      kingdeeProfiles={IT_KINGDEE_PROFILES}
      title={t('app.kuaizhizao.inventoryTransfer.documentPush.title')}
      hint={t('app.kuaizhizao.inventoryTransfer.documentPush.hint')}
      pipelineDesc={t('app.kuaizhizao.inventoryTransfer.documentPush.pipelineDesc')}
      searchPlaceholder={t('app.kuaizhizao.inventoryTransfer.documentPush.searchPlaceholder')}
      needSelectMessage={t('app.kuaizhizao.inventoryTransfer.documentPush.needSelect')}
      confirmText={t('app.kuaizhizao.documentPush.batch.confirm')}
      columns={columns}
      getRowLabel={(row) => row.code || String(row.id)}
      loadCandidates={loadCandidates}
      matchSaveApi={isKingdeeImTransdirbillBatchAddApi}
      preferSaveApi={preferTransdirbillApiUuid}
      saveApiSearchHints={IT_SAVE_API_HINTS}
      loadBinding={loadBinding}
      saveBinding={saveBinding}
      bindActionOptions={bindActionOptions}
      showScheduleControls={false}
      successCountKey="app.kuaizhizao.documentPush.batch.success"
      partialCountKey="app.kuaizhizao.documentPush.batch.partial"
      failedTitleKey="app.kuaizhizao.documentPush.pushFailed"
      skippedHintKey="app.kuaizhizao.documentPush.batch.skippedHint"
    />
  );
};

export default InventoryTransferDocumentPushPanel;

import React, { useCallback, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Alert, App, Modal, Select } from 'antd';
import { warehouseApi } from '../../../../master-data/services/warehouse';
import type { Warehouse } from '../../../../master-data/types/warehouse';
import { batchingOrderApi } from '../../../services/batching-order';
import { getApiErrorMessage } from '../../../../../utils/errorHandler';
import { MODAL_CONFIG } from '../../../../../components/layout-templates';

export type BatchingPullFromWorkOrderPayload = {
  work_order_id: number;
  allow_existing_draft?: boolean;
  warehouse_id?: number;
  warehouse_name?: string;
  target_warehouse_id?: number;
  target_warehouse_name?: string;
  batching_date?: string;
  remarks?: string;
  attachments?: unknown;
};

/** 取单时需要用户补选的仓库：拣选来源仓（主仓）或目标线边仓 */
export type BatchingPullWarehousePickKind = 'source' | 'target';

/**
 * 取单失败是否因为仓库定不了（没找到，或工单关联了多个有歧义）。
 * 是则返回需要用户补选的那一类仓库；后端不再取「首个启用仓」顶替，由这里弹窗让用户选。
 */
export function resolveBatchingPullWarehousePickKind(
  error: unknown,
): BatchingPullWarehousePickKind | null {
  const msg = getApiErrorMessage(error, '');
  const details = (error as { response?: { data?: { error?: { details?: { reason?: string } } } } })
    ?.response?.data?.error?.details;
  const reason = String(details?.reason ?? '');
  if (reason === 'line_side_warehouse_not_found' || reason === 'line_side_warehouse_ambiguous') {
    return 'target';
  }
  if (reason === 'source_warehouse_ambiguous') return 'source';
  if (msg.includes('未找到线边仓')) return 'target';
  if (msg.includes('未找到可用主仓')) return 'source';
  return null;
}

type Options = {
  onSuccess?: () => void | Promise<void>;
  successMessageKey?: string;
};

export function useBatchingPullFromWorkOrder(options: Options = {}) {
  const { t } = useTranslation();
  const { message: messageApi } = App.useApp();
  const successMessageKey =
    options.successMessageKey ?? 'app.kuaizhizao.batchingCenter.generateBatchingSuccess';

  const [modalOpen, setModalOpen] = useState(false);
  const [pendingPayload, setPendingPayload] = useState<BatchingPullFromWorkOrderPayload | null>(null);
  const [warehouseId, setWarehouseId] = useState<number | undefined>();
  const [warehouseName, setWarehouseName] = useState('');
  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [loadingWarehouses, setLoadingWarehouses] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [showAllWarehousesHint, setShowAllWarehousesHint] = useState(false);
  /** 这次要用户补选哪一类仓库：拣选来源仓 / 目标线边仓 */
  const [pickKind, setPickKind] = useState<BatchingPullWarehousePickKind>('target');
  /** 目标线边仓是「没找到」还是「关联了多个」：弹窗提示不同 */
  const [targetAmbiguous, setTargetAmbiguous] = useState(false);

  const loadWarehouses = useCallback(
    async (kind: BatchingPullWarehousePickKind) => {
      setLoadingWarehouses(true);
      try {
        if (kind === 'source') {
          // 拣选来源仓只列启用的普通仓
          const normalRes = await warehouseApi.list({
            warehouse_type: 'normal',
            is_active: true,
            limit: 200,
          });
          setWarehouses(normalRes.items ?? []);
          setShowAllWarehousesHint(false);
          return;
        }
        const lineSideRes = await warehouseApi.list({
          warehouse_type: 'line_side',
          is_active: true,
          limit: 200,
        });
        const lineSideItems = lineSideRes.items ?? [];
        if (lineSideItems.length > 0) {
          setWarehouses(lineSideItems);
          setShowAllWarehousesHint(false);
          return;
        }
        const allRes = await warehouseApi.list({ is_active: true, limit: 200 });
        setWarehouses(allRes.items ?? []);
        setShowAllWarehousesHint(true);
      } catch (error: unknown) {
        messageApi.error(getApiErrorMessage(error, t('common.loadFailed')));
        setWarehouses([]);
        setShowAllWarehousesHint(false);
      } finally {
        setLoadingWarehouses(false);
      }
    },
    [messageApi, t],
  );

  const closeModal = useCallback(() => {
    setModalOpen(false);
    setPendingPayload(null);
    setWarehouseId(undefined);
    setWarehouseName('');
    setShowAllWarehousesHint(false);
  }, []);

  const executePull = useCallback(
    async (payload: BatchingPullFromWorkOrderPayload) => {
      await batchingOrderApi.pullFromWorkOrder(payload);
      messageApi.success(t(successMessageKey));
      await options.onSuccess?.();
    },
    [messageApi, options, successMessageKey, t],
  );

  const pullFromWorkOrder = useCallback(
    async (payload: BatchingPullFromWorkOrderPayload) => {
      try {
        await executePull(payload);
        return true;
      } catch (error: unknown) {
        const kind = resolveBatchingPullWarehousePickKind(error);
        if (kind) {
          const details = (error as { response?: { data?: { error?: { details?: { reason?: string } } } } })
            ?.response?.data?.error?.details;
          setPendingPayload(payload);
          setPickKind(kind);
          setTargetAmbiguous(String(details?.reason ?? '') === 'line_side_warehouse_ambiguous');
          setWarehouseId(undefined);
          setWarehouseName('');
          setModalOpen(true);
          void loadWarehouses(kind);
          return false;
        }
        throw error;
      }
    },
    [executePull, loadWarehouses],
  );

  const confirmWarehouseSelection = useCallback(async () => {
    if (!pendingPayload) return;
    if (!warehouseId) {
      messageApi.warning(
        t(
          pickKind === 'source'
            ? 'app.kuaizhizao.batchingCenter.selectPickingWarehouse'
            : 'app.kuaizhizao.batchingCenter.selectTargetLineSideWarehouse',
        ),
      );
      return;
    }
    setSubmitting(true);
    try {
      // 选完再提交：另一类仓库也定不了时会再弹一次让用户补选
      const done = await pullFromWorkOrder({
        ...pendingPayload,
        ...(pickKind === 'source'
          ? { warehouse_id: warehouseId, warehouse_name: warehouseName }
          : { target_warehouse_id: warehouseId, target_warehouse_name: warehouseName }),
      });
      if (done) closeModal();
    } catch (error: unknown) {
      messageApi.error(
        getApiErrorMessage(error, t('app.kuaizhizao.batchingCenter.generateBatchingFailed')),
      );
    } finally {
      setSubmitting(false);
    }
  }, [
    closeModal,
    messageApi,
    pendingPayload,
    pickKind,
    pullFromWorkOrder,
    t,
    warehouseId,
    warehouseName,
  ]);

  const warehouseOptions = useMemo(
    () =>
      warehouses.map((item) => ({
        label: `${item.code ?? ''} ${item.name ?? ''}`.trim() || String(item.id),
        value: Number(item.id),
      })),
    [warehouses],
  );

  const isSourcePick = pickKind === 'source';
  const lineSideWarehouseModal = (
    <Modal
      title={t(
        isSourcePick
          ? 'app.kuaizhizao.batchingCenter.sourceWarehousePickModalTitle'
          : 'app.kuaizhizao.batchingCenter.lineSideWarehousePickModalTitle',
      )}
      open={modalOpen}
      onCancel={closeModal}
      onOk={() => void confirmWarehouseSelection()}
      confirmLoading={submitting}
      destroyOnHidden
      width={MODAL_CONFIG.S}
    >
      <Alert
        type="info"
        showIcon
        title={t(
          isSourcePick
            ? 'app.kuaizhizao.batchingCenter.sourceWarehousePickModalHint'
            : targetAmbiguous
              ? 'app.kuaizhizao.batchingCenter.lineSideWarehousePickModalAmbiguousHint'
              : 'app.kuaizhizao.batchingCenter.lineSideWarehousePickModalHint',
        )}
        style={{ marginBottom: 16 }}
      />
      {showAllWarehousesHint ? (
        <Alert
          type="warning"
          showIcon
          title={t('app.kuaizhizao.batchingCenter.lineSideWarehousePickModalFallbackHint')}
          style={{ marginBottom: 16 }}
        />
      ) : null}
      <Select
        showSearch
        allowClear
        placeholder={t(
          isSourcePick
            ? 'app.kuaizhizao.batchingCenter.selectPickingWarehouse'
            : 'app.kuaizhizao.batchingCenter.selectTargetLineSideWarehouse',
        )}
        style={{ width: '100%' }}
        loading={loadingWarehouses}
        options={warehouseOptions}
        value={warehouseId}
        optionFilterProp="label"
        onChange={(value) => {
          const id = value != null ? Number(value) : undefined;
          setWarehouseId(id);
          const wh = warehouses.find((item) => Number(item.id) === id);
          setWarehouseName(wh?.name ?? '');
        }}
      />
    </Modal>
  );

  return {
    pullFromWorkOrder,
    lineSideWarehouseModal,
  };
}

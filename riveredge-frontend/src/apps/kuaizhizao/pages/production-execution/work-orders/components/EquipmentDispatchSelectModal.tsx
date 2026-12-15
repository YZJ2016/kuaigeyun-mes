import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { App, Button, Modal, Space, Typography } from 'antd';
import { MODAL_CONFIG } from '../../../../../../components/layout-templates';
import { getEquipmentList } from '../../../../../../services/equipment';
import EquipmentDispatchCardPicker, {
  type EquipmentDispatchSnapshot,
} from './EquipmentDispatchCardPicker';

const EQUIPMENT_DISPATCH_PAGE_SIZE = 20;

type EquipmentListRow = {
  id: number;
  uuid?: string;
  code?: string;
  name?: string;
  status?: string;
  is_active?: boolean;
};

export interface EquipmentDispatchSelectModalProps {
  open: boolean;
  onClose: () => void;
  value?: number[];
  onConfirm: (equipmentIds: number[]) => void;
  equipmentList: EquipmentListRow[];
  snapshotsById: Record<number, EquipmentDispatchSnapshot>;
  listLoading?: boolean;
  snapshotsLoading?: boolean;
  canReadSnapshots: boolean;
  onOpenDetail?: (snapshot: EquipmentDispatchSnapshot) => void;
  dispatchOperationPlannedStart?: string | null;
  dispatchOperationPlannedEnd?: string | null;
  dispatchOperationId?: number;
  onQueriedIds?: (ids: number[]) => void;
}

const EquipmentDispatchSelectModal: React.FC<EquipmentDispatchSelectModalProps> = ({
  open,
  onClose,
  value,
  onConfirm,
  equipmentList,
  snapshotsById,
  listLoading = false,
  snapshotsLoading = false,
  canReadSnapshots,
  onOpenDetail,
  dispatchOperationPlannedStart,
  dispatchOperationPlannedEnd,
  dispatchOperationId,
  onQueriedIds,
}) => {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const [draftIds, setDraftIds] = useState<number[]>([]);
  const onQueriedIdsRef = useRef(onQueriedIds);
  const [keyword, setKeyword] = useState('');
  const [remoteRows, setRemoteRows] = useState<EquipmentListRow[]>([]);
  const [remoteLoading, setRemoteLoading] = useState(false);

  useEffect(() => {
    if (open) {
      setDraftIds(Array.isArray(value) ? value.filter((id) => Number(id) > 0) : []);
      setKeyword('');
    }
  }, [open, value]);

  useEffect(() => {
    onQueriedIdsRef.current = onQueriedIds;
  }, [onQueriedIds]);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    const timer = setTimeout(() => {
      setRemoteLoading(true);
      void getEquipmentList({
        is_active: true,
        limit: EQUIPMENT_DISPATCH_PAGE_SIZE,
        search: keyword.trim() || undefined,
      })
        .then((res) => {
          if (cancelled) return;
          const items = (res.items ?? [])
            .map((item) => {
              const row = item as EquipmentListRow & { id?: number };
              const id = Number(row.id);
              if (!Number.isInteger(id) || id <= 0) return null;
              return {
                id,
                uuid: row.uuid,
                code: row.code,
                name: row.name,
                status: row.status,
                is_active: row.is_active,
              };
            })
            .filter((row): row is EquipmentListRow => row != null);
          setRemoteRows(items);
          onQueriedIdsRef.current?.(items.map((row) => row.id));
        })
        .catch((error: unknown) => {
          if (cancelled) return;
          setRemoteRows([]);
          const text = error instanceof Error ? error.message.trim() : '';
          message.error(text || t('common.loadFailed'));
        })
        .finally(() => {
          if (!cancelled) setRemoteLoading(false);
        });
    }, 300);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [keyword, message, open, t]);

  const displayRows = useMemo(() => {
    const byId = new Map<number, EquipmentListRow>();
    for (const row of remoteRows) byId.set(row.id, row);
    for (const id of draftIds) {
      if (byId.has(id)) continue;
      const fromParent = equipmentList.find((row) => Number(row.id) === id);
      if (fromParent) {
        byId.set(id, fromParent);
        continue;
      }
      const snap = snapshotsById[id];
      if (!snap) continue;
      byId.set(id, {
        id,
        uuid: snap.equipment_uuid,
        code: snap.code,
        name: snap.name,
        status: snap.status,
        is_active: snap.is_active,
      });
    }
    return [...byId.values()];
  }, [draftIds, equipmentList, remoteRows, snapshotsById]);

  return (
    <Modal
      title={t('app.kuaizhizao.workOrder.equipmentDispatchPreview.selectModalTitle')}
      open={open}
      onCancel={onClose}
      width={MODAL_CONFIG.LARGE_WIDTH}
      destroyOnHidden
      mask={{ closable: true }}
      footer={
        <Space style={{ width: '100%', justifyContent: 'space-between' }}>
          <Typography.Text type="secondary">
            {t('app.kuaizhizao.workOrder.equipmentDispatchPreview.selectedCount', {
              count: draftIds.length,
            })}
          </Typography.Text>
          <Space>
            <Button
              onClick={() => {
                setDraftIds([]);
                onConfirm([]);
                onClose();
              }}
            >
              {t('app.kuaizhizao.workOrder.equipmentDispatchPreview.clearSelection')}
            </Button>
            <Button onClick={onClose}>{t('common.cancel')}</Button>
            <Button
              type="primary"
              disabled={draftIds.length === 0}
              onClick={() => {
                onConfirm(draftIds);
                onClose();
              }}
            >
              {t('common.confirm')}
            </Button>
          </Space>
        </Space>
      }
    >
      <EquipmentDispatchCardPicker
        value={draftIds}
        onChange={setDraftIds}
        equipmentList={displayRows}
        remoteSearch
        onKeywordChange={setKeyword}
        snapshotsById={snapshotsById}
        loading={remoteLoading || listLoading}
        snapshotsLoading={snapshotsLoading}
        canReadSnapshots={canReadSnapshots}
        onOpenDetail={onOpenDetail}
        dispatchOperationPlannedStart={dispatchOperationPlannedStart}
        dispatchOperationPlannedEnd={dispatchOperationPlannedEnd}
        dispatchOperationId={dispatchOperationId}
      />
    </Modal>
  );
};

export default EquipmentDispatchSelectModal;

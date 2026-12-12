/**
 * 质检项库管理弹窗（从质检方案列表打开）
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { ActionType, ProColumns } from '@ant-design/pro-components';
import { App, Modal } from 'antd';
import { UniTable } from '../../../../../components/uni-table';
import { MODAL_CONFIG } from '../../../../../components/layout-templates/constants';
import { alignProColumns, SALES_DOC_LIST_FIELD_RANK } from '../../sales-management/shared/documentFieldAlignment';
import { useResourcePermissions } from '../../../../../hooks/useResourcePermissions';
import { qualityInspectionItemsApi } from '../../../services/quality-execution';
import {
  normalizeEquipmentListResponse,
  resolveMasterDataListParams,
} from '../../../utils/equipmentListCore';
import {
  renderEquipmentMasterRowActions,
  renderIsActiveTag,
} from '../../equipment-management/shared/equipmentMasterDataDetail';
import { UNI_TABLE_MARKER_BADGE_COLUMN_DEFAULTS } from '../../../../../utils/uniTableLayoutColumns';
import type { QualityInspectionItemRecord } from '../../../utils/qualityInspectionItemSnapshot';
import { normalizeValueType } from '../../../types/inspectionStepSpec';
import { InspectionSamplingTypeTag, InspectionValueTypeTag } from '../../../components/inspectionStepTableBadges';
import { valueTypeOptions } from '../../../components/InspectionStepValueSpecFields';
import { QualityInspectionItemFormModal } from './QualityInspectionItemFormModal';

const P = 'app.kuaizhizao.quality.inspectionItem';
const RESOURCE = 'kuaizhizao:quality-management-inspection-items';

export interface QualityInspectionItemsManageModalProps {
  open: boolean;
  onClose: () => void;
}

export const QualityInspectionItemsManageModal: React.FC<QualityInspectionItemsManageModalProps> = ({
  open,
  onClose,
}) => {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const perms = useResourcePermissions(RESOURCE);
  const actionRef = useRef<ActionType>();
  const [formOpen, setFormOpen] = useState(false);
  const [editingTarget, setEditingTarget] = useState<QualityInspectionItemRecord | null>(null);

  const typeLabelMap = useMemo(() => {
    const opts = valueTypeOptions(t);
    return Object.fromEntries(opts.map((o) => [o.value, o.label]));
  }, [t]);

  // 管理弹窗关闭时一并收起里面新建/编辑弹窗
  useEffect(() => {
    if (!open) setFormOpen(false);
  }, [open]);

  const openCreate = useCallback(() => {
    setEditingTarget(null);
    setFormOpen(true);
  }, []);

  const openEdit = useCallback((record: QualityInspectionItemRecord) => {
    if (!record.id) return;
    setEditingTarget(record);
    setFormOpen(true);
  }, []);

  const executeDelete = useCallback(
    async (keys: React.Key[]) => {
      for (const id of keys) {
        await qualityInspectionItemsApi.delete(Number(id));
      }
      message.success(t('common.batchDeleteSuccess', { count: keys.length }));
      actionRef.current?.reload();
    },
    [message, t],
  );

  const columns: ProColumns<QualityInspectionItemRecord>[] = useMemo(
    () =>
      alignProColumns<QualityInspectionItemRecord>(
        [
          {
            title: t(`${P}.col.code`),
            dataIndex: 'item_code',
            width: 160,
            minWidth: 160,
            uniTableKeepWidth: true,
            resizable: false,
            ellipsis: true,
            fixed: 'left',
          },
          {
            title: t(`${P}.col.name`),
            dataIndex: 'item_name',
            minWidth: 160,
            uniTableRemainderFlex: true,
            resizable: false,
            ellipsis: true,
          },
          {
            title: t('app.kuaizhizao.quality.plans.stepSpec.valueType'),
            dataIndex: 'value_type',
            width: 112,
            minWidth: 112,
            uniTableKeepWidth: true,
            resizable: false,
            render: (_, r) => (
              <InspectionValueTypeTag
                valueType={r.value_type}
                label={typeLabelMap[normalizeValueType(r.value_type)]}
              />
            ),
          },
          {
            title: t('app.kuaizhizao.quality.plans.step.samplingType'),
            dataIndex: 'sampling_type',
            width: 112,
            minWidth: 112,
            uniTableKeepWidth: true,
            resizable: false,
            render: (_, r) => <InspectionSamplingTypeTag samplingType={r.sampling_type || 'full'} t={t} />,
          },
          {
            title: t('common.enabled'),
            dataIndex: 'is_active',
            ...UNI_TABLE_MARKER_BADGE_COLUMN_DEFAULTS,
            resizable: false,
            hideInSearch: true,
            render: (_, r) => renderIsActiveTag(t, r.is_active),
          },
          {
            title: t('common.actions'),
            key: 'option',
            fixed: 'right',
            hideInSearch: true,
            render: (_, record) =>
              renderEquipmentMasterRowActions({
                record: { ...record, code: record.item_code, name: record.item_name, id: record.id },
                t,
                canRead: perms.canRead,
                canUpdate: perms.canUpdate,
                canDelete: perms.canDelete,
                onDetail: () => {
                  void openEdit(record);
                },
                onEdit: () => {
                  void openEdit(record);
                },
                onDelete: (row) => {
                  if (row.id != null) {
                    void executeDelete([row.id]);
                  }
                },
              }),
          },
        ],
        SALES_DOC_LIST_FIELD_RANK,
      ),
    [t, perms, typeLabelMap, openEdit, executeDelete],
  );

  return (
    <>
      <Modal
        title={t('app.kuaizhizao.quality.plans.manageInspectionItems')}
        open={open}
        onCancel={onClose}
        footer={null}
        width={MODAL_CONFIG.EXTRA_LARGE_WIDTH}
        destroyOnHidden
      >
        <UniTable<QualityInspectionItemRecord>
          embedded
          columnPersistenceId="apps.kuaizhizao.quality-management.inspection-items-manage-modal-v3"
          // 管理弹窗内嵌表：无「离开列表返回继续查询」语义，禁用返回状态
          disableListReturnState
          actionRef={actionRef}
          rowKey="id"
          columns={columns}
          showFuzzySearch
          searchPlacement="toolbarRight"
          showAdvancedSearch={false}
          options={false}
          viewTypes={['table']}
          showCreateButton={perms.canCreate}
          createButtonText={t(`${P}.create`)}
          onCreate={openCreate}
          enableRowSelection={perms.canDelete}
          showDeleteButton={perms.canDelete}
          deleteConfirmTitle={t('common.batchDeleteTitle')}
          deleteConfirmDescription={(count) => t('common.batchDeleteContent', { count })}
          onDelete={executeDelete}
          pagination={{ pageSize: 10 }}
          allowCustomScrollY
          scroll={{ y: 360 }}
          request={async (params, sort, _filter, searchFormValues) => {
            try {
              const listParams = resolveMasterDataListParams(searchFormValues, sort);
              const res = await qualityInspectionItemsApi.list({
                skip: ((params.current ?? 1) - 1) * (params.pageSize ?? 10),
                limit: params.pageSize ?? 10,
                ...listParams,
              });
              const { data, total } = normalizeEquipmentListResponse(res);
              return { data: data as QualityInspectionItemRecord[], success: true, total };
            } catch {
              message.error(t(`${P}.listFailed`));
              return { data: [], success: false, total: 0 };
            }
          }}
        />
      </Modal>

      <QualityInspectionItemFormModal
        open={formOpen}
        editingItem={editingTarget}
        onClose={() => setFormOpen(false)}
        onSaved={() => actionRef.current?.reload()}
      />
    </>
  );
};

export default QualityInspectionItemsManageModal;
import React, { useCallback, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { ActionType, ProColumns, ProDescriptionsItemProps } from '@ant-design/pro-components';
import { App } from 'antd';
import { UniTable } from '../../../../../components/uni-table';
import { ListPageTemplate } from '../../../../../components/layout-templates';
import { useResourcePermissions } from '../../../../../hooks/useResourcePermissions';
import { useNewShortcut } from '../../../../../hooks/useNewShortcut';
import { withSingleNewShortcutHint } from '../../../../../utils/globalNewShortcut';
import { qualityInspectionItemsApi } from '../../../services/quality-execution';
import { formDateRangeFormItemProps } from '../../../../../utils/formDate';
import { alignProColumns, SALES_DOC_LIST_FIELD_RANK } from '../../sales-management/shared/documentFieldAlignment';
import { buildDocumentAuditColumns } from '../../shared/documentAuditColumns';
import {
  MASTER_DATA_PINNED_ACTIVE_FIELD,
  buildActiveStatusValueEnum,
  normalizeEquipmentListResponse,
  resolveMasterDataListParams,
} from '../../../utils/equipmentListCore';
import {
  buildDetailDrawerEditExtra,
  buildIsActiveDescriptionColumn,
  EquipmentMasterDetailDrawer,
  renderEquipmentMasterRowActions,
  renderIsActiveTag,
} from '../../equipment-management/shared/equipmentMasterDataDetail';
import { UNI_TABLE_MARKER_BADGE_COLUMN_DEFAULTS } from '../../../../../utils/uniTableLayoutColumns';
import type { QualityInspectionItemRecord } from '../../../utils/qualityInspectionItemSnapshot';
import { normalizeValueType } from '../../../types/inspectionStepSpec';
import { valueTypeOptions } from '../../../components/InspectionStepValueSpecFields';
import { InspectionSamplingTypeTag, InspectionValueTypeTag } from '../../../components/inspectionStepTableBadges';
import { QualityInspectionItemFormModal } from './QualityInspectionItemFormModal';

const P = 'app.kuaizhizao.quality.inspectionItem';
const RESOURCE = 'kuaizhizao:quality-management-inspection-items';

const QualityInspectionItemsPage: React.FC = () => {
  const { t } = useTranslation();
  const { message: messageApi } = App.useApp();
  const perms = useResourcePermissions(RESOURCE);
  const actionRef = useRef<ActionType>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [editingItem, setEditingItem] = useState<QualityInspectionItemRecord | null>(null);
  const [detailVisible, setDetailVisible] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detail, setDetail] = useState<QualityInspectionItemRecord | null>(null);

  const typeLabelMap = useMemo(() => {
    const opts = valueTypeOptions(t);
    return Object.fromEntries(opts.map((o) => [o.value, o.label]));
  }, [t]);

  const handleCreate = useCallback(() => {
    setEditingItem(null);
    setModalOpen(true);
  }, []);

  useNewShortcut(() => {
    if (perms.canCreate) handleCreate();
  });

  const handleEdit = useCallback((record: QualityInspectionItemRecord) => {
    if (!record.id) return;
    setEditingItem(record);
    setModalOpen(true);
  }, []);

  const closeFormModal = useCallback(() => setModalOpen(false), []);

  const handleDetail = useCallback(async (record: QualityInspectionItemRecord) => {
    if (!record.id) return;
    setDetailVisible(true);
    setDetailLoading(true);
    setDetail(null);
    try {
      const loaded = (await qualityInspectionItemsApi.get(record.id)) as QualityInspectionItemRecord;
      setDetail(loaded);
    } catch (error: unknown) {
      messageApi.error(error instanceof Error ? error.message : t('common.loadFailed'));
      setDetailVisible(false);
    } finally {
      setDetailLoading(false);
    }
  }, [messageApi, t]);

  const closeDetail = () => {
    setDetailVisible(false);
    setDetail(null);
  };

  const handleDelete = async (keys: React.Key[]) => {
    for (const id of keys) {
      await qualityInspectionItemsApi.delete(Number(id));
    }
    messageApi.success(t('common.batchDeleteSuccess', { count: keys.length }));
    actionRef.current?.reload();
  };

  const activeStatusValueEnum = useMemo(() => buildActiveStatusValueEnum(t), [t]);

  const detailBasicColumns = useMemo<ProDescriptionsItemProps<QualityInspectionItemRecord>[]>(
    () => [
      { title: t(`${P}.col.code`), dataIndex: 'item_code' },
      { title: t(`${P}.col.name`), dataIndex: 'item_name' },
      {
        title: t('app.kuaizhizao.quality.plans.stepSpec.valueType'),
        dataIndex: 'value_type',
        render: (_, record) => (
          <InspectionValueTypeTag
            valueType={record.value_type}
            label={typeLabelMap[normalizeValueType(record.value_type)]}
          />
        ),
      },
      {
        title: t('app.kuaizhizao.quality.plans.step.samplingType'),
        dataIndex: 'sampling_type',
        render: (_, record) => (
          <InspectionSamplingTypeTag samplingType={record.sampling_type || 'full'} t={t} />
        ),
      },
      { title: t('app.kuaizhizao.quality.plans.step.inspectionMethod'), dataIndex: 'inspection_method', span: 2 },
      { title: t('app.kuaizhizao.quality.plans.step.acceptanceCriteria'), dataIndex: 'acceptance_criteria', span: 2 },
      { title: t('common.remark'), dataIndex: 'remarks', span: 2 },
      buildIsActiveDescriptionColumn<QualityInspectionItemRecord>(t),
    ],
    [t, typeLabelMap],
  );

  const columns: ProColumns<QualityInspectionItemRecord>[] = useMemo(
    () =>
      alignProColumns<QualityInspectionItemRecord>(
        [
          {
            title: t('common.updatedAt'),
            dataIndex: 'updated_at_range',
            valueType: 'dateRange',
            hideInTable: true,
            formItemProps: formDateRangeFormItemProps,
          },
          {
            title: t('common.enabled'),
            dataIndex: 'is_active',
            valueType: 'select',
            valueEnum: activeStatusValueEnum,
            hideInTable: true,
          },
          {
            title: t(`${P}.col.code`),
            dataIndex: 'item_code',
            width: 160,
            minWidth: 160,
            uniTableKeepWidth: true,
            resizable: false,
            ellipsis: true,
            fixed: 'left',
            sorter: true,
          },
          {
            title: t(`${P}.col.name`),
            dataIndex: 'item_name',
            minWidth: 160,
            uniTableRemainderFlex: true,
            resizable: false,
            ellipsis: true,
            sorter: true,
          },
          {
            title: t('app.kuaizhizao.quality.plans.stepSpec.valueType'),
            dataIndex: 'value_type',
            width: 112,
            minWidth: 112,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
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
            hideInSearch: true,
            render: (_, r) => <InspectionSamplingTypeTag samplingType={r.sampling_type || 'full'} t={t} />,
          },
          {
            title: t('common.enabled'),
            dataIndex: 'is_active',
            ...UNI_TABLE_MARKER_BADGE_COLUMN_DEFAULTS,
            hideInSearch: true,
            render: (_, r) => renderIsActiveTag(t, r.is_active),
          },
          ...buildDocumentAuditColumns<QualityInspectionItemRecord>(t),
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
                onDetail: (row) => {
                  void handleDetail(row as QualityInspectionItemRecord);
                },
                onEdit: (row) => {
                  handleEdit(row as QualityInspectionItemRecord);
                },
                onDelete: (row) => {
                  if (row.id != null) {
                    void handleDelete([row.id]);
                  }
                },
              }),
          },
        ],
        SALES_DOC_LIST_FIELD_RANK,
      ),
    [t, perms, activeStatusValueEnum, typeLabelMap, handleDetail, handleEdit],
  );

  return (
    <>
      <ListPageTemplate>
        <UniTable<QualityInspectionItemRecord>
          headerTitle={t(`${P}.title`)}
          columnPersistenceId="apps.kuaizhizao.pages.quality-management.inspection-items-v2"
          actionRef={actionRef}
          rowKey="id"
          columns={columns}
          showAdvancedSearch
          pinnedTabsField={MASTER_DATA_PINNED_ACTIVE_FIELD}
          skipFuzzyPinyinClientFilter
          request={async (params, sort, _filter, searchFormValues) => {
            try {
              const listParams = resolveMasterDataListParams(searchFormValues, sort);
              const res = await qualityInspectionItemsApi.list({
                skip: ((params.current ?? 1) - 1) * (params.pageSize ?? 20),
                limit: params.pageSize,
                ...listParams,
              });
              const { data, total } = normalizeEquipmentListResponse(res);
              return { data: data as QualityInspectionItemRecord[], success: true, total };
            } catch {
              messageApi.error(t(`${P}.listFailed`));
              return { data: [], success: false, total: 0 };
            }
          }}
          showCreateButton={perms.canCreate}
          createButtonText={withSingleNewShortcutHint(t(`${P}.create`))}
          onCreate={handleCreate}
          showDeleteButton={perms.canDelete}
          deleteConfirmTitle={t('common.batchDeleteTitle')}
          deleteConfirmDescription={(count) => t('common.batchDeleteContent', { count })}
          onDelete={handleDelete}
          enableRowSelection={perms.canDelete}
        />
      </ListPageTemplate>

      <EquipmentMasterDetailDrawer
        open={detailVisible}
        loading={detailLoading}
        detail={detail ? { ...detail, code: detail.item_code, name: detail.item_name } : null}
        title={`${t(`${P}.detailTitle`)}${detail?.item_code ? ` - ${detail.item_code}` : ''}`}
        onClose={closeDetail}
        basicColumns={detailBasicColumns}
        extra={buildDetailDrawerEditExtra(t, Boolean(detail && perms.canUpdate), () => {
          if (!detail) return;
          closeDetail();
          handleEdit(detail);
        })}
      />

      <QualityInspectionItemFormModal
        open={modalOpen}
        editingItem={editingItem}
        onClose={closeFormModal}
        onSaved={() => actionRef.current?.reload()}
      />
    </>
  );
};

export default QualityInspectionItemsPage;

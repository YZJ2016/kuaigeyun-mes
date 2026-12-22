import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  ActionType,
  ProColumns,
  ProDescriptionsItemProps,
  ProForm,
  ProFormDatePicker,
  ProFormText,
  ProFormTextArea,
} from '@ant-design/pro-components';
import type { ColumnsType } from 'antd/es/table';
import { App, Button, Col, Input, InputNumber, Row, Select, Space, Spin, Table, Typography } from 'antd';
import { ArrowLeftOutlined, PlusOutlined } from '@ant-design/icons';
import dayjs from 'dayjs';
import { UniTable } from '../../../../../components/uni-table';
import CodeField from '../../../../../components/code-field';
import {
  DOCUMENT_DETAIL_PAGE_TITLE_STYLE,
  DocumentFormPageHeaderActions,
  DocumentFormPageLayout,
  ListPageTemplate,
} from '../../../../../components/layout-templates';
import { useLeaveFormTab } from '../../../../../components/uni-tabs/navigateClosingTab';
import { useSubmitShortcut } from '../../../../../hooks/useSubmitShortcut';
import { useResourcePermissions } from '../../../../../hooks/useResourcePermissions';
import { useNewShortcut } from '../../../../../hooks/useNewShortcut';
import { withSingleNewShortcutHint } from '../../../../../utils/globalNewShortcut';
import { rowActionKind } from '../../../../../components/uni-action';
import {
  buildDetailDrawerEditExtra,
  EquipmentMasterDetailDrawer,
  MasterDataLinesTable,
  useEquipmentDetailDrawer,
} from '../shared/equipmentMasterDataDetail';
import { getApiErrorMessage } from '../../../../../utils/errorHandler';
import { sparePartApi } from '../../../services/equipment';
import { sparePartReceiptsApi } from '../../../services/equipmentOps';
import {
  formDateFormItemProps,
  formDateRangeFormItemProps,
  toApiDateString,
} from '../../../../../utils/formDate';
import { todaySiteDateString } from '../../../../../utils/format';
import { pickListSearchKeywordOrFields } from '../../../../../utils/tableQueryKey';
import { alignProColumns, SALES_DOC_LIST_FIELD_RANK } from '../../sales-management/shared/documentFieldAlignment';
import { buildDocumentAuditColumns } from '../../shared/documentAuditColumns';
import {
  normalizeEquipmentListResponse,
  resolveApprovalDocListParams,
} from '../../../utils/equipmentListCore';
import { EQUIPMENT_DATE_FIELD_PROPS } from '../../../utils/equipmentFormFieldProps';
import {
  SPARE_PART_RECEIPT_LIST_PATH,
  sparePartReceiptCreatePath,
  sparePartReceiptEditPath,
} from './sparePartReceiptPaths';

const P = 'app.kuaizhizao.equipmentOps.sparePartReceipt';
const RESOURCE = 'kuaizhizao:spare-part-receipt';

interface ReceiptLine {
  spare_part_id?: number;
  quantity?: number;
  warehouse_location?: string;
  part_no?: string;
  part_name?: string;
  unit?: string;
  remark?: string;
}

interface SparePartReceipt {
  id?: number;
  receipt_no?: string;
  receipt_date?: string;
  supplier_name?: string;
  reference_no?: string;
  remark?: string;
  updated_at?: string;
  lines?: ReceiptLine[];
}

const emptyLine = (): ReceiptLine => ({ quantity: 1, warehouse_location: '默认库位' });

const SparePartReceiptsPage: React.FC = () => {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const editRouteMatch = location.pathname.match(/\/spare-part-receipts\/(\d+)\/edit$/);
  const editRouteId = editRouteMatch ? Number(editRouteMatch[1]) : null;
  const isEditPage = editRouteId != null && Number.isFinite(editRouteId) && editRouteId > 0;
  const isCreatePage = location.pathname.endsWith('/spare-part-receipts/new');
  const isFormPage = isCreatePage || isEditPage;
  const leaveReceiptFormPage = useLeaveFormTab(SPARE_PART_RECEIPT_LIST_PATH);
  const formPageInitRef = useRef<string | null>(null);
  const [formPageLoading, setFormPageLoading] = useState(false);
  const [formSubmitting, setFormSubmitting] = useState(false);
  const { message: messageApi } = App.useApp();
  const perms = useResourcePermissions(RESOURCE);
  const actionRef = useRef<ActionType>(null);
  const formRef = useRef<any>(null);
  const [sparePartOptions, setSparePartOptions] = useState<{ label: string; value: number }[]>([]);
  const [lines, setLines] = useState<ReceiptLine[]>([emptyLine()]);
  const { open: detailVisible, loading: detailLoading, detail, openDetail, closeDetail } =
    useEquipmentDetailDrawer<SparePartReceipt>();

  useSubmitShortcut(() => {
    void formRef.current?.submit?.();
  }, isFormPage);

  const handleDetail = useCallback(
    (record: SparePartReceipt) => {
      if (!record.id) return;
      void openDetail(() => sparePartReceiptsApi.get(record.id!) as Promise<SparePartReceipt>);
    },
    [openDetail],
  );

  const loadOptions = useCallback(async () => {
    const partRes = await sparePartApi.list({ limit: 1000, is_active: true });
    setSparePartOptions(
      (partRes?.items ?? []).map((p: { id: number; part_no: string; part_name: string }) => ({
        label: `${p.part_no} - ${p.part_name}`,
        value: p.id,
      })),
    );
  }, []);

  const handleCreate = useCallback(() => {
    navigate(sparePartReceiptCreatePath());
  }, [navigate]);

  useNewShortcut(
    isFormPage
      ? undefined
      : () => {
          if (perms.canCreate) handleCreate();
        },
  );

  const handleEdit = useCallback(
    (record: SparePartReceipt) => {
      if (!record.id) return;
      navigate(sparePartReceiptEditPath(record.id));
    },
    [navigate],
  );

  useEffect(() => {
    if (!isFormPage) {
      formPageInitRef.current = null;
      return;
    }
    if (isCreatePage) {
      const initKey = `create-${location.key}`;
      if (formPageInitRef.current === initKey) return;
      formPageInitRef.current = initKey;
      setLines([emptyLine()]);
      formRef.current?.resetFields();
      formRef.current?.setFieldsValue({ receipt_date: dayjs(todaySiteDateString()) });
      void (async () => {
        setFormPageLoading(true);
        try {
          await loadOptions();
        } finally {
          setFormPageLoading(false);
        }
      })();
      return;
    }
    if (!isEditPage || editRouteId == null) return;
    const initKey = `edit-${editRouteId}`;
    if (formPageInitRef.current === initKey) return;
    formPageInitRef.current = initKey;
    setFormPageLoading(true);
    void (async () => {
      try {
        const loaded = await sparePartReceiptsApi.get(editRouteId);
        await loadOptions();
        setLines(
          (loaded.lines ?? []).length > 0
            ? loaded.lines!.map((line: ReceiptLine) => ({
                spare_part_id: line.spare_part_id,
                quantity: line.quantity,
                warehouse_location: line.warehouse_location,
                remark: line.remark,
              }))
            : [emptyLine()],
        );
        formRef.current?.resetFields();
        formRef.current?.setFieldsValue({
          receipt_no: loaded.receipt_no,
          receipt_date: loaded.receipt_date ? dayjs(loaded.receipt_date) : null,
          supplier_name: loaded.supplier_name,
          reference_no: loaded.reference_no,
          remark: loaded.remark,
        });
      } catch (error: unknown) {
        messageApi.error(getApiErrorMessage(error, t(`${P}.listFailed`)));
        leaveReceiptFormPage();
      } finally {
        setFormPageLoading(false);
      }
    })();
  }, [
    editRouteId,
    isCreatePage,
    isEditPage,
    isFormPage,
    leaveReceiptFormPage,
    loadOptions,
    location.key,
    messageApi,
    t,
  ]);

  const handleDelete = async (keys: React.Key[]) => {
    try {
      for (const id of keys) {
        await sparePartReceiptsApi.delete(Number(id));
      }
      messageApi.success(t('common.batchDeleteSuccess', { count: keys.length }));
      actionRef.current?.reload();
    } catch (error: unknown) {
      messageApi.error(getApiErrorMessage(error, t('common.operationFailed')));
    }
  };

  const handleSubmit = async (values: Record<string, unknown>) => {
    const validLines = lines.filter((line) => line.spare_part_id && line.quantity);
    if (validLines.length === 0) {
      messageApi.error(t(`${P}.linesRequired`));
      return;
    }
    const payload = {
      receipt_date: toApiDateString(values.receipt_date),
      supplier_name: values.supplier_name,
      reference_no: values.reference_no,
      remark: values.remark,
      lines: validLines.map((line) => ({
        spare_part_id: line.spare_part_id,
        quantity: line.quantity,
        warehouse_location: line.warehouse_location || '默认库位',
        remark: line.remark,
      })),
    };
    setFormSubmitting(true);
    try {
      if (isEditPage && editRouteId) {
        await sparePartReceiptsApi.update(editRouteId, payload);
        messageApi.success(t('common.updateSuccess'));
      } else {
        await sparePartReceiptsApi.create(payload);
        messageApi.success(t('common.createSuccess'));
      }
      actionRef.current?.reload();
      if (detailVisible && detail?.id === editRouteId && editRouteId) {
        void handleDetail({ id: editRouteId });
      }
      leaveReceiptFormPage();
    } catch (error: unknown) {
      messageApi.error(getApiErrorMessage(error, t('common.operationFailed')));
    } finally {
      setFormSubmitting(false);
    }
  };

  const detailBasicColumns = useMemo<ProDescriptionsItemProps<SparePartReceipt>[]>(
    () => [
      { title: t(`${P}.col.receiptNo`), dataIndex: 'receipt_no' },
      { title: t(`${P}.col.receiptDate`), dataIndex: 'receipt_date', valueType: 'date' },
      { title: t(`${P}.col.supplier`), dataIndex: 'supplier_name' },
      { title: t(`${P}.col.referenceNo`), dataIndex: 'reference_no' },
      { title: t('common.remark'), dataIndex: 'remark', span: 2 },
    ],
    [t],
  );

  const detailLineColumns = useMemo<ColumnsType<ReceiptLine>>(
    () => [
      { title: t(`${P}.line.part`), dataIndex: 'part_name', render: (_, row) => row.part_name ?? row.part_no ?? '-' },
      { title: t(`${P}.line.partNo`), dataIndex: 'part_no', width: 120 },
      { title: t('common.quantity'), dataIndex: 'quantity', width: 80, align: 'right' },
      { title: t(`${P}.line.location`), dataIndex: 'warehouse_location' },
      { title: t('common.remark'), dataIndex: 'remark' },
    ],
    [t],
  );

  const columns: ProColumns<SparePartReceipt>[] = useMemo(
    () =>
      alignProColumns<SparePartReceipt>(
        [
          {
            title: t(`${P}.col.receiptDate`),
            dataIndex: 'receipt_date_range',
            valueType: 'dateRange',
            hideInTable: true,
            formItemProps: formDateRangeFormItemProps,
            search: { order: 10 } as ProColumns['search'],
          },
          {
            title: t('common.updatedAt'),
            dataIndex: 'updated_at_range',
            valueType: 'dateRange',
            hideInTable: true,
            formItemProps: formDateRangeFormItemProps,
            search: { order: 20 } as ProColumns['search'],
          },
          {
            title: t(`${P}.col.receiptNo`),
            dataIndex: 'receipt_no',
            width: 160,
            minWidth: 160,
            uniTableKeepWidth: true,
            resizable: false,
            ellipsis: true,
            fixed: 'left',
            sorter: true,
            search: { order: 30 } as ProColumns['search'],
            render: (_, row) => (row.receipt_no ? String(row.receipt_no) : '-'),
          },
          {
            title: t(`${P}.col.receiptDate`),
            dataIndex: 'receipt_date',
            width: 120,
            minWidth: 120,
            uniTableKeepWidth: true,
            resizable: false,
            sorter: true,
            hideInSearch: true,
            valueType: 'date',
          },
          {
            title: t(`${P}.col.supplier`),
            dataIndex: 'supplier_name',
            minWidth: 180,
            uniTablePrimaryFlex: true,
            uniTableRemainderFlex: true,
            resizable: false,
            ellipsis: true,
            search: { order: 40 } as ProColumns['search'],
            render: (_, row) => (row.supplier_name ? String(row.supplier_name) : '-'),
          },
          {
            title: t(`${P}.col.referenceNo`),
            dataIndex: 'reference_no',
            width: 160,
            minWidth: 160,
            uniTableKeepWidth: true,
            resizable: false,
            ellipsis: true,
            search: { order: 50 } as ProColumns['search'],
            render: (_, row) => (row.reference_no ? String(row.reference_no) : '-'),
          },
          ...buildDocumentAuditColumns<SparePartReceipt>(t),
          {
            title: t('common.actions'),
            key: 'option',
            fixed: 'right',
            hideInSearch: true,
            render: (_, record) => [
              perms.canRead ? (
                <Button key="detail" {...rowActionKind('read')} onClick={() => handleDetail(record)}>
                  {t('common.detail')}
                </Button>
              ) : null,
              perms.canUpdate ? (
                <Button key="edit" {...rowActionKind('update')} onClick={() => void handleEdit(record)}>
                  {t('common.edit')}
                </Button>
              ) : null,
            ],
          },
        ],
        SALES_DOC_LIST_FIELD_RANK,
      ),
    [t, perms, handleDetail, handleEdit],
  );

  const receiptFormPageTitle = isCreatePage ? t(`${P}.createModal`) : t(`${P}.editModal`);

  const receiptFormPageHeader = (
    <>
      <Space align="center" size={8}>
        <Button
          type="text"
          icon={<ArrowLeftOutlined />}
          aria-label={t('common.back')}
          onClick={leaveReceiptFormPage}
        />
        <Typography.Title level={4} style={DOCUMENT_DETAIL_PAGE_TITLE_STYLE}>
          {receiptFormPageTitle}
        </Typography.Title>
      </Space>
      <DocumentFormPageHeaderActions
        onCancel={leaveReceiptFormPage}
        onSaveDraft={() => void formRef.current?.submit?.()}
        onPrimarySubmit={() => void formRef.current?.submit?.()}
        isCreatePage={isCreatePage}
        showSaveDraft={false}
        showCommitSubmit={false}
        primaryLoading={formSubmitting}
      />
    </>
  );

  const renderReceiptLinesEditor = () => (
    <>
      <div style={{ marginBottom: 8, fontWeight: 500 }}>{t(`${P}.form.lines`)}</div>
      <Table
        size="small"
        pagination={false}
        dataSource={lines.map((line, index) => ({ ...line, key: index }))}
        columns={[
          {
            title: t(`${P}.line.part`),
            render: (_, __, index) => (
              <Select
                value={lines[index]?.spare_part_id}
                options={sparePartOptions}
                showSearch
                optionFilterProp="label"
                style={{ width: '100%' }}
                onChange={(value: number) => {
                  const next = [...lines];
                  next[index] = { ...next[index], spare_part_id: value };
                  setLines(next);
                }}
              />
            ),
          },
          {
            title: t('common.quantity'),
            width: 110,
            render: (_, __, index) => (
              <InputNumber
                min={1}
                value={lines[index]?.quantity}
                onChange={(value) => {
                  const next = [...lines];
                  next[index] = { ...next[index], quantity: Number(value) || 1 };
                  setLines(next);
                }}
              />
            ),
          },
          {
            title: t(`${P}.line.location`),
            width: 160,
            render: (_, __, index) => (
              <Input
                value={lines[index]?.warehouse_location}
                onChange={(event) => {
                  const next = [...lines];
                  next[index] = { ...next[index], warehouse_location: event.target.value };
                  setLines(next);
                }}
              />
            ),
          },
          {
            title: t('common.remark'),
            render: (_, __, index) => (
              <Input
                value={lines[index]?.remark}
                onChange={(event) => {
                  const next = [...lines];
                  next[index] = { ...next[index], remark: event.target.value };
                  setLines(next);
                }}
              />
            ),
          },
          {
            title: t('common.actions'),
            width: 70,
            render: (_, __, index) => (
              <Button
                type="link"
                danger
                disabled={lines.length <= 1}
                onClick={() => setLines(lines.filter((__, lineIndex) => lineIndex !== index))}
              >
                {t('common.delete')}
              </Button>
            ),
          },
        ]}
      />
      <Button
        type="dashed"
        icon={<PlusOutlined />}
        style={{ marginTop: 8 }}
        onClick={() => setLines([...lines, emptyLine()])}
      >
        {t(`${P}.form.addLine`)}
      </Button>
    </>
  );

  if (isFormPage) {
    return (
      <DocumentFormPageLayout header={receiptFormPageHeader}>
        <Spin spinning={formPageLoading || formSubmitting}>
          <div className="form-modal-content-inner">
            <ProForm
              formRef={formRef}
              grid={false}
              layout="vertical"
              submitter={false}
              onFinish={handleSubmit}
              onFinishFailed={({ errorFields }) => {
                const first = errorFields?.[0];
                const errText = first?.errors?.filter(Boolean)[0];
                messageApi.error(errText || t('components.layoutTemplates.formModal.checkFormHint'));
              }}
              scrollToFirstError={{ behavior: 'smooth', block: 'center' }}
            >
              <Row gutter={16}>
                <Col span={12}>
                  <CodeField
                    pageCode="kuaizhizao-spare-part-receipt"
                    name="receipt_no"
                    label={t(`${P}.col.receiptNo`)}
                    required
                    autoGenerateOnCreate={!isEditPage}
                    documentId={isEditPage ? editRouteId : undefined}
                    formRef={formRef}
                  />
                </Col>
                <Col span={12}>
                  <ProFormDatePicker
                    name="receipt_date"
                    label={t(`${P}.col.receiptDate`)}
                    rules={[{ required: true, message: t(`${P}.rule.receiptDateRequired`) }]}
                    formItemProps={formDateFormItemProps}
                    fieldProps={{ ...EQUIPMENT_DATE_FIELD_PROPS, style: { width: '100%' } }}
                  />
                </Col>
                <Col span={12}>
                  <ProFormText name="supplier_name" label={t(`${P}.col.supplier`)} />
                </Col>
                <Col span={12}>
                  <ProFormText name="reference_no" label={t(`${P}.col.referenceNo`)} />
                </Col>
                <Col span={24}>
                  <ProFormTextArea name="remark" label={t('common.remark')} fieldProps={{ rows: 2 }} />
                </Col>
                <Col span={24}>{renderReceiptLinesEditor()}</Col>
              </Row>
            </ProForm>
          </div>
        </Spin>
      </DocumentFormPageLayout>
    );
  }

  return (
    <>
      <ListPageTemplate>
        <UniTable<SparePartReceipt>
          headerTitle={t(`${P}.title`)}
          columnPersistenceId="apps.kuaizhizao.pages.equipment-management.spare-part-receipts-width-v1"
          actionRef={actionRef}
          rowKey="id"
          columns={columns}
          showAdvancedSearch
          skipFuzzyPinyinClientFilter
          permissionResource={RESOURCE}
          request={async (params, sort, _filter, searchFormValues) => {
            try {
              const listParams = resolveApprovalDocListParams(searchFormValues, sort, {
                docDateRangeKeys: ['receipt_date_range', 'receiptDateRange'],
                docDateParamPrefix: 'receipt',
              });
              const res = await sparePartReceiptsApi.list({
                skip: ((params.current ?? 1) - 1) * (params.pageSize ?? 20),
                limit: params.pageSize,
                ...listParams,
                keyword: pickListSearchKeywordOrFields(
                  searchFormValues,
                  'receipt_no',
                  'supplier_name',
                  'reference_no',
                ),
              });
              const { data, total } = normalizeEquipmentListResponse(res);
              return { data: data as SparePartReceipt[], success: true, total };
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
        detail={detail}
        title={`${t(`${P}.detailTitle`, { defaultValue: t('common.detail') })}${detail?.receipt_no ? ` - ${detail.receipt_no}` : ''}`}
        onClose={closeDetail}
        basicColumns={detailBasicColumns}
        linesTitle={t(`${P}.form.lines`)}
        lines={
          <MasterDataLinesTable
            rows={detail?.lines ?? []}
            columns={detailLineColumns}
            rowKey={(row) => String(row.spare_part_id ?? row.part_no ?? '')}
            emptyDescription={t('common.noData')}
          />
        }
        extra={buildDetailDrawerEditExtra(
          t,
          Boolean(detail && perms.canUpdate),
          () => {
            if (!detail) return;
            closeDetail();
            handleEdit(detail);
          },
        )}
      />
    </>
  );
};

export default SparePartReceiptsPage;

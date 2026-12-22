import { toApiDateTimeString, nowSiteDateTimeString } from '../../../../../utils/formDate';
/**
 * 线边备料页面
 *
 * 左栏备料建议 + 右栏线边备料单列表（自物料中心拆出，见 spec 368）。
 */

import React, { useRef, useState, useCallback, useMemo } from 'react';
import { useInvalidateMenuBadgeCounts } from '../../../../../hooks/useInvalidateMenuBadgeCounts';
import { ProFormText, ProFormTextArea, ProFormDatePicker, ProFormRadio, ProFormDependency, ProFormItem, ProFormSelect } from '@ant-design/pro-components';
import { App, Button, Tag, Table, Form as AntForm, Row, Col } from 'antd';
import { warehouseApi as masterWarehouseApi } from '../../../../master-data/services/warehouse';
import {
  PlusOutlined,
  DeleteOutlined,
  ShoppingOutlined,
} from '@ant-design/icons';
import { UniWarehouseSelect } from '../../../../../components/uni-warehouse-select';
import { buildDocumentLineDualQuantityFormColumns } from '../../../../../components/quantity-with-unit';
import { pickDocumentLineDualQuantityFields } from '../../../../../utils/materialDualQuantity';
import { UniPullQueryModal, isPullableScope, renderPullCapabilityTag, useUniPullQuery } from '../../../../../components/uni-pull-query';
import {
  FormModalTemplate,
  MODAL_CONFIG,
  WAREHOUSE_DETAIL_TABLE_STYLES,
} from '../../../../../components/layout-templates';
import { useResourcePermissions } from '../../../../../hooks/useResourcePermissions';
import { batchingOrderApi } from '../../../services/batching-order';
import { getApiErrorMessage } from '../../../../../utils/errorHandler';
import { batchingOrderCapabilityReasonMessage } from '../../../../../hooks/useDocumentCapabilities';
import DocumentAttachmentsField from '../../../components/DocumentAttachmentsField';
import { normalizeDocumentAttachments } from '../../../utils/documentAttachments';
import LineSidePrepSplitView from '../batching-center/LineSidePrepSplitView';
import { useMaterialCenterDetailDrawer } from '../batching-center/materialCenterDetail';
import { UniMaterialSelect } from '../../../../../components/uni-material-select';
import { UniTableDetailHeader } from '../../../../../components/uni-table-detail/UniTableDetail';
import { UniMaterialBatchPicker } from '../../../../../components/uni-material-batch-picker';
import type { Material } from '../../../../master-data/types/material';
import { useTranslation } from 'react-i18next';
import dayjs from 'dayjs';
import { resolveKuaizhizaoDocumentAction } from '../../../constants/documentActionRegistry';
import { buildWorkOrderLifecycleValueEnum, translateWorkOrderLifecycleStatus } from '../../../utils/workOrderLifecycle';
import { useCustomFields } from '../../../../../hooks/useCustomFields';
import { CustomFieldsFormSection } from '../../../../../components/custom-fields';
import { useWarehouseDepartmentOptions } from '../shared/warehouseDepartmentOptions';

const MATERIAL_CENTER_RESOURCE = 'kuaizhizao:warehouse-management-batching-center';
const BATCHING_ORDER_CUSTOM_FIELD_TABLE = 'apps_kuaizhizao_batching_orders';

/** 目标线边仓下拉选项（手工建单与从工单取单共用） */
async function fetchLineSideWarehouseSelectOptions() {
  const res = await masterWarehouseApi.list({ warehouse_type: 'line_side', is_active: true, limit: 200 });
  return (res.items ?? []).map((wh) => ({
    value: wh.id,
    name: wh.name || '',
    label: `${wh.name || ''}${wh.code ? ` / ${wh.code}` : ''}`.trim() || String(wh.id),
  }));
}

function warehouseSelectOptionName(option: unknown): string {
  const first = Array.isArray(option) ? option[0] : option;
  if (!first || typeof first !== 'object') return '';
  const row = first as { name?: unknown; label?: unknown };
  return String(row.name ?? row.label ?? '');
}

interface PullWorkOrderCandidate {
  id: number;
  code: string;
  name?: string;
  status?: string;
  planned_quantity?: number;
  pullable?: boolean;
  capabilities?: {
    push_batching_order?: { allowed?: boolean; reason?: string | null };
  };
}

const LineSidePrepPage: React.FC = () => {
  const { t } = useTranslation();
  const pullFromWorkOrderAction = resolveKuaizhizaoDocumentAction(t, 'batching_order.pull_from_work_order');
  const { message: messageApi } = App.useApp();
  const perms = useResourcePermissions(MATERIAL_CENTER_RESOURCE);

  const invalidateMenuBadgeCounts = useInvalidateMenuBadgeCounts();
  const [batchingListReloadKey, setBatchingListReloadKey] = useState(0);
  const bumpBatchingList = useCallback(() => {
    setBatchingListReloadKey((k) => k + 1);
    invalidateMenuBadgeCounts();
  }, [invalidateMenuBadgeCounts]);
  const workOrderStatusValueEnum = useMemo(() => buildWorkOrderLifecycleValueEnum(t), [t]);

  const renderWorkOrderStatusTag = useCallback(
    (status?: string | null) => {
      const raw = String(status ?? '').trim();
      if (!raw) return '-';
      const item = workOrderStatusValueEnum[raw];
      if (item) {
        const colorByProStatus: Record<string, string> = {
          Default: 'default',
          Processing: 'processing',
          Success: 'success',
          Error: 'error',
          Warning: 'warning',
        };
        return <Tag color={colorByProStatus[item.status ?? 'Default']} variant="solid">{item.text}</Tag>;
      }
      const label = translateWorkOrderLifecycleStatus(t, raw);
      return <Tag variant="solid">{label}</Tag>;
    },
    [t, workOrderStatusValueEnum],
  );
  const [createModalVisible, setCreateModalVisible] = useState(false);
  const [materialPickerOpen, setMaterialPickerOpen] = useState(false);
  const { openDetail: openMaterialCenterDetail, drawer: materialCenterDetailDrawer } =
    useMaterialCenterDetailDrawer();
  const formRef = useRef<any>(null);
  const defaultBatchingItem = { material_id: undefined, material_code: '', material_name: '', material_unit: '', required_quantity: 1 };

  const {
    customFields: batchingFormCustomFields,
    customFieldValues: batchingFormCustomFieldValues,
    extractFormValues: extractBatchingFormValues,
    saveCustomFieldValues: saveBatchingCustomFieldValues,
    resetFieldValues: resetBatchingFormFieldValues,
  } = useCustomFields({
    tableName: BATCHING_ORDER_CUSTOM_FIELD_TABLE,
    loadWhenOpen: true,
    open: createModalVisible,
  });
  const {
    options: departmentOptions,
    loading: departmentLoading,
  } = useWarehouseDepartmentOptions(createModalVisible);

  const appendBatchingItemsFromMaterials = useCallback(
    (selected: Material[]) => {
      const current = formRef.current?.getFieldValue('items') ?? [];
      const newRows = selected.map((m) => ({
        ...defaultBatchingItem,
        material_id: m.id,
        material_code: m.mainCode ?? m.code ?? '',
        material_name: m.name ?? '',
        material_unit: m.baseUnit ?? '',
      }));
      formRef.current?.setFieldsValue({ items: [...current, ...newRows] });
      messageApi.success(t('app.kuaizhizao.common.materialBatchAdded', { count: selected.length }));
    },
    [messageApi, t]
  );

  /**
   * 工单预览取可备料明细；有阻断或空明细时提示并返回 null。
   * 取单与「生成」共用：只预填新建窗口，保存才真正生成备料单。
   */
  const loadWorkOrderPreviewItems = async (workOrderId: number) => {
    const preview = (await batchingOrderApi.previewFromWorkOrder(workOrderId)) as {
      work_order_code?: string;
      items?: Array<Record<string, unknown>>;
      has_blocking_issues?: boolean;
      blocking_reason?: string;
    };
    if (preview.has_blocking_issues) {
      messageApi.warning(preview.blocking_reason || t('app.kuaizhizao.batchingCenter.createFailed'));
      return null;
    }
    const items = (preview.items ?? [])
      .filter((line) => Number(line.max_push_quantity ?? 0) > 0)
      .map((line) => ({
        ...defaultBatchingItem,
        material_id: Number(line.material_id) || undefined,
        material_code: String(line.material_code ?? ''),
        material_name: String(line.material_name ?? ''),
        material_unit: String(line.material_unit ?? ''),
        required_quantity: Number(line.max_push_quantity ?? 0) || 1,
      }));
    if (!items.length) {
      messageApi.warning(t('app.kuaizhizao.batchingCenter.manualNeedItems'));
      return null;
    }
    return { workOrderCode: preview.work_order_code || '', items };
  };

  /** 备料建议「生成」：先开新建窗口并预填明细，用户核对保存后才生成 */
  const openCreateFromWorkOrderPreview = async (workOrderId: number) => {
    try {
      const loaded = await loadWorkOrderPreviewItems(workOrderId);
      if (!loaded) return;
      setCreateModalVisible(true);
      window.setTimeout(() => {
        formRef.current?.resetFields();
        formRef.current?.setFieldsValue({
          create_mode: 'manual',
          batching_date: dayjs(),
          work_order_id: workOrderId,
          work_order_code: loaded.workOrderCode,
          items: loaded.items,
        });
      }, 0);
    } catch (error: unknown) {
      messageApi.error(getApiErrorMessage(error, t('app.kuaizhizao.batchingCenter.createFailed')));
    }
  };

  /** 参考销售订单：先打开弹窗，再让 CodeField 自动生成编号 */
  const handleCreate = (workOrderId?: number) => {
    setCreateModalVisible(true);
    window.setTimeout(() => {
      formRef.current?.resetFields();
      formRef.current?.setFieldsValue({
        create_mode: 'from_work_order',
        batching_date: dayjs(),
        work_order_id: workOrderId,
        work_order_code: '',
        items: [defaultBatchingItem],
      });
    }, 0);
  };

  const pullDocumentScopeOptions = useMemo(
    () => [
      { label: t('components.uniPullQuery.scopePullable'), value: 'pullable' },
      { label: t('components.uniPullQuery.scopeAll'), value: 'all' },
    ],
    [t],
  );

  const isPullBatchingWorkOrderSelectable = useCallback(
    (record: PullWorkOrderCandidate) => record.capabilities?.push_batching_order?.allowed !== false,
    [],
  );

  const pullFromWorkOrderQuery = useUniPullQuery<PullWorkOrderCandidate>({
    rowKey: 'id',
    selectionType: 'checkbox',
    scopeOptions: pullDocumentScopeOptions,
    defaultScope: 'pullable',
    loadData: async ({ keyword, page, pageSize, scope }) => {
      const res = await batchingOrderApi.listPullCandidates({
        skip: (page - 1) * pageSize,
        limit: pageSize,
        keyword: keyword.trim() || undefined,
      });
      const data = Array.isArray(res?.data) ? res.data : [];
      const filtered = isPullableScope(scope)
        ? data.filter((row) => isPullBatchingWorkOrderSelectable(row))
        : data;
      return { data: filtered, total: Number(res?.total ?? filtered.length) };
    },
    isRowDisabled: (record) => !isPullBatchingWorkOrderSelectable(record),
    onConfirm: async (_selectedKeys, selectedRows) => {
      const selected = (selectedRows || []).filter((row) => isPullBatchingWorkOrderSelectable(row));
      if (!selected.length) {
        messageApi.warning(t('app.kuaizhizao.batchingCenter.pull.selectWorkOrdersFirst'));
        return;
      }
      try {
        if (selected.length > 1) {
          messageApi.info(t('components.uniPullQuery.multiSelectedFirstOnly'));
        }
        const row = selected[0];
        const preview = (await batchingOrderApi.previewFromWorkOrder(row.id)) as {
          work_order_code?: string;
          items?: Array<Record<string, unknown>>;
          has_blocking_issues?: boolean;
          blocking_reason?: string;
        };
        if (preview.has_blocking_issues) {
          messageApi.warning(preview.blocking_reason || t('app.kuaizhizao.batchingCenter.createFailed'));
          return;
        }
        const pullWarehouseId = Number(formRef.current?.getFieldValue('_pull_warehouse_id')) || 0;
        const pullTargetWarehouseId = Number(formRef.current?.getFieldValue('_pull_target_warehouse_id')) || 0;
        const items = (preview.items ?? [])
          .filter((line) => Number(line.max_push_quantity ?? 0) > 0)
          .map((line) => ({
            ...defaultBatchingItem,
            material_id: Number(line.material_id) || undefined,
            material_code: String(line.material_code ?? ''),
            material_name: String(line.material_name ?? ''),
            material_unit: String(line.material_unit ?? ''),
            required_quantity: Number(line.max_push_quantity ?? 0) || 1,
          }));
        if (!items.length) {
          messageApi.warning(t('app.kuaizhizao.batchingCenter.manualNeedItems'));
          return;
        }
        pullFromWorkOrderQuery.closeModal();
        formRef.current?.setFieldsValue({
          create_mode: 'manual',
          work_order_id: row.id,
          work_order_code: preview.work_order_code || row.code || '',
          warehouse_id: pullWarehouseId > 0 ? pullWarehouseId : undefined,
          _warehouse_name: formRef.current?.getFieldValue('_pull_warehouse_name') || '',
          target_warehouse_id: pullTargetWarehouseId > 0 ? pullTargetWarehouseId : undefined,
          _target_warehouse_name: formRef.current?.getFieldValue('_pull_target_warehouse_name') || '',
          items,
        });
      } catch (error: unknown) {
        messageApi.error(getApiErrorMessage(error, t('app.kuaizhizao.batchingCenter.createFailed')));
      }
    },
  });

  const handleCreateSubmit = async (values: any) => {
    try {
      const { standardValues, customData } = extractBatchingFormValues(values);
      if (standardValues.create_mode === 'from_work_order') {
        pullFromWorkOrderQuery.openModal();
        return;
      }
      const items = standardValues.items || [];
      if (items.length === 0) {
        messageApi.error(t('app.kuaizhizao.batchingCenter.manualNeedItems'));
        throw new Error(t('app.kuaizhizao.batchingCenter.manualNeedItems'));
      }
      if (!standardValues.target_warehouse_id) {
        messageApi.error(t('app.kuaizhizao.batchingCenter.selectTargetLineSideWarehouse'));
        throw new Error(t('app.kuaizhizao.batchingCenter.selectTargetLineSideWarehouse'));
      }
      const orderData: any = {
        warehouse_id: standardValues.warehouse_id,
        warehouse_name: standardValues._warehouse_name || '',
        work_order_id:
          standardValues.work_order_id != null && Number(standardValues.work_order_id) > 0
            ? Number(standardValues.work_order_id)
            : undefined,
        work_order_code: standardValues.work_order_code || undefined,
        target_warehouse_id: standardValues.target_warehouse_id,
        target_warehouse_name: standardValues._target_warehouse_name || '',
        batching_date: toApiDateTimeString(standardValues.batching_date) ?? nowSiteDateTimeString(),
        department_id:
          standardValues.department_id != null && Number(standardValues.department_id) > 0
            ? Number(standardValues.department_id)
            : undefined,
        remarks: standardValues.remarks,
        attachments: normalizeDocumentAttachments(standardValues.attachments),
      };
      const itemPayload = items.map((it: any) => ({
        material_id: it.material_id,
        material_code: it.material_code || '',
        material_name: it.material_name || '',
        unit: it.material_unit || '',
        ...pickDocumentLineDualQuantityFields(it as Record<string, unknown>),
        required_quantity: Number(it.required_quantity) || 0,
        warehouse_id: standardValues.warehouse_id,
        warehouse_name: standardValues._warehouse_name || '',
      }));
      const created = await batchingOrderApi.create({ ...orderData, items: itemPayload });
      const recordId = Number((created as { id?: number })?.id ?? 0);
      if (recordId > 0 && Object.keys(customData).length > 0) {
        await saveBatchingCustomFieldValues(recordId, customData);
      }
      messageApi.success(t('app.kuaizhizao.batchingCenter.createSuccess'));
      resetBatchingFormFieldValues();
      setCreateModalVisible(false);
      formRef.current?.resetFields();
      bumpBatchingList();
    } catch (error: any) {
      if (error.message && !error.message.includes('请选择') && !error.message.includes('请添加')) {
        messageApi.error(error.message || t('app.kuaizhizao.batchingCenter.createFailed'));
      }
      throw error;
    }
  };

  return (
    <>
      <LineSidePrepSplitView
        onCreate={() => handleCreate()}
        onGenerateFromWorkOrder={(workOrderId) => void openCreateFromWorkOrderPreview(workOrderId)}
        onOpenDetail={openMaterialCenterDetail}
        canRead={perms.canRead}
        listReloadKey={batchingListReloadKey}
        onRefreshBatchingList={bumpBatchingList}
      />

      {/* 新建线边备料单 Modal */}
      <FormModalTemplate
        title={t('app.kuaizhizao.batchingCenter.createModalTitle')}
        open={createModalVisible}
        onClose={() => {
          setCreateModalVisible(false);
          formRef.current?.resetFields();
          resetBatchingFormFieldValues();
        }}
        onFinish={handleCreateSubmit}
        formRef={formRef}
        width={MODAL_CONFIG.STANDARD_WIDTH}
        grid={false}
      >
        <ProFormRadio.Group
          name="create_mode"
          label={t('app.kuaizhizao.batchingCenter.createMode')}
          options={[
            { label: pullFromWorkOrderAction.label, value: 'from_work_order' },
            { label: t('app.kuaizhizao.batchingCenter.createManual'), value: 'manual' },
          ]}
          rules={[{ required: true }]}
        />
        <ProFormDependency name={['create_mode']}>
          {({ create_mode }) =>
            create_mode === 'from_work_order' ? (
              <>
                <ProFormItem label={t('app.kuaizhizao.warehouseCommon.colWorkOrder')} required>
                  <Button onClick={() => pullFromWorkOrderQuery.openModal()}>
                    {t('app.kuaizhizao.batchingCenter.selectWorkOrder')}
                  </Button>
                </ProFormItem>
                <ProFormSelect
                  name="department_id"
                  label={t('app.kuaizhizao.warehouseCommon.fieldDepartment')}
                  placeholder={t('app.kuaizhizao.warehouseCommon.selectDepartment')}
                  options={departmentOptions}
                  fieldProps={{ loading: departmentLoading, showSearch: true, optionFilterProp: 'label' }}
                  allowClear
                />
                <Row gutter={16}>
                  <Col span={12}>
                    <UniWarehouseSelect
                      name="_pull_warehouse_id"
                      label={t('app.kuaizhizao.batchingCenter.pickingWarehouse')}
                      placeholder={t('app.kuaizhizao.batchingCenter.selectPickingWarehouse')}
                      allowClear
                      onChange={(_val, warehouse) => {
                        formRef.current?.setFieldsValue({ _pull_warehouse_name: warehouse?.name || '' });
                      }}
                    />
                  </Col>
                  <Col span={12}>
                    <ProFormSelect
                      name="_pull_target_warehouse_id"
                      label={t('app.kuaizhizao.batchingCenter.targetLineSideWarehouse')}
                      placeholder={t('app.kuaizhizao.batchingCenter.selectTargetLineSideWarehouse')}
                      allowClear
                      showSearch
                      fieldProps={{
                        optionFilterProp: 'label',
                        onChange: (_val: unknown, option: unknown) => {
                          formRef.current?.setFieldsValue({
                            _pull_target_warehouse_name: warehouseSelectOptionName(option),
                          });
                        },
                      }}
                      request={fetchLineSideWarehouseSelectOptions}
                    />
                  </Col>
                </Row>
              </>
            ) : null
          }
        </ProFormDependency>
        <ProFormDependency name={['create_mode']}>
          {({ create_mode }) =>
            create_mode === 'manual' ? (
              <div className="uni-table-detail" style={{ width: '100%' }}>
                <ProFormDependency name={['work_order_id']}>
                  {({ work_order_id }) =>
                    work_order_id ? (
                      <Row gutter={16} style={{ marginBottom: 12 }}>
                        <Col span={12}>
                          <ProFormText
                            name="work_order_code"
                            label={t('app.kuaizhizao.warehouseCommon.colWorkOrder')}
                            readonly
                          />
                        </Col>
                      </Row>
                    ) : null
                  }
                </ProFormDependency>
                <UniTableDetailHeader title={t('app.kuaizhizao.batchingCenter.batchingItems')} required />
                <AntForm.Item name="items" noStyle rules={[{ type: 'array', min: 1, message: t('app.kuaizhizao.batchingCenter.minOneItem') }]}>
                  <AntForm.List name="items">
                    {(fields, { add, remove }) => {
                      const cols = [
                        {
                          title: t('app.kuaizhizao.warehouseCommon.colMaterial'),
                          dataIndex: 'material_id',
                          width: 260,
                          render: (_: any, __: any, index: number) => (
                            <AntForm.Item noStyle shouldUpdate={(prev: any, curr: any) => prev?.items?.[index] !== curr?.items?.[index]}>
                              {({ getFieldValue }: any) => {
                                const row = getFieldValue('items')?.[index];
                                const mid = row?.material_id ? Number(row.material_id) : null;
                                const fallback = mid && (row?.material_code || row?.material_name)
                                  ? { value: mid, label: `${row.material_code || ''} - ${row.material_name || ''}`.trim() || String(mid) }
                                  : undefined;
                                return (
                                  <div className="warehouse-detail-material-cell">
                                    <UniMaterialSelect
                                      name={[index, 'material_id']}
                                      label=""
                                      placeholder={t('app.kuaizhizao.warehouseCommon.selectMaterial')}
                                      required
                                      size="small"
                                      listFieldKey={index}
                                      listFieldName="items"
                                      fillMapping={{
                                        material_code: 'mainCode',
                                        material_name: 'name',
                                        material_unit: 'baseUnit',
                                      }}
                                      fallbackOption={fallback}
                                      formItemProps={{ style: { margin: 0 } }}
                                      showQuickCreate
                                      showAdvancedSearch
                                    />
                                  </div>
                                );
                              }}
                            </AntForm.Item>
                          ),
                        },
                        ...buildDocumentLineDualQuantityFormColumns({
                          t,
                          getForm: () => formRef.current,
                          quantityField: 'required_quantity',
                          unitField: 'material_unit',
                          scenario: 'purchase',
                          quantityDecimals: 4,
                          unitWidth: 88,
                          quantityWidth: 180,
                          controlSize: 'small',
                          unitReadOnly: true,
                        }),
                        {
                          title: t('common.actions'),
                          width: 60,
                          render: (_: any, __: any, index: number) => (
                            <Button type="link" danger size="small" icon={<DeleteOutlined />} onClick={() => remove(index)} disabled={fields.length <= 1} />
                          ),
                        },
                      ];
                      const totalWidth = cols.reduce((s, c) => s + (c.width as number || 0), 0);
                      return (
                        <div style={{ width: '100%', minWidth: 0, boxSizing: 'border-box' }}>
                          <style>{WAREHOUSE_DETAIL_TABLE_STYLES}</style>
                          <div style={{ width: '100%', overflowX: 'auto' }}>
                            <Table
                              className="warehouse-detail-table"
                              size="small"
                              dataSource={fields.map((f, i) => ({ ...f, key: f.key ?? i }))}
                              rowKey="key"
                              pagination={false}
                              columns={cols}
                              scroll={fields.length > 0 ? { x: totalWidth } : undefined}
                              style={{ width: '100%', margin: 0 }}
                              footer={() => (
                                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', width: '100%' }}>
                                  <Button type="dashed" icon={<PlusOutlined />} style={{ flex: 1, minWidth: 120 }} onClick={() => add(defaultBatchingItem)}>
                                    {t('app.kuaizhizao.warehouseCommon.addItem')}
                                  </Button>
                                  <Button
                                    type="default"
                                    icon={<ShoppingOutlined />}
                                    style={{ flex: 1, minWidth: 120 }}
                                    onClick={() => setMaterialPickerOpen(true)}
                                  >
                                    {t('app.kuaizhizao.common.materialBatchSelect')}
                                  </Button>
                                </div>
                              )}
                            />
                          </div>
                        </div>
                      );
                    }}
                  </AntForm.List>
                </AntForm.Item>
              </div>
            ) : null
          }
        </ProFormDependency>
        <ProFormDependency name={['create_mode']}>
          {({ create_mode }) =>
            create_mode === 'manual' ? (
              <>
                <Row gutter={16}>
                  <Col span={12}>
                    <UniWarehouseSelect
                      name="warehouse_id"
                      label={t('app.kuaizhizao.batchingCenter.pickingWarehouse')}
                      placeholder={t('app.kuaizhizao.batchingCenter.selectPickingWarehouse')}
                      required
                      onChange={(val, wh) => formRef.current?.setFieldsValue({ _warehouse_name: wh?.name })}
                    />
                  </Col>
                  <Col span={12}>
                    <ProFormSelect
                      name="target_warehouse_id"
                      label={t('app.kuaizhizao.batchingCenter.targetLineSideWarehouseRequired')}
                      placeholder={t('app.kuaizhizao.batchingCenter.selectTargetLineSideWarehouse')}
                      rules={[
                        {
                          required: true,
                          message: t('app.kuaizhizao.batchingCenter.selectTargetLineSideWarehouse'),
                        },
                      ]}
                      showSearch
                      fieldProps={{
                        optionFilterProp: 'label',
                        onChange: (_val: unknown, option: unknown) => {
                          formRef.current?.setFieldsValue({
                            _target_warehouse_name: warehouseSelectOptionName(option),
                          });
                        },
                      }}
                      request={fetchLineSideWarehouseSelectOptions}
                    />
                  </Col>
                </Row>
                <Row gutter={16}>
                  <Col span={12}>
                    <ProFormDatePicker
                      name="batching_date"
                      label={t('app.kuaizhizao.batchingCenter.batchingDate')}
                      rules={[{ required: true, message: t('app.kuaizhizao.batchingCenter.selectBatchingDate') }]}
                      fieldProps={{ style: { width: '100%' } }}
                    />
                  </Col>
                  <Col span={12}>
                    <ProFormSelect
                      name="department_id"
                      label={t('app.kuaizhizao.warehouseCommon.fieldDepartment')}
                      placeholder={t('app.kuaizhizao.warehouseCommon.selectDepartment')}
                      options={departmentOptions}
                      fieldProps={{ loading: departmentLoading, showSearch: true, optionFilterProp: 'label' }}
                      allowClear
                    />
                  </Col>
                </Row>
                <CustomFieldsFormSection
                  customFields={batchingFormCustomFields}
                  customFieldValues={batchingFormCustomFieldValues}
                  gridColumns={2}
                />
                <DocumentAttachmentsField category="batching_order_attachments" />
                <ProFormTextArea
                  name="remarks"
                  label={t('common.remark')}
                  placeholder={t('app.kuaizhizao.warehouseCommon.placeholderRemarks')}
                  fieldProps={{ rows: 3 }}
                  colProps={{ span: 24 }}
                />
              </>
            ) : null
          }
        </ProFormDependency>
      </FormModalTemplate>

      <UniMaterialBatchPicker
        open={materialPickerOpen}
        onCancel={() => setMaterialPickerOpen(false)}
        onConfirm={appendBatchingItemsFromMaterials}
      />

      <UniPullQueryModal<PullWorkOrderCandidate>
        open={pullFromWorkOrderQuery.open}
        title={pullFromWorkOrderAction.label}
        onCancel={pullFromWorkOrderQuery.closeModal}
        onOk={pullFromWorkOrderQuery.handleConfirm}
        columns={[
          { title: t('app.kuaizhizao.warehouseCommon.colWorkOrderCode'), dataIndex: 'code', width: 180 },
          { title: t('app.kuaizhizao.warehouseCommon.colWorkOrderName'), dataIndex: 'name', width: 220 },
          {
            title: t('common.status'),
            dataIndex: 'status',
            width: 140,
            align: 'center' as const,
            render: (_: unknown, r: PullWorkOrderCandidate) => renderWorkOrderStatusTag(r.status),
          },
          { title: t('app.kuaizhizao.batchingCenter.requiredQty'), dataIndex: 'planned_quantity', width: 120 },
          {
            title: t('app.kuaizhizao.batchingCenter.pullGateStatus'),
            key: 'gate_status',
            width: 180,
            align: 'center' as const,
            render: (_: unknown, r: PullWorkOrderCandidate) =>
              renderPullCapabilityTag(
                r.capabilities?.push_batching_order?.allowed !== false,
                t('app.kuaizhizao.batchingCenter.canPull'),
                batchingOrderCapabilityReasonMessage(r.capabilities?.push_batching_order?.reason, t)
                  || t('app.kuaizhizao.batchingCenter.cannotPull'),
              ),
          },
        ]}
        rowKey="id"
        dataSource={pullFromWorkOrderQuery.dataSource}
        loading={pullFromWorkOrderQuery.loading}
        confirmLoading={pullFromWorkOrderQuery.confirmLoading}
        selectionType={pullFromWorkOrderQuery.selectionType}
        selectedRowKeys={pullFromWorkOrderQuery.selectedRowKeys}
        selectedRows={pullFromWorkOrderQuery.selectedRows}
        onSelectedRowKeysChange={pullFromWorkOrderQuery.handleSelectedRowKeysChange}
        isRowDisabled={pullFromWorkOrderQuery.isRowDisabled}
        searchDraft={pullFromWorkOrderQuery.searchDraft}
        onSearchDraftChange={pullFromWorkOrderQuery.setSearchDraft}
        onSearchApply={pullFromWorkOrderQuery.handleSearchApply}
        onSearchClear={pullFromWorkOrderQuery.handleSearchClear}
        appliedKeyword={pullFromWorkOrderQuery.appliedKeyword}
        page={pullFromWorkOrderQuery.page}
        pageSize={pullFromWorkOrderQuery.pageSize}
        total={pullFromWorkOrderQuery.total}
        onPageChange={pullFromWorkOrderQuery.handlePageChange}
        scopeOptions={pullFromWorkOrderQuery.scopeOptions}
        scope={pullFromWorkOrderQuery.scope}
        onScopeChange={pullFromWorkOrderQuery.handleScopeChange}
        searchPlaceholder={t('app.kuaizhizao.warehouseCommon.searchWorkOrderCodeOrName')}
        getRowLabel={(row) => [row.code, row.name].filter(Boolean).join(' ')}
        okText={t('app.kuaizhizao.batchingCenter.pull.ok')}
        cancelText={t('common.cancel')}
      />

      {materialCenterDetailDrawer}
    </>
  );
};

export default LineSidePrepPage;

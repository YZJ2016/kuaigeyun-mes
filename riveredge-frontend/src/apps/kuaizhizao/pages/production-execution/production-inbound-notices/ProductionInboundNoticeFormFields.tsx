import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ProFormDatePicker,
  ProFormItem,
  ProFormSelect,
  ProFormText,
  ProFormTextArea,
  type ProFormInstance,
} from '@ant-design/pro-components';
import {
  App,
  Button,
  DatePicker,
  Form as AntForm,
  Input,
  Row,
  Col,
  Select,
  Space,
  Table,
  type TableColumnsType,
} from 'antd';
import { ThunderboltOutlined } from '@ant-design/icons';
import { useTranslation } from 'react-i18next';
import { UniTableDetailHeader } from '../../../../../components/uni-table-detail';
import CodeField from '../../../../../components/code-field';
import { UniWarehouseSelect } from '../../../../../components/uni-warehouse-select';
import { UniDropdown } from '../../../../../components/uni-dropdown';
import {
  UniWhDropdown,
  UniWhLocationDropdown,
  useWarehouseHasLocations,
} from '../../../../../components/uni-wh-dropdown';
import { fetchMaterialForUnitSelectCache } from '../../../../../components/material-unit-select';
import { buildDocumentLineDualQuantityPairColumns } from '../../../../../components/quantity-with-unit';
import { getPopupContainerInModal } from '../../../../../utils/modalEventIsolation';
import { coerceFormDate, toApiDateString } from '../../../../../utils/formDate';
import { useNumericPrecisionPlaces } from '../../../../../hooks/useNumericPrecision';
import { useCurrentUser } from '../../../../../hooks/useCurrentUser';
import DocumentAttachmentsField from '../../../components/DocumentAttachmentsField';
import { workOrderApi } from '../../../services/work-order';
import { materialApi, materialBatchApi } from '../../../../master-data/services/material';
import {
  isMaterialBatchEntryEnabled,
  useWarehouseTrackingFlags,
} from '../../warehouse-management/shared/warehouseTrackingFlags';
import { useWarehouseDepartmentOptions } from '../../warehouse-management/shared/warehouseDepartmentOptions';

const LINE_CONTROL_SIZE = 'small';
const HEADER_FIVE_COL_PROPS = { flex: '0 0 20%', style: { minWidth: 0 } } as const;

type WorkOrderOption = {
  id: number;
  /** 工单号（工单接口字段是 code） */
  code?: string;
  order_code?: string;
  product_id?: number;
  product_code?: string;
  product_name?: string;
  product_unit?: string;
  workshop_id?: number | null;
  workshop_name?: string | null;
};

type LineBatchMeta = {
  uuid: string;
  batchManaged: boolean;
  defaultBatchRuleId: number | null;
};

type Translate = (key: string, opts?: Record<string, unknown>) => string;

// 同一物料的批号管理属性只并发请求一次（批号列、生产日期列、有效期列会同时取）
const lineBatchMetaRequests = new Map<number, Promise<LineBatchMeta | null>>();

/** 物料是否启用批号管理：批号管理以物料档案全量字段为准（下拉缓存里的标记可能滞后） */
function loadLineBatchMeta(materialId: number): Promise<LineBatchMeta | null> {
  const inFlight = lineBatchMetaRequests.get(materialId);
  if (inFlight) return inFlight;
  const request = (async () => {
    const picked = await fetchMaterialForUnitSelectCache(materialId);
    const uuid = String(picked?.uuid ?? '').trim();
    if (!uuid) return null;
    const full = await materialApi.get(uuid);
    return {
      uuid,
      batchManaged: !!full.batchManaged,
      defaultBatchRuleId:
        full.defaultBatchRuleId != null && Number(full.defaultBatchRuleId) > 0
          ? Number(full.defaultBatchRuleId)
          : null,
    };
  })()
    .catch(() => null)
    .finally(() => {
      lineBatchMetaRequests.delete(materialId);
    });
  lineBatchMetaRequests.set(materialId, request);
  return request;
}

function useLineBatchMeta(materialId: number | undefined): LineBatchMeta | null {
  const [meta, setMeta] = useState<LineBatchMeta | null>(null);

  useEffect(() => {
    let cancelled = false;
    const id = Number(materialId ?? 0);
    if (!(id > 0)) {
      setMeta(null);
      return undefined;
    }
    setMeta(null);
    void loadLineBatchMeta(id).then((next) => {
      if (!cancelled) setMeta(next);
    });
    return () => {
      cancelled = true;
    };
  }, [materialId]);

  return meta;
}

function positiveId(value: unknown): number | null {
  const n = Number(value);
  return Number.isFinite(n) && n > 0 ? n : null;
}

type LineCellProps = {
  index: number;
  formRef: React.RefObject<ProFormInstance | undefined>;
  t: Translate;
};

function NoticeLineWarehouseCell({ index, formRef, t }: LineCellProps) {
  const materialId = Number(AntForm.useWatch(['items', index, 'material_id']) || 0);
  return (
    <div>
      <AntForm.Item name={[index, 'warehouse_name']} hidden>
        <Input />
      </AntForm.Item>
      <AntForm.Item name={[index, 'warehouse_id']} style={{ marginBottom: 0 }}>
        <UniWhDropdown
          size={LINE_CONTROL_SIZE}
          materialId={materialId > 0 ? materialId : undefined}
          showStock={materialId > 0}
          allowClear
          placeholder={t('app.kuaizhizao.productionInboundNotice.form.lineWarehouseFollowHeader')}
          getPopupContainer={getPopupContainerInModal}
          onChange={(_value, wh) => {
            // 换仓清库位（行上原有库位属于原仓库）
            formRef.current?.setFieldsValue({
              items: (
                (formRef.current?.getFieldValue('items') ?? []) as Record<string, unknown>[]
              ).map((row, rowIndex) =>
                rowIndex === index
                  ? { ...row, warehouse_name: wh?.name ?? '', location_id: undefined, location_code: '' }
                  : row,
              ),
            });
          }}
        />
      </AntForm.Item>
    </div>
  );
}

function NoticeLineLocationCell({ index, formRef, t }: LineCellProps) {
  const materialId = Number(AntForm.useWatch(['items', index, 'material_id']) || 0);
  const warehouseId = Number(AntForm.useWatch(['items', index, 'warehouse_id']) || 0);
  const headerWarehouseId = Number(AntForm.useWatch('warehouse_id') || 0);
  // 行仓库没单独选时跟随表头仓库（保存时由后端落到行上）
  const effectiveWarehouseId = warehouseId > 0 ? warehouseId : headerWarehouseId;
  const hasLocations = useWarehouseHasLocations(effectiveWarehouseId > 0 ? effectiveWarehouseId : undefined);

  return (
    <>
      <AntForm.Item name={[index, 'location_code']} hidden>
        <Input />
      </AntForm.Item>
      {hasLocations === false ? (
        <>
          <AntForm.Item name={[index, 'location_id']} hidden>
            <Input />
          </AntForm.Item>
          <span className="uni-wh-whole-location-auto">
            {t('app.kuaizhizao.warehouseOutbound.pull.wholeLocationAuto')}
          </span>
        </>
      ) : (
        <AntForm.Item name={[index, 'location_id']} style={{ marginBottom: 0 }}>
          <UniWhLocationDropdown
            warehouseId={effectiveWarehouseId > 0 ? effectiveWarehouseId : undefined}
            materialId={materialId > 0 ? materialId : undefined}
            showStock={false}
            allowClear
            size={LINE_CONTROL_SIZE}
            getPopupContainer={getPopupContainerInModal}
            disabled={!(effectiveWarehouseId > 0) || hasLocations === undefined}
            placeholder={
              effectiveWarehouseId > 0
                ? t('app.kuaizhizao.warehouseInbound.col.location')
                : t('app.kuaizhizao.warehouseOutbound.field.selectWarehouseFirst')
            }
            onChange={(_value, loc) => {
              formRef.current?.setFieldValue(['items', index, 'location_code'], loc?.code ?? '');
            }}
          />
        </AntForm.Item>
      )}
    </>
  );
}

function NoticeLineBatchCell({ index, t }: { index: number; t: Translate }) {
  const { message: messageApi } = App.useApp();
  const form = AntForm.useFormInstance();
  const trackingFlags = useWarehouseTrackingFlags();
  const materialId = Number(AntForm.useWatch(['items', index, 'material_id']) || 0);
  const meta = useLineBatchMeta(materialId > 0 ? materialId : undefined);
  const [generating, setGenerating] = useState(false);

  const handleGenerate = useCallback(async () => {
    if (!meta?.uuid) {
      messageApi.warning(t('app.kuaizhizao.warehouseOtherInbound.msg.selectMaterialFirst'));
      return;
    }
    setGenerating(true);
    try {
      const res = await materialBatchApi.generate(meta.uuid, { ruleId: meta.defaultBatchRuleId ?? undefined });
      // 批号换了：批次日期跟着新批号走，清掉行上旧的日期（保存时由后端按批号档案 / 入库日期落）
      form.setFields([
        { name: ['items', index, 'batch_number'], value: res.batch_no },
        { name: ['items', index, 'production_date'], value: undefined },
        { name: ['items', index, 'expiry_date'], value: undefined },
      ]);
      messageApi.success(t('app.kuaizhizao.warehouseOtherInbound.msg.batchGenerated'));
    } catch (error: unknown) {
      const err = error as { message?: string };
      messageApi.error(err?.message || t('app.kuaizhizao.warehouseOtherInbound.msg.batchGenerateFailed'));
    } finally {
      setGenerating(false);
    }
  }, [form, index, messageApi, meta, t]);

  if (!isMaterialBatchEntryEnabled(trackingFlags, meta?.batchManaged)) return <span>—</span>;
  return (
    <Space size={2}>
      <AntForm.Item name={[index, 'batch_number']} style={{ marginBottom: 0 }}>
        <Input size={LINE_CONTROL_SIZE} style={{ width: 110 }} />
      </AntForm.Item>
      <Button
        type="link"
        size="small"
        icon={<ThunderboltOutlined />}
        loading={generating}
        style={{ padding: 0 }}
        onClick={() => void handleGenerate()}
      />
    </Space>
  );
}

function NoticeLineBatchDateCell({
  index,
  field,
  t,
}: {
  index: number;
  field: 'production_date' | 'expiry_date';
  t: Translate;
}) {
  const trackingFlags = useWarehouseTrackingFlags();
  const materialId = Number(AntForm.useWatch(['items', index, 'material_id']) || 0);
  const meta = useLineBatchMeta(materialId > 0 ? materialId : undefined);
  if (!isMaterialBatchEntryEnabled(trackingFlags, meta?.batchManaged)) return <span>—</span>;
  return (
    <AntForm.Item name={[index, field]} style={{ marginBottom: 0 }}>
      <DatePicker size={LINE_CONTROL_SIZE} style={{ width: '100%' }} />
    </AntForm.Item>
  );
}

export const defaultProductionInboundNoticeItem = {
  material_id: undefined as number | undefined,
  material_code: '',
  material_name: '',
  material_unit: '件',
  notice_quantity: 1,
  aux_quantity: undefined as number | undefined,
  aux_unit: undefined as string | undefined,
  unit_conversion_rate: undefined as number | undefined,
  receipt_kind: 'finished_goods',
  // 行仓库：不填即跟随表头仓库，保存时由后端落到行上
  warehouse_id: undefined as number | undefined,
  warehouse_name: '',
  location_id: undefined as number | undefined,
  location_code: '',
  batch_number: undefined as string | undefined,
  production_date: undefined as unknown,
  expiry_date: undefined as unknown,
  work_order_reporting_id: undefined as number | undefined,
  notes: undefined as string | undefined,
};

/** 编辑回填：接口明细行 → 表单行（日期转 dayjs，空值保持 undefined） */
export function toProductionInboundNoticeFormItem(line: Record<string, unknown>): Record<string, unknown> {
  const text = (value: unknown): string | undefined => {
    if (value == null) return undefined;
    const str = String(value).trim();
    return str || undefined;
  };
  const numeric = (value: unknown): number | undefined => {
    if (value == null || value === '') return undefined;
    const n = Number(value);
    return Number.isFinite(n) ? n : undefined;
  };
  return {
    ...defaultProductionInboundNoticeItem,
    material_id: positiveId(line.material_id) ?? undefined,
    material_code: String(line.material_code ?? ''),
    material_name: String(line.material_name ?? ''),
    material_spec: text(line.material_spec),
    material_model: text(line.material_model),
    material_unit: String(line.material_unit ?? '件'),
    notice_quantity: Number(line.notice_quantity) || 0,
    aux_quantity: numeric(line.aux_quantity),
    aux_unit: text(line.aux_unit),
    unit_conversion_rate: numeric(line.unit_conversion_rate),
    receipt_kind: String(line.receipt_kind ?? 'finished_goods'),
    warehouse_id: positiveId(line.warehouse_id) ?? undefined,
    warehouse_name: line.warehouse_name != null ? String(line.warehouse_name) : '',
    location_id: positiveId(line.location_id) ?? undefined,
    location_code: line.location_code != null ? String(line.location_code) : '',
    batch_number: text(line.batch_number),
    production_date: coerceFormDate(line.production_date) ?? undefined,
    expiry_date: coerceFormDate(line.expiry_date) ?? undefined,
    work_order_reporting_id: positiveId(line.work_order_reporting_id) ?? undefined,
    notes: text(line.notes),
  };
}

/** 保存：表单行 → 接口明细（行号不下发，后端按明细顺序落；行仓库留空即跟随表头仓库） */
export function toProductionInboundNoticeItemPayload(row: Record<string, unknown>): Record<string, unknown> {
  const text = (value: unknown): string | undefined => {
    const str = String(value ?? '').trim();
    return str || undefined;
  };
  const numeric = (value: unknown): number | undefined => {
    if (value == null || value === '') return undefined;
    const n = Number(value);
    return Number.isFinite(n) ? n : undefined;
  };
  return {
    material_id: Number(row.material_id),
    material_code: String(row.material_code ?? ''),
    material_name: String(row.material_name ?? ''),
    material_spec: text(row.material_spec),
    material_model: text(row.material_model),
    material_unit: String(row.material_unit ?? '件'),
    notice_quantity: Number(row.notice_quantity),
    aux_quantity: numeric(row.aux_quantity),
    aux_unit: text(row.aux_unit),
    unit_conversion_rate: numeric(row.unit_conversion_rate),
    receipt_kind: String(row.receipt_kind ?? 'finished_goods'),
    warehouse_id: positiveId(row.warehouse_id) ?? undefined,
    warehouse_name: text(row.warehouse_name),
    location_id: positiveId(row.location_id) ?? undefined,
    location_code: text(row.location_code),
    batch_number: text(row.batch_number),
    production_date: toApiDateString(row.production_date),
    expiry_date: toApiDateString(row.expiry_date),
    work_order_reporting_id: positiveId(row.work_order_reporting_id) ?? undefined,
    notes: text(row.notes),
  };
}

export function ProductionInboundNoticeFormFields({
  formRef,
  isCreatePage,
  formKey,
  lockWorkOrderSelection = false,
  documentId,
}: {
  formRef: React.RefObject<ProFormInstance | undefined>;
  isCreatePage: boolean;
  /** 表单实例标识（新建 / 各编辑页各不相同）：经办部门默认值每次进入表单只补一次 */
  formKey: string;
  /** 取单进入新建页时锁定工单，避免 request 下拉尚未加载导致只回显 id */
  lockWorkOrderSelection?: boolean;
  /** 编辑态单据 ID：用于全站统一编号可编辑性 */
  documentId?: number | null;
}) {
  const { t } = useTranslation();
  const quantityDecimals = useNumericPrecisionPlaces('quantity');
  const currentUser = useCurrentUser();
  const departmentOptions = useWarehouseDepartmentOptions(true);
  const departmentPrefilledForRef = useRef<string | null>(null);
  const form = AntForm.useFormInstance();
  const headerWarehouseId = AntForm.useWatch('warehouse_id', form);
  // 表头仓库改动前的值（Select 的 onChange 触发时表单里已是新值，改前的值只能在这里留一份）
  const headerWarehouseIdBeforeChangeRef = useRef<number | undefined>(undefined);
  headerWarehouseIdBeforeChangeRef.current =
    headerWarehouseId != null && headerWarehouseId !== '' ? Number(headerWarehouseId) : undefined;

  // 新建时经办部门默认取当前登录人所在部门（部门树晚到也能补上，不覆盖用户清空后的选择）
  const currentUserDepartmentUuid = String(currentUser?.department?.uuid ?? '').trim();
  useEffect(() => {
    if (!isCreatePage || departmentPrefilledForRef.current === formKey) return;
    if (!currentUserDepartmentUuid || !departmentOptions.options.length) return;
    departmentPrefilledForRef.current = formKey;
    if (positiveId(formRef.current?.getFieldValue('department_id')) != null) return;
    const hit = departmentOptions.options.find((o) => o.uuid === currentUserDepartmentUuid);
    if (hit) formRef.current?.setFieldValue('department_id', hit.value);
  }, [currentUserDepartmentUuid, departmentOptions.options, formKey, formRef, isCreatePage]);

  const syncWorkOrderContext = async (workOrderId: number) => {
    if (!Number.isFinite(workOrderId) || workOrderId <= 0) return;
    try {
      const wo = (await workOrderApi.get(String(workOrderId))) as WorkOrderOption;
      formRef.current?.setFieldsValue({
        work_order_code: wo.code ?? wo.order_code ?? '',
        product_name: wo.product_name,
        workshop_name: wo.workshop_name ?? '',
        items: [
          {
            ...defaultProductionInboundNoticeItem,
            material_id: wo.product_id,
            material_code: wo.product_code ?? '',
            material_name: wo.product_name ?? '',
            material_unit: wo.product_unit || '件',
            notice_quantity: 1,
            receipt_kind: 'finished_goods',
          },
        ],
      });
    } catch (error: unknown) {
      // 工单读取失败时不改行，保存时由后端校验
      void error;
    }
  };

  const lineColumns = useMemo<TableColumnsType<Record<string, unknown>>>(() => {
    const rowIndexOf = (row: Record<string, unknown>) => Number(row.name);
    const head: TableColumnsType<Record<string, unknown>> = [
      {
        // 行号：按当前明细顺序保存（后端按明细顺序落行号）
        title: t('app.kuaizhizao.salesOrder.lineNo'),
        width: 56,
        render: (_value, _row, index) => index + 1,
      },
      {
        title: t('app.kuaizhizao.productionInboundNotice.form.lineMaterial'),
        width: 240,
        render: (_value, row) => {
          const index = rowIndexOf(row);
          return (
            // 物料由工单产品带入（一单一产品）：行上保留物料 id / 编码，保存时随行提交
            <div>
              <AntForm.Item name={[index, 'material_id']} hidden>
                <Input />
              </AntForm.Item>
              <AntForm.Item name={[index, 'material_code']} hidden>
                <Input />
              </AntForm.Item>
              <AntForm.Item
                name={[index, 'material_name']}
                rules={[{ required: true }]}
                style={{ marginBottom: 0 }}
              >
                <AntForm.Item noStyle shouldUpdate>
                  {() => {
                    const line = formRef.current?.getFieldValue(['items', index]);
                    return (
                      <span>
                        {[line?.material_code, line?.material_name].filter(Boolean).join(' - ') || '-'}
                      </span>
                    );
                  }}
                </AntForm.Item>
              </AntForm.Item>
            </div>
          );
        },
      },
    ];
    const tail: TableColumnsType<Record<string, unknown>> = [
      {
        title: t('app.kuaizhizao.productionInboundNotice.form.receiptKind'),
        width: 140,
        render: (_value, row) => {
          const index = rowIndexOf(row);
          return (
            <AntForm.Item name={[index, 'receipt_kind']} style={{ marginBottom: 0 }}>
              <Select
                options={[
                  {
                    value: 'finished_goods',
                    label: t('app.kuaizhizao.productionInboundNotice.form.receiptKindFinished'),
                  },
                  {
                    value: 'semi_finished_goods',
                    label: t('app.kuaizhizao.productionInboundNotice.form.receiptKindSemi'),
                  },
                ]}
              />
            </AntForm.Item>
          );
        },
      },
      {
        title: t('app.kuaizhizao.productionInboundNotice.columns.warehouse'),
        width: 220,
        render: (_value, row) => <NoticeLineWarehouseCell index={rowIndexOf(row)} formRef={formRef} t={t} />,
      },
      {
        title: t('app.kuaizhizao.warehouseInbound.col.location'),
        width: 180,
        render: (_value, row) => <NoticeLineLocationCell index={rowIndexOf(row)} formRef={formRef} t={t} />,
      },
      {
        title: t('app.kuaizhizao.warehouseInbound.col.batchNo'),
        width: 150,
        render: (_value, row) => <NoticeLineBatchCell index={rowIndexOf(row)} t={t} />,
      },
      {
        // 批次日期（选填）：通知仓库时随行带到入库明细；没填由入库单按入库日期 / 保质期落
        title: t('app.kuaizhizao.warehouseCommon.colProductionDate'),
        width: 140,
        render: (_value, row) => <NoticeLineBatchDateCell index={rowIndexOf(row)} field="production_date" t={t} />,
      },
      {
        title: t('app.kuaizhizao.warehouseCommon.colExpiryDate'),
        width: 140,
        render: (_value, row) => <NoticeLineBatchDateCell index={rowIndexOf(row)} field="expiry_date" t={t} />,
      },
      {
        title: t('common.remark'),
        width: 160,
        render: (_value, row) => {
          const index = rowIndexOf(row);
          return (
            <AntForm.Item name={[index, 'notes']} style={{ marginBottom: 0 }}>
              <Input size={LINE_CONTROL_SIZE} />
            </AntForm.Item>
          );
        },
      },
    ];
    return [
      ...head,
      // 主数量 / 副数量：列构件按表格行下标落到 items（表内没有删行 / 换序，行下标即明细下标）
      ...(buildDocumentLineDualQuantityPairColumns({
        t: t as (key: string) => string,
        getForm: () => formRef.current,
        quantityField: 'notice_quantity',
        unitField: 'material_unit',
        scenario: 'production',
        quantityPrecision: quantityDecimals,
        inlineUnitWithQuantity: true,
      }) as TableColumnsType<Record<string, unknown>>),
      ...tail,
    ];
  }, [formRef, quantityDecimals, t]);

  return (
    <>
      <Row gutter={16} wrap={false}>
        <Col {...HEADER_FIVE_COL_PROPS}>
          <CodeField
            pageCode="kuaizhizao-production-inbound-notice"
            name="notice_code"
            label={t('app.kuaizhizao.productionInboundNotice.columns.noticeCode')}
            required
            autoGenerateOnCreate={isCreatePage}
            documentId={isCreatePage ? undefined : documentId}
            formRef={formRef}
          />
        </Col>
        <Col {...HEADER_FIVE_COL_PROPS}>
          {isCreatePage && !lockWorkOrderSelection ? (
            <ProFormSelect
              name="work_order_id"
              label={t('app.kuaizhizao.productionInboundNotice.columns.workOrder')}
              rules={[{ required: true, message: t('app.kuaizhizao.productionInboundNotice.form.selectWorkOrder') }]}
              showSearch
              debounceTime={300}
              fieldProps={{ optionFilterProp: 'label' }}
              request={async ({ keyWords }) => {
                try {
                  const res = (await workOrderApi.list({
                    skip: 0,
                    limit: 100,
                    keyword: keyWords || undefined,
                  })) as { data?: WorkOrderOption[] };
                  return (res.data ?? []).map((wo) => ({
                    label: `${wo.code ?? wo.order_code ?? wo.id}${wo.product_name ? ` - ${wo.product_name}` : ''}`,
                    value: wo.id,
                  }));
                } catch {
                  return [];
                }
              }}
              onChange={(val) => {
                const id = Number(val);
                if (Number.isFinite(id) && id > 0) void syncWorkOrderContext(id);
              }}
            />
          ) : (
            <ProFormText
              name="work_order_code"
              label={t('app.kuaizhizao.productionInboundNotice.columns.workOrder')}
              readonly
            />
          )}
        </Col>
        {/* 表头产品、车间是工单的快照（只读，后端只认工单） */}
        <Col {...HEADER_FIVE_COL_PROPS}>
          <ProFormText name="product_name" label={t('app.kuaizhizao.productionInboundNotice.columns.product')} readonly />
        </Col>
        <Col {...HEADER_FIVE_COL_PROPS}>
          <ProFormText name="workshop_name" label={t('app.kuaizhizao.warehouseInbound.field.workshop')} readonly />
        </Col>
        <Col {...HEADER_FIVE_COL_PROPS}>
          <UniWarehouseSelect
            name="warehouse_id"
            label={t('app.kuaizhizao.productionInboundNotice.columns.warehouse')}
            onChange={(_value, warehouse) => {
              const previousId = Number(headerWarehouseIdBeforeChangeRef.current ?? 0);
              // 行仓库跟随表头：只改「仍等于原表头仓库」的行，行上单独选过别的仓不动
              const items = (formRef.current?.getFieldValue('items') ?? []) as Record<string, unknown>[];
              formRef.current?.setFieldsValue({
                warehouse_name: warehouse?.name ?? '',
                items: items.map((row) => {
                  const lineWarehouseId = Number(row.warehouse_id ?? 0);
                  const followsHeader =
                    !(lineWarehouseId > 0) || !(previousId > 0) || lineWarehouseId === previousId;
                  if (!followsHeader) return row;
                  return {
                    ...row,
                    warehouse_id: warehouse?.id,
                    warehouse_name: warehouse?.name ?? '',
                    location_id: undefined,
                    location_code: '',
                  };
                }),
              });
            }}
          />
        </Col>
      </Row>
      <Row gutter={16} wrap={false}>
        <Col {...HEADER_FIVE_COL_PROPS}>
          <ProFormDatePicker
            name="planned_inbound_date"
            label={t('app.kuaizhizao.productionInboundNotice.columns.plannedInboundDate')}
            width="100%"
          />
        </Col>
        <Col {...HEADER_FIVE_COL_PROPS}>
          <ProFormItem
            name="department_id"
            label={t('field.document.department')}
            normalize={(v) => positiveId(v) ?? undefined}
          >
            <UniDropdown
              placeholder={t('app.kuaizhizao.warehouseCommon.selectDepartment')}
              showSearch
              allowClear
              loading={departmentOptions.loading}
              options={departmentOptions.options}
              getPopupContainer={getPopupContainerInModal}
              style={{ width: '100%' }}
            />
          </ProFormItem>
        </Col>
      </Row>
      {(!isCreatePage || lockWorkOrderSelection) && <ProFormText name="work_order_id" hidden />}
      <ProFormText name="warehouse_name" hidden />
      <div className="uni-table-detail" style={{ width: '100%' }}>
        <UniTableDetailHeader title={t('app.kuaizhizao.productionInboundNotice.form.linesSection')} required />
        <AntForm.Item
          name="items"
          rules={[
            {
              type: 'array',
              min: 1,
              message: t('app.kuaizhizao.productionInboundNotice.form.needValidLines'),
            },
          ]}
        >
          <AntForm.List name="items">
            {(fields) => (
              <Table
                size="small"
                pagination={false}
                rowKey="key"
                scroll={{ x: 1500 }}
                dataSource={fields as unknown as Record<string, unknown>[]}
                columns={lineColumns}
              />
            )}
          </AntForm.List>
        </AntForm.Item>
      </div>
      <Row gutter={16}>
        <Col span={24}>
          <ProFormTextArea name="notes" label={t('common.remark')} fieldProps={{ rows: 3 }} />
        </Col>
        <Col span={24}>
          <DocumentAttachmentsField category="production_inbound_notice_attachments" />
        </Col>
      </Row>
    </>
  );
}

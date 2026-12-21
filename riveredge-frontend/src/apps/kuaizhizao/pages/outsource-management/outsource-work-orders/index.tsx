import { rowActionKind } from '../../../../../components/uni-action';
import { ActionConfirmPopconfirm } from '../../../../../components/action-confirm';
/**
 * 工单委外管理页面
 *
 * 提供工单委外的 CRUD 功能，包括列表展示、创建、编辑、删除等操作。
 * 发料经仓储下推预览勾选物料后进入录入页；收货选单后直接进入入库录入。
 *
 * 根据功能点2.1.10：工单委外管理（核心功能，新增）
 *
 * Author: Auto (AI Assistant)
 * Date: 2026-01-16
 * Updated: 2026-01-20（重命名为工单委外）
 */

import React, { useRef, useState, useEffect, useMemo, useCallback } from 'react';
import { useInvalidateMenuBadgeCounts } from '../../../../../hooks/useInvalidateMenuBadgeCounts';
import { useNavigate, useSearchParams, useLocation } from 'react-router-dom';
import { useLeaveFormTab } from '../../../../../components/uni-tabs/navigateClosingTab';
import {
  OUTSOURCE_MATERIAL_RETURN_LIST_PATH,
  OUTSOURCE_PRODUCT_RETURN_LIST_PATH,
  OUTSOURCE_RECEIPT_LIST_PATH,
  inboundOutsourceEntryPath,
} from '../../warehouse-management/inbound/inboundPaths';
import {
  OUTSOURCE_ISSUE_LIST_PATH,
  outboundOutsourceEntryPath,
} from '../../warehouse-management/outbound/outboundPaths';
import {
  ActionType,
  ProColumns,
  ProDescriptionsItemProps,
  ProForm,
  ProFormText,
  ProFormSelect,
  ProFormDatePicker,
  ProFormDigit,
  ProFormTextArea,
} from '@ant-design/pro-components';
import {
  App,
  Alert,
  Button,
  Col,
  Form,
  Tag,
  Modal,
  Descriptions,
  Typography,
  Empty,
  Spin,
  Space,
  Table,
  Input,
  theme as AntdTheme,
} from 'antd';
import {
  ArrowLeftOutlined,
  EditOutlined,
  EyeOutlined,
  SendOutlined,
  StopOutlined,
  CloseCircleOutlined,
  PrinterOutlined,
} from '@ant-design/icons';
import { UniTable, type UniTableRequestMeta} from '../../../../../components/uni-table';
import { useResourcePermissions } from '../../../../../hooks/useResourcePermissions';
import { useKuaizhizaoPrintModal } from '../../../hooks/useKuaizhizaoPrintModal';
import { fetchAllListItems } from '../../../../../utils/fetchAllListPages';
import { capDocumentBatchPrintRows } from '../../../utils/documentBatchPrint';
import CodeField from '../../../../../components/code-field';
import { buildFutureDateShortcutFieldProps } from '../../../../../utils/futureDatePickerShortcuts';
import {
  ListPageTemplate,
  DetailDrawerTemplate,
  MODAL_CONFIG,
  DRAWER_CONFIG,
  DocumentFormPageLayout,
  DocumentFormPageHeaderActions,
  DOCUMENT_DETAIL_PAGE_TITLE_STYLE,
  FormModalGridBlock,
  useDetailDrawerDescriptionItems,
  type StatCard,
} from '../../../../../components/layout-templates';
import { UniTableDetailHeader } from '../../../../../components/uni-table-detail';
import { useSubmitShortcut } from '../../../../../hooks/useSubmitShortcut';
import { SimpleSparkline } from '../../../../../components';
import { outsourceWorkOrderApi } from '../../../services/production';
import {
  outsourceMaterialIssueApi,
  outsourceMaterialReceiptApi,
  outsourceMaterialReturnApi,
  outsourceProductReturnApi,
} from '../../../services/production';
import { getOutsourceWorkOrderLifecycle, buildOutsourceWorkOrderLifecycleValueEnum, resolveOutsourceWorkOrderListApiParams } from '../../../utils/outsourceWorkOrderLifecycle';
import { UniLifecycle, UniLifecycleStepper } from '../../../../../components/uni-lifecycle';
import { DocumentTrackingTimelineBody, useDocumentTracking } from '../../../../../components/document-tracking-panel';
import { WarehouseTraceBriefPrimaryActions } from '../../warehouse-management/WarehouseTraceBriefFooter';
import { searchReferenceDisplayAll, resolveReferenceDisplay, formatReferenceDisplayLabel } from '../../../../../utils/referenceDisplay';
import dayjs from 'dayjs';
import { useQuery } from '@tanstack/react-query';
import { getBusinessConfig } from '../../../../../services/businessConfig';
import {
  buildPayableLedgerRecognitionOptions,
  orgFinancePayableDefault,
} from '../../../../../utils/documentLedgerRecognition';
import { AmountDisplay } from '../../../../../components/permission';
import { KUAIZHIZAO_OUTSOURCE_WORK_ORDER_FIELD_RESOURCE as OO } from '../../../constants/fieldPermissionResources';
import { useTranslation } from 'react-i18next';
import { useNumericPrecision } from '../../../../../hooks/useNumericPrecision';
import { useCustomFields } from '../../../../../hooks/useCustomFields';
import { useCustomFieldsForList } from '../../../../../hooks/useCustomFieldsForList';
import { useNewShortcut } from '../../../../../hooks/useNewShortcut';
import {
  CustomFieldsFormSection,
  CustomFieldsDetailSection,
  hasCustomFieldsDetailContent,
} from '../../../../../components/custom-fields';
import DocumentAttachmentsField from '../../../components/DocumentAttachmentsField';
import {
  OUTSOURCE_WORK_ORDER_LIST_PATH,
  outsourceWorkOrderCreatePath,
  outsourceWorkOrderEditPath,
} from './outsourceWorkOrderPaths';
import { mapAttachmentsToUploadList, normalizeDocumentAttachments } from '../../../utils/documentAttachments';
import { computeSimpleDocumentLineTotal } from '../../../utils/documentLineAmounts';
import {
  OutsourceDateFields,
  OutsourceDepartmentField,
  OutsourcePriceFields,
  OutsourceReadonlyFieldBox,
  OutsourceSupplierContactFields,
  OutsourceTaxAmountFields,
  outsourceDateText,
  outsourceFormText,
  outsourceHeaderText,
  outsourcePriceTypeText,
  outsourcePriorityTag,
  useDocumentDefaultCurrency,
  useOutsourcePriorityOptions,
} from '../../../components/OutsourceHeaderFields';
import { applySupplierFormFieldsWhenSelected } from '../../purchase-management/shared/applySupplierFormFields';
import { DEFAULT_PURCHASE_PRICE_TYPE } from '../../purchase-management/shared/purchasePriceType';
import { resolveKuaizhizaoDocumentAction } from '../../../constants/documentActionRegistry';
import { buildUniPushMenuItems, buildUniPushToolbarDisabledReason, UniPushToolbarButton } from '../../../../../components/uni-push';
import { buildDocumentCreateDraftKey, setDocumentFormDraft } from '../../../../../utils/documentFormDraftCache';
import { outsourceWorkOrderCapabilityReasonMessage } from '../../../../../hooks/useDocumentCapabilities';
import { getApiErrorMessage } from '../../../../../utils/errorHandler';
import {
  encodeSingleOrInQuery,
  pickProTableFilterValues,
  withColumnHeaderFilters,
} from '../../../../../utils/proTableColumnFilters';
import type { PushPreviewResponse } from '../../../services/sales-order';
import { formatDateTime, formatDateTimeBySiteSetting, formatQuantity } from '../../../../../utils/format';
import { extractProTableSort } from '../../../../../utils/tableQueryKey';
import { formDateFormItemProps, formDateRangeFormItemProps, toApiDateTimeString } from '../../../../../utils/formDate';
import { alignProColumns, alignDescriptionColumns, SALES_DOC_LIST_FIELD_RANK } from '../../sales-management/shared/documentFieldAlignment';
import type { AuditPhaseRecord } from '../../../../../components/uni-audit/AuditPhaseBadge';
import { buildDocumentAuditColumns } from '../../shared/documentAuditColumns';
import { DocumentPushProgressBar, DOCUMENT_PROGRESS_COLUMN_DEFAULTS } from '../../sales-management/shared/DocumentPushProgressBar';
import { outsourceWorkOrderPushPercent } from '../../sales-management/shared/pushProgress';
import { withSingleNewShortcutHint } from '../../../../../utils/globalNewShortcut';
import { buildDocumentListHelpViewConfig, DOCUMENT_LIST_HELP_KEYS } from '../../../../../components/page-help-wiki';

const OUTSOURCE_WORK_ORDER_CUSTOM_FIELD_TABLE = 'apps_kuaizhizao_outsource_work_orders';
const OUTSOURCE_WORK_ORDER_HOST_RESOURCE = 'kuaizhizao:outsource-work-order';
/** 选中供应商时回填到委外工单表单的字段（表单没有采购员 / 结算 / 付款字段） */
const OWO_SUPPLIER_FORM_FIELDS = [
  'payable_recognition',
  'supplier_contact',
  'supplier_phone',
  'currency',
  'exchange_rate',
] as const;
const owoText = outsourceHeaderText;
const owoFormText = outsourceFormText;
const owoDateText = outsourceDateText;

interface OutsourceWorkOrder {
  id?: number;
  tenantId?: number;
  code?: string;
  name?: string;
  productId?: number;
  productCode?: string;
  productName?: string;
  quantity?: number;
  supplierId?: number;
  supplierCode?: string;
  supplierName?: string;
  outsourceOperation?: string;
  outsourceOperationName?: string;
  unitPrice?: number;
  totalAmount?: number;
  status?: string;
  priority?: string;
  plannedStartDate?: string;
  plannedEndDate?: string;
  actualStartDate?: string;
  actualEndDate?: string;
  receivedQuantity?: number;
  qualifiedQuantity?: number;
  unqualifiedQuantity?: number;
  issuedQuantity?: number;
  isFrozen?: boolean;
  freezeReason?: string;
  frozenAt?: string;
  frozenBy?: number;
  frozenByName?: string;
  remarks?: string;
  attachments?: Array<{ uid?: string; name?: string; url?: string }>;
  createdAt?: string;
  updatedAt?: string;
  /** 后端 snake_case */
  tenant_id?: number;
  product_id?: number;
  product_code?: string;
  product_name?: string;
  supplier_id?: number;
  supplier_code?: string;
  supplier_name?: string;
  outsource_operation?: string;
  outsource_operation_name?: string;
  unit_price?: number;
  total_amount?: number;
  planned_start_date?: string;
  planned_end_date?: string;
  actual_start_date?: string;
  actual_end_date?: string;
  issued_quantity?: number;
  received_quantity?: number;
  qualified_quantity?: number;
  unqualified_quantity?: number;
  updated_at?: string;
  /** 表头快照（建单 / 下达时落值；接口按 snake_case 返回） */
  order_date?: string;
  required_date?: string;
  product_spec?: string;
  product_model?: string;
  product_unit?: string;
  currency?: string;
  exchange_rate?: number;
  price_type?: string;
  tax_rate?: number | null;
  net_amount?: number | null;
  tax_amount?: number | null;
  department_id?: number;
  department_name?: string;
  supplier_contact?: string;
  supplier_phone?: string;
  sales_order_id?: number;
  sales_order_code?: string;
  customer_id?: number;
  customer_name?: string;
  customer_order_no?: string;
  project_name?: string;
  payable_recognition?: string;
  capabilities?: {
    push_outsource_issue?: { allowed?: boolean; reason?: string };
    push_outsource_receipt?: { allowed?: boolean; reason?: string };
    push_outsource_material_return?: { allowed?: boolean; reason?: string };
    push_outsource_product_return?: { allowed?: boolean; reason?: string };
    cancel?: { allowed?: boolean; reason?: string };
    close?: { allowed?: boolean; reason?: string };
  };
}


function getOutsourceOperationDisplay(
  record: Pick<
    OutsourceWorkOrder,
    'outsourceOperationName' | 'outsource_operation_name' | 'outsourceOperation' | 'outsource_operation'
  >,
): string {
  return (
    record.outsourceOperationName ||
    record.outsource_operation_name ||
    record.outsourceOperation ||
    record.outsource_operation ||
    '-'
  );
}

const OPERATION_UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

/** 物料 source_config.outsource_operation 存工序 UUID，展示需解析为名称 */
async function resolveOutsourceOperationName(value?: string | null): Promise<string | undefined> {
  const raw = String(value ?? '').trim();
  if (!raw) return undefined;
  if (!OPERATION_UUID_RE.test(raw)) return raw;
  try {
    const items = await resolveReferenceDisplay({
      resource: 'master-data:process:operation',
      recordUuids: [raw],
      hostResource: OUTSOURCE_WORK_ORDER_HOST_RESOURCE,
    });
    const op = items[0];
    if (!op) return raw;
    return formatReferenceDisplayLabel(op) || raw;
  } catch {
    return raw;
  }
}

/** 委外总金额只读展示：数量 × 单价（口径与后端建单一致；须在 ProForm 内用 Form.useWatch） */
const OutsourceTotalAmountReadonly: React.FC = () => {
  const quantity = Form.useWatch('quantity');
  const unitPrice = Form.useWatch('unitPrice');
  return (
    <OutsourceReadonlyFieldBox>
      <AmountDisplay
        resource={OO}
        fieldName="total_amount"
        value={(Number(quantity) || 0) * (Number(unitPrice) || 0)}
      />
    </OutsourceReadonlyFieldBox>
  );
};

const OWO_STAT_SPARK_1 = [2, 3, 4, 3, 5, 4, 6];
const OWO_STAT_SPARK_2 = [1, 2, 1, 0, 2, 1, 1];
const OWO_STAT_SPARK_3 = [3, 4, 5, 6, 5, 7, 8];


export const OutsourceWorkOrdersTable: React.FC = () => {
  const navigate = useNavigate();
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const editRouteMatch = location.pathname.match(/\/outsource-work-orders\/(\d+)\/edit$/);
  const editRouteId = editRouteMatch ? Number(editRouteMatch[1]) : null;
  const isEditPage =
    editRouteId != null && Number.isFinite(editRouteId) && editRouteId > 0;
  const isCreatePage = location.pathname.endsWith('/outsource-work-orders/new');
  const isFormPage = isCreatePage || isEditPage;
  const leaveOutsourceWorkOrderFormPage = useLeaveFormTab(OUTSOURCE_WORK_ORDER_LIST_PATH);
  const formPageInitRef = useRef<string | null>(null);
  const [formPageLoading, setFormPageLoading] = useState(false);
  const highlightOpenedRef = useRef(false);
  const { t } = useTranslation();
  const { quantity: quantityDecimals, price: priceDecimals } = useNumericPrecision();
  /** 委外单价是本币口径：表单币种缺省取站点本币（缺省 CNY），与采购单据同一规则 */
  const defaultDocumentCurrency = useDocumentDefaultCurrency();
  const { data: financeBusinessConfig } = useQuery({
    queryKey: ['businessConfigFinanceRecognition'],
    queryFn: getBusinessConfig,
    staleTime: 60_000,
  });
  const payableLedgerRecognitionOptions = useMemo(
    () => buildPayableLedgerRecognitionOptions(t),
    [t],
  );
  const orgPayableDefault = useMemo(
    () => orgFinancePayableDefault(financeBusinessConfig),
    [financeBusinessConfig],
  );
  const pushToInboundAction = resolveKuaizhizaoDocumentAction(t, 'inbound.pull_from_outsource_work_order');
  const pushToOutboundAction = resolveKuaizhizaoDocumentAction(t, 'outbound.pull_from_outsource_work_order');
  const { message: messageApi, modal } = App.useApp();
  const { token } = AntdTheme.useToken();
  const outsourceWorkOrderDetailDrawerZIndex = token.zIndexPopupBase;
  const actionRef = useRef<ActionType>(null);
  const tableRowsRef = useRef<OutsourceWorkOrder[]>([]);
  const { openPrint, PrintModal } = useKuaizhizaoPrintModal();
  const outsourceWorkOrderPerms = useResourcePermissions(OUTSOURCE_WORK_ORDER_HOST_RESOURCE);

  const invalidateMenuBadgeCounts = useInvalidateMenuBadgeCounts();
  const [statsVersion, setStatsVersion] = useState(0);
  const [localStats, setLocalStats] = useState<
    { total: number; draft: number; inProgress: number } | undefined
  >({ total: 0, draft: 0, inProgress: 0 });
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([]);

  const handlePrint = (record: OutsourceWorkOrder) => {
    if (record.id == null) return;
    openPrint({ documentType: 'outsource_work_order', documentId: record.id });
  };

  const canPrintRecord = (record: OutsourceWorkOrder) =>
    Boolean(outsourceWorkOrderPerms.canPrint) &&
    record.id != null &&
    record.capabilities?.print?.allowed !== false;

  const lastListSearchRef = useRef<Record<string, unknown>>({});

  const handleToolbarPrint = async (keys: React.Key[]) => {
    let candidates: OutsourceWorkOrder[] = [];
    if (keys.length > 0) {
      const fromPage = keys
        .map((key) => tableRowsRef.current.find((row) => String(row.id) === String(key)))
        .filter((row): row is OutsourceWorkOrder => row != null);
      if (fromPage.length === keys.length) {
        candidates = fromPage;
      } else {
        const allRows = await fetchAllListItems((p) =>
          outsourceWorkOrderApi.list({
            ...resolveOutsourceWorkOrderListApiParams(
              { current: 1, pageSize: p.limit },
              undefined,
              lastListSearchRef.current,
            ),
            skip: p.skip,
            limit: p.limit,
          }),
        );
        const keySet = new Set(keys.map((key) => String(key)));
        candidates = allRows.filter((row) => row.id != null && keySet.has(String(row.id)));
      }
    } else {
      candidates = await fetchAllListItems((p) =>
        outsourceWorkOrderApi.list({
          ...resolveOutsourceWorkOrderListApiParams(
            { current: 1, pageSize: p.limit },
            undefined,
            lastListSearchRef.current,
          ),
          skip: p.skip,
          limit: p.limit,
        }),
      );
    }
    const printable = candidates.filter((row) => canPrintRecord(row));
    if (printable.length < candidates.length) {
      messageApi.warning(t('app.kuaizhizao.warehouseOutbound.msg.printNotSupported'));
    }
    const capped = capDocumentBatchPrintRows(printable);
    if (!capped.rows.length) {
      messageApi.warning(t('common.noData'));
      return;
    }
    if (capped.truncated) {
      messageApi.warning(t('app.kuaizhizao.documentBatchPrint.truncated', { max: 100 }));
    }
    const ids = capped.rows.map((row) => Number(row.id)).filter((id) => id > 0);
    openPrint({
      documentType: 'outsource_work_order',
      documentId: ids[0],
      documentIds: ids,
    });
  };


  // 产品/供应商列表：仅供新建/编辑弹窗与高级搜索供应商下拉；按需加载，无 master-data 权限时不阻断列表
  const [productList, setProductList] = useState<any[]>([]);
  const [supplierList, setSupplierList] = useState<any[]>([]);
  /** 选中供应商后按采购单据同一规则回填：立账策略、首条联系人、币种与汇率（表单没有采购员 / 结算 / 付款字段） */
  const applyOwoSupplierFormFields = useCallback(
    (supplier: Record<string, unknown> | null) =>
      applySupplierFormFieldsWhenSelected(formRef, supplier, {
        supplierList,
        orgPayableDefault,
        defaultCurrency: defaultDocumentCurrency,
        hostResource: OUTSOURCE_WORK_ORDER_HOST_RESOURCE,
        onlyFields: OWO_SUPPLIER_FORM_FIELDS,
      }),
    [supplierList, orgPayableDefault, defaultDocumentCurrency],
  );
  const formReferenceLoadedRef = useRef(false);
  const { options: priorityOptions, searchValueEnum: prioritySearchValueEnum, loading: priorityLoading } =
    useOutsourcePriorityOptions(t);

  const [isEdit, setIsEdit] = useState(false);
  const [currentWorkOrder, setCurrentWorkOrder] = useState<OutsourceWorkOrder | null>(null);
  const formRef = useRef<any>(null);

  const {
    customFields: owoFormCustomFields,
    customFieldValues: owoFormCustomFieldValues,
    loadFieldValues: loadOwoFormFieldValues,
    extractFormValues: extractOwoFormValues,
    saveCustomFieldValues: saveOwoCustomFieldValues,
    resetFieldValues: resetOwoFormFieldValues,
  } = useCustomFields({
    tableName: OUTSOURCE_WORK_ORDER_CUSTOM_FIELD_TABLE,
    hostResource: OUTSOURCE_WORK_ORDER_HOST_RESOURCE,
    loadWhenOpen: true,
    open: isFormPage,
  });

  const {
    customFields: owoListCustomFields,
    generateCustomFieldColumns: generateOwoCustomFieldColumns,
    enrichRecordsWithCustomFields: enrichOwoRecordsWithCustomFields,
    customFieldValues: owoDetailCustomFieldValues,
    loadFieldValuesForDetail: loadOwoFieldValuesForDetail,
    resetDetailFieldValues: resetOwoDetailFieldValues,
  } = useCustomFieldsForList<OutsourceWorkOrder>({
    tableName: OUTSOURCE_WORK_ORDER_CUSTOM_FIELD_TABLE,
    hostResource: OUTSOURCE_WORK_ORDER_HOST_RESOURCE,
  });
  // 详情 Drawer 相关状态
  const [drawerVisible, setDrawerVisible] = useState(false);
  const [workOrderDetail, setWorkOrderDetail] = useState<OutsourceWorkOrder | null>(null);

  const [owoTrackingRefreshKey, setOwoTrackingRefreshKey] = useState(0);

  const outsourceWorkOrderTracking = useDocumentTracking(
    drawerVisible && workOrderDetail?.id ? 'outsource_work_order' : undefined,
    workOrderDetail?.id,
    owoTrackingRefreshKey,
  );

  const refreshLocalStats = useCallback(async () => {
    try {
      const stats = await outsourceWorkOrderApi.statistics();
      setLocalStats({
        total: stats.total,
        draft: stats.draft,
        inProgress: stats.in_progress,
      });
    } catch {
      // P3-04：失败显「-」，避免统计卡归 0 误导
      setLocalStats(undefined);
    }
  }, []);

  useEffect(() => {
    void refreshLocalStats();
  }, [statsVersion, refreshLocalStats]);

  type OutsourcePushPreviewKind = 'outbound_issue' | 'inbound_receipt';
  const [pushPreviewOpen, setPushPreviewOpen] = useState(false);
  const [closeModalOpen, setCloseModalOpen] = useState(false);
  const [closeModalRecord, setCloseModalRecord] = useState<OutsourceWorkOrder | null>(null);
  const [closeReason, setCloseReason] = useState('');
  const [closeSubmitting, setCloseSubmitting] = useState(false);
  const [pushPreviewLoading, setPushPreviewLoading] = useState(false);
  const [pushPreviewKind, setPushPreviewKind] = useState<OutsourcePushPreviewKind | null>(null);
  const [pushPreviewWorkOrderId, setPushPreviewWorkOrderId] = useState<number | null>(null);
  const [pushPreviewData, setPushPreviewData] = useState<PushPreviewResponse | null>(null);
  const [pushPreviewSelectedMaterialIds, setPushPreviewSelectedMaterialIds] = useState<number[]>([]);

  // 当前选中产品的物料来源信息
  const [selectedMaterialSourceInfo, setSelectedMaterialSourceInfo] = useState<{
    sourceType?: string;
    sourceTypeName?: string;
    supplierId?: number;
    supplierCode?: string;
    supplierName?: string;
    /** 物料配置中的工序 UUID（提交仍用此值，后端会规范为名称） */
    outsourceOperation?: string;
    /** 展示用工序名称 */
    outsourceOperationName?: string;
    unitPrice?: number;
    validationErrors?: string[];
    canCreateWorkOrder?: boolean;
  } | null>(null);

  const loadFormReferenceData = useCallback(async () => {
    if (formReferenceLoadedRef.current) return;
    const [productsResult, suppliersResult] = await Promise.allSettled([
      searchReferenceDisplayAll({
        resource: 'master-data:material',
        hostResource: OUTSOURCE_WORK_ORDER_HOST_RESOURCE,
        sourceType: 'Outsource',
      }),
      searchReferenceDisplayAll({
        resource: 'master-data:supply-chain:supplier',
        hostResource: OUTSOURCE_WORK_ORDER_HOST_RESOURCE,
      }),
    ]);
    let loaded = false;
    if (productsResult.status === 'fulfilled') {
      const outsourceProducts = productsResult.value
        .filter((item) => item.id != null)
        .map((item) => ({
          id: item.id,
          uuid: item.uuid,
          code: item.code ?? item.extra?.main_code,
          name: item.name ?? item.label,
          sourceType: item.extra?.source_type,
          source_type: item.extra?.source_type,
        }));
      setProductList(outsourceProducts);
      loaded = true;
    }
    if (suppliersResult.status === 'fulfilled') {
      setSupplierList(
        suppliersResult.value
          .filter((item) => item.id != null)
          .map((item) => ({
            id: item.id,
            uuid: item.uuid,
            code: item.code,
            name: item.name ?? item.label,
          })),
      );
      loaded = true;
    }
    if (loaded) {
      formReferenceLoadedRef.current = true;
    }
  }, []);

  useEffect(() => {
    void loadFormReferenceData();
  }, [loadFormReferenceData]);

  useEffect(() => {
    if (isFormPage) {
      void loadFormReferenceData();
    }
  }, [isFormPage, loadFormReferenceData]);

  const getOwoStatusTag = useCallback(
    (status?: string) => {
      const statusMap: Record<string, { color: string; key: string }> = {
        draft: { color: 'default', key: 'app.kuaizhizao.outsourceWorkOrder.statusDraft' },
        released: { color: 'processing', key: 'app.kuaizhizao.outsourceWorkOrder.statusReleased' },
        in_progress: { color: 'processing', key: 'app.kuaizhizao.outsourceWorkOrder.statusInProgress' },
        completed: { color: 'success', key: 'app.kuaizhizao.outsourceWorkOrder.statusCompleted' },
        cancelled: { color: 'error', key: 'app.kuaizhizao.outsourceWorkOrder.statusCancelled' },
      };
      const s = statusMap[status || 'draft'] || { color: 'default', key: 'app.kuaizhizao.outsourceWorkOrder.statusUnknown' };
      return <Tag color={s.color}>{t(s.key)}</Tag>;
    },
    [t],
  );

  const getOwoPriorityTag = useCallback(
    (priority?: string) => outsourcePriorityTag(t, priority),
    [t],
  );

  const getSourceTypeLabel = useCallback(
    (sourceType: string) => {
      const keys: Record<string, string> = {
        Make: 'app.kuaizhizao.outsourceWorkOrder.sourceTypeMake',
        Buy: 'app.kuaizhizao.outsourceWorkOrder.sourceTypeBuy',
        Phantom: 'app.kuaizhizao.outsourceWorkOrder.sourceTypePhantom',
        Outsource: 'app.kuaizhizao.outsourceWorkOrder.sourceTypeOutsource',
        Configure: 'app.kuaizhizao.outsourceWorkOrder.sourceTypeConfigure',
      };
      return keys[sourceType] ? t(keys[sourceType]) : sourceType;
    },
    [t],
  );

  const detailBaseColumns: ProDescriptionsItemProps<OutsourceWorkOrder>[] = useMemo(
    () => [
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colCode'),
        dataIndex: 'code',
        render: (_, r) => (
          <Typography.Text copyable={{ text: String(r.code ?? '') }}>{r.code ?? '-'}</Typography.Text>
        ),
      },
      { title: t('app.kuaizhizao.outsourceWorkOrder.colName'), dataIndex: 'name' },
      {
        title: t('app.kuaizhizao.outsourceHeader.orderDate'),
        dataIndex: 'order_date',
        render: (_, record) => owoDateText(record.order_date),
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colProductCode'),
        dataIndex: ['productCode', 'product_code'] as any,
        render: (_, record) => (
          <Typography.Text copyable={{ text: String(record.productCode || record.product_code || '') }}>
            {record.productCode || record.product_code || '-'}
          </Typography.Text>
        ),
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colProductName'),
        dataIndex: ['productName', 'product_name'] as any,
        render: (_, record) => record.productName || record.product_name || '-',
      },
      {
        title: t('app.kuaizhizao.outsourceHeader.productSpecModel'),
        dataIndex: ['productSpec', 'product_spec'] as any,
        render: (_, record) => {
          const parts = [record.product_spec, record.product_model].map((v) => String(v ?? '').trim()).filter(Boolean);
          return parts.length ? parts.join(' / ') : '-';
        },
      },
      {
        title: t('common.unit'),
        dataIndex: ['productUnit', 'product_unit'] as any,
        render: (_, record) => owoText(record.product_unit),
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colQuantity'),
        dataIndex: 'quantity',
        render: (_, record) => (formatQuantity(record.quantity)),
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colSupplier'),
        dataIndex: ['supplierName', 'supplier_name'] as any,
        render: (_, record) => record.supplierName || record.supplier_name || '-',
      },
      {
        title: t('app.kuaizhizao.outsourceHeader.supplierContact'),
        dataIndex: 'supplier_contact',
        render: (_, record) => owoText(record.supplier_contact),
      },
      {
        title: t('app.kuaizhizao.outsourceHeader.supplierPhone'),
        dataIndex: 'supplier_phone',
        render: (_, record) => owoText(record.supplier_phone),
      },
      {
        title: t('app.kuaizhizao.outsourceHeader.salesOrder'),
        dataIndex: 'sales_order_code',
        render: (_, record) => owoText(record.sales_order_code),
      },
      {
        title: t('app.kuaizhizao.outsourceHeader.customer'),
        dataIndex: 'customer_name',
        render: (_, record) => owoText(record.customer_name),
      },
      {
        title: t('app.kuaizhizao.outsourceHeader.customerOrderNo'),
        dataIndex: 'customer_order_no',
        render: (_, record) => owoText(record.customer_order_no),
      },
      {
        title: t('field.document.projectName'),
        dataIndex: 'project_name',
        render: (_, record) => owoText(record.project_name),
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colOperation'),
        dataIndex: ['outsourceOperation', 'outsource_operation'] as any,
        render: (_, record) => getOutsourceOperationDisplay(record),
      },
      {
        title: t('field.document.department'),
        dataIndex: 'department_name',
        render: (_, record) => owoText(record.department_name),
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colUnitPrice'),
        dataIndex: ['unitPrice', 'unit_price'] as any,
        render: (_, record) => {
          const price = record.unitPrice || record.unit_price;
          return price != null ? (
            <AmountDisplay resource={OO} fieldName="unit_price" value={Number(price)} />
          ) : (
            '-'
          );
        },
      },
      {
        title: t('app.kuaizhizao.outsourceHeader.priceType'),
        dataIndex: 'price_type',
        render: (_, record) => outsourcePriceTypeText(t, record.price_type),
      },
      {
        title: t('app.kuaizhizao.outsourceHeader.currencyRate'),
        dataIndex: 'currency',
        render: (_, record) =>
          `${owoText(record.currency)} / ${record.exchange_rate != null ? Number(record.exchange_rate) : '-'}`,
      },
      {
        title: t('app.kuaizhizao.outsourceHeader.taxRate'),
        dataIndex: 'tax_rate',
        render: (_, record) => (record.tax_rate == null ? '-' : `${Number(record.tax_rate)}%`),
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colTotalAmount'),
        dataIndex: ['totalAmount', 'total_amount'] as any,
        render: (_, record) => {
          const amount = record.totalAmount || record.total_amount;
          return amount != null ? (
            <AmountDisplay resource={OO} fieldName="total_amount" value={Number(amount)} />
          ) : (
            '-'
          );
        },
      },
      {
        // 没填税率的单据不拆未税金额 / 税额（建单口径），显示「-」
        title: t('app.kuaizhizao.outsourceHeader.netAmount'),
        dataIndex: 'net_amount',
        render: (_, record) =>
          record.net_amount == null ? (
            '-'
          ) : (
            <AmountDisplay resource={OO} fieldName="net_amount" value={Number(record.net_amount)} />
          ),
      },
      {
        title: t('app.kuaizhizao.outsourceHeader.taxAmount'),
        dataIndex: 'tax_amount',
        render: (_, record) =>
          record.tax_amount == null ? (
            '-'
          ) : (
            <AmountDisplay resource={OO} fieldName="tax_amount" value={Number(record.tax_amount)} />
          ),
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colPriority'),
        dataIndex: 'priority',
        render: (_, record) => getOwoPriorityTag(record.priority),
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colIssuedQty'),
        dataIndex: ['issuedQuantity', 'issued_quantity'] as any,
        render: (_, record) => {
          const qty = record.issuedQuantity || record.issued_quantity;
          return formatQuantity(qty);
        },
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colReceivedQty'),
        dataIndex: ['receivedQuantity', 'received_quantity'] as any,
        render: (_, record) => {
          const qty = record.receivedQuantity || record.received_quantity;
          return formatQuantity(qty);
        },
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colQualifiedQty'),
        dataIndex: ['qualifiedQuantity', 'qualified_quantity'] as any,
        render: (_, record) => {
          const qty = record.qualifiedQuantity || record.qualified_quantity;
          return formatQuantity(qty);
        },
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colUnqualifiedQty'),
        dataIndex: ['unqualifiedQuantity', 'unqualified_quantity'] as any,
        render: (_, record) => {
          const qty = record.unqualifiedQuantity || record.unqualified_quantity;
          return formatQuantity(qty);
        },
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colPlannedStart'),
        dataIndex: ['plannedStartDate', 'planned_start_date'] as any,
        valueType: 'dateTime',
        render: (_, record) => {
          const date = record.plannedStartDate || record.planned_start_date;
          return date ? formatDateTimeBySiteSetting(date) : '-';
        },
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colPlannedEnd'),
        dataIndex: ['plannedEndDate', 'planned_end_date'] as any,
        valueType: 'dateTime',
        render: (_, record) => {
          const date = record.plannedEndDate || record.planned_end_date;
          return date ? formatDateTimeBySiteSetting(date) : '-';
        },
      },
      {
        title: t('app.kuaizhizao.outsourceHeader.requiredDate'),
        dataIndex: 'required_date',
        render: (_, record) => owoDateText(record.required_date),
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colActualStart'),
        dataIndex: ['actualStartDate', 'actual_start_date'] as any,
        valueType: 'dateTime',
        render: (_, record) => {
          const date = record.actualStartDate || record.actual_start_date;
          return date ? formatDateTimeBySiteSetting(date) : '-';
        },
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colActualEnd'),
        dataIndex: ['actualEndDate', 'actual_end_date'] as any,
        valueType: 'dateTime',
        render: (_, record) => {
          const date = record.actualEndDate || record.actual_end_date;
          return date ? formatDateTimeBySiteSetting(date) : '-';
        },
      },
    ],
    [getOwoPriorityTag, getOwoStatusTag, t],
  );

  const detailRemarksColumn: ProDescriptionsItemProps<OutsourceWorkOrder> = useMemo(
    () => ({
      title: t('common.remark'),
      dataIndex: 'remarks',
      span: 3,
    }),
    [t],
  );

  const owoDetailLifecycle = useMemo(
    () => (workOrderDetail ? getOutsourceWorkOrderLifecycle(workOrderDetail as Record<string, unknown>) : null),
    [workOrderDetail],
  );
  const owoNextSteps = owoDetailLifecycle?.nextStepSuggestions;
  const owoShowNextInTitle = Boolean(owoNextSteps?.length);

  /** 产品选择变更：获取物料来源信息并自动填充 */
  const handleProductChange = async (value: number | undefined) => {
    if (value) {
      const selectedMaterial = productList.find(p => p.id === value);
      if (selectedMaterial) {
        try {
          const items = await resolveReferenceDisplay({
            resource: 'master-data:material',
            recordIds: [Number(selectedMaterial.id)],
            hostResource: OUTSOURCE_WORK_ORDER_HOST_RESOURCE,
          });
          const materialDetail = items[0];
          if (!materialDetail) {
            setSelectedMaterialSourceInfo(null);
            return;
          }
          const sourceType = materialDetail.extra?.source_type as string | undefined;
          const sourceConfig = (materialDetail.extra?.source_config ?? {}) as Record<string, unknown>;

          const sourceTypeNames: Record<string, string> = {
            Make: getSourceTypeLabel('Make'),
            Buy: getSourceTypeLabel('Buy'),
            Phantom: getSourceTypeLabel('Phantom'),
            Outsource: getSourceTypeLabel('Outsource'),
            Configure: getSourceTypeLabel('Configure'),
          };

          if (sourceType === 'Outsource') {
            const supplierId = sourceConfig.outsource_supplier_id;
            const supplierCode = sourceConfig.outsource_supplier_code;
            const supplierName = sourceConfig.outsource_supplier_name;
            const outsourceOperation = sourceConfig.outsource_operation;
            const unitPrice = sourceConfig.outsource_price;
            const outsourceOperationName = await resolveOutsourceOperationName(outsourceOperation);

            setSelectedMaterialSourceInfo({
              sourceType,
              sourceTypeName: sourceTypeNames[sourceType] || sourceType,
              supplierId,
              supplierCode,
              supplierName,
              outsourceOperation,
              outsourceOperationName,
              unitPrice,
              canCreateWorkOrder: true,
            });

            if (supplierId) {
              formRef.current?.setFieldsValue({
                supplierId,
                outsourceOperation,
                unitPrice,
              });
              // 新建时供应商随物料来源配置带出：联系人 / 币种汇率 / 立账策略按「选中供应商」同一规则回填。
              // 编辑时不回填：表单随后回灌单据已存的值，不能被主数据默认值覆盖
              if (!isEdit) {
                void applyOwoSupplierFormFields({ id: supplierId });
              }
            }
          } else {
            const st = String(sourceType ?? '');
            setSelectedMaterialSourceInfo({
              sourceType,
              sourceTypeName: sourceTypeNames[st] || st,
              canCreateWorkOrder: false,
              validationErrors: [t('app.kuaizhizao.outsourceWorkOrder.validationNotOutsource', { type: st })],
            });
          }
        } catch (error) {
          console.error('获取物料详情失败:', error);
          setSelectedMaterialSourceInfo(null);
        }
      } else {
        setSelectedMaterialSourceInfo(null);
      }
    } else {
      setSelectedMaterialSourceInfo(null);
    }
  };

  const handleCreate = () => {
    navigate(outsourceWorkOrderCreatePath());
  };
  useNewShortcut(() => {
    if (!isFormPage) handleCreate();
  });
  const createButtonLabel = useMemo(
    () => withSingleNewShortcutHint(t('app.kuaizhizao.outsourceWorkOrder.createButton')),
    [t],
  );

  const loadOutsourceWorkOrderIntoForm = useCallback(
    async (detail: OutsourceWorkOrder) => {
      setIsEdit(true);
      setCurrentWorkOrder(detail);
      const productId = detail.productId ?? detail.product_id;
      if (productId != null) {
        await handleProductChange(productId);
      } else {
        setSelectedMaterialSourceInfo(null);
      }
      const fieldFormValues =
        detail.id != null ? await loadOwoFormFieldValues(detail.id) : {};
      formRef.current?.setFieldsValue({
        code: detail.code,
        name: detail.name,
        productId,
        quantity: detail.quantity,
        supplierId: detail.supplierId ?? detail.supplier_id,
        payable_recognition: (detail as { payable_recognition?: string }).payable_recognition,
        outsourceOperation: detail.outsourceOperation ?? detail.outsource_operation,
        unitPrice: detail.unitPrice ?? detail.unit_price,
        priority: detail.priority,
        order_date: detail.order_date ? dayjs(detail.order_date) : undefined,
        required_date: detail.required_date ? dayjs(detail.required_date) : undefined,
        currency: owoFormText(detail.currency),
        exchange_rate: detail.exchange_rate,
        price_type: detail.price_type ?? DEFAULT_PURCHASE_PRICE_TYPE,
        tax_rate: detail.tax_rate,
        department_id: detail.department_id,
        supplier_contact: owoFormText(detail.supplier_contact),
        supplier_phone: owoFormText(detail.supplier_phone),
        plannedStartDate:
          detail.plannedStartDate || detail.planned_start_date
            ? dayjs(detail.plannedStartDate || detail.planned_start_date)
            : undefined,
        plannedEndDate:
          detail.plannedEndDate || detail.planned_end_date
            ? dayjs(detail.plannedEndDate || detail.planned_end_date)
            : undefined,
        remarks: detail.remarks,
        attachments: mapAttachmentsToUploadList((detail as { attachments?: unknown }).attachments),
        ...fieldFormValues,
      });
    },
    [handleProductChange, loadOwoFormFieldValues],
  );

  const handleEdit = (record: OutsourceWorkOrder) => {
    if (record?.id == null) return;
    if (!isFormPage) {
      navigate(outsourceWorkOrderEditPath(record.id));
      return;
    }
    void loadOutsourceWorkOrderIntoForm(record);
  };

  useEffect(() => {
    if (!isFormPage) {
      formPageInitRef.current = null;
      return;
    }
    if (isCreatePage) {
      const initKey = 'create';
      if (formPageInitRef.current === initKey) return;
      formPageInitRef.current = initKey;
      setIsEdit(false);
      setCurrentWorkOrder(null);
      setSelectedMaterialSourceInfo(null);
      resetOwoFormFieldValues();
      formRef.current?.resetFields?.();
      return;
    }
    if (!isEditPage || editRouteId == null) return;
    const initKey = `edit-${editRouteId}`;
    if (formPageInitRef.current === initKey) return;
    formPageInitRef.current = initKey;
    setFormPageLoading(true);
    void (async () => {
      try {
        const detail = await outsourceWorkOrderApi.get(String(editRouteId));
        await loadOutsourceWorkOrderIntoForm(detail);
      } catch {
        messageApi.error(t('app.kuaizhizao.outsourceWorkOrder.fetchDetailFailed'));
        leaveOutsourceWorkOrderFormPage();
      } finally {
        setFormPageLoading(false);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isFormPage, isCreatePage, isEditPage, editRouteId]);

  /**
   * 下达委外工单（draft → released）
   */
  const handleRelease = async (record: OutsourceWorkOrder) => {
    if (record.id == null) return;
    try {
      const updated = await outsourceWorkOrderApi.release(String(record.id));
      messageApi.success(t('app.kuaizhizao.outsourceWorkOrder.releaseSuccess'));
      setStatsVersion((v) => v + 1);
      invalidateMenuBadgeCounts();
      actionRef.current?.reload();
      if (workOrderDetail?.id === record.id) {
        setWorkOrderDetail(updated);
        setOwoTrackingRefreshKey((k) => k + 1);
      }
    } catch (error: unknown) {
      messageApi.error(getApiErrorMessage(error, t('app.kuaizhizao.outsourceWorkOrder.releaseFailed')));
    }
  };

  const refreshAfterStatusChange = (updated: OutsourceWorkOrder, recordId?: number) => {
    setStatsVersion((v) => v + 1);
    invalidateMenuBadgeCounts();
    actionRef.current?.reload();
    if (workOrderDetail?.id === recordId || workOrderDetail?.id === updated.id) {
      setWorkOrderDetail(updated);
      setOwoTrackingRefreshKey((k) => k + 1);
    }
  };

  const executeCancel = async (record: OutsourceWorkOrder) => {
    try {
          const updated = await outsourceWorkOrderApi.cancel(String(record.id));
          messageApi.success(t('app.kuaizhizao.outsourceWorkOrder.cancelSuccess'));
          refreshAfterStatusChange(updated, record.id);
        } catch (error: unknown) {
          messageApi.error(getApiErrorMessage(error, t('app.kuaizhizao.outsourceWorkOrder.cancelFailed')));
        }
  };

  const handleCancel = (record: OutsourceWorkOrder) => {
    if (record.id == null) return;
    if (record.capabilities?.cancel?.allowed !== true) {
      const reason = outsourceWorkOrderCapabilityReasonMessage(record.capabilities?.cancel?.reason, t);
      if (reason) messageApi.warning(reason);
      return;
    }
    modal.confirm({
      title: t('common.cancel'),
      content: t('app.kuaizhizao.outsourceWorkOrder.confirmCancel'),
      okType: 'danger',
      onOk: () => executeCancel(record),
    });
  };

  const openCloseModal = (record: OutsourceWorkOrder) => {
    if (record.capabilities?.close?.allowed !== true) {
      const reason = outsourceWorkOrderCapabilityReasonMessage(record.capabilities?.close?.reason, t);
      if (reason) messageApi.warning(reason);
      return;
    }
    setCloseModalRecord(record);
    setCloseReason('');
    setCloseModalOpen(true);
  };

  const handleCloseConfirm = async () => {
    const reason = closeReason.trim();
    if (!reason) {
      messageApi.warning(t('app.kuaizhizao.outsourceWorkOrder.closeReasonRequired'));
      return;
    }
    if (closeModalRecord?.id == null) return;
    setCloseSubmitting(true);
    try {
      const updated = await outsourceWorkOrderApi.close(String(closeModalRecord.id), reason);
      messageApi.success(t('app.kuaizhizao.outsourceWorkOrder.closeSuccess'));
      setCloseModalOpen(false);
      setCloseModalRecord(null);
      setCloseReason('');
      refreshAfterStatusChange(updated, closeModalRecord.id);
    } catch (error: unknown) {
      messageApi.error(getApiErrorMessage(error, t('app.kuaizhizao.outsourceWorkOrder.closeFailed')));
    } finally {
      setCloseSubmitting(false);
    }
  };

  /**
   * 处理删除工单委外
   */
  const handleDelete = async (keys: React.Key[]) => {
    if (keys.length === 0) {
      messageApi.warning(t('app.kuaizhizao.outsourceWorkOrder.selectToDelete'));
      return;
    }
    try {
      const ids = keys.map((k) => Number(k));
      for (const id of keys) {
        await outsourceWorkOrderApi.delete(String(id));
      }
      messageApi.success(t('app.kuaizhizao.outsourceWorkOrder.deleteSuccess', { count: keys.length }));
      setSelectedRowKeys([]);
      if (workOrderDetail?.id != null && ids.includes(workOrderDetail.id)) {
        setDrawerVisible(false);
        setWorkOrderDetail(null);
      }
      setStatsVersion((v) => v + 1);
      invalidateMenuBadgeCounts();
      actionRef.current?.reload();
    } catch (error: any) {
      messageApi.error(error.message || t('common.deleteFailed'));
    }
  };

  /**
   * 处理查看详情
   */
  const handleDetail = async (record: OutsourceWorkOrder) => {
    try {
      const detail = await outsourceWorkOrderApi.get(record.id!.toString());
      setWorkOrderDetail(detail);
      setDrawerVisible(true);
      setOwoTrackingRefreshKey((k) => k + 1);
      if (detail.id != null) {
        await loadOwoFieldValuesForDetail(detail.id);
      }
    } catch (error) {
      messageApi.error(t('app.kuaizhizao.outsourceWorkOrder.fetchDetailFailed'));
    }
  };

  useEffect(() => {
    const highlightRaw = searchParams.get('highlight')?.trim();
    if (!highlightRaw) {
      highlightOpenedRef.current = false;
      return;
    }
    if (highlightOpenedRef.current) {
      return;
    }
    highlightOpenedRef.current = true;
    void (async () => {
      try {
        const id = Number(highlightRaw);
        if (Number.isFinite(id) && id > 0) {
          await handleDetail({ id });
        }
      } catch {
        messageApi.error(t('app.kuaizhizao.outsourceWorkOrder.fetchDetailFailed'));
      }
    })();
  }, [searchParams, messageApi, t]);

  /**
   * 处理提交表单
   */
  const handleSubmit = async (values: any): Promise<void> => {
    try {
      const { customData, standardValues } = extractOwoFormValues(values);
      Object.keys(values).forEach((key) => {
        if (key.startsWith('custom_')) delete values[key];
      });
      Object.assign(values, standardValues);

      // 物料来源验证
      if (values.productId && selectedMaterialSourceInfo) {
        if (selectedMaterialSourceInfo.canCreateWorkOrder === false) {
          messageApi.error(t('app.kuaizhizao.outsourceWorkOrder.materialSourceNotAllowed'));
          throw new Error(t('app.kuaizhizao.outsourceWorkOrder.materialSourceNotAllowed'));
        }
      }

      // 处理日期格式（转换为下划线命名；兼容 dayjs / 字符串）
      if (values.plannedStartDate) {
        values.planned_start_date = toApiDateTimeString(values.plannedStartDate);
        delete values.plannedStartDate;
      }
      if (values.plannedEndDate) {
        values.planned_end_date = toApiDateTimeString(values.plannedEndDate);
        delete values.plannedEndDate;
      }

      // 表头补全字段按 snake_case 直接提交：日期转接口格式；清空的税率 / 部门 / 供应商联系人传 null（编辑时才清得掉）
      if (values.order_date) {
        values.order_date = dayjs(values.order_date).format('YYYY-MM-DD');
      }
      if (values.required_date) {
        values.required_date = toApiDateTimeString(values.required_date);
      }
      values.tax_rate = values.tax_rate === '' ? null : (values.tax_rate ?? null);
      values.department_id = values.department_id ?? null;
      values.supplier_contact = owoFormText(values.supplier_contact) ?? null;
      values.supplier_phone = owoFormText(values.supplier_phone) ?? null;

      // 处理产品信息（转换为下划线命名）
      if (values.productId) {
        values.product_id = values.productId;
        delete values.productId;
        const selectedProduct = productList.find(p => p.id === values.product_id);
        if (selectedProduct) {
          values.product_code = selectedProduct.code || selectedProduct.mainCode;
          values.product_name = selectedProduct.name;
        }
      }

      // 处理供应商信息（转换为下划线命名）
      if (values.supplierId) {
        values.supplier_id = values.supplierId;
        delete values.supplierId;
        const selectedSupplier = supplierList.find(s => s.id === values.supplier_id);
        if (selectedSupplier) {
          values.supplier_code = selectedSupplier.code;
          values.supplier_name = selectedSupplier.name;
        }
      }

      // 如果从物料来源信息中获取了委外工序和单价，使用它们（转换为下划线命名）
      if (selectedMaterialSourceInfo) {
        if (!values.outsource_operation && selectedMaterialSourceInfo.outsourceOperation) {
          values.outsource_operation = selectedMaterialSourceInfo.outsourceOperation;
        }
        if (!values.unit_price && selectedMaterialSourceInfo.unitPrice) {
          values.unit_price = selectedMaterialSourceInfo.unitPrice;
        }
        if (!values.supplier_id && selectedMaterialSourceInfo.supplierId) {
          values.supplier_id = selectedMaterialSourceInfo.supplierId;
          values.supplier_code = selectedMaterialSourceInfo.supplierCode;
          values.supplier_name = selectedMaterialSourceInfo.supplierName;
        }
      }

      // 处理委外工序（转换为下划线命名）
      if (values.outsourceOperation) {
        values.outsource_operation = values.outsourceOperation;
        delete values.outsourceOperation;
      }

      // 计算总金额（转换为下划线命名）
      if (values.quantity && values.unit_price) {
        values.total_amount = computeSimpleDocumentLineTotal(
          values.quantity,
          values.unit_price,
        );
      } else if (values.quantity && values.unitPrice) {
        values.unit_price = values.unitPrice;
        delete values.unitPrice;
        values.total_amount = computeSimpleDocumentLineTotal(
          values.quantity,
          values.unit_price,
        );
      }

      values.attachments = normalizeDocumentAttachments(values.attachments);

      const wid = currentWorkOrder?.id;
      let recordId = wid;

      if (isEdit && wid) {
        await outsourceWorkOrderApi.update(wid.toString(), values);
        messageApi.success(t('app.kuaizhizao.outsourceWorkOrder.updateSuccess'));
      } else {
        const created = await outsourceWorkOrderApi.create(values);
        recordId = created?.id;
        messageApi.success(t('app.kuaizhizao.outsourceWorkOrder.createSuccess'));
      }

      if (recordId != null) {
        await saveOwoCustomFieldValues(recordId, customData);
      }

      resetOwoFormFieldValues();
      setSelectedMaterialSourceInfo(null);
      invalidateMenuBadgeCounts();

      if (isFormPage) {
        leaveOutsourceWorkOrderFormPage();
      }
      actionRef.current?.reload();
      setStatsVersion((v) => v + 1);
      if (recordId && workOrderDetail?.id === recordId) {
        try {
          const fresh = await outsourceWorkOrderApi.get(String(recordId));
          setWorkOrderDetail(fresh);
          setOwoTrackingRefreshKey((k) => k + 1);
          await loadOwoFieldValuesForDetail(recordId);
        } catch {
          /* ignore */
        }
      }
    } catch (error: any) {
      messageApi.error(error.message || t('common.operationFailed'));
      throw error;
    }
  };

  /**
   * 下推预览：映射委外发料预览为统一 PushPreviewResponse
   */
  const mapOutsourceIssuePreview = useCallback(
    (preview: {
      lines?: Array<{
        material_id?: number;
        material_code?: string;
        material_name?: string;
        required_quantity?: number | string;
        issued_quantity?: number | string;
        pending_quantity?: number | string;
      }>;
      message?: string | null;
      outsource_work_order_code?: string;
      allow_manual_lines?: boolean;
    }): PushPreviewResponse => {
      const allowManual = preview.allow_manual_lines !== false;
      const items = (preview.lines ?? []).map((line) => ({
        item_id: Number(line.material_id),
        material_code: String(line.material_code ?? ''),
        material_name: String(line.material_name ?? ''),
        quantity: Number(line.required_quantity ?? 0),
        pushed_quantity: Number(line.issued_quantity ?? 0),
        max_push_quantity: Number(line.pending_quantity ?? 0),
      }));
      const pushableCount = items.filter((row) => Number(row.max_push_quantity ?? 0) > 0).length;
      let blockingReason: string | null = null;
      if (!allowManual && (!items.length || pushableCount === 0)) {
        blockingReason = preview.message || t('app.kuaizhizao.warehouseOutbound.pull.osPreviewNoLines');
      }
      const infoReason =
        allowManual && (preview.message || (!items.length && pushableCount === 0))
          ? preview.message || t('app.kuaizhizao.warehouseOutbound.pull.osPreviewManualHint')
          : null;
      return {
        target_type: 'outsource_material_issue',
        summary: t('app.kuaizhizao.warehouseOutbound.pull.osPreviewSummary', {
          code: preview.outsource_work_order_code ?? '',
          pushable: pushableCount,
          total: items.length,
        }),
        items,
        tip: allowManual
          ? t('app.kuaizhizao.warehouseOutbound.pull.osPreviewManualTip')
          : t('app.kuaizhizao.warehouseOutbound.pull.osPreviewTip'),
        has_blocking_issues: !!blockingReason,
        blocking_reason: blockingReason || infoReason,
        allow_manual_lines: allowManual,
      } as PushPreviewResponse & { allow_manual_lines?: boolean };
    },
    [t],
  );

  const mapOutsourceReceiptPreview = useCallback(
    (preview: {
      lines?: Array<Record<string, unknown>>;
      message?: string | null;
      outsource_work_order_code?: string;
    }): PushPreviewResponse => {
      const items = (preview.lines ?? []).map((line) => ({
        item_id: Number(line.product_id ?? 0),
        material_code: String(line.product_code ?? ''),
        material_name: String(line.product_name ?? ''),
        quantity: Number(line.ordered_quantity ?? 0),
        pushed_quantity: Number(line.received_quantity ?? 0),
        max_push_quantity: Number(line.pending_quantity ?? 0),
      }));
      const pushableCount = items.filter((row) => Number(row.max_push_quantity ?? 0) > 0).length;
      let blockingReason: string | null = null;
      if (!items.length || pushableCount === 0) {
        blockingReason = preview.message || t('app.kuaizhizao.warehouseInbound.pull.outsource.previewNoLines');
      }
      return {
        target_type: 'outsource_receipt',
        summary: t('app.kuaizhizao.warehouseInbound.pull.outsource.receiptPreviewSummary', {
          code: preview.outsource_work_order_code ?? '',
          pushable: pushableCount,
          total: items.length,
        }),
        items,
        tip: t('app.kuaizhizao.warehouseInbound.pull.outsource.previewTip'),
        has_blocking_issues: !!blockingReason,
        blocking_reason: blockingReason,
      };
    },
    [t],
  );

  const resetPushPreview = useCallback(() => {
    setPushPreviewOpen(false);
    setPushPreviewLoading(false);
    setPushPreviewKind(null);
    setPushPreviewWorkOrderId(null);
    setPushPreviewData(null);
    setPushPreviewSelectedMaterialIds([]);
  }, []);

  const openPushPreview = useCallback(
    async (record: OutsourceWorkOrder) => {
      if (!record.id) return;
      if (record.capabilities?.push_outsource_issue?.allowed !== true) {
        const reason = outsourceWorkOrderCapabilityReasonMessage(
          record.capabilities?.push_outsource_issue?.reason,
          t,
        );
        messageApi.warning(reason || t('app.kuaizhizao.warehouseOutbound.pull.osPreviewBlocked'));
        return;
      }
      setPushPreviewOpen(true);
      setPushPreviewLoading(true);
      setPushPreviewKind('outbound_issue');
      setPushPreviewWorkOrderId(record.id);
      setPushPreviewData(null);
      setPushPreviewSelectedMaterialIds([]);
      try {
        const res = await outsourceMaterialIssueApi.issuePreview(record.id);
        const raw = (res as { data?: unknown })?.data ?? res;
        const mapped = mapOutsourceIssuePreview(raw as Parameters<typeof mapOutsourceIssuePreview>[0]);
        setPushPreviewData(mapped);
        setPushPreviewSelectedMaterialIds(
          (mapped.items || [])
            .filter((row) => Number(row.max_push_quantity ?? 0) > 0)
            .map((row) => Number(row.item_id)),
        );
      } catch (error: unknown) {
        messageApi.error(
          getApiErrorMessage(error, t('app.kuaizhizao.warehouseOutbound.pull.osPreviewFailed')),
        );
        resetPushPreview();
      } finally {
        setPushPreviewLoading(false);
      }
    },
    [mapOutsourceIssuePreview, messageApi, resetPushPreview, t],
  );

  const handlePushPreviewConfirm = useCallback(() => {
    if (!pushPreviewWorkOrderId || !pushPreviewData || pushPreviewData.has_blocking_issues) return;
    if (pushPreviewKind === 'outbound_issue') {
      const allowManual =
        (pushPreviewData as PushPreviewResponse & { allow_manual_lines?: boolean }).allow_manual_lines !== false;
      const rowById = new Map(
        (pushPreviewData.items || []).map((row) => [Number(row.item_id), row]),
      );
      const selectedIds = pushPreviewSelectedMaterialIds.filter((id) => {
        const row = rowById.get(id);
        return row && Number(row.max_push_quantity ?? 0) > 0;
      });
      if (!selectedIds.length && !allowManual) {
        messageApi.warning(t('app.kuaizhizao.warehouseOutbound.pull.osSelectLinesFirst'));
        return;
      }
      const issueQuantities: Record<number, number> = {};
      selectedIds.forEach((id) => {
        issueQuantities[id] = Number(rowById.get(id)?.max_push_quantity ?? 0);
      });
      const entryPath = outboundOutsourceEntryPath(pushPreviewWorkOrderId, OUTSOURCE_ISSUE_LIST_PATH);
      const draftKey = buildDocumentCreateDraftKey('kuaizhizao:outbound-outsource-pull', entryPath, '');
      if (selectedIds.length) {
        setDocumentFormDraft(draftKey, { issueQuantities });
      }
      resetPushPreview();
      navigate(entryPath);
    }
  }, [
    messageApi,
    navigate,
    pushPreviewData,
    pushPreviewKind,
    pushPreviewSelectedMaterialIds,
    pushPreviewWorkOrderId,
    resetPushPreview,
    t,
  ]);

  const handlePushToInboundEntry = (record: OutsourceWorkOrder) => {
    void (async () => {
      if (!record.id) return;
      if (record.capabilities?.push_outsource_receipt?.allowed !== true) {
        const reason = outsourceWorkOrderCapabilityReasonMessage(
          record.capabilities?.push_outsource_receipt?.reason,
          t,
        );
        messageApi.warning(reason || t('app.kuaizhizao.warehouseInbound.pull.outsource.previewBlocked'));
        return;
      }
      try {
        const res = await outsourceMaterialReceiptApi.receiptPreview(record.id);
        const raw = (res as { data?: unknown })?.data ?? res;
        const mapped = mapOutsourceReceiptPreview(raw as Parameters<typeof mapOutsourceReceiptPreview>[0]);
        if (
          mapped.has_blocking_issues ||
          !(mapped.items || []).some((row) => Number(row.max_push_quantity ?? 0) > 0)
        ) {
          messageApi.warning(
            outsourceWorkOrderCapabilityReasonMessage(mapped.blocking_reason, t) ||
              mapped.blocking_reason ||
              t('app.kuaizhizao.warehouseInbound.pull.outsource.previewBlocked'),
          );
          return;
        }
        const firstLine = mapped.items?.[0];
        const qty = Number(firstLine?.max_push_quantity ?? 0);
        const entryPath = inboundOutsourceEntryPath(
          record.id,
          'outsource_receipt',
          OUTSOURCE_RECEIPT_LIST_PATH,
        );
        const draftKey = buildDocumentCreateDraftKey('kuaizhizao:inbound-outsource-pull', entryPath, '');
        setDocumentFormDraft(draftKey, {
          receiptLine: {
            receiptQuantity: qty,
            qualifiedQuantity: qty,
            unqualifiedQuantity: 0,
          },
        });
        navigate(entryPath);
      } catch (error: unknown) {
        messageApi.error(
          getApiErrorMessage(error, t('app.kuaizhizao.warehouseInbound.pull.outsource.previewFailed')),
        );
      }
    })();
  };

  const handlePushToOutboundEntry = (record: OutsourceWorkOrder) => {
    void openPushPreview(record);
  };

  const handlePushToOutsourceReturn = (
    record: OutsourceWorkOrder,
    kind: 'outsource_material_return' | 'outsource_product_return',
  ) => {
    void (async () => {
      if (!record.id) return;
      const capability =
        kind === 'outsource_material_return'
          ? record.capabilities?.push_outsource_material_return
          : record.capabilities?.push_outsource_product_return;
      if (capability?.allowed !== true) {
        messageApi.warning(
          outsourceWorkOrderCapabilityReasonMessage(capability?.reason, t) ||
            t('components.uniPush.disabled.unavailable'),
        );
        return;
      }
      try {
        const res =
          kind === 'outsource_material_return'
            ? await outsourceMaterialReturnApi.returnPreview(record.id)
            : await outsourceProductReturnApi.returnPreview(record.id);
        const raw = (res as { data?: { lines?: Array<Record<string, unknown>>; message?: string }; lines?: Array<Record<string, unknown>>; message?: string })?.data
          ?? res;
        const preview = raw as { lines?: Array<Record<string, unknown>>; message?: string };
        const lines = preview.lines ?? [];
        const hasReturnable = lines.some(
          (line) => Number(line.returnable_quantity ?? line.returnableQuantity ?? 0) > 0,
        );
        if (!hasReturnable) {
          messageApi.warning(
            preview.message ||
              t(
                kind === 'outsource_material_return'
                  ? 'app.kuaizhizao.warehouseInbound.entry.outsource.noMaterialReturnLines'
                  : 'app.kuaizhizao.warehouseInbound.entry.outsource.noProductReturnLines',
              ),
          );
          return;
        }
        navigate(
          inboundOutsourceEntryPath(
            record.id,
            kind,
            kind === 'outsource_material_return'
              ? OUTSOURCE_MATERIAL_RETURN_LIST_PATH
              : OUTSOURCE_PRODUCT_RETURN_LIST_PATH,
          ),
        );
      } catch (error: unknown) {
        messageApi.error(
          getApiErrorMessage(error, t('app.kuaizhizao.warehouseInbound.pull.outsource.previewFailed')),
        );
      }
    })();
  };

  const pushPreviewTitle = pushToOutboundAction.label;

  const selectedOwoForToolbar = useMemo(() => {
    if (selectedRowKeys.length !== 1) return null;
    const id = Number(selectedRowKeys[0]);
    if (!Number.isFinite(id) || id <= 0) return null;
    return tableRowsRef.current.find((row) => row.id === id) ?? null;
  }, [selectedRowKeys]);

  const buildOutsourcePushMenuItems = (record: OutsourceWorkOrder | null) => {
      const issueAllowed = record?.capabilities?.push_outsource_issue?.allowed === true;
      const receiptAllowed = record?.capabilities?.push_outsource_receipt?.allowed === true;
      const materialReturnAllowed = record?.capabilities?.push_outsource_material_return?.allowed === true;
      const productReturnAllowed = record?.capabilities?.push_outsource_product_return?.allowed === true;
      return buildUniPushMenuItems([
        {
          key: 'push-outbound',
          label: pushToOutboundAction.label,
          disabled: !record || !issueAllowed,
          title: record && !issueAllowed
            ? outsourceWorkOrderCapabilityReasonMessage(
                record.capabilities?.push_outsource_issue?.reason,
                t,
              )
            : undefined,
          onClick: () => {
            if (record && issueAllowed) handlePushToOutboundEntry(record);
          },
        },
        {
          key: 'push-inbound',
          label: pushToInboundAction.label,
          disabled: !record || !receiptAllowed,
          title: record && !receiptAllowed
            ? outsourceWorkOrderCapabilityReasonMessage(
                record.capabilities?.push_outsource_receipt?.reason,
                t,
              )
            : undefined,
          onClick: () => {
            if (record && receiptAllowed) handlePushToInboundEntry(record);
          },
        },
        {
          key: 'push-material-return',
          label: t('app.kuaizhizao.warehouseInbound.pull.outsourceType.materialReturn'),
          disabled: !record || !materialReturnAllowed,
          title: record && !materialReturnAllowed
            ? outsourceWorkOrderCapabilityReasonMessage(
                record.capabilities?.push_outsource_material_return?.reason,
                t,
              )
            : undefined,
          onClick: () => {
            if (record && materialReturnAllowed) {
              handlePushToOutsourceReturn(record, 'outsource_material_return');
            }
          },
        },
        {
          key: 'push-product-return',
          label: t('app.kuaizhizao.warehouseInbound.pull.outsourceType.productReturn'),
          disabled: !record || !productReturnAllowed,
          title: record && !productReturnAllowed
            ? outsourceWorkOrderCapabilityReasonMessage(
                record.capabilities?.push_outsource_product_return?.reason,
                t,
              )
            : undefined,
          onClick: () => {
            if (record && productReturnAllowed) {
              handlePushToOutsourceReturn(record, 'outsource_product_return');
            }
          },
        },
      ]);
  };

  const toolbarPushMenuItems = buildOutsourcePushMenuItems(selectedOwoForToolbar);
  const detailPushMenuItems = buildOutsourcePushMenuItems(workOrderDetail);

  const outsourcePushBlockedReason = useCallback(
    (record: OutsourceWorkOrder | null) => {
      if (!record) return undefined;
      const allowed = [
        record.capabilities?.push_outsource_issue,
        record.capabilities?.push_outsource_receipt,
        record.capabilities?.push_outsource_material_return,
        record.capabilities?.push_outsource_product_return,
      ];
      if (allowed.some((cap) => cap?.allowed === true)) return undefined;
      return (
        outsourceWorkOrderCapabilityReasonMessage(
          allowed.map((cap) => cap?.reason).find((reason) => !!reason),
          t,
        ) || t('components.uniPush.disabled.unavailable')
      );
    },
    [t],
  );

  const toolbarPushDisabledReason = useMemo(() => {
    const base = buildUniPushToolbarDisabledReason(t, {
      selectedCount: selectedRowKeys.length,
      hasSelectedRecord: !!selectedOwoForToolbar,
    });
    if (base) return base;
    return outsourcePushBlockedReason(selectedOwoForToolbar);
  }, [outsourcePushBlockedReason, selectedOwoForToolbar, selectedRowKeys.length, t]);

  const renderOwoRowActionNodes = (record: OutsourceWorkOrder): React.ReactNode[] => {
    const nodes: React.ReactNode[] = [];
    nodes.push(
      <Button {...rowActionKind('read')}
        key="detail"
        type="link"
        size="small"
        icon={<EyeOutlined />}
        onClick={(e) => {
          e.stopPropagation();
          void handleDetail(record);
        }}
      >
        {t('common.detail')}
      </Button>
    );
    nodes.push(
      <Button {...rowActionKind('update')}
        key="edit"
        type="link"
        size="small"
        icon={<EditOutlined />}
        disabled={record.status === 'completed' || record.status === 'cancelled'}
        onClick={(e) => {
          e.stopPropagation();
          void handleEdit(record);
        }}
      >
        {t('common.edit')}
      </Button>
    );
    if (record.status === 'draft') {
      nodes.push(
        <Button
          {...rowActionKind('submit')}
          key="release"
          type="link"
          size="small"
          icon={<SendOutlined />}
          onClick={(e) => {
            e.stopPropagation();
            void handleRelease(record);
          }}
        >
          {t('app.kuaizhizao.outsourceWorkOrder.actionRelease')}
        </Button>,
      );
    }
    if (record.capabilities?.cancel?.allowed === true) {
      nodes.push(
        <Button
          {...rowActionKind('revoke')}
          key="cancel"
          type="link"
          size="small"
          danger
          icon={<CloseCircleOutlined />}
          onClick={(e) => {
            e.stopPropagation();
            handleCancel(record);
          }}
        >
          {t('common.cancel')}
        </Button>,
      );
    }
    if (record.capabilities?.close?.allowed === true) {
      nodes.push(
        <Button
          {...rowActionKind('approve')}
          key="close"
          type="link"
          size="small"
          icon={<StopOutlined />}
          onClick={(e) => {
            e.stopPropagation();
            openCloseModal(record);
          }}
        >
          {t('app.kuaizhizao.outsourceWorkOrder.actionClose')}
        </Button>,
      );
    }
    if (canPrintRecord(record)) {
      nodes.push(
        <Button
          {...rowActionKind('print')}
          key="print"
          type="link"
          size="small"
          icon={<PrinterOutlined />}
          onClick={(e) => {
            e.stopPropagation();
            handlePrint(record);
          }}
        >
          {t('components.uniAction.print')}
        </Button>,
      );
    }
    return nodes;
  };

  const owoCustomFieldColumns = generateOwoCustomFieldColumns();
  const outsourceWorkOrderLifecycleValueEnum = useMemo(
    () => buildOutsourceWorkOrderLifecycleValueEnum(t),
    [t],
  );
  const supplierSearchValueEnum = useMemo(
    () =>
      Object.fromEntries(
        supplierList.map((s: { id: number; name?: string; code?: string }) => [
          String(s.id),
          { text: s.name || s.code || String(s.id) },
        ]),
      ),
    [supplierList],
  );

  const columns: ProColumns<OutsourceWorkOrder>[] = useMemo(
    () => alignProColumns<OutsourceWorkOrder>([
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colPlannedStart'),
        dataIndex: 'planned_start_date_range',
        valueType: 'dateRange',
        hideInTable: true,
        hideInSearch: false,
        fieldProps: {
          placeholder: [t('app.kuaizhizao.quotation.dateRangeStart'), t('app.kuaizhizao.quotation.dateRangeEnd')],
        },
        formItemProps: formDateRangeFormItemProps,
      },
      {
        title: t('common.createdAt'),
        dataIndex: 'created_at_range',
        valueType: 'dateRange',
        hideInTable: true,
        hideInSearch: false,
        fieldProps: {
          placeholder: [t('app.kuaizhizao.quotation.dateRangeStart'), t('app.kuaizhizao.quotation.dateRangeEnd')],
        },
        formItemProps: formDateRangeFormItemProps,
      },
      {
        title: t('app.kuaizhizao.outsourceHeader.orderDate'),
        dataIndex: 'order_date_range',
        valueType: 'dateRange',
        hideInTable: true,
        hideInSearch: false,
        fieldProps: {
          placeholder: [t('app.kuaizhizao.quotation.dateRangeStart'), t('app.kuaizhizao.quotation.dateRangeEnd')],
        },
        formItemProps: formDateRangeFormItemProps,
      },
      {
        title: t('app.kuaizhizao.outsourceHeader.customer'),
        dataIndex: 'customer_name',
        hideInTable: true,
        hideInSearch: false,
      },
      {
        title: t('app.kuaizhizao.outsourceHeader.salesOrder'),
        dataIndex: 'sales_order_code',
        hideInTable: true,
        hideInSearch: false,
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colCode'),
        key: 'code',
        dataIndex: 'code',
        width: 196,
        minWidth: 196,
        uniTableKeepWidth: true,
        resizable: false,
        ellipsis: false,
        fixed: 'left',
        sorter: true,
        hideInSearch: false,
        render: (_, r) => String(r.code ?? '').trim() || null,
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colName'),
        dataIndex: 'name',
        width: 200,
        ellipsis: true,
        sorter: true,
        hideInTable: true,
        hideInSearch: false,
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colProductCode'),
        key: 'owo_product_code',
        dataIndex: 'product_code',
        width: 160,
        minWidth: 160,
        uniTableKeepWidth: true,
        resizable: false,
        ellipsis: true,
        sorter: true,
        hideInSearch: true,
        render: (_, record) => String(record.productCode || record.product_code || '').trim() || null,
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colProductName'),
        key: 'owo_product_name',
        dataIndex: 'product_name',
        width: 180,
        minWidth: 180,
        uniTableKeepWidth: true,
        resizable: false,
        ellipsis: true,
        sorter: true,
        hideInSearch: false,
        render: (_, record) => String(record.productName || record.product_name || '').trim() || null,
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colSupplier'),
        key: 'supplier_name',
        dataIndex: 'supplier_name',
        minWidth: 160,
        uniTableRemainderFlex: true,
        resizable: false,
        ellipsis: true,
        hideInSearch: true,
        render: (_, record) => String(record.supplierName || record.supplier_name || '').trim() || null,
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colSupplier'),
        dataIndex: 'supplier_id',
        width: 150,
        ellipsis: true,
        hideInTable: true,
        hideInSearch: false,
        valueType: 'select',
        valueEnum: supplierSearchValueEnum,
      },
      {
        // 需求计算生成的委外工单随需求行所属的销售订单带出（手工建单的为空）
        title: t('app.kuaizhizao.outsourceHeader.customer'),
        dataIndex: 'customer_name',
        width: 150,
        ellipsis: true,
        hideInSearch: true,
        render: (_, record) => owoText(record.customer_name),
      },
      {
        title: t('app.kuaizhizao.outsourceHeader.supplierContact'),
        dataIndex: 'supplier_contact',
        width: 100,
        ellipsis: true,
        hideInSearch: true,
        render: (_, record) => owoText(record.supplier_contact),
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colOperation'),
        dataIndex: 'outsource_operation',
        width: 150,
        ellipsis: true,
        sorter: true,
        hideInTable: true,
        hideInSearch: true,
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colQuantity'),
        dataIndex: 'quantity',
        width: 100,
        minWidth: 100,
        uniTableKeepWidth: true,
        resizable: false,
        sorter: true,
        hideInSearch: true,
        render: (_, record) => (formatQuantity(record.quantity)),
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colUnitPrice'),
        dataIndex: 'unit_price',
        width: 100,
        minWidth: 100,
        uniTableKeepWidth: true,
        resizable: false,
        sorter: true,
        hideInSearch: true,
        render: (_, record) => {
          const price = record.unitPrice || record.unit_price;
          return price != null && !(typeof price === 'string' && price === '') ? (
            <AmountDisplay resource={OO} fieldName="unit_price" value={Number(price)} />
          ) : (
            '-'
          );
        },
      },
      {
        // 没填税率的单据不拆未税金额 / 税额（建单口径），三列显示「-」
        title: t('app.kuaizhizao.outsourceHeader.taxRate'),
        dataIndex: 'tax_rate',
        width: 80,
        minWidth: 80,
        uniTableKeepWidth: true,
        resizable: false,
        hideInSearch: true,
        render: (_, record) => (record.tax_rate == null ? '-' : `${Number(record.tax_rate)}%`),
      },
      {
        title: t('app.kuaizhizao.outsourceHeader.netAmount'),
        dataIndex: 'net_amount',
        width: 110,
        minWidth: 110,
        uniTableKeepWidth: true,
        resizable: false,
        hideInSearch: true,
        render: (_, record) =>
          record.net_amount == null ? (
            '-'
          ) : (
            <AmountDisplay resource={OO} fieldName="net_amount" value={Number(record.net_amount)} />
          ),
      },
      {
        title: t('app.kuaizhizao.outsourceHeader.taxAmount'),
        dataIndex: 'tax_amount',
        width: 100,
        minWidth: 100,
        uniTableKeepWidth: true,
        resizable: false,
        hideInSearch: true,
        render: (_, record) =>
          record.tax_amount == null ? (
            '-'
          ) : (
            <AmountDisplay resource={OO} fieldName="tax_amount" value={Number(record.tax_amount)} />
          ),
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colTotalAmount'),
        dataIndex: 'total_amount',
        width: 120,
        minWidth: 120,
        uniTableKeepWidth: true,
        resizable: false,
        sorter: true,
        hideInSearch: true,
        render: (_, record) => {
          const amount = record.totalAmount || record.total_amount;
          return amount != null && !(typeof amount === 'string' && amount === '') ? (
            <AmountDisplay resource={OO} fieldName="total_amount" value={Number(amount)} />
          ) : (
            '-'
          );
        },
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colPriority'),
        dataIndex: 'priority',
        width: 100,
        minWidth: 100,
        uniTableKeepWidth: true,
        resizable: false,
        hideInSearch: false,
        valueType: 'select',
        valueEnum: prioritySearchValueEnum,
        render: (_, record) => getOwoPriorityTag(record.priority),
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colIssuedQty'),
        dataIndex: ['issuedQuantity', 'issued_quantity'],
        width: 100,
        minWidth: 100,
        uniTableKeepWidth: true,
        resizable: false,
        render: (_, record) => {
          const qty = record.issuedQuantity || record.issued_quantity;
          return formatQuantity(qty);
        },
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colReceivedQty'),
        dataIndex: ['receivedQuantity', 'received_quantity'],
        width: 100,
        minWidth: 100,
        uniTableKeepWidth: true,
        resizable: false,
        render: (_, record) => {
          const qty = record.receivedQuantity || record.received_quantity;
          return formatQuantity(qty);
        },
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colQualifiedQty'),
        dataIndex: ['qualifiedQuantity', 'qualified_quantity'],
        width: 100,
        minWidth: 100,
        uniTableKeepWidth: true,
        resizable: false,
        render: (_, record) => {
          const qty = record.qualifiedQuantity || record.qualified_quantity;
          return formatQuantity(qty);
        },
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colPlannedStart'),
        key: 'planned_start_date',
        dataIndex: 'planned_start_date',
        width: 200,
        minWidth: 200,
        uniTableKeepWidth: true,
        resizable: false,
        sorter: true,
        hideInSearch: true,
        render: (_, record) => {
          const start = record.plannedStartDate || record.planned_start_date;
          return start ? formatDateTime(start, 'YYYY-MM-DD HH:mm:ss') : null;
        },
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.colPlannedEnd'),
        key: 'planned_end_date',
        dataIndex: 'planned_end_date',
        width: 200,
        minWidth: 200,
        uniTableKeepWidth: true,
        resizable: false,
        hideInSearch: true,
        render: (_, record) => {
          const end = record.plannedEndDate || record.planned_end_date;
          return end ? formatDateTime(end, 'YYYY-MM-DD HH:mm:ss') : null;
        },
      },
      {
        title: t('app.kuaizhizao.outsourceHeader.orderDate'),
        dataIndex: 'order_date',
        width: 110,
        minWidth: 110,
        uniTableKeepWidth: true,
        resizable: false,
        sorter: true,
        hideInSearch: true,
        render: (_, record) => owoDateText(record.order_date),
      },
      {
        title: t('app.kuaizhizao.outsourceHeader.requiredDate'),
        dataIndex: 'required_date',
        width: 110,
        minWidth: 110,
        uniTableKeepWidth: true,
        resizable: false,
        sorter: true,
        hideInSearch: true,
        render: (_, record) => owoDateText(record.required_date),
      },
      {
        title: t('field.document.department'),
        dataIndex: 'department_name',
        width: 120,
        ellipsis: true,
        hideInSearch: true,
        render: (_, record) => owoText(record.department_name),
      },
      {
        title: t('app.kuaizhizao.outsourceHeader.salesOrder'),
        dataIndex: 'sales_order_code',
        width: 150,
        ellipsis: true,
        hideInSearch: true,
        render: (_, record) => owoText(record.sales_order_code),
      },
      {
        title: t('app.kuaizhizao.salesManagement.pushProgress.title'),
        dataIndex: 'downstream_push_progress',
        ...DOCUMENT_PROGRESS_COLUMN_DEFAULTS,
        render: (_, record) => {
          const percent = outsourceWorkOrderPushPercent(record);
          return (
            <DocumentPushProgressBar
              percent={percent}
              tooltip={t('app.kuaizhizao.salesManagement.pushProgress.percentOnly', {
                percent: Math.round(percent),
              })}
            />
          );
        },
      },
      ...buildDocumentAuditColumns<OutsourceWorkOrder>(t),
      withColumnHeaderFilters(
        {
          title: t('app.kuaizhizao.outsourceWorkOrder.colLifecycle'),
          // 搜索仍绑 status；key 声明列身份，UniTable 据此给出与审核状态列一致的宽度与对齐
          key: 'lifecycle',
          dataIndex: 'status',
          fixed: 'right',
          hideInSearch: false,
          valueType: 'select',
          valueEnum: outsourceWorkOrderLifecycleValueEnum,
          render: (_, record) => {
            const lifecycle = getOutsourceWorkOrderLifecycle(record as Record<string, unknown>);
            return (
              <UniLifecycle
                percent={lifecycle.percent}
                stageName={lifecycle.stageName}
                status={lifecycle.status}
                subStages={lifecycle.subStages}
                showLabel
                size="small"
                showCircleTooltip={false}
              />
            );
          },
        },
        outsourceWorkOrderLifecycleValueEnum,
        { filterMultiple: true },
      ),
      ...owoCustomFieldColumns,
      {
        title: t('common.actions'),
        key: 'option',
        fixed: 'right',
        hideInSearch: true,
        render: (_, record) => renderOwoRowActionNodes(record),
      },
    ], SALES_DOC_LIST_FIELD_RANK),
    [getOwoPriorityTag, owoCustomFieldColumns, outsourceWorkOrderLifecycleValueEnum, prioritySearchValueEnum, supplierSearchValueEnum, t],
  );

  const handleWorkOrderListRequest = async (
    params: any,
    sort: Record<string, 'ascend' | 'descend' | null>,
    filter: Record<string, React.ReactText[] | null>,
    searchFormValues?: Record<string, unknown>,
    meta?: UniTableRequestMeta,
  ) => {
    try {
      const headerStatuses = pickProTableFilterValues(filter, 'status');
      const mergedSearch = {
        ...(searchFormValues ?? {}),
        ...(headerStatuses.length === 1 ? { status: headerStatuses[0] } : {}),
      };
      lastListSearchRef.current = mergedSearch as Record<string, unknown>;
      const apiParams = resolveOutsourceWorkOrderListApiParams(params, sort, mergedSearch) as Parameters<
        typeof outsourceWorkOrderApi.list
      >[0];

      const response = await outsourceWorkOrderApi.list({
        ...apiParams,
        ...encodeSingleOrInQuery('status', headerStatuses),
      });
      const list = response.data ?? [];
      const enriched = meta?.purpose === 'prefetch'
        ? list
        : await enrichOwoRecordsWithCustomFields(list);
      return {
        data: enriched,
        success: response.success,
        total: response.total ?? 0,
      };
    } catch (error) {
      console.error('获取工单委外列表失败:', error);
      messageApi.error(t('app.kuaizhizao.outsourceWorkOrder.fetchListFailed'));
      return {
        data: [],
        success: false,
        total: 0,
      };
    }
  };

  const statCards: StatCard[] = useMemo(
    () => [
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.statTotal'),
        value: localStats?.total ?? '-',
        valueStyle: { color: token.colorPrimary },
        backgroundChart: <SimpleSparkline data={OWO_STAT_SPARK_1} color={token.colorPrimary} />,
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.statDraft'),
        value: localStats?.draft ?? '-',
        valueStyle: { color: token.colorWarning },
        backgroundChart: <SimpleSparkline data={OWO_STAT_SPARK_2} color={token.colorWarning} />,
      },
      {
        title: t('app.kuaizhizao.outsourceWorkOrder.statInProgress'),
        value: localStats?.inProgress ?? '-',
        valueStyle: { color: token.colorSuccess },
        backgroundChart: <SimpleSparkline data={OWO_STAT_SPARK_3} color={token.colorSuccess} />,
      },
    ],
    [localStats, t, token.colorPrimary, token.colorSuccess, token.colorWarning],
  );

  const timeconfigBasicItems0 = useDetailDrawerDescriptionItems(
    detailBaseColumns, workOrderDetail,
    'outsource_work_order',
  );

  const timeconfigBasicItems1 = useDetailDrawerDescriptionItems(
    [detailRemarksColumn], workOrderDetail,
    'outsource_work_order',
  );

  useSubmitShortcut(() => void formRef.current?.submit?.(), isFormPage);

  const outsourceWorkOrderFormPageHeader = (
    <>
      <Space align="center" size={8}>
        <Button
          type="text"
          icon={<ArrowLeftOutlined />}
          aria-label={t('common.back')}
          onClick={leaveOutsourceWorkOrderFormPage}
        />
        <Typography.Title level={4} style={DOCUMENT_DETAIL_PAGE_TITLE_STYLE}>
          {isCreatePage
            ? t('app.kuaizhizao.menu.outsource-management.outsource-work-orders.new')
            : t('app.kuaizhizao.menu.outsource-management.outsource-work-orders.edit')}
        </Typography.Title>
      </Space>
      <DocumentFormPageHeaderActions
        onCancel={leaveOutsourceWorkOrderFormPage}
        onSaveDraft={() => void formRef.current?.submit?.()}
        onPrimarySubmit={() => void formRef.current?.submit?.()}
        isCreatePage={isCreatePage}
        showSaveDraft={false}
        showCommitSubmit={false}
      />
    </>
  );

  const outsourceWorkOrderFormFields = (
    <>
      <CodeField
        pageCode="kuaizhizao-production-outsource-work-order"
        name="code"
        label={t('app.kuaizhizao.outsourceWorkOrder.fieldCode')}
        autoGenerateOnCreate={!isEdit}
        showGenerateButton={false}
        documentId={isEdit ? currentWorkOrder?.id : undefined}
        context={{}}
        colProps={{ span: 12 }}
      />
      <ProFormText
        name="name"
        label={t('app.kuaizhizao.outsourceWorkOrder.fieldName')}
        placeholder={t('app.kuaizhizao.outsourceWorkOrder.placeholderName')}
        disabled={isEdit}
        colProps={{ span: isEdit ? 24 : 12 }}
      />
      <FormModalGridBlock>
        <div className="uni-table-detail">
          <UniTableDetailHeader
            title={t('app.kuaizhizao.outsourceWorkOrder.productSectionTitle')}
            required
          />
        </div>
      </FormModalGridBlock>
      <ProFormSelect
        name="productId"
        label={t('app.kuaizhizao.outsourceWorkOrder.fieldProduct')}
        placeholder={t('app.kuaizhizao.outsourceWorkOrder.placeholderProduct')}
        rules={[{ required: true, message: t('app.kuaizhizao.outsourceWorkOrder.ruleSelectProduct') }]}
        colProps={{ span: 12 }}
        options={productList.map((product: any) => ({
          label: `${product.code || product.mainCode || ''} - ${product.name || ''}`.trim() || String(product.id),
          value: product.id,
        }))}
        fieldProps={{
          showSearch: true,
          allowClear: true,
          disabled: isEdit,
          optionFilterProp: 'label',
          onChange: (value) => void handleProductChange(value as number | undefined),
          style: { width: '100%' },
        }}
      />
      <ProFormSelect
        name="supplierId"
        label={t('app.kuaizhizao.outsourceWorkOrder.fieldSupplier')}
        placeholder={t('app.kuaizhizao.outsourceWorkOrder.placeholderSupplier')}
        rules={[{ required: true, message: t('app.kuaizhizao.outsourceWorkOrder.ruleSelectSupplier') }]}
        colProps={{ span: 12 }}
        options={supplierList.map((supplier: any) => ({
          label: `${supplier.code ?? supplier.supplier_code ?? ''} - ${supplier.name ?? supplier.supplier_name ?? ''}`.trim() || String(supplier.id),
          value: supplier.id,
        }))}
        fieldProps={{
          showSearch: true,
          allowClear: true,
          disabled: isEdit,
          optionFilterProp: 'label',
          style: { width: '100%' },
          onChange: (value: number | undefined) => {
            const sup = supplierList.find((s) => Number(s.id) === Number(value));
            void applyOwoSupplierFormFields((sup ?? null) as Record<string, unknown> | null);
          },
        }}
      />
      <OutsourceSupplierContactFields t={t} colProps={{ span: 12 }} />
      <ProFormSelect
        name="payable_recognition"
        label={t('field.document.ledgerRecognition')}
        colProps={{ span: 12 }}
        options={payableLedgerRecognitionOptions}
        initialValue={orgPayableDefault}
        rules={[{ required: true, message: t('field.document.ledgerRecognitionRequired') }]}
        fieldProps={{ style: { width: '100%' } }}
      />
      <OutsourceDepartmentField colProps={{ span: 12 }} />
      <OutsourceDateFields t={t} colProps={{ span: 12 }} withRequiredDate />
      {isEdit &&
      (owoText(currentWorkOrder?.sales_order_code) !== '-' || owoText(currentWorkOrder?.customer_name) !== '-') ? (
        // 来源销售订单与客户是建单时落的快照：整行只读展示
        <Col span={24}>
          <Form.Item label={t('app.kuaizhizao.outsourceHeader.salesOrder')}>
            <OutsourceReadonlyFieldBox>
              {[
                owoText(currentWorkOrder?.sales_order_code),
                owoText(currentWorkOrder?.customer_name) !== '-'
                  ? `${t('app.kuaizhizao.outsourceHeader.customer')}：${currentWorkOrder?.customer_name}`
                  : '',
                owoText(currentWorkOrder?.customer_order_no) !== '-'
                  ? `${t('app.kuaizhizao.outsourceHeader.customerOrderNo')}：${currentWorkOrder?.customer_order_no}`
                  : '',
                owoText(currentWorkOrder?.project_name) !== '-'
                  ? `${t('field.document.projectName')}：${currentWorkOrder?.project_name}`
                  : '',
              ]
                .filter(Boolean)
                .join(' · ')}
            </OutsourceReadonlyFieldBox>
          </Form.Item>
        </Col>
      ) : null}
      <OutsourcePriceFields colProps={{ span: 6 }} />
      {selectedMaterialSourceInfo ? (
        <Col span={24}>
          <div
            style={{
              padding: 12,
              marginBottom: 24,
              background: token.colorFillAlter,
              borderRadius: token.borderRadius,
              border: `1px solid ${token.colorBorderSecondary}`,
            }}
          >
            <div style={{ marginBottom: 8 }}>
              <span style={{ fontWeight: 600 }}>{t('app.kuaizhizao.outsourceWorkOrder.materialSourceType')}</span>
              <Tag color="cyan" style={{ marginInlineStart: 8 }}>
                {selectedMaterialSourceInfo.sourceTypeName ||
                  selectedMaterialSourceInfo.sourceType ||
                  t('app.kuaizhizao.outsourceWorkOrder.materialSourceNotConfigured')}
              </Tag>
            </div>
            {selectedMaterialSourceInfo.validationErrors &&
            selectedMaterialSourceInfo.validationErrors.length > 0
              ? selectedMaterialSourceInfo.validationErrors.map((err, index) => (
                  <div key={index} style={{ color: token.colorError, marginBottom: 4 }}>
                    {'\u00D7 '}
                    {err}
                  </div>
                ))
              : null}
            {selectedMaterialSourceInfo.canCreateWorkOrder === false ? (
              <div style={{ marginTop: 8, color: token.colorError, fontWeight: 600 }}>
                {t('app.kuaizhizao.outsourceWorkOrder.materialSourceNotAllowedHint')}
              </div>
            ) : null}
            {selectedMaterialSourceInfo.canCreateWorkOrder ? (
              <div style={{ marginTop: 8, color: token.colorSuccess }}>
                {t('app.kuaizhizao.outsourceWorkOrder.materialSourceValidationPass')}
                {selectedMaterialSourceInfo.supplierName ? (
                  <span style={{ marginInlineStart: 16 }}>
                    {t('app.kuaizhizao.outsourceWorkOrder.defaultSupplier')}
                    {selectedMaterialSourceInfo.supplierName}
                  </span>
                ) : null}
                {selectedMaterialSourceInfo.outsourceOperation ? (
                  <span style={{ marginInlineStart: 16 }}>
                    {t('app.kuaizhizao.outsourceWorkOrder.outsourceOperationLabel')}
                    {selectedMaterialSourceInfo.outsourceOperationName ||
                      selectedMaterialSourceInfo.outsourceOperation}
                  </span>
                ) : null}
                {selectedMaterialSourceInfo.unitPrice != null ? (
                  <span style={{ marginInlineStart: 16 }}>
                    {t('app.kuaizhizao.outsourceWorkOrder.fieldUnitPrice')}：
                    <AmountDisplay
                      resource={OO}
                      fieldName="unit_price"
                      value={Number(selectedMaterialSourceInfo.unitPrice)}
                    />
                  </span>
                ) : null}
              </div>
            ) : null}
          </div>
        </Col>
      ) : null}
      <ProFormDigit
        name="quantity"
        label={t('app.kuaizhizao.outsourceWorkOrder.fieldQuantity')}
        placeholder={t('app.kuaizhizao.outsourceWorkOrder.placeholderQuantity')}
        min={0}
        precision={quantityDecimals}
        rules={[{ required: true, message: t('app.kuaizhizao.outsourceWorkOrder.ruleEnterQuantity') }]}
        fieldProps={{ style: { width: '100%' } }}
        colProps={{ span: 6 }}
      />
      <ProFormDigit
        name="unitPrice"
        label={t('app.kuaizhizao.outsourceWorkOrder.fieldUnitPrice')}
        placeholder={t('app.kuaizhizao.outsourceWorkOrder.placeholderUnitPrice')}
        min={0}
        precision={priceDecimals}
        fieldProps={{ style: { width: '100%' } }}
        colProps={{ span: 6 }}
      />
      <Col span={6}>
        <Form.Item label={t('app.kuaizhizao.outsourceWorkOrder.fieldTotalAmount')}>
          <OutsourceTotalAmountReadonly />
        </Form.Item>
      </Col>
      <ProFormSelect
        name="priority"
        label={t('app.kuaizhizao.outsourceWorkOrder.fieldPriority')}
        initialValue="normal"
        placeholder={t('app.kuaizhizao.outsourceWorkOrder.placeholderPriority')}
        colProps={{ span: 6 }}
        options={priorityOptions}
        fieldProps={{
          showSearch: true,
          allowClear: true,
          loading: priorityLoading,
          optionFilterProp: 'label',
          style: { width: '100%' },
        }}
      />
      <OutsourceTaxAmountFields resource={OO} quantityName="quantity" unitPriceName="unitPrice" colProps={{ span: 12 }} />
      <ProFormDatePicker
        name="plannedStartDate"
        label={t('app.kuaizhizao.outsourceWorkOrder.fieldPlannedStart')}
        placeholder={t('app.kuaizhizao.outsourceWorkOrder.placeholderPlannedStart')}
        formItemProps={formDateFormItemProps}
        fieldProps={{ style: { width: '100%' } }}
        colProps={{ span: 12 }}
      />
      <ProFormDatePicker
        name="plannedEndDate"
        label={t('app.kuaizhizao.outsourceWorkOrder.fieldPlannedEnd')}
        placeholder={t('app.kuaizhizao.outsourceWorkOrder.placeholderPlannedEnd')}
        formItemProps={formDateFormItemProps}
        fieldProps={buildFutureDateShortcutFieldProps({
          getForm: () => formRef.current,
          fieldName: 'plannedEndDate',
          baseFieldName: 'plannedStartDate',
          t,
          fieldProps: { style: { width: '100%' } },
        })}
        colProps={{ span: 12 }}
      />
      <CustomFieldsFormSection
        customFields={owoFormCustomFields}
        customFieldValues={owoFormCustomFieldValues}
        gridColumns={2}
      />
      <DocumentAttachmentsField category="outsource_work_order_attachments" />
      <ProFormTextArea
        name="remarks"
        label={t('common.remark')}
        placeholder={t('app.kuaizhizao.outsourceWorkOrder.placeholderRemarks')}
        fieldProps={{ rows: 4 }}
        colProps={{ span: 24 }}
      />
    </>
  );

  return (
    <>
      {!isFormPage ? (
      <ListPageTemplate statCards={statCards}>
        <UniTable<OutsourceWorkOrder>
          headerTitle={t('app.kuaizhizao.outsourceWorkOrder.title')}
        viewTypes={['table', 'help']}
          helpViewConfig={buildDocumentListHelpViewConfig(DOCUMENT_LIST_HELP_KEYS.outsourceWorkOrder)}
          columnPersistenceId="apps.kuaizhizao.pages.outsource-management.outsource-work-orders-width-v2"
          actionRef={actionRef}
          rowKey="id"
          columns={columns}
          showAdvancedSearch={true}
          skipFuzzyPinyinClientFilter
          pinnedTabsField="status"
          pinnedTabsValueEnum={outsourceWorkOrderLifecycleValueEnum}
          request={handleWorkOrderListRequest}
          enableRowSelection={true}
          selectedRowKeys={selectedRowKeys}
          onRowSelectionChange={setSelectedRowKeys}
          onTableDataChange={(rows) => {
            tableRowsRef.current = rows;
          }}
        showCreateButton={true}
          createButtonText={createButtonLabel}
          onCreate={handleCreate}
          toolBarRender={() => [
            <UniPushToolbarButton
              key={`outsource-work-order-push-${selectedOwoForToolbar?.id ?? 'none'}`}
              menuItems={toolbarPushMenuItems}
              disabled={selectedRowKeys.length !== 1 || !selectedOwoForToolbar}
              disabledReason={toolbarPushDisabledReason}
              sourceDocument={
                selectedOwoForToolbar?.id
                  ? { type: 'outsource_work_order', id: Number(selectedOwoForToolbar.id) }
                  : null
              }
              pushTargets={{
                'push-outbound': 'outsource_issue',
                'push-inbound': 'outsource_receipt',
                'push-material-return': 'outsource_material_return',
                'push-product-return': 'outsource_product_return',
              }}
            />,
          ]}
          showDeleteButton={true}
          deleteButtonText={t('common.delete')}
          onDelete={handleDelete}
          deleteConfirmTitle={(count) => t('app.kuaizhizao.outsourceWorkOrder.confirmBatchDelete', { count })}

          showPrintButton={outsourceWorkOrderPerms.canPrint}
          printAllowBatchSelection
          printButtonText={t('components.uniAction.print')}
          onPrint={(keys) => {
            void handleToolbarPrint(keys);
          }}
        />
      </ListPageTemplate>
      ) : null}

      {isFormPage ? (
        <DocumentFormPageLayout header={outsourceWorkOrderFormPageHeader}>
          <Spin spinning={formPageLoading}>
            <div className="form-modal-content-inner">
              <ProForm
                formRef={formRef}
                grid
                submitter={false}
                onFinish={handleSubmit}
                onFinishFailed={({ errorFields }) => {
                  const first = errorFields?.[0];
                  const errText = first?.errors?.filter(Boolean)[0];
                  messageApi.error(
                    errText || t('components.layoutTemplates.formModal.checkFormHint'),
                  );
                }}
                scrollToFirstError={{ behavior: 'smooth', block: 'center' }}
                layout="vertical"
              >
                {outsourceWorkOrderFormFields}
              </ProForm>
            </div>
          </Spin>
        </DocumentFormPageLayout>
      ) : null}

      {!isFormPage ? (
      <>
      <DetailDrawerTemplate
        title={`${t('app.kuaizhizao.outsourceWorkOrder.detailTitle')}${workOrderDetail?.code ? ` - ${workOrderDetail.code}` : ''}`}
        open={drawerVisible}
        zIndex={outsourceWorkOrderDetailDrawerZIndex}
        onClose={() => {
          setDrawerVisible(false);
          setWorkOrderDetail(null);
          resetOwoDetailFieldValues();
        }}
        size={DRAWER_CONFIG.HALF_WIDTH}
        extra={
          workOrderDetail ? (
            <Space>
              {workOrderDetail.status === 'draft' ? (
                <Button type="primary" icon={<SendOutlined />} onClick={() => void handleRelease(workOrderDetail)}>
                  {t('app.kuaizhizao.outsourceWorkOrder.actionRelease')}
                </Button>
              ) : null}
              {workOrderDetail.capabilities?.cancel?.allowed === true ? (
                <ActionConfirmPopconfirm title={t('common.cancel')} description={t('app.kuaizhizao.outsourceWorkOrder.confirmCancel')} okType="danger" onConfirm={() => executeCancel(workOrderDetail)}>
              <Button danger icon={<CloseCircleOutlined />} onClick={(e) => e.stopPropagation()}>
                  {t('common.cancel')}
                </Button>
            </ActionConfirmPopconfirm>
              ) : null}
              {workOrderDetail.capabilities?.close?.allowed === true ? (
                <Button icon={<StopOutlined />} onClick={() => openCloseModal(workOrderDetail)}>
                  {t('app.kuaizhizao.outsourceWorkOrder.actionClose')}
                </Button>
              ) : null}
              {canPrintRecord(workOrderDetail) ? (
                <Button icon={<PrinterOutlined />} onClick={() => handlePrint(workOrderDetail)}>
                  {t('components.uniAction.print')}
                </Button>
              ) : null}
            </Space>
          ) : null
        }
        footer={
          workOrderDetail?.id ? (
            <UniPushToolbarButton
              menuItems={detailPushMenuItems}
              disabledReason={outsourcePushBlockedReason(workOrderDetail)}
              sourceDocument={{ type: 'outsource_work_order', id: Number(workOrderDetail.id) }}
              pushTargets={{
                'push-outbound': 'outsource_issue',
                'push-inbound': 'outsource_receipt',
                'push-material-return': 'outsource_material_return',
                'push-product-return': 'outsource_product_return',
              }}
            />
          ) : null
        }
        collaborationTitleSuffix={
          workOrderDetail && owoShowNextInTitle ? (
            <Typography.Text type="secondary" style={{ fontSize: 13, fontWeight: 400 }}>
              {t('common.next')}：
              {owoNextSteps!.join(t('components.uniLifecycle.nextStepSeparator'))}
            </Typography.Text>
          ) : undefined
        }
        collaborationAuditRecord={workOrderDetail as AuditPhaseRecord | null}
        basic={
          workOrderDetail ? (
            <>
              <Descriptions
                column={3}
                size="small"
                items={timeconfigBasicItems0}
              />
              {hasCustomFieldsDetailContent(owoListCustomFields, owoDetailCustomFieldValues) ? (
                <div style={{ marginTop: 16 }}>
                  <CustomFieldsDetailSection
                    customFields={owoListCustomFields}
                    customFieldValues={owoDetailCustomFieldValues}
                  />
                </div>
              ) : null}
              <Descriptions
                column={3}
                size="small"
                style={{ marginTop: 16 }}
                items={timeconfigBasicItems1}
              />
            </>
          ) : undefined
        }
        collaboration={
          workOrderDetail && (owoDetailLifecycle?.mainStages ?? []).length > 0 ? (
            <UniLifecycleStepper
              steps={owoDetailLifecycle!.mainStages ?? []}
              status={owoDetailLifecycle!.status}
              showLabels
              nextStepSuggestions={owoDetailLifecycle!.nextStepSuggestions}
              hideNextStepSuggestions={owoShowNextInTitle}
            />
          ) : null
        }
        lines={
          workOrderDetail ? (
            <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={t('app.kuaizhizao.outsourceWorkOrder.noLineItems')} />
          ) : undefined
        }
        timeline={
          workOrderDetail ? (
            outsourceWorkOrderTracking.data && !outsourceWorkOrderTracking.loading ? (
              <DocumentTrackingTimelineBody data={outsourceWorkOrderTracking.data} />
            ) : outsourceWorkOrderTracking.error ? (
              <Typography.Text type="danger">{outsourceWorkOrderTracking.error}</Typography.Text>
            ) : !outsourceWorkOrderTracking.loading ? (
              <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={t('components.documentTrackingPanel.noOperations')} />
            ) : null
          ) : undefined
        }
        traceDocument={
          workOrderDetail?.id != null
            ? {
                documentType: 'outsource_work_order',
                documentId: workOrderDetail.id,
                selfDocumentId: workOrderDetail.id,
                renderBriefActions: (doc) => (
                  <WarehouseTraceBriefPrimaryActions
                    doc={doc}
                    t={t}
                    navigate={navigate}
                    closeDrawer={() => {
                      setDrawerVisible(false);
                      setWorkOrderDetail(null);
                    }}
                  />
                ),
              }
            : undefined
        }
      />

      <Modal
        title={pushPreviewTitle}
        open={pushPreviewOpen}
        destroyOnHidden
        width={MODAL_CONFIG.EXTRA_LARGE_WIDTH}
        onCancel={resetPushPreview}
        okText={t('common.next')}
        cancelText={t('common.cancel')}
        onOk={() => handlePushPreviewConfirm()}
        okButtonProps={{
          disabled:
            pushPreviewLoading ||
            !pushPreviewData ||
            !!pushPreviewData?.has_blocking_issues ||
            ((pushPreviewData as PushPreviewResponse & { allow_manual_lines?: boolean }).allow_manual_lines ===
              false &&
              !(pushPreviewData?.items || []).some((row) => Number(row.max_push_quantity ?? 0) > 0)),
        }}
      >
        {pushPreviewLoading ? (
          <div style={{ minHeight: 120, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 12 }}>
            <Spin />
            <div style={{ color: 'var(--ant-color-primary)' }}>{t('app.kuaizhizao.salesOrder.loadingPreview')}</div>
          </div>
        ) : pushPreviewData ? (
          <div>
            <p style={{ marginBottom: 12, fontWeight: 500 }}>{pushPreviewData.summary}</p>
            {pushPreviewData.blocking_reason ? (
              <Alert
                type={pushPreviewData.has_blocking_issues ? 'warning' : 'info'}
                showIcon
                style={{ marginBottom: 12 }}
                title={
                  outsourceWorkOrderCapabilityReasonMessage(pushPreviewData.blocking_reason, t) ||
                  pushPreviewData.blocking_reason
                }
              />
            ) : null}
            {pushPreviewData.items?.length > 0 ? (
              <Table
                size="small"
                dataSource={pushPreviewData.items}
                rowKey={(row) => String(row.item_id)}
                pagination={false}
                scroll={{ x: 960 }}
                rowSelection={{
                  selectedRowKeys: pushPreviewSelectedMaterialIds.map(String),
                  onChange: (keys) => setPushPreviewSelectedMaterialIds(keys.map((k) => Number(k))),
                  getCheckboxProps: (row) => ({
                    disabled: Number(row.max_push_quantity ?? 0) <= 0,
                  }),
                }}
                columns={[
                  { title: t('app.kuaizhizao.salesOrder.materialCode'), dataIndex: 'material_code', width: 130, ellipsis: true },
                  { title: t('app.kuaizhizao.salesOrder.materialName'), dataIndex: 'material_name', width: 160, ellipsis: true },
                  { title: t('common.quantity'), dataIndex: 'quantity', width: 90, align: 'right', render: formatQuantity },
                  {
                    title: t('app.kuaizhizao.warehouseOutbound.pull.colIssuedQty'),
                    dataIndex: 'pushed_quantity',
                    width: 90,
                    align: 'right',
                    render: formatQuantity,
                  },
                  {
                    title: t('app.kuaizhizao.warehouseOutbound.pull.colPendingIssue'),
                    dataIndex: 'max_push_quantity',
                    width: 90,
                    align: 'right',
                    render: formatQuantity,
                  },
                ]}
              />
            ) : (
              <Empty
                image={Empty.PRESENTED_IMAGE_SIMPLE}
                description={t('app.kuaizhizao.warehouseOutbound.pull.osPreviewNoLines')}
              />
            )}
            {pushPreviewData.tip ? (
              <Typography.Paragraph type="secondary" style={{ marginTop: 12, marginBottom: 0 }}>
                {pushPreviewData.tip}
              </Typography.Paragraph>
            ) : null}
          </div>
        ) : null}
      </Modal>

      <Modal
        title={t('app.kuaizhizao.outsourceWorkOrder.actionClose')}
        open={closeModalOpen}
        destroyOnHidden
        confirmLoading={closeSubmitting}
        okText={t('app.kuaizhizao.outsourceWorkOrder.actionClose')}
        cancelText={t('common.cancel')}
        onCancel={() => {
          if (closeSubmitting) return;
          setCloseModalOpen(false);
          setCloseModalRecord(null);
          setCloseReason('');
        }}
        onOk={() => void handleCloseConfirm()}
      >
        <Typography.Paragraph>{t('app.kuaizhizao.outsourceWorkOrder.confirmClose')}</Typography.Paragraph>
        <Input.TextArea
          rows={3}
          value={closeReason}
          onChange={(e) => setCloseReason(e.target.value)}
          placeholder={t('app.kuaizhizao.outsourceWorkOrder.closeReasonPlaceholder')}
        />
      </Modal>
      </>
      ) : null}
      {PrintModal}
    </>
  );
};

const OutsourceWorkOrdersPage: React.FC = () => {
  return <OutsourceWorkOrdersTable />;
};

export default OutsourceWorkOrdersPage;

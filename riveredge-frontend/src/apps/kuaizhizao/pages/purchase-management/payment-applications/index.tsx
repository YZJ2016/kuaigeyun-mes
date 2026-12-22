/**
 * 付款申请单
 */

import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import type { ActionType, ProColumns, ProFormInstance } from '@ant-design/pro-components';
import {
  ModalForm,
  ProForm,
  ProFormDatePicker,
  ProFormDependency,
  ProFormDigit,
  ProFormItem,
  ProFormSelect,
  ProFormSwitch,
  ProFormText,
  ProFormTextArea,
} from '@ant-design/pro-components';
import {
  App,
  Button,
  Col,
  Descriptions,
  Form,
  Input,
  InputNumber,
  Modal,
  Row,
  Select,
  Space,
  Spin,
  Table,
  Tabs,
  Typography,
} from 'antd';
import { ArrowLeftOutlined, PlusOutlined, PrinterOutlined } from '@ant-design/icons';
import { useLocation, useNavigate } from 'react-router-dom';
import type { TFunction } from 'i18next';
import { UniPullCreateToolbar } from '../../../../../components/uni-pull';
import { buildUniPushMenuItems, buildUniPushToolbarDisabledReason, UniPushToolbarButton } from '../../../../../components/uni-push';
import { useLinkedDocumentDetail } from '../../../../../components/linked-document-detail';
import {
  DOCUMENT_LINE_MATERIALS_COLUMN_WIDTH_FLAGS,
  DOCUMENT_LINE_MATERIALS_KEY,
  type DocumentLineMaterialPreviewItem,
  renderDocumentLineMaterialsPreview,
} from '../../../../../components/document-line-materials-preview';
import { resolveKuaizhizaoDocumentAction } from '../../../constants/documentActionRegistry';
import { usePaymentApplicationPullMenus } from './usePaymentApplicationPullMenus';
import {
  itemsCompatibleWithApplicationKind,
  usePaymentApplicationFormLinePull,
} from './usePaymentApplicationFormLinePull';
import { PaymentApplicationSupplierPayeeSection } from './PaymentApplicationSupplierPayeeSection';
import type { FormListFieldData } from 'antd/es/form/FormList';
import dayjs from '../../../../../config/dayjs';
import { useTranslation } from 'react-i18next';
import { rowActionKind } from '../../../../../components/uni-action';
import { ActionConfirmPopconfirm } from '../../../../../components/action-confirm';
import { UniTable } from '../../../../../components/uni-table';
import {
  ListPageTemplate,
  DetailDrawerTemplate,
  DetailDrawerLinesScroll,
  DRAWER_CONFIG,
  MODAL_CONFIG,
  DOCUMENT_DETAIL_PAGE_TITLE_STYLE,
  DocumentFormPageHeaderActions,
  DocumentFormPageLayout,
  DetailDrawerSection,
} from '../../../../../components/layout-templates';
import { DocumentDetailTableStyles } from '../../../components/document-detail-table/documentDetailTable';
import { SALES_FORM_ROW_GUTTER } from '../../sales-management/shared/salesFormLayout';
import { useLeaveFormTab } from '../../../../../components/uni-tabs/navigateClosingTab';
import { useSubmitShortcut } from '../../../../../hooks/useSubmitShortcut';
import {
  UniBatchMenuButton,
  UniCapabilityBatchButton,
  defaultAuditBatchAllowed,
  pickCapability,
  runCapabilityBatchLoop,
  useAuditBatchRunner,
  withDocumentSubmitCombinedItem,
  type AuditBatchAction,
  type UniBatchMenuItem,
} from '../../../../../components/uni-batch';
import { UniWorkflowActions } from '../../../../../components/uni-workflow-actions';
import { UniTableStackedPrimaryCell } from '../../../../../components/uni-table/stackedPrimaryColumn';
import DocumentAttachmentsField from '../../../components/DocumentAttachmentsField';
import {
  LedgerAccountFormFields,
} from '../../../../kuaicaiwu/components/LedgerAccountFormFields';
import {
  mapAttachmentsToUploadList,
  normalizeDocumentAttachments,
  openDocumentAttachment,
} from '../../../utils/documentAttachments';
import { renderDocumentStatusTag } from '../../../../../utils/documentLifecycleStatusTag';
import { MarkerTag } from '../../../../../constants/statusBadges';
import {
  UNI_TABLE_MARKER_BADGE_COLUMN_DEFAULTS,
  UNI_TABLE_PAYMENT_SETTLEMENT_COLUMN_DEFAULTS,
} from '../../../../../utils/uniTableLayoutColumns';
import { alignProColumns, SALES_DOC_LIST_FIELD_RANK } from '../../sales-management/shared/documentFieldAlignment';
import { createListAuditPhaseColumn } from '../../sales-management/shared/listAuditPhaseColumn';
import { buildDocumentAuditColumns } from '../../shared/documentAuditColumns';
import {
  financeDocCodePartnerSearchColumns,
  resolvePaymentApplicationListParams,
} from '../../../../kuaicaiwu/utils/financeListCore';
import {
  assertBankAccountForPaymentMethod,
  BANK_TRANSFER_PAYMENT_METHOD,
  filterBankAccountsForPaymentMethod,
  formatBankAccountOptionLabel,
  formatPaymentMethod,
  getPaymentMethodOptions,
  EMPLOYEE_ADVANCE_PAYMENT_METHOD,
  hidesSupplierPayeeAccount,
  isCashPaymentMethod,
  isEmployeeAdvancePaymentMethod,
  isNotePaymentMethod,
  isPrepaymentOffsetPaymentMethod,
} from '../../../../kuaicaiwu/utils/financeSharedOptions';
import { formatPayeeAccountFields } from '../../../utils/partnerPayeeAccounts';
import { PaymentAdvancePayeeField } from '../../../../kuaicaiwu/pages/finance-management/shared/PaymentAdvancePayeeField';
import { getDictionaryOptions } from '../../../../master-data/services/supply-chain';
import { ThemedSegmented } from '../../../../../components/themed-segmented';
import {
  referenceDisplayToIdOptions,
  searchReferenceDisplay,
} from '../../../../../utils/referenceDisplay';
import { useAuditRequired } from '../../../../../hooks/useAuditRequired';
import { getStatusLabel, isPendingReviewStatus } from '../../../constants/documentStatus';
import { useResourcePermissions } from '../../../../../hooks/useResourcePermissions';
import { useKuaizhizaoPrintModal } from '../../../hooks/useKuaizhizaoPrintModal';
import {
  formatCurrencyAmount,
  formatDateBySiteSetting,
  todaySiteDateString,
} from '../../../../../utils/format';
import {
  renderDocumentAmountDisplay,
  renderDocumentPartyNameDisplay,
} from '../../../utils/documentFieldDisplay';
import { getApiErrorMessage } from '../../../../../utils/errorHandler';
import { coerceFormDate, toApiDateString } from '../../../../../utils/formDate';
import { normalizeFormListItems } from '../../../../../utils/formListItems';
import { fetchAllListItems } from '../../../../../utils/fetchAllListPages';
import { capDocumentBatchPrintRows } from '../../../utils/documentBatchPrint';
import { downloadRecordsAsXlsx } from '../../../../../utils/exportRecordsXlsx';
import {
  KUAIZHIZAO_DOC_HOST,
  loadSupplierFormReferenceList,
} from '../../../../../utils/documentFormReferenceLoad';
import { UniTableDetail } from '../../../../../components/uni-table-detail';
import {
  canOpenLinkedDocumentDetail,
  normalizeLinkedDocumentType,
} from '../../../utils/linkedDocumentDetail';
import { bankAccountService, type BankAccount } from '../../../../kuaicaiwu/services/finance/bank-account';
import {
  listPaymentApplications,
  getPaymentApplication,
  createPaymentApplication,
  updatePaymentApplication,
  deletePaymentApplication,
  submitPaymentApplication,
  submitPaymentApplicationForReview,
  withdrawPaymentApplication,
  revokePaymentApplication,
  approvePaymentApplication,
  pushPaymentApplicationToPayment,
  listPayablesForPaymentApplication,
  previewPullPaymentApplicationFromPurchaseOrder,
  type PaymentApplication,
  type PaymentApplicationLine,
  type PaymentApplicationPurchaseOrderSource,
} from '../../../services/payment-application';
import { getPurchaseOrder } from '../../../services/purchase';
import {
  PurchaseDepartmentFormField,
  filterPurchaseDepartmentOptionsByMembershipUuids,
  resolveDepartmentOnPersonChange,
  resolvePurchaseDepartmentPayload,
  usePurchaseDepartmentOptions,
} from '../shared/PurchaseDepartmentFormField';
import { EquipmentPersonSelect } from '../../../components/EquipmentPersonSelect';
import { useCurrentUser } from '../../../../../hooks/useCurrentUser';
import { resolveUserDisplay } from '../../../../../services/user';
import { resolvePaymentApplicationSettlementDisplay } from './paymentApplicationListStatus';
import {
  fetchPayableLineMaterialPreviewItems,
  isPurchaseOrderSourceType,
  mapPurchaseOrderItemsToPreview,
  resolvePaymentApplicationLineMaterialPreview,
} from './paymentApplicationLineMaterialsPreview';
import {
  PaymentApplicationFormPayableMaterialPreviewsProvider,
  resolveFormPaymentApplicationLineRow,
  usePaymentApplicationPayableMaterialPreviewMap,
} from './PaymentApplicationFormPayableMaterialPreviews';
import { applyHeaderAmountToPrepaymentLines } from './paymentApplicationPrepaymentAllocation';

const RESOURCE = 'kuaizhizao:payment-application';

/** 搜索行钉住 Tab：审批阶段 + 付款状态 */
const PAYMENT_APPLICATION_PINNED_TABS_FIELDS = ['approvalPhase', 'paymentSettlement'] as const;
const PAYMENT_APPLICATION_LIST_PATH = '/apps/kuaizhizao/purchase-management/payment-applications';
const PAYMENT_APPLICATION_CREATE_PATH = `${PAYMENT_APPLICATION_LIST_PATH}/new`;
const paymentApplicationEditPath = (id: number) => `${PAYMENT_APPLICATION_LIST_PATH}/${id}/edit`;

/** 五等分单格；末行不足五项时不补空列、不拉宽 */
const paymentApplicationFifthCol = (_slotIndex: number) => ({
  flex: '0 0 20%',
  style: { minWidth: 0 },
});

/** 详情明细列宽：来源类型最长「其他费用支出」，来源单号按采购单号整段展示 */
const PAYMENT_APPLICATION_DETAIL_LINE_WIDTH = {
  lineNo: 56,
  sourceType: 128,
  sourceCode: 200,
  lineMaterials: 280,
  quantity: 120,
  taxRate: 72,
  payableCode: 188,
  requestAmount: 128,
  paidAmount: 128,
} as const;

const PAYMENT_APPLICATION_DETAIL_LINES_MIN_WIDTH = Object.values(
  PAYMENT_APPLICATION_DETAIL_LINE_WIDTH,
).reduce((sum, width) => sum + width, 0);

const PAYMENT_APP_SOURCE_TYPE_KEYS = [
  'payable',
  'purchase_order',
  'purchase_receipt',
  'other_expense',
  'document_reconciliation',
] as const;

function paymentApplicationSourceTypeLabel(t: TFunction, sourceType: string | undefined): string {
  const st = String(sourceType || '').trim();
  if (!st) return '—';
  if ((PAYMENT_APP_SOURCE_TYPE_KEYS as readonly string[]).includes(st)) {
    return t(`app.kuaizhizao.paymentApplication.sourceType.${st}`);
  }
  return st;
}

/** 采购订单预付等明细尚无应付单，后端不要求 payable_id */
function paymentApplicationLineNeedsPayable(
  lineKind: string | undefined,
  sourceType: string | undefined,
): boolean {
  if (String(lineKind || '').trim() === 'prepayment') return false;
  if (String(sourceType || '').trim() === 'purchase_order') return false;
  return true;
}

/** 表单结算类型仅暴露普通付款/预付款；其余头类型按普通付款编辑 */
function formApplicationKind(kind: unknown): 'goods' | 'prepayment' {
  return String(kind || '').trim() === 'prepayment' ? 'prepayment' : 'goods';
}

function lineKindFromApplicationKind(kind: unknown): 'goods' | 'prepayment' {
  return formApplicationKind(kind);
}

function sumPaymentApplicationFormLineAmounts(items: unknown): number {
  const rows = normalizeFormListItems<Record<string, unknown>>(items);
  return rows.reduce((acc, row) => {
    const amount = Number(row.requestAmount);
    return acc + (Number.isFinite(amount) ? amount : 0);
  }, 0);
}

function resolvePaymentApplicationHeaderRequestAmount(items: unknown): number | undefined {
  const rows = normalizeFormListItems<Record<string, unknown>>(items);
  if (!rows.length) {
    return undefined;
  }
  const sum = sumPaymentApplicationFormLineAmounts(items);
  return sum > 0 ? sum : undefined;
}

/** 明细变动后回写表头申请金额（只读展示），避免误触表头→明细分摊 */
function PaymentApplicationLineItemsHeaderSync({
  syncHeaderFromLines,
}: {
  syncHeaderFromLines: () => void;
}) {
  const items = Form.useWatch('items');
  useLayoutEffect(() => {
    syncHeaderFromLines();
  }, [items, syncHeaderFromLines]);
  return null;
}

function resolvePaymentApplicationFormLineOrderAmount(row: Record<string, unknown>): number {
  const amount = Number(row.sourceOrderAmount ?? 0);
  return Number.isFinite(amount) && amount > 0 ? amount : 0;
}

function isPrepaymentPurchaseOrderFormLine(
  row: Record<string, unknown>,
  applicationKind: unknown,
): boolean {
  return (
    formApplicationKind(applicationKind) === 'prepayment'
    && String(row.sourceType || '').trim() === 'purchase_order'
  );
}

async function buildPaymentApplicationEditFormItems(
  applicationKind: string,
  lines: PaymentApplicationLine[],
): Promise<Record<string, unknown>[]> {
  const kind = formApplicationKind(applicationKind);
  const baseRows = (lines ?? []).map((line) => ({
    lineKind: line.lineKind ?? 'goods',
    sourceType: line.sourceType || 'payable',
    sourceId: line.sourceId,
    sourceCode: line.sourceCode,
    payableId: line.payableId ?? (line.sourceType === 'payable' ? line.sourceId : undefined),
    payableCode: line.payableCode,
    maxRequestAmount: line.maxRequestAmount,
    requestAmount: line.requestAmount,
    materialName: line.materialName,
    materialSpec: line.materialSpec,
    quantity: line.quantity,
    materialUnit: line.materialUnit,
    sourceLineId: line.sourceLineId,
    taxRate: line.taxRate != null && Number(line.taxRate) >= 0 ? Number(line.taxRate) : undefined,
  }));
  if (kind !== 'prepayment') {
    return baseRows;
  }
  return Promise.all(
    baseRows.map(async (row) => {
      if (String(row.sourceType || '').trim() !== 'purchase_order' || !row.sourceId) {
        return row;
      }
      try {
        const preview = await previewPullPaymentApplicationFromPurchaseOrder(Number(row.sourceId));
        const sourceOrderAmount = Number(preview.source_order_amount ?? preview.sourceOrderAmount ?? 0);
        const maxRemaining = Number(preview.max_push_quantity ?? 0);
        return {
          ...row,
          sourceOrderAmount: sourceOrderAmount > 0 ? sourceOrderAmount : undefined,
          maxRequestAmount:
            maxRemaining > 0
              ? maxRemaining
              : row.maxRequestAmount,
        };
      } catch {
        return row;
      }
    }),
  );
}

/** 明细表 5 列业务字段 + 订单总金额 + 申请金额 + 操作列 */
const PAYMENT_APPLICATION_LINE_SUMMARY_LABEL_COL_SPAN = 5;
const PAYMENT_APPLICATION_LINE_ORDER_AMOUNT_COL_INDEX = 5;
const PAYMENT_APPLICATION_LINE_REQUEST_AMOUNT_COL_INDEX = 6;
const PAYMENT_APPLICATION_LINE_OP_COL_INDEX = 7;
const PAYMENT_APPLICATION_FORM_LINE_MATERIALS_WIDTH = 280;

function PaymentApplicationFormLineMaterialsCell({
  field,
  formRef,
}: {
  field: FormListFieldData;
  formRef: React.RefObject<ProFormInstance | undefined>;
}) {
  const { t } = useTranslation();
  const payablePreviewByPayableId = usePaymentApplicationPayableMaterialPreviewMap();
  return (
    <>
      <Form.Item name={[field.name, 'materialName']} hidden>
        <Input />
      </Form.Item>
      <Form.Item name={[field.name, 'materialSpec']} hidden>
        <Input />
      </Form.Item>
      <Form.Item name={[field.name, 'quantity']} hidden>
        <Input />
      </Form.Item>
      <Form.Item name={[field.name, 'materialUnit']} hidden>
        <Input />
      </Form.Item>
      <Form.Item name={[field.name, 'sourceLineId']} hidden>
        <Input />
      </Form.Item>
      <Form.Item shouldUpdate style={{ margin: 0 }}>
        {() => {
          const row = resolveFormPaymentApplicationLineRow(
            formRef.current?.getFieldValue('items'),
            field.name,
          );
          const preview = resolvePaymentApplicationLineMaterialPreview(row, {
            poPreviewByOrderId: {},
            payablePreviewByPayableId,
          });
          if (!preview.length) {
            return '—';
          }
          return renderDocumentLineMaterialsPreview(preview, t);
        }}
      </Form.Item>
    </>
  );
}

function PaymentApplicationLinesSummaryRow() {
  const { t } = useTranslation();
  const form = Form.useFormInstance();
  const items = Form.useWatch('items', form);
  const rows = normalizeFormListItems<Record<string, unknown>>(items);
  if (!rows.length) {
    return null;
  }
  const requestTotal = sumPaymentApplicationFormLineAmounts(items);
  const orderTotal = rows.reduce(
    (acc, row) => acc + resolvePaymentApplicationFormLineOrderAmount(row), 0,
  );
  return (
    <Table.Summary fixed>
      <Table.Summary.Row>
        <Table.Summary.Cell
          index={0}
          colSpan={PAYMENT_APPLICATION_LINE_SUMMARY_LABEL_COL_SPAN}
          align="left"
        >
          <span style={{ fontWeight: 600 }}>
            {t('app.kuaizhizao.paymentApplication.requestAmountTotal')}
          </span>
        </Table.Summary.Cell>
        <Table.Summary.Cell
          index={PAYMENT_APPLICATION_LINE_ORDER_AMOUNT_COL_INDEX}
          align="right"
          className="uni-detail-fixed-amount-summary"
        >
          <span style={{ fontWeight: 600, whiteSpace: 'nowrap' }}>
            {orderTotal > 0 ? formatCurrencyAmount(orderTotal) : '—'}
          </span>
        </Table.Summary.Cell>
        <Table.Summary.Cell
          index={PAYMENT_APPLICATION_LINE_REQUEST_AMOUNT_COL_INDEX}
          align="right"
          className="uni-detail-fixed-amount-summary"
        >
          <span style={{ fontWeight: 600, whiteSpace: 'nowrap' }}>
            {formatCurrencyAmount(requestTotal)}
          </span>
        </Table.Summary.Cell>
        <Table.Summary.Cell index={PAYMENT_APPLICATION_LINE_OP_COL_INDEX} className="uni-detail-fixed-op-summary" />
      </Table.Summary.Row>
    </Table.Summary>
  );
}

function resolvePaymentApplicationLinkedDocType(sourceType: string): string {
  const st = normalizeLinkedDocumentType(sourceType);
  if (st === 'purchase_order' || st === 'purchase_receipt') return st;
  return st;
}

function isBaseCurrency(currency: unknown): boolean {
  return String(currency ?? 'CNY').trim().toUpperCase() === 'CNY';
}

/** 付款账户标签：与付款单入账账户同一展示口径 */
function resolvePaymentApplicationBankAccountLabel(
  accounts: BankAccount[],
  id?: number | null,
): string {
  if (id == null) return '—';
  const account = accounts.find((a) => a.id === Number(id));
  return account ? formatBankAccountOptionLabel(account) : `#${id}`;
}

/** 付款账户：按付款方式过滤银行账户 / 库存现金；票据、预付抵扣没有出账账户 */
function PaymentApplicationBankAccountField({ accounts }: { accounts: BankAccount[] }) {
  const { t } = useTranslation();
  const form = ProForm.useFormInstance();
  const method = ProForm.useWatch('paymentMethod', form);
  const bankAccountId = ProForm.useWatch('bankAccountId', form);

  useEffect(() => {
    if (method == null || bankAccountId == null || bankAccountId === '') return;
    const validIds = new Set(
      filterBankAccountsForPaymentMethod(accounts, method).map((a) => a.id),
    );
    if (!validIds.has(Number(bankAccountId))) {
      form.setFieldValue('bankAccountId', undefined);
    }
  }, [accounts, bankAccountId, form, method]);

  return (
    <ProFormDependency name={['paymentMethod']}>
      {({ paymentMethod: currentMethod }) => {
        if (isNotePaymentMethod(currentMethod) || isPrepaymentOffsetPaymentMethod(currentMethod)) {
          return null;
        }
        const filtered = filterBankAccountsForPaymentMethod(accounts, currentMethod);
        const cash = isCashPaymentMethod(currentMethod);
        return (
          <ProFormSelect
            name="bankAccountId"
            label={t('app.kuaizhizao.paymentApplication.paymentAccount')}
            options={filtered.map((a) => ({ label: formatBankAccountOptionLabel(a), value: a.id }))}
            placeholder={
              filtered.length === 0
                ? cash
                  ? t('app.kuaicaiwu.common.noCashAccountHint')
                  : t('app.kuaicaiwu.common.noBankAccountHint')
                : undefined
            }
            showSearch
            allowClear
            fieldProps={{ optionFilterProp: 'label', optionLabelProp: 'label' }}
          />
        );
      }}
    </ProFormDependency>
  );
}

/** 采购员（id + 姓名快照）：每次远端查 20 条，选项里没有的用姓名快照回显 */
function PaymentApplicationBuyerField() {
  const { t } = useTranslation();
  const form = Form.useFormInstance();
  const buyerId = Form.useWatch('buyerId', form);
  const buyerName = Form.useWatch('buyerName', form);

  return (
    <>
      <ProFormSelect
        name="buyerId"
        label={t('app.kuaizhizao.purchaseOrder.form.buyer')}
        placeholder={t('app.kuaizhizao.purchaseOrder.form.buyerPlaceholder')}
        showSearch
        allowClear
        debounceTime={300}
        params={{ buyerId: buyerId ?? '', buyerName: buyerName ?? '' }}
        request={async ({ keyWords }) => {
          const keyword = typeof keyWords === 'string' ? keyWords.trim() : '';
          const res = await searchReferenceDisplay({
            resource: 'system:user',
            hostResource: KUAIZHIZAO_DOC_HOST.paymentApplication,
            keyword: keyword || undefined,
            pageSize: 20,
            isActive: true,
          });
          const options = referenceDisplayToIdOptions(res.items);
          const currentId = form.getFieldValue('buyerId');
          const currentName = String(form.getFieldValue('buyerName') ?? '').trim();
          if (
            currentId != null
            && currentId !== ''
            && currentName
            && !options.some((option) => Number(option.value) === Number(currentId))
          ) {
            options.unshift({ value: Number(currentId), label: currentName });
          }
          return options;
        }}
        fieldProps={{
          filterOption: false,
          onChange: (
            _value: unknown,
            option: { label?: unknown } | { label?: unknown }[] | undefined,
          ) => {
            const picked = Array.isArray(option) ? option[0] : option;
            form.setFieldsValue({
              buyerName: picked?.label == null ? undefined : String(picked.label),
            });
          },
        }}
      />
      <Form.Item name="buyerName" hidden>
        <Input />
      </Form.Item>
    </>
  );
}

/** 详情「来源采购订单」单张订单块：页签与直接展开共用的内容。 */
function PaymentApplicationSourceOrderBlock({
  po,
  canOpen,
  onOpen,
}: {
  po: PaymentApplicationPurchaseOrderSource;
  canOpen: boolean;
  onOpen: (id: number) => void;
}) {
  const { t } = useTranslation();
  return (
    <>
      <Descriptions size="small" column={3} bordered>
        <Descriptions.Item label={t('app.kuaizhizao.purchaseOrder.col.orderCode')}>
          {canOpen ? (
            <Button
              type="link"
              size="small"
              style={{ padding: 0, height: 'auto' }}
              onClick={() => onOpen(po.id)}
            >
              {po.orderCode}
            </Button>
          ) : (
            po.orderCode
          )}
        </Descriptions.Item>
        <Descriptions.Item label={t('app.kuaizhizao.purchaseOrder.form.orderDate')}>
          {po.orderDate ? formatDateBySiteSetting(po.orderDate) : '—'}
        </Descriptions.Item>
        <Descriptions.Item label={t('app.kuaizhizao.purchaseOrder.form.orderType')}>
          {po.orderType || '—'}
        </Descriptions.Item>
        <Descriptions.Item label={t('app.kuaizhizao.purchaseOrder.form.buyer')}>
          {po.buyerName || '—'}
        </Descriptions.Item>
        <Descriptions.Item label={t('app.kuaizhizao.salesOrder.totalAmountLabel')}>
          {formatCurrencyAmount(po.totalAmount)}
        </Descriptions.Item>
      </Descriptions>
      <Table
        style={{ marginTop: 8 }}
        size="small"
        pagination={false}
        rowKey="id"
        dataSource={po.items}
        columns={[
          {
            title: t('app.kuaizhizao.purchaseOrder.col.materialCode'),
            dataIndex: 'materialCode',
            width: 110,
            ellipsis: true,
          },
          {
            title: t('app.kuaizhizao.purchaseOrder.col.materialName'),
            dataIndex: 'materialName',
            width: 140,
            ellipsis: true,
          },
          {
            title: t('app.kuaizhizao.purchaseOrder.col.spec'),
            dataIndex: 'materialSpec',
            width: 100,
            ellipsis: true,
          },
          {
            title: t('common.quantity'),
            key: 'qty',
            width: 100,
            align: 'right',
            render: (_, row) =>
              row.quantity ? `${row.quantity}${row.unit ? ` ${row.unit}` : ''}` : '—',
          },
          {
            title: t('app.kuaizhizao.purchaseOrder.col.unitPrice'),
            key: 'unitPrice',
            width: 100,
            align: 'right',
            render: (_, row) => formatCurrencyAmount(row.unitPrice),
          },
          {
            title: t('app.kuaizhizao.salesOrder.totalAmountLabel'),
            dataIndex: 'totalPrice',
            width: 110,
            align: 'right',
            render: (v) => formatCurrencyAmount(v),
          },
          {
            title: t('common.remark'),
            dataIndex: 'notes',
            ellipsis: true,
          },
        ]}
      />
    </>
  );
}

const PaymentApplicationsPage: React.FC = () => {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const isCreatePage = location.pathname.endsWith('/payment-applications/new');
  const editRouteMatch = location.pathname.match(/\/payment-applications\/(\d+)\/edit$/);
  const editRouteId = editRouteMatch ? Number(editRouteMatch[1]) : null;
  const isEditPage = editRouteId != null && Number.isFinite(editRouteId) && editRouteId > 0;
  const isFormPage = isCreatePage || isEditPage;
  const leavePaymentApplicationFormPage = useLeaveFormTab(PAYMENT_APPLICATION_LIST_PATH);
  const formPageInitKeyRef = useRef<string | null>(null);
  const [formPageLoading, setFormPageLoading] = useState(false);
  const { message: messageApi } = App.useApp();
  const linkedDetail = useLinkedDocumentDetail();
  const actionRef = useRef<ActionType>();
  const tableRowsRef = useRef<PaymentApplication[]>([]);
  const lastPaymentApplicationListQueryRef = useRef<Record<string, unknown>>({});
  const handlePaymentApplicationPulled = useCallback(
    (applicationId?: number) => {
      actionRef.current?.reload();
      const id = Number(applicationId);
      if (Number.isFinite(id) && id > 0) {
        navigate(paymentApplicationEditPath(id));
      }
    },
    [navigate],
  );
  const { menuItems: pullCreateMenuItems, renderPullModals } = usePaymentApplicationPullMenus({
    onCreated: handlePaymentApplicationPulled,
  });
  const perms = useResourcePermissions(RESOURCE);
  const {
    options: departmentOptions,
    loading: departmentOptionsLoading,
    resolveName: resolveDepartmentName,
  } = usePurchaseDepartmentOptions();
  /** 申请人任职部门 uuid 集：null=不限定（未选人/未知任职） */
  const [applicantDeptMembershipUuids, setApplicantDeptMembershipUuids] = useState<string[] | null>(null);
  const currentUser = useCurrentUser();
  const paymentApplicationApprovalPhaseEnum = useMemo(
    () =>
      ({
        draft: { text: t('app.kuaizhizao.paymentApplication.approvalPhase.draft') },
        submitted: { text: t('app.kuaizhizao.paymentApplication.approvalPhase.submitted') },
        pending_review: {
          text: t('app.kuaizhizao.paymentApplication.approvalPhase.pendingReview'),
        },
        approved: { text: t('app.kuaizhizao.paymentApplication.approvalPhase.approved') },
        rejected: { text: t('app.kuaizhizao.paymentApplication.approvalPhase.rejected') },
      }) as const,
    [t],
  );
  const paymentApplicationSettlementEnum = useMemo(
    () =>
      ({
        unpaid: { text: t('app.kuaizhizao.paymentApplication.settlement.unpaid') },
        partial: { text: t('app.kuaizhizao.paymentApplication.settlement.partial') },
        paid: { text: t('app.kuaizhizao.paymentApplication.settlement.paid') },
      }) as const,
    [t],
  );
  const { openPrint, PrintModal } = useKuaizhizaoPrintModal();
  const auditEnabled = useAuditRequired('payment_application', true);
  const paymentApplicationAuditColumn = useMemo(
    () => createListAuditPhaseColumn<PaymentApplication>({ t, auditEnabled }),
    [t, auditEnabled],
  );
  const paymentApplicationWorkflowStatuses = useMemo(
    () => ({
      draftStatuses: ['草稿', 'draft', 'DRAFT'],
      pendingStatuses: ['待审核', 'pending_review', 'PENDING_REVIEW', 'PENDING'],
      approvedStatuses: ['已批准', '部分付款', '已通过', 'APPROVED', 'AUDITED', '已审核'],
      rejectedStatuses: ['已驳回', 'rejected', 'REJECTED'],
    }),
    [],
  );
  const paymentMethodOptions = useMemo(() => getPaymentMethodOptions(t), [t]);
  const invoiceStatusOptions = useMemo(
    () => [
      {
        value: '有发票',
        label: t('app.kuaizhizao.paymentApplication.invoiceStatus.hasInvoice'),
      },
      {
        value: '无发票',
        label: t('app.kuaizhizao.paymentApplication.invoiceStatus.noInvoice'),
      },
      {
        value: '发票后补',
        label: t('app.kuaizhizao.paymentApplication.invoiceStatus.later'),
      },
    ],
    [t],
  );
  const [currencyOptions, setCurrencyOptions] = useState<
    Awaited<ReturnType<typeof getDictionaryOptions>>
  >([]);
  const [currencyOptionsLoading, setCurrencyOptionsLoading] = useState(false);
  useEffect(() => {
    let cancelled = false;
    setCurrencyOptionsLoading(true);
    void getDictionaryOptions('CURRENCY').then((options) => {
      if (cancelled) return;
      setCurrencyOptions(options);
      setCurrencyOptionsLoading(false);
    });
    return () => {
      cancelled = true;
    };
  }, [i18n.language]);
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([]);

  const selectedApplicationsForBatch = useMemo(
    () =>
      selectedRowKeys
        .map((key) => tableRowsRef.current.find((row) => String(row.id) === String(key)))
        .filter((row): row is PaymentApplication => row != null),
    [selectedRowKeys],
  );

  const selectedApplicationForToolbar = useMemo(() => {
    if (selectedApplicationsForBatch.length !== 1) return null;
    return selectedApplicationsForBatch[0] ?? null;
  }, [selectedApplicationsForBatch]);

  const paymentApplicationAuditBatchHandlers = useMemo(
    () => ({
      submit: (id: number) => submitPaymentApplication(id),
      approve: (id: number) => approvePaymentApplication(id, { approved: true }),
      withdraw: (id: number) => withdrawPaymentApplication(id),
      revoke: (id: number) => revokePaymentApplication(id),
    }),
    [],
  );

  const handlePaymentApplicationAuditBatchSuccess = useCallback(() => {
    setSelectedRowKeys([]);
    actionRef.current?.reload();
  }, []);

  const {
    runAction: runPaymentApplicationAuditBatch,
    auditModal: paymentApplicationAuditModal,
  } = useAuditBatchRunner<PaymentApplication>({
    permGates: perms,
    handlers: paymentApplicationAuditBatchHandlers,
    onBatchComplete: handlePaymentApplicationAuditBatchSuccess,
    auditEntity: {
      entityType: 'payment_application',
      entityName: t('app.kuaizhizao.paymentApplication.entityName'),
    },
  });

  const paymentApplicationToolbarAuditMenus = useMemo(() => {
    const canPerm = (action: AuditBatchAction) => {
      const perm = action === 'approve' ? 'audit' : action === 'submit' ? 'submit' : 'revoke';
      return perms.canAction?.(perm) ?? false;
    };
    const item = (
      key: string,
      action: AuditBatchAction,
      label: string,
      capKey: string,
      rows: PaymentApplication[],
    ): UniBatchMenuItem => ({
      key,
      label,
      disabled:
        selectedApplicationsForBatch.length > 0
        && !defaultAuditBatchAllowed(rows, canPerm(action), capKey, (row) => row),
      onClick: (keys) => {
        const idSet = new Set(rows.map((row) => String(row.id)));
        return runPaymentApplicationAuditBatch(
          action,
          keys.filter((rowKey) => idSet.has(String(rowKey))),
          rows,
          auditEnabled,
        );
      },
    });
    const capOn = (row: PaymentApplication, capKey: string) => pickCapability(row, capKey)?.allowed === true;
    const submittedRows = selectedApplicationsForBatch.filter(
      (row) => String(row.status || '').trim() === 'SUBMITTED' && capOn(row, 'withdraw_submit'),
    );
    const pendingRows = selectedApplicationsForBatch.filter((row) => {
      const status = String(row.status || '').trim();
      return status !== 'SUBMITTED' && isPendingReviewStatus(status) && capOn(row, 'withdraw_submit');
    });
    const submitReviewRows = selectedApplicationsForBatch.filter((row) =>
      (row.audit?.allowed_actions ?? []).includes('submit_review'),
    );
    const canSubmitReview = perms.canAction?.('submit') ?? false;
    const submitRows = selectedApplicationsForBatch.filter((row) => capOn(row, 'submit'));
    const submitMenuItem = item('submit', 'submit', t('common.submit'), 'submit', submitRows);
    const submitDisabled = Boolean(submitMenuItem.disabled);
    return {
      submit: withDocumentSubmitCombinedItem(
        [
          submitMenuItem,
          item('withdraw-submit', 'withdraw', t('app.kuaizhizao.paymentApplication.toolbar.withdrawSubmit'), 'withdraw_submit', submittedRows),
          {
            key: 'submit-review',
            label: t('app.kuaizhizao.paymentApplication.toolbar.submitReview'),
            disabled: selectedApplicationsForBatch.length > 0 && !(canSubmitReview && submitReviewRows.length > 0),
            onClick: (keys: React.Key[]) => runCapabilityBatchLoop({
              keys,
              records: submitReviewRows,
              capabilityKey: 'submit_review',
              permAllowed: canSubmitReview,
              notAllowedMessage: t('app.kuaizhizao.paymentApplication.toolbar.submitReviewNotAllowed'),
              onRun: (id) => submitPaymentApplicationForReview(id),
              message: messageApi,
              t,
              onSuccess: handlePaymentApplicationAuditBatchSuccess,
            }),
          },
        ],
        {
          t,
          message: messageApi,
          disabled: submitDisabled,
          commitRecords: submitRows,
          permAllowed: canSubmitReview,
          commit: (id) => submitPaymentApplication(id),
          submitReview: (id) => submitPaymentApplicationForReview(id),
          onSuccess: handlePaymentApplicationAuditBatchSuccess,
        },
      ),
      audit: [
        item('approve', 'approve', t('components.uniAction.audit'), 'approve', selectedApplicationsForBatch.filter((row) => capOn(row, 'approve'))),
        item('withdraw-review', 'withdraw', t('app.kuaizhizao.paymentApplication.toolbar.withdrawReview'), 'withdraw_submit', pendingRows),
        item('revoke', 'revoke', t('app.kuaizhizao.paymentApplication.toolbar.revoke'), 'revoke_approval', selectedApplicationsForBatch.filter((row) => capOn(row, 'revoke_approval'))),
      ] satisfies UniBatchMenuItem[],
    };
  }, [
    auditEnabled,
    handlePaymentApplicationAuditBatchSuccess,
    messageApi,
    perms,
    runPaymentApplicationAuditBatch,
    selectedApplicationsForBatch,
    t,
  ]);

  const paymentApplicationToolbarBatchMenuItems = useMemo<UniBatchMenuItem[]>(
    () => [
      ...paymentApplicationToolbarAuditMenus.submit,
      { key: 'payment-application-batch-div', label: '—', disabled: true, onClick: () => {} },
      ...paymentApplicationToolbarAuditMenus.audit,
    ],
    [paymentApplicationToolbarAuditMenus.audit, paymentApplicationToolbarAuditMenus.submit],
  );

  const [detailOpen, setDetailOpen] = useState(false);
  const [detail, setDetail] = useState<PaymentApplication | null>(null);
  const [poLinePreviewByOrderId, setPoLinePreviewByOrderId] = useState<
    Record<number, DocumentLineMaterialPreviewItem[]>
  >({});
  const [payableLinePreviewByPayableId, setPayableLinePreviewByPayableId] = useState<
    Record<number, DocumentLineMaterialPreviewItem[]>
  >({});
  const [editId, setEditId] = useState<number | null>(null);
  const [editingStatus, setEditingStatus] = useState<string | null>(null);
  const commitAfterSaveRef = useRef(false);
  const [paymentFormBusy, setPaymentFormBusy] = useState(false);
  const [pushPaymentOpen, setPushPaymentOpen] = useState(false);
  const [pushPaymentSubmitting, setPushPaymentSubmitting] = useState(false);
  const [bankAccounts, setBankAccounts] = useState<BankAccount[]>([]);
  const formRef = useRef<ProFormInstance>();
  const pushPaymentFormRef = useRef<ProFormInstance>();
  const skipHeaderDrivenLineUpdateRef = useRef(false);
  const getApplicationKind = useCallback(
    () => formApplicationKind(formRef.current?.getFieldValue('applicationKind')),
    [],
  );
  const syncHeaderRequestAmountFromLineItems = useCallback(() => {
    const form = formRef.current;
    if (!form) {
      return;
    }
    const next = resolvePaymentApplicationHeaderRequestAmount(form.getFieldValue('items'));
    const current = form.getFieldValue('headerRequestAmount');
    if (current === next) {
      return;
    }
    if (
      typeof current === 'number'
      && typeof next === 'number'
      && Math.abs(current - next) < 0.0001
    ) {
      return;
    }
    skipHeaderDrivenLineUpdateRef.current = true;
    form.setFieldsValue({ headerRequestAmount: next });
  }, []);
  const formLinePull = usePaymentApplicationFormLinePull({ formRef, getApplicationKind });
  /** 复制新建：在 Tab 表单页挂载前缓存初值，由 initPaymentApplicationCreateForm 写入 */
  const pendingEditValuesRef = useRef<Record<string, unknown> | null>(null);
  const [supplierOptions, setSupplierOptions] = useState<Array<{ id: number; name: string }>>([]);
  const [payableOptions, setPayableOptions] = useState<
    Array<{ payableId: number; payableCode: string; maxRequestAmount: number }>
  >([]);
  const [payableSupplierId, setPayableSupplierId] = useState<number | null>(null);
  const [payablesLoading, setPayablesLoading] = useState(false);

  useEffect(() => {
    void bankAccountService
      .list({ limit: 200, is_active: true })
      .then((res) => setBankAccounts(res.data || []))
      .catch(() => setBankAccounts([]));
  }, []);

  const openPushPaymentModal = useCallback(() => {
    if (!detail) return;
    setPushPaymentOpen(true);
  }, [detail]);

  const onSupplierChange = useCallback(
    async (supplierId: number, opts?: { silentEmpty?: boolean }) => {
      if (!Number.isFinite(supplierId) || supplierId <= 0) {
        setPayableSupplierId(null);
        setPayableOptions([]);
        return;
      }
      setPayableSupplierId(supplierId);
      setPayablesLoading(true);
      try {
        const res = await listPayablesForPaymentApplication(supplierId, { limit: 200 });
        const options = (res.data ?? []).map((row) => ({
          payableId: Number(row.payable_id),
          payableCode: String(row.payable_code ?? ''),
          maxRequestAmount: Number(row.max_request_amount ?? 0),
        }));
        setPayableOptions(options.filter((o) => o.payableId > 0 && o.maxRequestAmount > 0));
        // 编辑打开时静默：已有明细不代表还能再拉新应付；仅用户改供应商时提示
        if (options.length === 0 && !opts?.silentEmpty) {
          const kind = formApplicationKind(formRef.current?.getFieldValue('applicationKind'));
          messageApi.info(
            kind === 'prepayment'
              ? t('app.kuaizhizao.paymentApplication.noPayablesUsePrepaymentPull')
              : t('app.kuaizhizao.paymentApplication.noPayablesForSupplier'),
          );
        }
      } catch (err: unknown) {
        setPayableOptions([]);
        const msg = err instanceof Error ? err.message : t('common.loadFailed');
        messageApi.error(msg);
      } finally {
        setPayablesLoading(false);
      }
    },
    [messageApi, t],
  );

  const openDetail = useCallback(async (record: PaymentApplication) => {
    const full = await getPaymentApplication(record.id);
    setDetail(full);
    setDetailOpen(true);
  }, []);

  useEffect(() => {
    if (!detailOpen || !detail?.items?.length) {
      setPoLinePreviewByOrderId({});
      setPayableLinePreviewByPayableId({});
      return;
    }
    const sources = detail.purchaseOrderSources ?? [];
    const seeded: Record<number, DocumentLineMaterialPreviewItem[]> = {};
    for (const po of sources) {
      const mapped = mapPurchaseOrderItemsToPreview(po.items);
      if (mapped.length) {
        seeded[Number(po.id)] = mapped;
      }
    }
    setPoLinePreviewByOrderId(seeded);

    const needFetch = new Set<number>();
    for (const row of detail.items) {
      if (String(row.materialName ?? '').trim()) continue;
      if (!isPurchaseOrderSourceType(row.sourceType)) continue;
      const sid = row.sourceId != null ? Number(row.sourceId) : 0;
      if (sid <= 0 || seeded[sid]?.length) continue;
      needFetch.add(sid);
    }
    const needPayableFetch = new Set<number>();
    for (const row of detail.items) {
      if (String(row.materialName ?? '').trim()) continue;
      const payableId = Number(row.payableId ?? 0);
      if (payableId > 0 && String(row.sourceType ?? '').trim() === 'payable') {
        needPayableFetch.add(payableId);
      }
    }
    if (!needFetch.size && !needPayableFetch.size) {
      return;
    }
    let cancelled = false;
    void (async () => {
      const poFetched: Record<number, DocumentLineMaterialPreviewItem[]> = {};
      const payableFetched: Record<number, DocumentLineMaterialPreviewItem[]> = {};
      await Promise.all([
        ...[...needFetch].map(async (id) => {
          try {
            const po = await getPurchaseOrder(id);
            const mapped = mapPurchaseOrderItemsToPreview(po.items);
            if (mapped.length) {
              poFetched[id] = mapped;
            }
          } catch {
            /* 无读权限或单据已删：保持占位 */
          }
        }),
        ...[...needPayableFetch].map(async (payableId) => {
          try {
            const preview = await fetchPayableLineMaterialPreviewItems(payableId);
            if (preview.length) {
              payableFetched[payableId] = preview;
            }
          } catch {
            /* 无读权限或单据已删：保持占位 */
          }
        }),
      ]);
      if (cancelled) return;
      if (Object.keys(poFetched).length) {
        setPoLinePreviewByOrderId((prev) => ({ ...prev, ...poFetched }));
      }
      if (Object.keys(payableFetched).length) {
        setPayableLinePreviewByPayableId((prev) => ({ ...prev, ...payableFetched }));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [detailOpen, detail?.id, detail?.items, detail?.purchaseOrderSources]);

  const loadPaymentApplicationEditForm = useCallback(
    async (id: number) => {
      setFormPageLoading(true);
      try {
        const full = await getPaymentApplication(id);
        const suppliers = await loadSupplierFormReferenceList(KUAIZHIZAO_DOC_HOST.paymentApplication);
        setSupplierOptions(suppliers.map((s) => ({ id: s.id, name: s.name })));
        setEditId(full.id);
        setEditingStatus(full.status ?? null);
        const formItems = await buildPaymentApplicationEditFormItems(
          full.applicationKind,
          full.items ?? [],
        );
        formRef.current?.resetFields();
        setApplicantDeptMembershipUuids(null);
        formRef.current?.setFieldsValue({
          applicationCode: full.applicationCode,
          supplierId: full.supplierId,
          department_id: full.departmentId,
          applicantId: full.applicantId ?? undefined,
          applicantName: full.applicantName ?? undefined,
          applicationDate: coerceFormDate(full.applicationDate) ?? dayjs(),
          expectedPaymentDate: coerceFormDate(full.expectedPaymentDate),
          paymentMethod: full.paymentMethod || BANK_TRANSFER_PAYMENT_METHOD,
          advancePayeeId: full.advancePayeeId,
          advancePayeeName: full.advancePayeeName,
          applicationKind: formApplicationKind(full.applicationKind),
          invoiceStatus: full.invoiceStatus,
          currency: full.currency || 'CNY',
          exchangeRate: full.exchangeRate ?? 1,
          bankAccountId: full.bankAccountId ?? undefined,
          buyerId: full.buyerId ?? undefined,
          buyerName: full.buyerName ?? undefined,
          paymentTerms: full.paymentTerms,
          supplierAccountName: full.supplierAccountName,
          supplierBankName: full.supplierBankName,
          supplierBankAccount: full.supplierBankAccount,
          notes: full.notes,
          requirePaymentVoucher: Boolean(full.requirePaymentVoucher),
          attachments: mapAttachmentsToUploadList(
            full.attachments as Parameters<typeof mapAttachmentsToUploadList>[0],
          ),
          headerRequestAmount: full.totalRequestAmount,
          items: formItems,
        });
        await onSupplierChange(Number(full.supplierId), { silentEmpty: true });
        // 申请人回显：id 解析 uuid 与任职部门，限定部门候选
        if (Number(full.applicantId) > 0) {
          try {
            const resolved = await resolveUserDisplay({ user_ids: [Number(full.applicantId)] });
            const applicant = resolved[0];
            if (applicant) {
              const memberships = applicant.membership_departments ?? [];
              setApplicantDeptMembershipUuids(memberships.map((m) => m.uuid));
              formRef.current?.setFieldsValue({
                applicantUuid: applicant.uuid,
                applicantId: applicant.id,
                applicantName:
                  applicant.full_name || applicant.label || full.applicantName,
              });
            }
          } catch {
            /* 申请人回显失败不阻塞编辑 */
          }
        }
      } catch (error: unknown) {
        messageApi.error(getApiErrorMessage(error, t('common.loadFailed')));
        leavePaymentApplicationFormPage();
      } finally {
        setFormPageLoading(false);
      }
    },
    [leavePaymentApplicationFormPage, messageApi, onSupplierChange, t],
  );

  const openEdit = useCallback(
    (record: PaymentApplication) => {
      if (record.capabilities?.update?.allowed === false) {
        messageApi.warning(t('common.updateFailed'));
        return;
      }
      navigate(paymentApplicationEditPath(record.id));
    },
    [messageApi, navigate, t],
  );

  const initPaymentApplicationCreateForm = useCallback(async () => {
    setEditId(null);
    setEditingStatus(null);
    const suppliers = await loadSupplierFormReferenceList(KUAIZHIZAO_DOC_HOST.paymentApplication);
    setSupplierOptions(suppliers.map((s) => ({ id: s.id, name: s.name })));
    setPayableOptions([]);
    setPayableSupplierId(null);
    formRef.current?.resetFields();
    const pending = pendingEditValuesRef.current;
    if (pending) {
      pendingEditValuesRef.current = null;
      formRef.current?.setFieldsValue(pending);
      const supplierId = pending.supplierId;
      if (supplierId != null && Number(supplierId) > 0) {
        await onSupplierChange(Number(supplierId), { silentEmpty: true });
      }
      return;
    }
    const rememberedKind = (() => {
      try {
        const raw = sessionStorage.getItem('kuaizhizao.paymentApplication.lastApplicationKind');
        return raw === 'prepayment' ? 'prepayment' : 'goods';
      } catch {
        return 'goods';
      }
    })();
    setApplicantDeptMembershipUuids(null);
    formRef.current?.setFieldsValue({
      applicationDate: dayjs(),
      paymentMethod: BANK_TRANSFER_PAYMENT_METHOD,
      // 记住上次结算类型，避免预付款保存后再新建误进「从应付单」取单导致明细为空
      applicationKind: rememberedKind,
      requirePaymentVoucher: false,
      attachments: [],
      items: [],
    });
    // 默认申请人为当前用户：解析 uuid 与任职部门，带出部门并限定候选
    const uid = Number(currentUser?.id);
    if (Number.isFinite(uid) && uid > 0) {
      try {
        const resolved = await resolveUserDisplay({ user_ids: [uid] });
        const applicant = resolved[0];
        if (applicant) {
          const memberships = applicant.membership_departments ?? [];
          setApplicantDeptMembershipUuids(memberships.map((m) => m.uuid));
          const dept = resolveDepartmentOnPersonChange(
            { membership_departments: memberships },
            departmentOptions,
          );
          formRef.current?.setFieldsValue({
            applicantUuid: applicant.uuid,
            applicantId: applicant.id,
            applicantName: applicant.full_name || applicant.label,
            department_id: dept.department_id,
            department_name: dept.department_name,
          });
        }
      } catch {
        /* 默认申请人失败不阻塞新建 */
      }
    }
  }, [currentUser, departmentOptions, onSupplierChange]);

  useEffect(() => {
    if (!isFormPage) {
      formPageInitKeyRef.current = null;
      return;
    }
    const initKey = isCreatePage ? 'create' : `edit-${editRouteId}`;
    if (formPageInitKeyRef.current === initKey) return;
    formPageInitKeyRef.current = initKey;
    if (isCreatePage) {
      void initPaymentApplicationCreateForm();
    } else if (editRouteId != null) {
      void loadPaymentApplicationEditForm(editRouteId);
    }
  }, [
    editRouteId,
    initPaymentApplicationCreateForm,
    isCreatePage,
    isFormPage,
    loadPaymentApplicationEditForm,
  ]);

  const executeDeleteOne = useCallback(
    async (row: PaymentApplication) => {
      try {
        await deletePaymentApplication(row.id);
        messageApi.success(t('app.kuaizhizao.paymentApplication.deleteSuccess'));
        if (detail?.id === row.id) {
          setDetail(null);
          setDetailOpen(false);
        }
        actionRef.current?.reload();
      } catch (error: unknown) {
        messageApi.error(
          getApiErrorMessage(error) || t('app.kuaizhizao.paymentApplication.deleteFailed'),
        );
      }
    },
    [detail?.id, messageApi, t],
  );

  const columns: ProColumns<PaymentApplication>[] = useMemo(
    () =>
      alignProColumns<PaymentApplication>(
        [
          ...financeDocCodePartnerSearchColumns({
            docCodeLabel: t('app.kuaizhizao.paymentApplication.applicationCode'),
            docCodeField: 'applicationCode',
            partnerLabel: t('app.kuaizhizao.paymentApplication.supplierName'),
            partnerIdField: 'supplierId',
            partnerNameField: 'supplierName',
            partnerRequest: async ({ keyWords }) => {
              const list = await loadSupplierFormReferenceList(KUAIZHIZAO_DOC_HOST.paymentApplication);
              const kw = String(keyWords ?? '')
                .trim()
                .toLowerCase();
              const filtered = kw
                ? list.filter(
                    (s) =>
                      String(s.name ?? '')
                        .toLowerCase()
                        .includes(kw) ||
                      String(s.code ?? '')
                        .toLowerCase()
                        .includes(kw),
                  )
                : list;
              return filtered.slice(0, 50).map((s) => ({ label: s.name, value: s.id }));
            },
          }),
          {
            title: t('app.kuaizhizao.paymentApplication.col.supplierAndCode'),
            key: 'finance_doc_partner_stacked',
            dataIndex: 'applicationCode',
            width: 240,
            minWidth: 240,
            uniTableKeepWidth: true,
            uniTablePrimaryFlex: false,
            resizable: false,
            fixed: 'left',
            hideInSearch: true,
            ellipsis: false,
            render: (_, r) => (
              <UniTableStackedPrimaryCell
                primary={String(r.supplierName ?? '')}
                primaryContent={renderDocumentPartyNameDisplay(
                  r.supplierName,
                  RESOURCE,
                  'supplier_name',
                )}
                secondary={String(r.applicationCode ?? '')}
                onSecondaryClick={() => void openDetail(r)}
              />
            ),
          },
          {
            title: t('app.kuaizhizao.paymentApplication.supplierName'),
            dataIndex: 'supplierName',
            hideInTable: true,
          },
          {
            title: t('app.kuaizhizao.paymentApplication.applicationKind'),
            key: 'finance_payment_settlement_type',
            dataIndex: 'applicationKind',
            ...UNI_TABLE_MARKER_BADGE_COLUMN_DEFAULTS,
            hideInSearch: true,
            render: (_, r) => {
              const kind = formApplicationKind(r.applicationKind);
              return (
                <MarkerTag color={kind === 'prepayment' ? 'blue' : 'default'}>
                  {kind === 'prepayment'
                    ? t('app.kuaizhizao.paymentApplication.applicationKind.prepayment')
                    : t('app.kuaizhizao.paymentApplication.applicationKind.goods')}
                </MarkerTag>
              );
            },
          },
          {
            title: t('app.kuaizhizao.paymentApplication.totalRequestAmount'),
            key: 'total_amount',
            dataIndex: 'totalRequestAmount',
            align: 'right',
            width: 140,
            minWidth: 140,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
            render: (_, r) =>
              renderDocumentAmountDisplay(
                r.totalRequestAmount,
                RESOURCE,
                'total_request_amount',
                r.currency,
              ),
          },
          {
            title: t('app.kuaizhizao.paymentApplication.remainingAmount'),
            key: 'remaining_amount',
            dataIndex: 'remainingAmount',
            align: 'right',
            width: 132,
            minWidth: 132,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
            render: (_, r) =>
              renderDocumentAmountDisplay(r.remainingAmount, RESOURCE, 'remaining_amount', r.currency),
          },
          {
            title: t('app.kuaizhizao.paymentApplication.paidAmount'),
            key: 'paid_amount',
            dataIndex: 'paidAmount',
            align: 'right',
            width: 132,
            minWidth: 132,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
            render: (_, r) =>
              renderDocumentAmountDisplay(r.paidAmount, RESOURCE, 'paid_amount', r.currency),
          },
          {
            title: t('app.kuaizhizao.paymentApplication.applicationDate'),
            key: 'application_date',
            dataIndex: 'applicationDate',
            valueType: 'date',
            width: 132,
            minWidth: 132,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
            render: (_, r) => (r.applicationDate ? formatDateBySiteSetting(r.applicationDate) : '—'),
          },
          {
            title: t('app.kuaizhizao.paymentApplication.paymentReason'),
            key: 'payment_reason',
            dataIndex: 'paymentReason',
            width: 200,
            minWidth: 160,
            uniTableKeepWidth: true,
            ellipsis: true,
            hideInSearch: true,
            render: (_, r) => r.paymentReason?.trim() || '—',
          },
          {
            title: t('app.kuaizhizao.paymentApplication.paymentReason'),
            dataIndex: 'paymentReason',
            hideInTable: true,
            order: 13,
            fieldProps: { allowClear: true },
          },
          {
            title: t('app.kuaizhizao.common.colLineMaterials'),
            key: DOCUMENT_LINE_MATERIALS_KEY,
            dataIndex: 'items',
            ...DOCUMENT_LINE_MATERIALS_COLUMN_WIDTH_FLAGS,
            hideInSearch: true,
            render: (_, r) =>
              renderDocumentLineMaterialsPreview(
                (r.items ?? []).map((line) => {
                  // 明细列只显示物品名称（行无品名时后端已按来源物料回填）
                  const materialName = String(line.materialName ?? '').trim();
                  if (!materialName) return null;
                  return {
                    material_name: materialName,
                    material_spec: line.materialSpec?.trim() || undefined,
                  };
                }).filter((row): row is DocumentLineMaterialPreviewItem => row != null),
                t,
              ),
          },
          {
            title: t('app.kuaizhizao.paymentApplication.notes'),
            dataIndex: 'notes',
            minWidth: 160,
            uniTableRemainderFlex: true,
            uniTablePrimaryFlex: true,
            resizable: false,
            hideInSearch: true,
            ellipsis: true,
            render: (_, r) => r.notes?.trim() || '—',
          },
          ...buildDocumentAuditColumns<PaymentApplication>(t),
          ...(paymentApplicationAuditColumn ? [paymentApplicationAuditColumn] : []),
          {
            title: t('app.kuaizhizao.paymentApplication.col.approvalStatus'),
            key: 'approval_phase',
            dataIndex: 'approvalPhase',
            hideInTable: true,
            valueType: 'select',
            valueEnum: paymentApplicationApprovalPhaseEnum,
          },
          {
            title: t('app.kuaizhizao.paymentApplication.col.paymentSettlement'),
            key: 'payment_settlement',
            dataIndex: 'paymentSettlement',
            ...UNI_TABLE_PAYMENT_SETTLEMENT_COLUMN_DEFAULTS,
            fixed: 'right',
            valueType: 'select',
            valueEnum: paymentApplicationSettlementEnum,
            render: (_, r) => {
              const settlement = resolvePaymentApplicationSettlementDisplay(r);
              if (!settlement) return '—';
              return renderDocumentStatusTag(settlement.label, settlement.raw);
            },
          },
          {
            title: t('common.actions'),
            key: 'action',
            fixed: 'right',
            hideInSearch: true,
            render: (_, row) => {
              const nodes: React.ReactNode[] = [];
              if (perms.canRead) {
                nodes.push(
                  <Button key="detail" {...rowActionKind('read')} onClick={() => void openDetail(row)} />,
                );
              }
              if (perms.canUpdate && row.capabilities?.update?.allowed) {
                nodes.push(
                  <Button key="edit" {...rowActionKind('update')} onClick={() => void openEdit(row)} />,
                );
              }
              return nodes;
            },
          },
        ],
        SALES_DOC_LIST_FIELD_RANK,
      ),
    [
      openDetail,
      openEdit,
      paymentApplicationAuditColumn,
      paymentApplicationApprovalPhaseEnum,
      paymentApplicationSettlementEnum,
      perms.canRead,
      perms.canUpdate,
      t,
    ],
  );

  const openCreate = () => {
    pendingEditValuesRef.current = null;
    navigate(PAYMENT_APPLICATION_CREATE_PATH);
  };

  const handleBatchDelete = async (keys: React.Key[]) => {
    if (!keys.length) return;
    const rows = keys
      .map((key) => tableRowsRef.current.find((row) => String(row.id) === String(key)))
      .filter((row): row is PaymentApplication => row != null);
    const deletable = rows.filter((row) => row.capabilities?.delete?.allowed === true);
    if (deletable.length === 0) {
      messageApi.warning(t('app.kuaizhizao.paymentApplication.batchDeleteNoneDeletable'));
      return;
    }
    if (deletable.length < rows.length) {
      messageApi.warning(t('app.kuaizhizao.paymentApplication.batchDeletePartial'));
    }
    for (const row of deletable) {
      await deletePaymentApplication(row.id);
    }
    messageApi.success(t('app.kuaizhizao.paymentApplication.batchDeleteSuccess', { count: deletable.length }));
    setSelectedRowKeys([]);
    if (detail?.id != null && deletable.some((row) => row.id === detail.id)) {
      setDetail(null);
      setDetailOpen(false);
    }
    actionRef.current?.reload();
  };

  const handleSave = async (values: Record<string, unknown>) => {
    const shouldCommit = commitAfterSaveRef.current;
    commitAfterSaveRef.current = false;
    const wasEdit = editId != null;
    const supplier = supplierOptions.find((s) => s.id === values.supplierId);
    const items: PaymentApplicationLine[] = normalizeFormListItems<Record<string, unknown>>(
      values.items,
    ).map((row: Record<string, unknown>, index: number) => {
      const payableId = row.payableId as number | undefined;
      const opt = payableOptions.find((p) => p.payableId === payableId);
      const sourceType = String(row.sourceType || 'payable').trim() || 'payable';
      const sourceId =
        row.sourceId != null && Number(row.sourceId) > 0
          ? Number(row.sourceId)
          : payableId;
      const sourceCode =
        (row.sourceCode as string | undefined)?.trim()
        || opt?.payableCode
        || (row.payableCode as string | undefined);
      return {
        sourceType,
        sourceId,
        sourceCode,
        payableId,
        payableCode: opt?.payableCode || (row.payableCode as string | undefined),
        lineKind: String(row.lineKind || 'goods'),
        requestAmount: Number(row.requestAmount),
        materialName: (row.materialName as string | undefined) || undefined,
        materialSpec: (row.materialSpec as string | undefined) || undefined,
        quantity: row.quantity != null && row.quantity !== '' ? Number(row.quantity) : undefined,
        materialUnit: (row.materialUnit as string | undefined) || undefined,
        sourceLineId: row.sourceLineId != null ? Number(row.sourceLineId) : undefined,
        taxRate:
          row.taxRate != null && row.taxRate !== '' && Number.isFinite(Number(row.taxRate))
            ? Number(row.taxRate)
            : undefined,
        lineNo: index + 1,
      };
    });
    const employeeAdvance = isEmployeeAdvancePaymentMethod(values.paymentMethod);
    const hidePayeeAccount = hidesSupplierPayeeAccount(values.paymentMethod);
    const applicationKind = formApplicationKind(values.applicationKind);
    try {
      sessionStorage.setItem(
        'kuaizhizao.paymentApplication.lastApplicationKind',
        applicationKind,
      );
    } catch {
      /* ignore quota / private mode */
    }
    const deptPayload = resolvePurchaseDepartmentPayload(
      values.department_id,
      resolveDepartmentName,
    );
    const payload = {
      ...(editId
        ? {}
        : { applicationCode: String(values.applicationCode ?? '').trim() || undefined }),
      supplierId: values.supplierId,
      supplierName: supplier?.name ?? values.supplierName,
      applicantId: values.applicantId ?? undefined,
      applicantName: (values.applicantName as string | undefined) ?? undefined,
      departmentId: deptPayload.department_id,
      departmentName: deptPayload.department_name,
      applicationKind,
      applicationDate: toApiDateString(values.applicationDate),
      expectedPaymentDate: toApiDateString(values.expectedPaymentDate),
      paymentMethod: values.paymentMethod,
      currency: String(values.currency ?? 'CNY').trim() || 'CNY',
      exchangeRate:
        values.exchangeRate != null && values.exchangeRate !== ''
          ? Number(values.exchangeRate)
          : undefined,
      bankAccountId: values.bankAccountId ?? undefined,
      buyerId: values.buyerId ?? undefined,
      buyerName: values.buyerName ?? undefined,
      paymentTerms: String(values.paymentTerms ?? '').trim() || undefined,
      advancePayeeId: employeeAdvance ? values.advancePayeeId : undefined,
      advancePayeeName: employeeAdvance
        ? String(values.advancePayeeName ?? '').trim() || undefined
        : undefined,
      invoiceStatus: values.invoiceStatus,
      supplierAccountName: hidePayeeAccount ? undefined : values.supplierAccountName,
      supplierBankName: hidePayeeAccount ? undefined : values.supplierBankName,
      supplierBankAccount: hidePayeeAccount ? undefined : values.supplierBankAccount,
      notes: values.notes,
      paymentReason: String(values.paymentReason ?? '').trim(),
      requirePaymentVoucher: Boolean(values.requirePaymentVoucher),
      attachments: normalizeDocumentAttachments(values.attachments),
      items: items.map((line) => ({
        ...line,
        lineKind:
          applicationKind === 'prepayment'
            ? 'prepayment'
            : String(line.lineKind || '').trim() === 'prepayment'
              ? 'goods'
              : line.lineKind || 'goods',
      })),
    };
    setPaymentFormBusy(true);
    let savedId = editId;
    try {
      if (editId) {
        await updatePaymentApplication(editId, payload);
      } else {
        const created = await createPaymentApplication({
          ...payload,
          ...(shouldCommit ? {} : { skipPostCreateLifecycle: true }),
        });
        savedId = created.id;
        setEditId(created.id);
      }
      if (shouldCommit && savedId != null) {
        try {
          await submitPaymentApplication(savedId);
        } catch (error) {
          setEditId(savedId);
          messageApi.error(getApiErrorMessage(error, t('common.saveFailed')));
          actionRef.current?.reload();
          return;
        }
        messageApi.success(t('app.kuaizhizao.paymentApplication.committed'));
      } else if (wasEdit) {
        messageApi.success(t('common.updateSuccess'));
      } else {
        messageApi.success(t('common.createSuccess'));
      }
      leavePaymentApplicationFormPage();
      setEditId(null);
      setEditingStatus(null);
      actionRef.current?.reload();
    } finally {
      setPaymentFormBusy(false);
    }
  };

  const paymentApplicationCanCommit =
    isCreatePage
    || editId == null
    || ['', '草稿', 'draft', 'DRAFT', '已驳回', 'REJECTED', 'rejected'].includes(
      String(editingStatus || '').trim(),
    );

  const toolbarPushMenuItems = useMemo(
    () => buildUniPushMenuItems([
      {
        key: 'push-payment',
        label: t('app.kuaizhizao.paymentApplication.pushPayment'),
        targetDocumentType: 'payment',
        disabledReason:
          selectedApplicationForToolbar
          && (
            perms.canAction?.('push') !== true
            || selectedApplicationForToolbar.capabilities?.push_payment?.allowed !== true
          )
            ? t('app.kuaizhizao.paymentApplication.toolbar.pushNotAllowed')
            : undefined,
        onClick: () => {
          const row = selectedApplicationForToolbar;
          if (!row?.id) return;
          void getPaymentApplication(row.id).then((full) => {
            setDetail(full);
            setPushPaymentOpen(true);
          }).catch((error: unknown) => {
            messageApi.error(getApiErrorMessage(error, t('common.loadFailed')));
          });
        },
      },
    ]),
    [messageApi, perms, selectedApplicationForToolbar, t],
  );

  const toolbarPushDisabledReason = buildUniPushToolbarDisabledReason(t, {
    selectedCount: selectedRowKeys.length,
    hasSelectedRecord: Boolean(selectedApplicationForToolbar),
  });

  async function handleCopySelectedPaymentApplication() {
    const row = selectedApplicationForToolbar;
    if (!row?.id) {
      messageApi.warning(t('app.kuaizhizao.paymentApplication.selectToCopy'));
      return;
    }
    try {
      const full = await getPaymentApplication(row.id);
      const formItems = (await buildPaymentApplicationEditFormItems(
        full.applicationKind,
        full.items ?? [],
      )).map((line) => ({
        lineKind: line.lineKind,
        requestAmount: line.requestAmount,
        materialName: line.materialName,
        materialSpec: line.materialSpec,
        quantity: line.quantity,
        materialUnit: line.materialUnit,
        taxRate:
          line.taxRate != null && Number(line.taxRate) >= 0 ? Number(line.taxRate) : undefined,
      }));
      pendingEditValuesRef.current = {
        supplierId: full.supplierId,
        applicationDate: dayjs(),
        expectedPaymentDate: coerceFormDate(full.expectedPaymentDate),
        paymentMethod: full.paymentMethod || BANK_TRANSFER_PAYMENT_METHOD,
        advancePayeeId: full.advancePayeeId,
        advancePayeeName: full.advancePayeeName,
        applicationKind: formApplicationKind(full.applicationKind),
        invoiceStatus: full.invoiceStatus,
        currency: full.currency || 'CNY',
        exchangeRate: full.exchangeRate ?? 1,
        bankAccountId: full.bankAccountId ?? undefined,
        buyerId: full.buyerId ?? undefined,
        buyerName: full.buyerName ?? undefined,
        paymentTerms: full.paymentTerms,
        supplierAccountName: full.supplierAccountName,
        supplierBankName: full.supplierBankName,
        supplierBankAccount: full.supplierBankAccount,
        notes: full.notes,
        requirePaymentVoucher: Boolean(full.requirePaymentVoucher),
        attachments: mapAttachmentsToUploadList(
          full.attachments as Parameters<typeof mapAttachmentsToUploadList>[0],
        ),
        headerRequestAmount: full.totalRequestAmount,
        items: formItems,
      };
      formPageInitKeyRef.current = null;
      navigate(PAYMENT_APPLICATION_CREATE_PATH);
    } catch (error) {
      messageApi.error(getApiErrorMessage(error, t('common.loadFailed')));
    }
  }

  const handlePaymentFormValuesChange = useCallback(
    (changedValues: Record<string, unknown>, allValues: Record<string, unknown>) => {
      if (Object.prototype.hasOwnProperty.call(changedValues, 'items')) {
        syncHeaderRequestAmountFromLineItems();
        return;
      }
      if (skipHeaderDrivenLineUpdateRef.current) {
        skipHeaderDrivenLineUpdateRef.current = false;
        return;
      }
      if (!Object.prototype.hasOwnProperty.call(changedValues, 'headerRequestAmount')) {
        return;
      }
      const rows = normalizeFormListItems<Record<string, unknown>>(allValues.items);
      if (!rows.length) {
        return;
      }
      const kind = formApplicationKind(allValues.applicationKind);
      const nextAmount = Number(changedValues.headerRequestAmount);
      if (!Number.isFinite(nextAmount)) {
        return;
      }
      if (
        kind === 'prepayment'
        && rows.every((row) => isPrepaymentPurchaseOrderFormLine(row, kind))
      ) {
        formRef.current?.setFieldsValue({
          items: applyHeaderAmountToPrepaymentLines(nextAmount, rows),
        });
        return;
      }
      if (rows.length !== 1) {
        return;
      }
      formRef.current?.setFieldsValue({
        items: [{ ...rows[0], requestAmount: nextAmount }],
      });
    },
    [formRef, syncHeaderRequestAmountFromLineItems],
  );

  const triggerPaymentApplicationCommit = useCallback(() => {
    commitAfterSaveRef.current = true;
    void formRef.current
      ?.validateFields()
      .then((values) => handleSave(values as Record<string, unknown>))
      .catch((error: unknown) => {
        commitAfterSaveRef.current = false;
        if (error && typeof error === 'object' && 'errorFields' in (error as object)) return;
        messageApi.error(getApiErrorMessage(error, t('common.saveFailed')));
      });
  }, [formRef, handleSave, messageApi, t]);

  useSubmitShortcut(() => {
    void formRef.current
      ?.validateFields()
      .then((values) => handleSave(values as Record<string, unknown>))
      .catch(() => {});
  }, isFormPage);

  if (isFormPage) {
    return (
      <>
        <DocumentFormPageLayout
          header={
            <>
              <Space align="center" size={8}>
                <Button
                  type="text"
                  icon={<ArrowLeftOutlined />}
                  aria-label={t('common.back')}
                  onClick={leavePaymentApplicationFormPage}
                />
                <Typography.Title level={4} style={DOCUMENT_DETAIL_PAGE_TITLE_STYLE}>
                  {isCreatePage
                    ? t('app.kuaizhizao.paymentApplication.create')
                    : t('app.kuaizhizao.paymentApplication.editTitle')}
                </Typography.Title>
              </Space>
              <DocumentFormPageHeaderActions
                onCancel={leavePaymentApplicationFormPage}
                onSaveDraft={() => {
                  void formRef.current
                    ?.validateFields()
                    .then((values) => handleSave(values as Record<string, unknown>))
                    .catch((error: unknown) => {
                      if (error && typeof error === 'object' && 'errorFields' in (error as object)) return;
                      messageApi.error(getApiErrorMessage(error, t('common.saveFailed')));
                    });
                }}
                onPrimarySubmit={() => {
                  void formRef.current
                    ?.validateFields()
                    .then((values) => handleSave(values as Record<string, unknown>))
                    .catch((error: unknown) => {
                      if (error && typeof error === 'object' && 'errorFields' in (error as object)) return;
                      messageApi.error(getApiErrorMessage(error, t('common.saveFailed')));
                    });
                }}
                isCreatePage={isCreatePage}
                showSaveDraft={false}
                canSubmitAfterSave={false}
                showCommitSubmit={paymentApplicationCanCommit}
                saveDraftLoading={paymentFormBusy}
                commitSubmitLoading={paymentFormBusy}
                onCommitSubmit={triggerPaymentApplicationCommit}
              />
            </>
          }
        >
          <Spin spinning={formPageLoading || paymentFormBusy}>
            <div className="form-modal-content-inner">
              <ProForm
                formRef={formRef}
                layout="vertical"
                submitter={false}
                onFinish={async (values) => {
                  try {
                    await handleSave(values as Record<string, unknown>);
                  } catch (error) {
                    messageApi.error(getApiErrorMessage(error, t('common.saveFailed')));
                  }
                }}
                scrollToFirstError
                onValuesChange={handlePaymentFormValuesChange}
              >
        <PaymentApplicationLineItemsHeaderSync
          syncHeaderFromLines={syncHeaderRequestAmountFromLineItems}
        />
        <DetailDrawerSection titleAccent title={t('app.uniDetail.sectionBasic')}>
        <div className="document-form-untitled-groups">
          <div className="document-form-untitled-group">
        <Row gutter={[SALES_FORM_ROW_GUTTER, SALES_FORM_ROW_GUTTER]}>
          <Col {...paymentApplicationFifthCol(0)}>
            <ProFormText
              name="applicationCode"
              label={t('app.kuaizhizao.paymentApplication.applicationCode')}
              disabled={editId != null}
              placeholder={editId != null ? undefined : t('common.autoCodePlaceholder')}
              fieldProps={{ maxLength: 50 }}
            />
          </Col>
          <Col {...paymentApplicationFifthCol(1)}>
            <ProFormSelect
              name="supplierId"
              label={t('app.kuaizhizao.paymentApplication.supplierName')}
              rules={[{ required: true }]}
              options={supplierOptions.map((s) => ({ value: s.id, label: s.name }))}
              fieldProps={{
                showSearch: true,
                optionFilterProp: 'label',
                onChange: (v) => {
                  void onSupplierChange(Number(v));
                  formRef.current?.setFieldsValue({ items: [], headerRequestAmount: undefined });
                },
              }}
            />
          </Col>
          <Col {...paymentApplicationFifthCol(1)}>
            <ProFormDatePicker
              name="applicationDate"
              label={t('app.kuaizhizao.paymentApplication.applicationDate')}
              rules={[{ required: true }]}
              fieldProps={{ style: { width: '100%' } }}
            />
          </Col>
          <Col {...paymentApplicationFifthCol(2)}>
            <ProFormDatePicker
              name="expectedPaymentDate"
              label={t('app.kuaizhizao.paymentApplication.expectedPaymentDate')}
              fieldProps={{ style: { width: '100%' } }}
            />
          </Col>
          <Col {...paymentApplicationFifthCol(3)}>
            <ProFormSelect
              name="paymentMethod"
              label={t('app.kuaizhizao.paymentApplication.paymentMethod')}
              rules={[{ required: true }]}
              options={paymentMethodOptions}
            />
          </Col>
          <Col {...paymentApplicationFifthCol(0)}>
            <EquipmentPersonSelect
              uuidFieldName="applicantUuid"
              idFieldName="applicantId"
              nameFieldName="applicantName"
              label={t('app.kuaizhizao.paymentApplication.applicantName')}
              formRef={formRef}
              onUserChange={(user) => {
                const picked = Array.isArray(user) ? user[0] : user;
                const memberships = picked?.membership_departments;
                if (Array.isArray(memberships)) {
                  setApplicantDeptMembershipUuids(memberships.map((m) => m.uuid));
                  const resolved = resolveDepartmentOnPersonChange(
                    { membership_departments: memberships },
                    departmentOptions,
                  );
                  formRef.current?.setFieldsValue({
                    department_id: resolved.department_id ?? undefined,
                    department_name: resolved.department_name ?? undefined,
                  });
                } else {
                  setApplicantDeptMembershipUuids(null);
                }
              }}
            />
          </Col>
          <Col {...paymentApplicationFifthCol(1)}>
            <PurchaseDepartmentFormField
              required
              options={filterPurchaseDepartmentOptionsByMembershipUuids(
                applicantDeptMembershipUuids,
                departmentOptions,
              )}
              loading={departmentOptionsLoading}
            />
          </Col>
        <ProFormDependency name={['paymentMethod']}>
          {({ paymentMethod: method }) => {
            const hidePayee = hidesSupplierPayeeAccount(method);
            return (
              <>
                <Col {...paymentApplicationFifthCol(0)}>
                  <ProFormSelect
                    name="invoiceStatus"
                    label={t('app.kuaizhizao.paymentApplication.invoiceStatus')}
                    rules={[{ required: true, message: t('common.required') }]}
                    options={invoiceStatusOptions}
                  />
                </Col>
                <Col {...paymentApplicationFifthCol(1)}>
                  <ProFormDigit
                    name="headerRequestAmount"
                    label={t('app.kuaizhizao.paymentApplication.totalRequestAmount')}
                    min={0.01}
                    fieldProps={{ precision: 2, style: { width: '100%' }, readOnly: true }}
                  />
                </Col>
                {!hidePayee ? (
                  <Col {...paymentApplicationFifthCol(2)}>
                    <PaymentApplicationSupplierPayeeSection />
                  </Col>
                ) : null}
                <Col {...paymentApplicationFifthCol(0)}>
                  <ProFormItem
                    name="applicationKind"
                    label={t('app.kuaizhizao.paymentApplication.applicationKind')}
                    initialValue="goods"
                    rules={[{ required: true }]}
                  >
                    <ThemedSegmented
                      className="form-field-segmented"
                      style={{ width: 'fit-content', maxWidth: '100%' }}
                      options={[
                        {
                          label: t('app.kuaizhizao.paymentApplication.applicationKind.goods'),
                          value: 'goods',
                        },
                        {
                          label: t('app.kuaizhizao.paymentApplication.applicationKind.prepayment'),
                          value: 'prepayment',
                        },
                      ]}
                      onChange={(next) => {
                        const lineKind = lineKindFromApplicationKind(next);
                        const items = normalizeFormListItems<Record<string, unknown>>(
                          formRef.current?.getFieldValue('items'),
                        );
                        if (!itemsCompatibleWithApplicationKind(items, lineKind)) {
                          formRef.current?.setFieldsValue({
                            applicationKind: lineKind,
                            items: [],
                          });
                          messageApi.info(t('app.kuaizhizao.paymentApplication.settlementTypeClearedLines'));
                          return;
                        }
                        formRef.current?.setFieldsValue({
                          applicationKind: lineKind,
                          items: items.map((row) => ({ ...row, lineKind })),
                        });
                      }}
                    />
                  </ProFormItem>
                </Col>
                <Col {...paymentApplicationFifthCol(0)}>
                  <ProFormSwitch
                    name="requirePaymentVoucher"
                    label={t('app.kuaizhizao.paymentApplication.requirePaymentVoucher')}
                    tooltip={t('app.kuaizhizao.paymentApplication.requirePaymentVoucherHint')}
                  />
                </Col>
              </>
            );
          }}
        </ProFormDependency>
          <Col {...paymentApplicationFifthCol(0)}>
            <ProFormSelect
              name="currency"
              label={t('app.kuaizhizao.purchaseOrder.form.currency')}
              placeholder={t('app.kuaizhizao.purchaseOrder.form.currencyPlaceholder')}
              initialValue="CNY"
              options={currencyOptions}
              fieldProps={{
                showSearch: true,
                loading: currencyOptionsLoading,
                optionFilterProp: 'label',
                onChange: (value: unknown) => {
                  if (isBaseCurrency(value)) {
                    formRef.current?.setFieldValue('exchangeRate', 1);
                  }
                },
              }}
            />
          </Col>
          <Col {...paymentApplicationFifthCol(1)}>
            <ProFormDependency name={['currency']}>
              {({ currency }) => (
                <ProFormDigit
                  name="exchangeRate"
                  label={t('app.kuaizhizao.purchaseOrder.form.exchangeRate')}
                  tooltip={t('app.kuaizhizao.purchaseOrder.form.exchangeRateHint')}
                  initialValue={1}
                  min={0.000001}
                  max={9999.999999}
                  fieldProps={{
                    precision: 6,
                    disabled: isBaseCurrency(currency),
                    style: { width: '100%' },
                  }}
                  rules={
                    isBaseCurrency(currency)
                      ? []
                      : [{ required: true, message: t('app.kuaizhizao.purchaseOrder.form.exchangeRateRequired') }]
                  }
                />
              )}
            </ProFormDependency>
          </Col>
          <Col {...paymentApplicationFifthCol(2)}>
            <PaymentApplicationBankAccountField accounts={bankAccounts} />
          </Col>
          <Col {...paymentApplicationFifthCol(3)}>
            <PaymentApplicationBuyerField />
          </Col>
          <Col {...paymentApplicationFifthCol(4)}>
            <ProFormText
              name="paymentTerms"
              label={t('app.kuaizhizao.paymentApplication.paymentTerms')}
              fieldProps={{ maxLength: 200 }}
            />
          </Col>
        <ProFormDependency name={['paymentMethod']}>
          {({ paymentMethod: method }) =>
            method === EMPLOYEE_ADVANCE_PAYMENT_METHOD ? (
              <Col {...paymentApplicationFifthCol(0)}>
                <PaymentAdvancePayeeField
                  methodField="paymentMethod"
                  payeeIdField="advancePayeeId"
                  payeeNameField="advancePayeeName"
                  hostResource={KUAIZHIZAO_DOC_HOST.paymentApplication}
                  colProps={false}
                />
              </Col>
            ) : null
          }
        </ProFormDependency>
        </Row>
          </div>
          <div className="document-form-untitled-group">
            <Row gutter={SALES_FORM_ROW_GUTTER}>
              <Col span={24}>
                <ProFormTextArea
                  name="paymentReason"
                  label={t('app.kuaizhizao.paymentApplication.paymentReason')}
                  rules={[{ required: true, whitespace: true, message: t('common.required') }]}
                  fieldProps={{ rows: 2 }}
                />
              </Col>
            </Row>
          </div>
        </div>
        </DetailDrawerSection>

        <DetailDrawerSection titleAccent title={t('app.uniDetail.sectionLines')}>
        <DocumentDetailTableStyles />
        <PaymentApplicationFormPayableMaterialPreviewsProvider>
        <UniTableDetail
          name="items"
          title={t('app.kuaizhizao.paymentApplication.lines')}
          required
          disabledAdd
          onBatchSelect={formLinePull.openAddDetailPull}
          batchSelectText={t('common.addDetail')}
          summary={() => <PaymentApplicationLinesSummaryRow />}
          columns={[
            {
              title: t('app.kuaizhizao.paymentApplication.sourceType'),
              dataIndex: 'sourceType',
              width: 120,
              render: (_: unknown, field: FormListFieldData) => (
                <>
                  <Form.Item name={[field.name, 'sourceType']} hidden>
                    <Input />
                  </Form.Item>
                  <Form.Item name={[field.name, 'sourceId']} hidden>
                    <Input />
                  </Form.Item>
                  <Form.Item name={[field.name, 'sourceCode']} hidden>
                    <Input />
                  </Form.Item>
                  <Form.Item name={[field.name, 'payableCode']} hidden>
                    <Input />
                  </Form.Item>
                  <Form.Item name={[field.name, 'lineKind']} hidden>
                    <Input />
                  </Form.Item>
                  <Form.Item shouldUpdate style={{ margin: 0 }}>
                    {() => {
                      const st = formRef.current?.getFieldValue(['items', field.name, 'sourceType']);
                      return paymentApplicationSourceTypeLabel(t, st);
                    }}
                  </Form.Item>
                </>
              ),
            },
            {
              title: t('app.kuaizhizao.paymentApplication.sourceCode'),
              dataIndex: 'sourceCode',
              width: 160,
              render: (_: unknown, field: FormListFieldData) => (
                <Form.Item shouldUpdate style={{ margin: 0 }}>
                  {() => {
                    const code = formRef.current?.getFieldValue(['items', field.name, 'sourceCode']);
                    const payableCode = formRef.current?.getFieldValue([
                      'items',
                      field.name,
                      'payableCode',
                    ]);
                    return String(code || payableCode || '—');
                  }}
                </Form.Item>
              ),
            },
            {
              title: t('app.kuaizhizao.common.colLineMaterials'),
              key: 'lineMaterials',
              width: PAYMENT_APPLICATION_FORM_LINE_MATERIALS_WIDTH,
              ellipsis: false,
              render: (_: unknown, field: FormListFieldData) => (
                <PaymentApplicationFormLineMaterialsCell field={field} formRef={formRef} />
              ),
            },
            {
              title: t('app.kuaizhizao.paymentApplication.quantity'),
              dataIndex: 'quantity',
              width: 100,
              render: (_: unknown, field: FormListFieldData) => (
                <Form.Item shouldUpdate style={{ margin: 0 }}>
                  {() => {
                    const qty = formRef.current?.getFieldValue(['items', field.name, 'quantity']);
                    const unit = formRef.current?.getFieldValue([
                      'items',
                      field.name,
                      'materialUnit',
                    ]);
                    if (qty == null || qty === '') return '—';
                    const unitText = unit ? ` ${unit}` : '';
                    return `${qty}${unitText}`;
                  }}
                </Form.Item>
              ),
            },
            {
              title: t('app.kuaizhizao.purchaseOrder.col.taxRate'),
              dataIndex: 'taxRate',
              width: 72,
              align: 'right' as const,
              render: (_: unknown, field: FormListFieldData) => (
                <>
                  <Form.Item name={[field.name, 'taxRate']} hidden>
                    <Input />
                  </Form.Item>
                  <Form.Item shouldUpdate style={{ margin: 0 }}>
                    {() => {
                      const raw = formRef.current?.getFieldValue(['items', field.name, 'taxRate']);
                      const num = Number(raw);
                      return Number.isFinite(num) && num >= 0 ? `${num}%` : '—';
                    }}
                  </Form.Item>
                </>
              ),
            },
            {
              title: t('app.kuaizhizao.paymentApplication.payableCode'),
              dataIndex: 'payableId',
              width: 200,
              render: (_: unknown, field: FormListFieldData) => (
                <>
                  <Form.Item name={[field.name, 'payableId']} hidden>
                    <Input />
                  </Form.Item>
                  <Form.Item
                    noStyle
                    dependencies={[
                      ['items', field.name, 'lineKind'],
                      ['items', field.name, 'sourceType'],
                      ['items', field.name, 'payableCode'],
                    ]}
                  >
                    {() => {
                      const lineKind = formRef.current?.getFieldValue(['items', field.name, 'lineKind']);
                      const sourceType = formRef.current?.getFieldValue([
                        'items',
                        field.name,
                        'sourceType',
                      ]);
                      const needsPayable = paymentApplicationLineNeedsPayable(lineKind, sourceType);
                      if (!needsPayable) {
                        return (
                          <span style={{ color: 'var(--ant-color-text-secondary)' }}>
                            {t('app.kuaizhizao.paymentApplication.payableOptionalPrepayment')}
                          </span>
                        );
                      }
                      const payableCode = formRef.current?.getFieldValue([
                        'items',
                        field.name,
                        'payableCode',
                      ]);
                      return String(payableCode || '—');
                    }}
                  </Form.Item>
                </>
              ),
            },
            {
              title: t('app.kuaizhizao.paymentApplication.orderTotalAmount'),
              dataIndex: 'sourceOrderAmount',
              width: 140,
              align: 'right',
              fixed: 'right',
              onHeaderCell: () => ({ className: 'uni-detail-fixed-amount-header' }),
              render: (_: unknown, field: FormListFieldData) => (
                <>
                  <Form.Item name={[field.name, 'sourceOrderAmount']} hidden>
                    <Input />
                  </Form.Item>
                  <Form.Item name={[field.name, 'maxRequestAmount']} hidden>
                    <Input />
                  </Form.Item>
                  <Form.Item shouldUpdate style={{ margin: 0 }}>
                    {() => {
                      const row = normalizeFormListItems<Record<string, unknown>>(
                        formRef.current?.getFieldValue('items'),
                      )[field.name];
                      const amount = row ? resolvePaymentApplicationFormLineOrderAmount(row) : 0;
                      return amount > 0 ? formatCurrencyAmount(amount) : '—';
                    }}
                  </Form.Item>
                </>
              ),
            },
            {
              title: t('app.kuaizhizao.paymentApplication.requestAmount'),
              dataIndex: 'requestAmount',
              width: 140,
              align: 'right',
              fixed: 'right',
              onHeaderCell: () => ({ className: 'uni-detail-fixed-amount-header' }),
              render: (_: unknown, field: FormListFieldData) => (
                <Form.Item
                  name={[field.name, 'requestAmount']}
                  style={{ margin: 0 }}
                  rules={[{ required: true }]}
                >
                  <InputNumber size="small" min={0.01} precision={2} style={{ width: '100%' }} />
                </Form.Item>
              ),
            },
          ]}
        />
        </PaymentApplicationFormPayableMaterialPreviewsProvider>
        <ProFormTextArea
          name="notes"
          label={t('app.kuaizhizao.paymentApplication.notes')}
          fieldProps={{ rows: 3 }}
        />
        </DetailDrawerSection>

        <DetailDrawerSection titleAccent title={t('app.uniDetail.sectionAttachments')} marginBottom={0}>
          <DocumentAttachmentsField category="payment_application_attachments" label={false} />
        </DetailDrawerSection>
              </ProForm>
            </div>
          </Spin>
        </DocumentFormPageLayout>
        {formLinePull.renderPullModals()}
      </>
    );
  }

  return (
    <>
      {paymentApplicationAuditModal}
      <ListPageTemplate>
        <UniTable<PaymentApplication>
          actionRef={actionRef}
          permissionResource={RESOURCE}
          pinnedTabsField={[...PAYMENT_APPLICATION_PINNED_TABS_FIELDS]}
          columnPersistenceId="apps.kuaizhizao.pages.purchase-management.payment-applications-width-v10"
          headerTitle={t('app.kuaizhizao.menu.purchase-management.payment-applications')}
          rowKey="id"
          columns={columns}
          showAdvancedSearch
          showCreateButton={false}
          toolBarRender={() => [
            ...(perms.canCreate ? [
              <UniPullCreateToolbar
                key="create-payment-application-with-pull"
                compactKey="create-payment-application-with-pull"
                createIcon={<PlusOutlined />}
                createLabel={t('app.kuaizhizao.paymentApplication.create')}
                onCreate={() => void openCreate()}
                menuItems={[
                  ...pullCreateMenuItems,
                  { type: 'divider', key: 'copy-selected-divider' },
                  {
                    key: 'copy-selected',
                    label: t('app.kuaizhizao.paymentApplication.copySelectedCreate'),
                    disabled: !selectedApplicationForToolbar,
                    onClick: () => void handleCopySelectedPaymentApplication(),
                  },
                ]}
              />,
            ] : []),
            <UniPushToolbarButton
              key={`payment-application-push-${selectedApplicationForToolbar?.id ?? 'none'}`}
              menuItems={toolbarPushMenuItems}
              disabled={selectedRowKeys.length !== 1 || !selectedApplicationForToolbar}
              disabledReason={toolbarPushDisabledReason}
              sourceDocument={
                selectedApplicationForToolbar?.id
                  ? { type: 'payment_application', id: Number(selectedApplicationForToolbar.id) }
                  : null
              }
              pushTargets={{ 'push-payment': 'payment' }}
            />,
            <UniBatchMenuButton
              key="payment-application-submit"
              selectedRowKeys={selectedRowKeys}
              menuItems={paymentApplicationToolbarAuditMenus.submit}
              buttonText={t('common.submit')}
            />,
            <UniBatchMenuButton
              key="payment-application-audit"
              selectedRowKeys={selectedRowKeys}
              menuItems={paymentApplicationToolbarAuditMenus.audit}
              buttonText={t('components.uniAction.audit')}
            />,
          ]}
          enableRowSelection
          selectedRowKeys={selectedRowKeys}
          onRowSelectionChange={setSelectedRowKeys}
          showDeleteButton={perms.canDelete}
          deleteButtonText={t('common.delete')}
          onDelete={handleBatchDelete}
          deleteConfirmTitle={(count) =>
            t('app.kuaizhizao.paymentApplication.confirmBatchDelete', { count })
          }
          toolBarActionsAfterDelete={[]}
          toolBarActionsAfterBatch={[
            <UniBatchMenuButton
              key="payment-application-batch-actions"
              selectedRowKeys={selectedRowKeys}
              menuItems={paymentApplicationToolbarBatchMenuItems}
              buttonText={t('components.uniBatch.batchActions')}
              appendAuditDetail={false}
            />,
          ]}
          rightToolBarActionsBeforeExport={[
            <UniCapabilityBatchButton
              key="payment-application-print"
              selectedRowKeys={selectedRowKeys}
              selectedRecords={selectedApplicationsForBatch}
              capabilityKey="print"
              permAllowed={perms.canPrint}
              allowEmptyRun
              batchAllowed={(records, perm) =>
                Boolean(perm) &&
                (records.length === 0 ||
                  records.some((record) => record.capabilities?.print?.allowed === true))
              }
              onRunSelected={async (ids) => {
                const loadFilteredRows = async () =>
                  fetchAllListItems<PaymentApplication>((p) =>
                    listPaymentApplications({
                      ...lastPaymentApplicationListQueryRef.current,
                      ...p,
                    }),
                  );
                let candidates: PaymentApplication[] = [];
                if (ids.length > 0) {
                  const fromPage = ids
                    .map((id) => tableRowsRef.current.find((row) => Number(row.id) === Number(id)))
                    .filter((row): row is PaymentApplication => row != null);
                  if (fromPage.length === ids.length) {
                    candidates = fromPage;
                  } else {
                    const allRows = await loadFilteredRows();
                    const idSet = new Set(ids.map((id) => Number(id)));
                    candidates = allRows.filter((row) => row.id != null && idSet.has(Number(row.id)));
                  }
                } else {
                  candidates = await loadFilteredRows();
                }
                const printable = candidates.filter((row) => row.capabilities?.print?.allowed === true);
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
                const printIds = capped.rows.map((row) => Number(row.id)).filter((id) => id > 0);
                openPrint({
                  documentType: 'payment_application',
                  documentId: printIds[0],
                  documentIds: printIds,
                });
              }}
              labels={{
                single: t('components.uniAction.print'),
                batch: t('components.uniAction.print'),
              }}
              icon={<PrinterOutlined />}
              size="medium"
            />,
          ]}
          showExportButton
          onExport={async (type, keys, pageData) => {
            try {
              let items =
                type === 'currentPage'
                  ? (pageData ?? [])
                  : await fetchAllListItems((p) => listPaymentApplications(p));
              if (type === 'currentPage' && pageData?.length) {
                items = pageData;
              } else if (type === 'selected' && keys?.length) {
                items = items.filter(
                  (d: PaymentApplication) => d.id != null && keys.includes(d.id),
                );
              }
              if (items.length === 0) {
                messageApi.warning(t('common.noDataToExport'));
                return;
              }
              await downloadRecordsAsXlsx(
                items as Array<Record<string, unknown>>,
                `payment-applications-${todaySiteDateString()}.xlsx`,
              );
              messageApi.success(t('common.exportSuccess', { count: items.length }));
            } catch (error: any) {
              messageApi.error(error?.message || t('common.exportFailed'));
            }
          }}
          onTableDataChange={(rows) => {
            tableRowsRef.current = rows;
          }}
          skipFuzzyPinyinClientFilter
          request={async (params, _sort, _filter, searchFormValues) => {
            const listParams = resolvePaymentApplicationListParams(searchFormValues);
            lastPaymentApplicationListQueryRef.current = { ...listParams };
            const res = await listPaymentApplications({
              skip: ((params.current ?? 1) - 1) * (params.pageSize ?? 20),
              limit: params.pageSize ?? 20,
              ...listParams,
            });
            return { data: res.data, success: true, total: res.total };
          }}
        />
      </ListPageTemplate>

      <DetailDrawerTemplate
        open={detailOpen}
        onClose={() => setDetailOpen(false)}
        width={DRAWER_CONFIG.STANDARD_WIDTH}
        title={detail?.applicationCode}
        extra={
          detail ? (
            <Space>
              {perms.canDelete && detail.capabilities?.delete?.allowed === true ? (
                <ActionConfirmPopconfirm
                  {...rowActionKind('delete')}
                  title={t('app.kuaizhizao.paymentApplication.deleteTitle')}
                  description={t('app.kuaizhizao.paymentApplication.deleteContent', {
                    code: detail.applicationCode,
                  })}
                  okType="danger"
                  onConfirm={() => executeDeleteOne(detail)}
                >
                  <Button {...rowActionKind('delete')} danger onClick={(e) => e.stopPropagation()}>
                    {t('common.delete')}
                  </Button>
                </ActionConfirmPopconfirm>
              ) : null}
              <UniWorkflowActions
                record={detail}
                entityType="payment_application"
                entityName={t('app.kuaizhizao.paymentApplication.entityName')}
                statusField="status"
                reviewStatusField="reviewStatus"
                {...paymentApplicationWorkflowStatuses}
                theme="default"
                size="medium"
                onSuccess={() => {
                  void getPaymentApplication(detail.id).then(setDetail);
                  actionRef.current?.reload();
                }}
              />
              {detail.capabilities?.push_payment?.allowed && perms.canAction?.('push') ? (
                <Button type="primary" onClick={openPushPaymentModal}>
                  {t('app.kuaizhizao.paymentApplication.pushPayment')}
                </Button>
              ) : null}
            </Space>
          ) : null
        }
      >
        {detail ? (
          <>
            <Descriptions column={2} size="small" bordered>
              <Descriptions.Item label={t('app.kuaizhizao.paymentApplication.supplierName')}>
                {renderDocumentPartyNameDisplay(detail.supplierName, RESOURCE, 'supplier_name')}
              </Descriptions.Item>
              <Descriptions.Item label={t('app.kuaizhizao.paymentApplication.col.paymentSettlement')}>
                {(() => {
                  const settlement = resolvePaymentApplicationSettlementDisplay(detail);
                  if (!settlement) return '—';
                  return renderDocumentStatusTag(settlement.label, settlement.raw);
                })()}
              </Descriptions.Item>
              <Descriptions.Item label={t('app.kuaizhizao.purchase.field.department')}>
                {detail.departmentName?.trim() || '—'}
              </Descriptions.Item>
              <Descriptions.Item label={t('app.kuaizhizao.paymentApplication.invoiceStatus')}>
                {detail.invoiceStatus || '—'}
              </Descriptions.Item>
              <Descriptions.Item label={t('app.kuaizhizao.paymentApplication.applicantName')}>
                {detail.applicantName || '—'}
              </Descriptions.Item>
              <Descriptions.Item label={t('app.kuaizhizao.paymentApplication.reviewerName')}>
                {detail.reviewerName || '—'}
              </Descriptions.Item>
              <Descriptions.Item label={t('app.kuaizhizao.purchaseOrder.form.buyer')}>
                {detail.buyerName?.trim() || '—'}
              </Descriptions.Item>
              <Descriptions.Item label={t('app.kuaizhizao.paymentApplication.paymentTerms')}>
                {detail.paymentTerms?.trim() || '—'}
              </Descriptions.Item>
              <Descriptions.Item label={t('app.kuaizhizao.paymentApplication.applicationDate')}>
                {detail.applicationDate ? formatDateBySiteSetting(detail.applicationDate) : '—'}
              </Descriptions.Item>
              <Descriptions.Item label={t('app.kuaizhizao.paymentApplication.expectedPaymentDate')}>
                {detail.expectedPaymentDate
                  ? formatDateBySiteSetting(detail.expectedPaymentDate)
                  : '—'}
              </Descriptions.Item>
              <Descriptions.Item label={t('app.kuaizhizao.purchaseOrder.form.currency')}>
                {detail.currency || 'CNY'}
              </Descriptions.Item>
              <Descriptions.Item label={t('app.kuaizhizao.purchaseOrder.form.exchangeRate')}>
                {detail.exchangeRate != null ? String(Number(detail.exchangeRate)) : '—'}
              </Descriptions.Item>
              <Descriptions.Item label={t('app.kuaizhizao.paymentApplication.totalRequestAmount')}>
                {renderDocumentAmountDisplay(
                  detail.totalRequestAmount,
                  RESOURCE,
                  'total_request_amount',
                  detail.currency,
                )}
              </Descriptions.Item>
              <Descriptions.Item label={t('app.kuaizhizao.paymentApplication.remainingAmount')}>
                {renderDocumentAmountDisplay(
                  detail.remainingAmount,
                  RESOURCE,
                  'remaining_amount',
                  detail.currency,
                )}
              </Descriptions.Item>
              <Descriptions.Item label={t('app.kuaizhizao.paymentApplication.paidAmount')}>
                {renderDocumentAmountDisplay(
                  detail.paidAmount,
                  RESOURCE,
                  'paid_amount',
                  detail.currency,
                )}
              </Descriptions.Item>
              <Descriptions.Item label={t('app.kuaizhizao.paymentApplication.paymentMethod')}>
                {formatPaymentMethod(detail.paymentMethod, t)}
              </Descriptions.Item>
              <Descriptions.Item label={t('app.kuaizhizao.paymentApplication.applicationKind')}>
                {formApplicationKind(detail.applicationKind) === 'prepayment'
                  ? t('app.kuaizhizao.paymentApplication.applicationKind.prepayment')
                  : t('app.kuaizhizao.paymentApplication.applicationKind.goods')}
              </Descriptions.Item>
              <Descriptions.Item label={t('app.kuaizhizao.paymentApplication.paymentAccount')}>
                {resolvePaymentApplicationBankAccountLabel(bankAccounts, detail.bankAccountId)}
              </Descriptions.Item>
              {isEmployeeAdvancePaymentMethod(detail.paymentMethod) ? (
                <Descriptions.Item label={t('app.kuaicaiwu.payment.advancePayee')}>
                  {detail.advancePayeeName || '—'}
                </Descriptions.Item>
              ) : null}
              {!hidesSupplierPayeeAccount(detail.paymentMethod) ? (
                <>
                  <Descriptions.Item label={t('app.kuaizhizao.paymentApplication.supplierAccountName')}>
                    {detail.supplierAccountName || '—'}
                  </Descriptions.Item>
                  <Descriptions.Item label={t('app.kuaizhizao.paymentApplication.supplierBankName')}>
                    {detail.supplierBankName || '—'}
                  </Descriptions.Item>
                  <Descriptions.Item label={t('app.kuaizhizao.paymentApplication.supplierBankAccount')}>
                    {detail.supplierBankAccount || '—'}
                  </Descriptions.Item>
                </>
              ) : null}
              <Descriptions.Item label={t('app.kuaizhizao.paymentApplication.notes')} span={2}>
                {detail.notes?.trim() || '—'}
              </Descriptions.Item>
              <Descriptions.Item label={t('app.kuaizhizao.paymentApplication.requirePaymentVoucher')}>
                {detail.requirePaymentVoucher ? t('common.yes') : t('common.no')}
              </Descriptions.Item>
              <Descriptions.Item label={t('app.kuaizhizao.paymentApplication.attachments')} span={2}>
                {Array.isArray(detail.attachments) && detail.attachments.length > 0 ? (
                  <Space wrap size={[8, 4]}>
                    {detail.attachments.map((file, idx) => {
                      const name = String(
                        (file as { name?: string; original_name?: string }).name
                          || (file as { original_name?: string }).original_name
                          || (file as { uid?: string }).uid
                          || idx + 1,
                      );
                      return (
                        <Button
                          key={String((file as { uid?: string }).uid || idx)}
                          type="link"
                          size="small"
                          style={{ padding: 0, height: 'auto' }}
                          onClick={() =>
                            void openDocumentAttachment(
                              file as Parameters<typeof openDocumentAttachment>[0],
                            )
                          }
                        >
                          {name}
                        </Button>
                      );
                    })}
                  </Space>
                ) : (
                  '—'
                )}
              </Descriptions.Item>
            </Descriptions>
            {detail.linkedPayments && detail.linkedPayments.length > 0 ? (
              <Descriptions column={1} size="small" style={{ marginTop: 16 }}>
                <Descriptions.Item label={t('app.kuaizhizao.paymentApplication.linkedPayments')}>
                  <Space wrap size={[8, 4]}>
                    {detail.linkedPayments.map((p) => {
                      const canOpen = canOpenLinkedDocumentDetail('payment');
                      return (
                        <Button
                          key={p.id}
                          type="link"
                          size="small"
                          style={{ padding: 0, height: 'auto' }}
                          onClick={() => {
                            if (!canOpen || !linkedDetail) {
                              messageApi.warning(t('app.kuaizhizao.paymentApplication.linkedPaymentOpenFailed'));
                              return;
                            }
                            const ok = linkedDetail.openLinkedDocumentDetail('payment', p.id);
                            if (!ok) {
                              messageApi.warning(t('app.kuaizhizao.paymentApplication.linkedPaymentOpenFailed'));
                            }
                          }}
                        >
                          {p.code || p.id}
                        </Button>
                      );
                    })}
                  </Space>
                </Descriptions.Item>
              </Descriptions>
            ) : null}
            {detail.purchaseOrderSources && detail.purchaseOrderSources.length > 0 ? (
              <div style={{ marginTop: 16 }}>
                <Typography.Text strong>
                  {t('app.kuaizhizao.paymentApplication.sourcePurchaseOrders')}
                </Typography.Text>
                {detail.purchaseOrderSources.length === 1 ? (
                  <div style={{ marginTop: 12 }}>
                    <PaymentApplicationSourceOrderBlock
                      po={detail.purchaseOrderSources[0]}
                      canOpen={canOpenLinkedDocumentDetail('purchase_order')}
                      onOpen={(id) =>
                        void linkedDetail?.openLinkedDocumentDetail('purchase_order', id)
                      }
                    />
                  </div>
                ) : (
                  <Tabs
                    style={{ marginTop: 12 }}
                    items={detail.purchaseOrderSources.map((po) => ({
                      key: String(po.id),
                      label: po.orderCode || String(po.id),
                      children: (
                        <PaymentApplicationSourceOrderBlock
                          po={po}
                          canOpen={canOpenLinkedDocumentDetail('purchase_order')}
                          onOpen={(id) =>
                            void linkedDetail?.openLinkedDocumentDetail('purchase_order', id)
                          }
                        />
                      ),
                    }))}
                  />
                )}
              </div>
            ) : null}
            <DetailDrawerLinesScroll style={{ marginTop: 16 }}>
              <Table
                size="small"
                pagination={false}
                rowKey="id"
                tableLayout="fixed"
                style={{ minWidth: PAYMENT_APPLICATION_DETAIL_LINES_MIN_WIDTH }}
                dataSource={detail.items}
                columns={[
                  {
                    title: t('app.kuaizhizao.salesOrder.lineNo'),
                    dataIndex: 'lineNo',
                    width: PAYMENT_APPLICATION_DETAIL_LINE_WIDTH.lineNo,
                    render: (_, row) => row.lineNo ?? '—',
                  },
                  {
                    title: t('app.kuaizhizao.paymentApplication.sourceType'),
                    key: 'sourceType',
                    width: PAYMENT_APPLICATION_DETAIL_LINE_WIDTH.sourceType,
                    render: (_, row) => paymentApplicationSourceTypeLabel(t, row.sourceType),
                  },
                  {
                    title: t('app.kuaizhizao.paymentApplication.sourceCode'),
                    key: 'source',
                    width: PAYMENT_APPLICATION_DETAIL_LINE_WIDTH.sourceCode,
                    render: (_, row) => {
                      const st = String(row.sourceType ?? '').trim();
                      const sid = row.sourceId;
                      const code = row.sourceCode || row.payableCode;
                      if (!code && sid == null) return '—';
                      const docType = resolvePaymentApplicationLinkedDocType(st);
                      if (sid != null && canOpenLinkedDocumentDetail(docType)) {
                        return (
                          <Button
                            type="link"
                            size="small"
                            style={{ padding: 0, height: 'auto', whiteSpace: 'nowrap' }}
                            onClick={() =>
                              linkedDetail?.openLinkedDocumentDetail(docType, Number(sid))
                            }
                          >
                            {code || sid}
                          </Button>
                        );
                      }
                      return code || String(sid ?? '—');
                    },
                  },
                  {
                    title: t('app.kuaizhizao.common.colLineMaterials'),
                    key: 'lineMaterials',
                    width: PAYMENT_APPLICATION_DETAIL_LINE_WIDTH.lineMaterials,
                    ellipsis: false,
                    render: (_, row) => {
                      const preview = resolvePaymentApplicationLineMaterialPreview(row, {
                        purchaseOrderSources: detail.purchaseOrderSources,
                        poPreviewByOrderId: poLinePreviewByOrderId,
                        payablePreviewByPayableId: payableLinePreviewByPayableId,
                      });
                      const node = renderDocumentLineMaterialsPreview(preview, t);
                      return preview.length > 0 ? node : '—';
                    },
                  },
                  {
                    title: t('app.kuaizhizao.paymentApplication.quantity'),
                    key: 'quantity',
                    width: PAYMENT_APPLICATION_DETAIL_LINE_WIDTH.quantity,
                    align: 'right',
                    render: (_, row) => {
                      if (row.quantity == null) return '—';
                      const unit = row.materialUnit ? ` ${row.materialUnit}` : '';
                      return `${row.quantity}${unit}`;
                    },
                  },
                  {
                    title: t('app.kuaizhizao.purchaseOrder.col.taxRate'),
                    key: 'taxRate',
                    width: PAYMENT_APPLICATION_DETAIL_LINE_WIDTH.taxRate,
                    align: 'right' as const,
                    render: (_, row) =>
                      row.taxRate != null && Number(row.taxRate) > 0 ? `${Number(row.taxRate)}%` : '—',
                  },
                  {
                    title: t('app.kuaizhizao.paymentApplication.payableCode'),
                    dataIndex: 'payableCode',
                    width: PAYMENT_APPLICATION_DETAIL_LINE_WIDTH.payableCode,
                    ellipsis: true,
                  },
                  {
                    title: t('app.kuaizhizao.paymentApplication.requestAmount'),
                    dataIndex: 'requestAmount',
                    width: PAYMENT_APPLICATION_DETAIL_LINE_WIDTH.requestAmount,
                    align: 'right',
                    render: (v) => formatCurrencyAmount(v),
                  },
                  {
                    title: t('app.kuaizhizao.paymentApplication.paidAmount'),
                    dataIndex: 'paidAmount',
                    width: PAYMENT_APPLICATION_DETAIL_LINE_WIDTH.paidAmount,
                    align: 'right',
                    render: (v) => formatCurrencyAmount(v),
                  },
                ]}
              />
            </DetailDrawerLinesScroll>
          </>
        ) : null}
      </DetailDrawerTemplate>

      <ModalForm
        key={detail ? `push-payment-${detail.id}` : 'push-payment'}
        title={t('app.kuaizhizao.paymentApplication.pushPayment')}
        open={pushPaymentOpen}
        formRef={pushPaymentFormRef}
        initialValues={{
          payment_method: detail?.paymentMethod || BANK_TRANSFER_PAYMENT_METHOD,
          // 没改的话沿用申请的期望付款日与付款账户
          payment_date: coerceFormDate(detail?.expectedPaymentDate) ?? dayjs(),
          bank_account_id: detail?.bankAccountId ?? undefined,
          notes: detail
            ? t('app.kuaizhizao.paymentApplication.pushPaymentDefaultNotes', {
                code: detail.applicationCode,
              })
            : undefined,
        }}
        modalProps={{
          destroyOnHidden: true,
          confirmLoading: pushPaymentSubmitting,
          mask: { closable: !pushPaymentSubmitting },
        }}
        width={MODAL_CONFIG.STANDARD_WIDTH}
        grid
        onOpenChange={setPushPaymentOpen}
        onFinish={async (values) => {
          if (!detail) return false;
          try {
            assertBankAccountForPaymentMethod(
              values.payment_method as string,
              values.bank_account_id,
              t,
            );
          } catch (e) {
            messageApi.warning((e as Error).message);
            return false;
          }
          setPushPaymentSubmitting(true);
          try {
            const res = await pushPaymentApplicationToPayment(detail.id, {
              paymentMethod: values.payment_method,
              bankAccountId: values.bank_account_id,
              paymentDate: toApiDateString(values.payment_date),
              notes: values.notes,
            });
            messageApi.success(
              t('app.kuaizhizao.paymentApplication.pushPaymentSuccess', {
                code: String(res.payment_code ?? ''),
              }),
            );
            const full = await getPaymentApplication(detail.id);
            setDetail(full);
            actionRef.current?.reload();
            return true;
          } catch (e) {
            messageApi.error(
              getApiErrorMessage(e, t('app.kuaizhizao.paymentApplication.pushPaymentFailed')),
            );
            return false;
          } finally {
            setPushPaymentSubmitting(false);
          }
        }}
      >
        <ProFormSelect
          name="payment_method"
          label={t('app.kuaizhizao.paymentApplication.paymentMethod')}
          rules={[{ required: true }]}
          options={paymentMethodOptions}
          colProps={{ span: 12 }}
        />
        <ProFormDatePicker
          name="payment_date"
          label={t('app.kuaizhizao.paymentApplication.paymentDate')}
          rules={[{ required: true }]}
          fieldProps={{ style: { width: '100%' } }}
          colProps={{ span: 12 }}
        />
        <LedgerAccountFormFields
          accounts={bankAccounts}
          accountLabel={t('app.kuaicaiwu.payment.outBankAccount')}
          noteLabel={t('app.kuaicaiwu.payment.outAccountNote')}
        />
        <ProFormTextArea
          name="notes"
          label={t('app.kuaizhizao.paymentApplication.notes')}
          fieldProps={{ rows: 2 }}
          colProps={{ span: 24 }}
        />
      </ModalForm>

      {renderPullModals()}
      {PrintModal}
    </>
  );
};

export default PaymentApplicationsPage;

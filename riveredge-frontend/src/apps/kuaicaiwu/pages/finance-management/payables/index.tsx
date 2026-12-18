/**
 * 应付单列表页
 */
import React, { useRef, useState, useEffect, useMemo, useCallback } from 'react';
import { rowActionKind, rowActionMakePayment, rowActionIssueInvoice } from '../../../../../components/uni-action';
import { ActionConfirmPopconfirm } from '../../../../../components/action-confirm';
import { ActionType, ProColumns } from '@ant-design/pro-components';
import { Alert, App, Button, Col, Empty, Form, InputNumber, Row, Space, Spin, Table, Typography } from 'antd';
import { ProForm, ProFormDatePicker, ProFormMoney, ProFormSelect, ProFormText, ProFormTextArea } from '@ant-design/pro-components';
import { ArrowLeftOutlined, PlusOutlined } from '@ant-design/icons';
import { apiRequest } from '../../../../../services/api';
import {
    PAYABLE_LIST_MAX_LIMIT,
    payableService,
    type PayablePullCandidate,
    type PayablePullPreview,
} from '../../../services/finance/payable';
import { Payable, PayableCreateData } from '../../../types/finance/payable';
import { importInChunksViaPerItemCreate } from '../../../../../utils/chunkedBulkImport';
import { buildFutureDateShortcutFieldProps } from '../../../../../utils/futureDatePickerShortcuts';
import { useTranslation } from 'react-i18next';
import {
  buildFactoryImportTemplate,
  resolveFactoryImportHeaderIndexMap,
} from '../../../../../utils/spreadsheetImportTemplate';
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { UniTable } from '../../../../../components/uni-table';
import {
  UniBatchMenuButton,
  pickCapability,
  runCapabilityBatchLoop,
  useAuditBatchRunner,
  withDocumentSubmitCombinedItem,
  type UniBatchMenuItem,
} from '../../../../../components/uni-batch';
import { useResourcePermissions } from '../../../../../hooks/useResourcePermissions';
import { useAuditRequired } from '../../../../../hooks/useAuditRequired';
import { isPendingReviewStatus } from '../../../../kuaizhizao/constants/documentStatus';
import { UniLifecycle } from '../../../../../components/uni-lifecycle';
import {
    DOCUMENT_DETAIL_PAGE_TITLE_STYLE,
    DocumentFormPageHeaderActions,
    DocumentFormPageLayout,
    ListPageTemplate,
} from '../../../../../components/layout-templates';
import {
    uniTabKey,
    useLeaveFormTab,
} from '../../../../../components/uni-tabs/navigateClosingTab';
import {
    FINANCE_PULL_PREVIEW_DETAIL_CLASS,
    FINANCE_PULL_PREVIEW_DETAIL_TABLE_CLASS,
    FINANCE_PULL_PREVIEW_DETAIL_TITLE_CLASS,
} from '../shared/financePullPreviewLayout';
import '../shared/financePullPreview.less';
import { useSubmitShortcut } from '../../../../../hooks/useSubmitShortcut';
import { renderDocumentPaymentMethodDisplay } from '../../../../kuaizhizao/components/PaymentMethodWithMixFormItems';
import { UniPullCreateToolbar } from '../../../../../components/uni-pull';
import {
  UniPullQueryModal,
  useUniPullQuery,
} from '../../../../../components/uni-pull-query';
import { loadFinancePullCandidatePage } from '../shared/loadFinancePullCandidatePage';
import { getPayableLifecycle } from '../../../utils/financeLifecycle';
import {
  isPurchaseReturnOffsetPayable,
  payableDisplayTotalAmount,
} from '../../../utils/payableOffset';
import { buildPayableStatusEnum, buildReviewStatusEnum } from '../../../utils/financeSharedOptions';
import { buildKuaicaiwuPullCreateMenuItems, getKuaicaiwuDocumentAction } from '../../../constants/documentActionRegistry';
import { payableCapabilityReasonMessage } from '../../../utils/payableCapabilityMessages';
import { renderRefundExecutionMarker } from '../../../utils/financeUiLabels';
import dayjs from 'dayjs';
import DocumentAttachmentsField from '../../../../kuaizhizao/components/DocumentAttachmentsField';
import { normalizeDocumentAttachments } from '../../../../kuaizhizao/utils/documentAttachments';
import { formatDateTime, todaySiteDateString, formatCurrencyAmount, formatAmount } from '../../../../../utils/format';
import { KUAICAIWU_PAYABLE_FIELD_RESOURCE as AP_FIELD } from '../../../../../constants/fieldPermissionResources';
import {
  resolveDocumentStackedPartyPrimary,
  renderDocumentAmountDisplay,
} from '../../../../kuaizhizao/utils/documentFieldDisplay';
import {
  FINANCE_DOC_PINNED_STATUS_FIELD,
  financeDocCodePartnerSearchColumns,
  financeDocCreatedUpdatedColumns,
  parseFinanceAgingUrlFilters,
  PAYABLE_LIST_AMOUNT_SUMMARY_FIELDS,
  resolvePayableListParams,
} from '../../../utils/financeListCore';
import { buildUniReportSummaryFooter } from '../../../../../components/uni-report/UniReportSummaryFooter';
import { formatAgingBucket } from '../../../utils/financeUiLabels';
import type { PayableListParams } from '../../../types/finance/payable';
import { alignProColumns, SALES_DOC_LIST_FIELD_RANK } from '../../../../kuaizhizao/pages/sales-management/shared/documentFieldAlignment';
import { createListAuditPhaseColumn } from '../../../../kuaizhizao/pages/sales-management/shared/listAuditPhaseColumn';
import {
  DocumentPushProgressBar,
  DOCUMENT_PROGRESS_COLUMN_DEFAULTS,
} from '../../../../kuaizhizao/pages/sales-management/shared/DocumentPushProgressBar';
import { payablePaymentPushPercent, payableInvoicePushPercent } from '../../../../kuaizhizao/pages/sales-management/shared/pushProgress';
import { renderPayableInvoiceStatusTag } from '../../../utils/financeInvoiceStatusUi';
import { UniTableStackedPrimaryCell } from '../../../../../components/uni-table/stackedPrimaryColumn';
import { UNI_TABLE_MARKER_BADGE_COLUMN_DEFAULTS } from '../../../../../utils/uniTableLayoutColumns';
import { MarkerTag } from '../../../../../constants/statusBadges';
import { fetchAllListItems } from '../../../../../utils/fetchAllListPages';
import { downloadRecordsAsXlsx } from '../../../../../utils/exportRecordsXlsx';
import { LinkedDocumentCode } from '../../../../../components/linked-document-code/LinkedDocumentCode';
import { buildDocumentListHelpViewConfig, DOCUMENT_LIST_HELP_KEYS } from '../../../../../components/page-help-wiki';
import MergeFinanceDocsModal, {
  type MergeFinanceMode,
  type MergeFinanceSourceRow,
} from '../../../components/MergeFinanceDocsModal';
import {
  initPullReceiptLineSelection,
  pullReceiptDetailLineRowKey,
  pullReceiptSelectedIdsAsRowKeys,
  sumPullReceiptLineAmounts,
  reconcilePullReceiptLinesForHeaderAmount,
    type PullReceiptFinanceDetailLine,
} from '../../../../kuaizhizao/utils/pullReceiptFinanceLines';
import {
    financeCreatePath,
    financeDetailPath,
    financeEditPath,
    financeListPath,
    matchFinanceFormRoute,
    openFinancePullFormPage,
    readFinancePullDraft,
    replaceFinanceFormTabWith,
} from '../shared/financeFormTab';

const P = 'app.kuaicaiwu.payable';
const PAYABLE_RESOURCE = 'kuaicaiwu:payable';
const PAYMENT_RESOURCE = 'kuaicaiwu:payment';
const PURCHASE_INVOICE_RESOURCE = 'kuaicaiwu:purchase-invoice';
const PAYABLE_ROUTE = 'payables';

type PullPreviewKind = 'purchase_order' | 'purchase_receipt';

const formatPullMoney = (value: number) =>
  formatCurrencyAmount(value || 0);

const EDITABLE_PAYABLE_REVIEW = new Set(['', '草稿', 'draft', '驳回', 'rejected', '已驳回']);

function canCorrectPayableRow(record: Payable): boolean {
  if (isPurchaseReturnOffsetPayable(record)) return false;
  if (Number(record.paid_amount ?? 0) > 0) return false;
  if (Number(record.refunded_amount ?? 0) > 0) return false;
  const refundExec = String(record.refund_execution_status || '').trim();
  if (refundExec === '部分退款' || refundExec === '全部退款') return false;
  const review = String(record.review_status || '').trim();
  if (!EDITABLE_PAYABLE_REVIEW.has(review)) return false;
  return true;
}

const PayableList: React.FC = () => {
    const actionRef = useRef<ActionType>();
    const lastListParamsRef = useRef<Record<string, string | number | boolean | undefined>>({});
    /** 页签表单的受控 form：取单明细与表头金额联动要用 useWatch / setFieldsValue */
    const [createForm] = Form.useForm();
    const [formPageLoading, setFormPageLoading] = useState(false);
    const [formSubmitting, setFormSubmitting] = useState(false);
    const [editingForForm, setEditingForForm] = useState<Payable | null>(null);
    const [pullSubmitting, setPullSubmitting] = useState(false);
    const [pullPreviewData, setPullPreviewData] = useState<PayablePullPreview | null>(null);
    const [pullPreviewSourceIds, setPullPreviewSourceIds] = useState<number[]>([]);
    const [pullPreviewKind, setPullPreviewKind] = useState<PullPreviewKind | null>(null);
    const [pullReceiptSelectedIds, setPullReceiptSelectedIds] = useState<number[]>([]);
    const [pullReceiptLineAmounts, setPullReceiptLineAmounts] = useState<Record<number, number>>({});
    const pullFromPurchaseOrderCloseRef = useRef<(() => void) | null>(null);
    const pullFromPurchaseOrderOpenRef = useRef<(() => void) | null>(null);
    const pullFromPurchaseReceiptCloseRef = useRef<(() => void) | null>(null);
    const pullFromPurchaseReceiptOpenRef = useRef<(() => void) | null>(null);
    const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([]);
    const [tableRows, setTableRows] = useState<Payable[]>([]);
    const [payableFilterAmountTotals, setPayableFilterAmountTotals] = useState<
        Record<string, number> | undefined
    >(undefined);
    const payableAmountTotalsRequestRef = useRef(0);
    const [supplierOptions, setSupplierOptions] = useState<{ label: string; value: number }[]>([]);
    const { message: messageApi } = App.useApp();
    const { t, i18n } = useTranslation();
    const navigate = useNavigate();
    const location = useLocation();
    const { isCreatePage, isEditPage, editRouteId, isFormPage } = matchFinanceFormRoute(
        location.pathname,
        PAYABLE_ROUTE,
    );
    const listPath = financeListPath(PAYABLE_ROUTE);
    const leavePayableFormPage = useLeaveFormTab(listPath);
    const formPageSearch = new URLSearchParams(location.search);
    /** 取单新建页签：地址栏带 flow，预览结果由取单弹窗经 location.state 交过来 */
    const isPullCreatePage = isCreatePage && formPageSearch.has('flow');
    const pullDraft = isPullCreatePage
        ? readFinancePullDraft<PayablePullPreview>(location.state)
        : null;
    /** 复制新建页签只认地址栏 copy=<源单 id>：dayjs 进 location.state 会被克隆掉原型，初值按 id 取源单回填 */
    const copySourceId = isCreatePage ? Number(formPageSearch.get('copy') || 0) : 0;
    const formPageInitRef = useRef<string | null>(null);
    const commitAfterSaveRef = useRef(false);
    const [searchParams, setSearchParams] = useSearchParams();
    const urlAgingFilters = useMemo(() => parseFinanceAgingUrlFilters(searchParams), [searchParams]);
    const pullFromPurchaseOrderAction = getKuaicaiwuDocumentAction('payable.pull_from_purchase_order');
    const pullFromPurchaseReceiptAction = getKuaicaiwuDocumentAction('payable.pull_from_purchase_receipt');

    const payableAuditEnabled = useAuditRequired('payable', false);
    const payableAuditColumn = useMemo(
        () => createListAuditPhaseColumn<Payable>({ t, auditEnabled: payableAuditEnabled }),
        [t, payableAuditEnabled],
    );
    const payablePerms = useResourcePermissions(PAYABLE_RESOURCE);
    const paymentPerms = useResourcePermissions(PAYMENT_RESOURCE);
    const purchaseInvoicePerms = useResourcePermissions(PURCHASE_INVOICE_RESOURCE);
    const selectedRecordsForBatch = useMemo(
        () => tableRows.filter((row) => row.id != null && selectedRowKeys.includes(row.id)),
        [tableRows, selectedRowKeys],
    );
    const {
        runAction: runPayableAuditBatch,
        auditModal: payableAuditModal,
    } = useAuditBatchRunner<Payable>({
        permGates: payablePerms,
        handlers: {
            approve: (id) => payableService.approvePayable(id),
            revoke: (id) => payableService.revokePayable(id),
            withdraw: (id) => payableService.withdrawPayable(id),
        },
        onBatchComplete: () => {
            setSelectedRowKeys([]);
            actionRef.current?.reload();
        },
        auditEntity: {
            entityType: 'payable',
            entityName: t(`${P}.entityName`),
        },
    });
    const handlePayableAuditBatchSuccess = () => {
        setSelectedRowKeys([]);
        actionRef.current?.reload();
    };
    const payableToolbarAuditMenus = useMemo(() => {
        const reviewOf = (row: Payable) => String(row.review_status || '').trim();
        const allowed = (row: Payable, key: string) => pickCapability(row, key)?.allowed === true;
        const run = (
            records: Payable[],
            capabilityKey: string,
            permAllowed: boolean,
            onRun: (id: number) => Promise<unknown>,
            notAllowedMessage?: string,
        ) =>
            runCapabilityBatchLoop({
                keys: records.map((row) => Number(row.id)),
                records,
                capabilityKey,
                permAllowed,
                notAllowedMessage,
                onRun,
                onSuccess: handlePayableAuditBatchSuccess,
                message: messageApi,
                t,
            });
        const submitRows = selectedRecordsForBatch.filter((row) => allowed(row, 'submit'));
        const committedRows = selectedRecordsForBatch.filter(
            (row) => reviewOf(row) === 'SUBMITTED' && allowed(row, 'withdraw_submit'),
        );
        const pendingRows = selectedRecordsForBatch.filter((row) => {
            const review = reviewOf(row);
            return review !== 'SUBMITTED' && isPendingReviewStatus(review) && allowed(row, 'withdraw_submit');
        });
        const reviewRows = selectedRecordsForBatch.filter((row) => allowed(row, 'submit_review'));
        const approveRows = selectedRecordsForBatch.filter(
            (row) => reviewOf(row) !== 'SUBMITTED' && isPendingReviewStatus(reviewOf(row)) && allowed(row, 'approve'),
        );
        const revokeRows = selectedRecordsForBatch.filter((row) => allowed(row, 'revoke_approval'));
        const canSubmit = payablePerms.canAction?.('submit') ?? false;
        const canApprove = payablePerms.canAction?.('approve') ?? false;
        const canRevoke = payablePerms.canAction?.('revoke') ?? false;
        const hasSelection = selectedRecordsForBatch.length > 0;
        const submitDisabled = hasSelection && !(canSubmit && submitRows.length > 0);
        const submitItems: UniBatchMenuItem[] = withDocumentSubmitCombinedItem(
            [
                {
                    key: 'submit',
                    label: t('common.submit'),
                    disabled: submitDisabled,
                    onClick: () => run(submitRows, 'submit', canSubmit, (id) => payableService.commitPayable(id)),
                },
                {
                    key: 'withdraw-submit',
                    label: t(`${P}.toolbar.withdrawSubmit`),
                    disabled: hasSelection && committedRows.length === 0,
                    onClick: () =>
                        run(committedRows, 'withdraw_submit', canSubmit, (id) => payableService.withdrawPayable(id)),
                },
                {
                    key: 'submit-review',
                    label: t(`${P}.toolbar.submitReview`),
                    disabled: hasSelection && !(canSubmit && reviewRows.length > 0),
                    onClick: () =>
                        run(
                            reviewRows,
                            'submit_review',
                            canSubmit,
                            (id) => payableService.submitPayableForReview(id),
                            t(`${P}.toolbar.submitReviewNotAllowed`),
                        ),
                },
            ],
            {
                t,
                message: messageApi,
                disabled: submitDisabled,
                commitRecords: submitRows,
                permAllowed: canSubmit,
                commit: (id) => payableService.commitPayable(id),
                submitReview: (id) => payableService.submitPayableForReview(id),
                onSuccess: handlePayableAuditBatchSuccess,
            },
        );
        const auditItems: UniBatchMenuItem[] = [
            {
                key: 'approve',
                label: t('components.uniAction.audit'),
                disabled: hasSelection && !(canApprove && approveRows.length > 0),
                onClick: () =>
                    void runPayableAuditBatch(
                        'approve',
                        approveRows.map((row) => Number(row.id)),
                        approveRows,
                        payableAuditEnabled,
                    ),
            },
            {
                key: 'withdraw-review',
                label: t(`${P}.toolbar.withdrawReview`),
                disabled: hasSelection && pendingRows.length === 0,
                onClick: () =>
                    run(pendingRows, 'withdraw_submit', canSubmit, (id) => payableService.withdrawPayable(id)),
            },
            {
                key: 'revoke',
                label: t(`${P}.toolbar.revoke`),
                disabled: hasSelection && !(canRevoke && revokeRows.length > 0),
                onClick: () =>
                    run(revokeRows, 'revoke_approval', canRevoke, (id) => payableService.revokePayable(id)),
            },
        ];
        return { submitItems, auditItems };
    }, [messageApi, payablePerms, payableAuditEnabled, runPayableAuditBatch, selectedRecordsForBatch, t]);

    const payableToolbarBatchMenuItems = useMemo<UniBatchMenuItem[]>(
        () => [
            ...payableToolbarAuditMenus.submitItems,
            { key: 'payable-batch-div', label: '—', disabled: true, onClick: () => {} },
            ...payableToolbarAuditMenus.auditItems,
        ],
        [payableToolbarAuditMenus.auditItems, payableToolbarAuditMenus.submitItems],
    );

    const [mergeModalOpen, setMergeModalOpen] = useState(false);
    const [mergeMode, setMergeMode] = useState<MergeFinanceMode>('merge_payment');
    const [mergeSources, setMergeSources] = useState<MergeFinanceSourceRow[]>([]);
    useEffect(() => {
    actionRef.current?.reload();
    }, [urlAgingFilters.aging_bucket, urlAgingFilters.overdue_only]);

    const agingFilterDescription = useMemo(() => {
        const parts: string[] = [];
        if (urlAgingFilters.aging_bucket) {
            parts.push(formatAgingBucket(urlAgingFilters.aging_bucket, t));
        }
        if (urlAgingFilters.overdue_only) {
            parts.push(t('app.kuaicaiwu.financeUi.aging.overdueOnly'));
        }
        return parts.join(' / ');
    }, [t, urlAgingFilters.aging_bucket, urlAgingFilters.overdue_only]);

    const openMergeModal = (mode: MergeFinanceMode) => {
        const selected = selectedRecordsForBatch;
        if (selected.length === 0) {
            messageApi.warning(t('app.kuaicaiwu.mergeFinance.needSelection'));
            return;
        }
        const partnerIds = new Set(selected.map((r) => Number(r.supplier_id)));
        if (partnerIds.size !== 1) {
            messageApi.error(t('app.kuaicaiwu.mergeFinance.sameSupplierRequired'));
            return;
        }
        const sources: MergeFinanceSourceRow[] = [];
        for (const row of selected) {
            const isInvoice = mode === 'merge_purchase_invoice';
            const available = isInvoice
                ? Number(row.remaining_invoice_amount ?? row.total_amount ?? 0)
                : Number(row.remaining_amount ?? 0);
            const pushAllowed = isInvoice
                ? row.capabilities?.push_purchase_invoice?.allowed !== false
                : row.capabilities?.push_payment?.allowed !== false;
            if (!(available > 0) || !pushAllowed) {
                messageApi.error(
                    t('app.kuaicaiwu.mergeFinance.sourceNotEligible', {
                        code: row.payable_code || row.id,
                    }),
                );
                return;
            }
            sources.push({
                id: Number(row.id),
                code: String(row.payable_code || row.id),
                partnerId: Number(row.supplier_id),
                partnerName: String(row.supplier_name || ''),
                availableAmount: available,
            });
        }
        if (mode === 'merge_payment') {
            // 合并付款改用付款单明细页按行填写本次金额
            navigate('/apps/kuaicaiwu/finance-management/payments', {
                state: { pullPayableIds: sources.map((s) => s.id) },
            });
            return;
        }
        setMergeMode(mode);
        setMergeSources(sources);
        setMergeModalOpen(true);
    };

    const mergePaymentDisabled =
        !paymentPerms.canCreate ||
        selectedRecordsForBatch.length === 0 ||
        selectedRecordsForBatch.some((r) => isPurchaseReturnOffsetPayable(r)) ||
        new Set(selectedRecordsForBatch.map((r) => Number(r.supplier_id))).size !== 1;
    const mergeInvoiceDisabled =
        !purchaseInvoicePerms.canCreate ||
        selectedRecordsForBatch.length === 0 ||
        selectedRecordsForBatch.some((r) => isPurchaseReturnOffsetPayable(r)) ||
        new Set(selectedRecordsForBatch.map((r) => Number(r.supplier_id))).size !== 1;

    const payableImportTemplate = useMemo(
        () =>
            buildFactoryImportTemplate(
                t,
                [
                    {
                        field: 'supplier',
                        required: true,
                        labelKey: `${P}.import.supplierName`,
                        aliases: ['供应商名称', '供应商'],
                    },
                    {
                        field: 'amount',
                        required: true,
                        labelKey: `${P}.import.amount`,
                        aliases: ['应付金额', '金额'],
                    },
                    { field: 'dueDate', labelKey: `${P}.import.dueDate`, aliases: ['到期日期'] },
                    { field: 'businessDate', labelKey: `${P}.import.businessDate`, aliases: ['业务日期'] },
                    { field: 'notes', labelKey: 'common.remark', aliases: ['备注'] },
                ],
                [
                    t(`${P}.importExample.supplierName`),
                    t(`${P}.importExample.amount`),
                    t(`${P}.importExample.dueDate`),
                    t(`${P}.importExample.businessDate`),
                    '',
                ],
            ),
        [t, i18n.language],
    );

    useEffect(() => {
        const load = async () => {
            try {
                const res = await apiRequest<unknown>('/apps/master-data/supply-chain/suppliers', { params: { limit: 1000, is_active: true } });
                const list = Array.isArray(res) ? res : (res as any)?.data ?? (res as any)?.items ?? [];
                setSupplierOptions((Array.isArray(list) ? list : []).map((s: any) => ({
                    label: s.name || s.supplier_name || s.code || String(s.id),
                    value: s.id,
                })));
            } catch {
                setSupplierOptions([]);
            }
        };
        load();
    }, []);

    /** 表单页签保存后离开：有记录就转详情页签，否则回列表 */
    const closeFormPageTo = (recordId?: number | null) => {
        void actionRef.current?.reload();
        if (recordId != null) {
            replaceFinanceFormTabWith(
                navigate,
                financeDetailPath(PAYABLE_ROUTE, recordId),
                uniTabKey(location.pathname, location.search),
            );
            return;
        }
        leavePayableFormPage();
    };

    const handleCreate = async (values: any) => {
        const today = formatDateTime(dayjs(), 'YYYY-MM-DD');
        const data: PayableCreateData = {
            source_type: '手工',
            source_id: 0,
            source_code: '手工',
            supplier_id: values.supplier_id,
            supplier_name: supplierOptions.find(o => o.value === values.supplier_id)?.label || '',
            total_amount: values.total_amount,
            paid_amount: 0,
            remaining_amount: values.total_amount,
            due_date: values.due_date || today,
            business_date: values.business_date || today,
            status: '未付款',
            review_status: '草稿',
            notes: values.notes,
            attachments: normalizeDocumentAttachments(values.attachments),
        };
        const commit = commitAfterSaveRef.current;
        commitAfterSaveRef.current = false;
        try {
            const created = await payableService.createPayable(data);
            if (commit && created?.id) {
                try {
                    await payableService.commitPayable(created.id);
                } catch (error: any) {
                    messageApi.error(error?.message || t('common.operationFailed'));
                    // 单已建出、只是提交失败：同样转到详情页签处理
                    closeFormPageTo(created.id);
                    return false;
                }
                messageApi.success(t(`${P}.toolbar.submitted`));
            } else {
                messageApi.success(t('common.createSuccess'));
            }
            closeFormPageTo(created?.id);
            return true;
        } catch (error: any) {
            messageApi.error(error?.message || t('common.operationFailed'));
            return false;
        }
    };

    const executeDeleteOne = async (record: Payable) => {
        try {
            await payableService.deletePayable(record.id);
            messageApi.success(t('common.deleteSuccess'));
            actionRef.current?.reload();
        } catch (error: any) {
            messageApi.error(error?.message || t('common.deleteFailed'));
        }
    };

    const handleUpdate = async (values: any) => {
        if (!editingForForm) return false;
        const today = formatDateTime(dayjs(), 'YYYY-MM-DD');
        try {
            const commit = commitAfterSaveRef.current;
            commitAfterSaveRef.current = false;
            await payableService.updatePayable(editingForForm.id, {
                supplier_id: values.supplier_id,
                supplier_name:
                    supplierOptions.find((o) => o.value === values.supplier_id)?.label ||
                    editingForForm.supplier_name,
                total_amount: values.total_amount,
                due_date: values.due_date || today,
                business_date: values.business_date || today,
                notes: values.notes,
                attachments: normalizeDocumentAttachments(values.attachments),
            });
            if (commit) {
                await payableService.commitPayable(editingForForm.id);
                messageApi.success(t(`${P}.toolbar.submitted`));
            } else {
                messageApi.success(t('common.updateSuccess'));
            }
            closeFormPageTo(editingForForm.id);
            return true;
        } catch (error: any) {
            messageApi.error(error?.message || t('common.updateFailed'));
            return false;
        }
    };

    const openPullPreview = async (
        kind: PullPreviewKind,
        sourceIdsInput: number | number[],
        options?: { closeSourceModal?: () => void; reopenSourceModal?: () => void },
    ) => {
        const sourceIds = (Array.isArray(sourceIdsInput) ? sourceIdsInput : [sourceIdsInput])
            .map((id) => Number(id))
            .filter((id) => Number.isFinite(id) && id > 0);
        if (!sourceIds.length) return;
        options?.closeSourceModal?.();
        const hideLoading = messageApi.loading(t(`${P}.pullPreviewLoading`), 0);
        try {
            const data =
                kind === 'purchase_order'
                    ? await payableService.previewPullFromPurchaseOrder(sourceIds[0])
                    : sourceIds.length === 1
                      ? await payableService.previewPullFromPurchaseReceipt(sourceIds[0])
                      : await payableService.previewPullFromPurchaseReceipts(sourceIds);
            if (data.has_blocking_issues) {
                messageApi.warning(
                    payableCapabilityReasonMessage(data.blocking_reason, t)
                        || t(`${P}.pullPreviewBlocked`),
                );
                options?.reopenSourceModal?.();
                return;
            }
            const maxPush =
                Number(
                    data.max_push_total
                        ?? (data.items || []).reduce(
                            (sum, row) => sum + Number(row.max_push_quantity ?? 0),
                            0,
                        ),
                ) || 0;
            if (maxPush <= 0) {
                messageApi.warning(t(`${P}.pullNoPayableAmount`));
                options?.reopenSourceModal?.();
                return;
            }
            // 预览结果交给新建页签填写，列表上不再开填写弹窗
            openFinancePullFormPage(navigate, PAYABLE_ROUTE, {
                kind,
                sourceIds,
                preview: data,
            });
        } catch (e: any) {
            messageApi.error(
                e?.response?.data?.detail?.message || e?.response?.data?.detail || e?.message || t(`${P}.loadSourceFailed`),
            );
            options?.reopenSourceModal?.();
        } finally {
            hideLoading();
        }
    };

    const isPullPayableSelectable = useCallback(
        (record: PayablePullCandidate) => record.capabilities?.pull_payable?.allowed !== false,
        [],
    );

    const pullQueryScopeOptions = useMemo(
        () => [
            { label: t('components.uniPullQuery.scopePullable'), value: 'pullable' },
            { label: t('components.uniPullQuery.scopeAll'), value: 'all' },
        ],
        [t],
    );

    const pullFromPurchaseOrderQuery = useUniPullQuery<PayablePullCandidate>({
        rowKey: 'id',
        selectionType: 'checkbox',
        scopeOptions: pullQueryScopeOptions,
        defaultScope: 'pullable',
        isRowDisabled: (record) => !isPullPayableSelectable(record),
        loadData: async (params) => {
            try {
                return await loadFinancePullCandidatePage(
                    params,
                    params.scope,
                    isPullPayableSelectable,
                    (api) => payableService.listPurchaseOrderPullCandidates(api),
                );
            } catch (e: any) {
                messageApi.error(
                    e?.response?.data?.detail?.message || e?.response?.data?.detail || e?.message || t(`${P}.loadSourceFailed`),
                );
                return { data: [], total: 0 };
            }
        },
        onConfirm: async (keys, rows) => {
            const selectedIds = rows
                .filter((x) => keys.some((k) => String(k) === String(x.id)))
                .map((x) => Number(x.id))
                .filter((id) => Number.isFinite(id) && id > 0);
            if (!selectedIds.length) {
                messageApi.warning(t(`${P}.selectSource`, { label: pullFromPurchaseOrderAction.sourceLabel }));
                return;
            }
            await openPullPreview('purchase_order', selectedIds[0], {
                closeSourceModal: () => pullFromPurchaseOrderCloseRef.current?.(),
                reopenSourceModal: () => pullFromPurchaseOrderOpenRef.current?.(),
            });
            if (selectedIds.length > 1) {
                messageApi.info(t(`${P}.pull.multiSelectedFirstOnly`));
            }
        },
    });
    pullFromPurchaseOrderCloseRef.current = pullFromPurchaseOrderQuery.closeModal;
    pullFromPurchaseOrderOpenRef.current = pullFromPurchaseOrderQuery.openModal;

    const pullFromPurchaseReceiptQuery = useUniPullQuery<PayablePullCandidate>({
        rowKey: 'id',
        selectionType: 'checkbox',
        scopeOptions: pullQueryScopeOptions,
        defaultScope: 'pullable',
        isRowDisabled: (record) => !isPullPayableSelectable(record),
        loadData: async (params) => {
            try {
                return await loadFinancePullCandidatePage(
                    params,
                    params.scope,
                    isPullPayableSelectable,
                    (api) => payableService.listPurchaseReceiptPullCandidates(api),
                );
            } catch (e: any) {
                messageApi.error(
                    e?.response?.data?.detail?.message || e?.response?.data?.detail || e?.message || t(`${P}.loadSourceFailed`),
                );
                return { data: [], total: 0 };
            }
        },
        onConfirm: async (keys, rows) => {
            const selectedIds = rows
                .filter((x) => keys.some((k) => String(k) === String(x.id)))
                .map((x) => Number(x.id))
                .filter((id) => Number.isFinite(id) && id > 0);
            if (!selectedIds.length) {
                messageApi.warning(t(`${P}.selectSource`, { label: pullFromPurchaseReceiptAction.sourceLabel }));
                return;
            }
            const supplierIds = new Set(
                rows
                    .filter((x) => selectedIds.includes(Number(x.id)))
                    .map((x) => Number(x.supplier_id ?? 0))
                    .filter((id) => id > 0),
            );
            if (supplierIds.size > 1) {
                messageApi.warning(t('app.kuaicaiwu.mergeFinance.sameSupplierRequired'));
                return;
            }
            await openPullPreview('purchase_receipt', selectedIds, {
                closeSourceModal: () => pullFromPurchaseReceiptCloseRef.current?.(),
                reopenSourceModal: () => pullFromPurchaseReceiptOpenRef.current?.(),
            });
        },
    });
    pullFromPurchaseReceiptCloseRef.current = pullFromPurchaseReceiptQuery.closeModal;
    pullFromPurchaseReceiptOpenRef.current = pullFromPurchaseReceiptQuery.openModal;

    const handlePullCreateSubmit = async (values: any) => {
        if (!pullPreviewData || !pullPreviewSourceIds.length || !pullPreviewKind) {
            messageApi.warning(t(`${P}.pullPreviewIncomplete`));
            return false;
        }
        if (pullPreviewData.has_blocking_issues) {
            messageApi.warning(
                payableCapabilityReasonMessage(pullPreviewData.blocking_reason, t)
                    || t(`${P}.pullPreviewBlocked`),
            );
            return false;
        }
        const maxPush =
            Number(
                pullPreviewData.max_push_total ??
                    (pullPreviewData.items || []).reduce(
                        (sum, row) => sum + Number(row.max_push_quantity ?? 0),
                        0,
                    ),
            ) || 0;
        const totalAmount = Number(values.total_amount) || 0;
        if (totalAmount <= 0) {
            messageApi.warning(t(`${P}.amountRequired`));
            return false;
        }
        if (totalAmount > maxPush) {
            messageApi.warning(t(`${P}.pullExceedMax`, { max: formatAmount(maxPush) }));
            return false;
        }
        let pullReceiptLines: PayableCreateData['pull_receipt_lines'];
        if (
            pullPreviewKind === 'purchase_receipt'
            && (pullPreviewData.detail_lines?.length ?? 0) > 0
        ) {
            if (pullReceiptSelectedIds.length === 0) {
                messageApi.warning(t(`${P}.pull.selectAtLeastOneLine`));
                return false;
            }
            const detailLines = pullPreviewData.detail_lines ?? [];
            const reconciled = reconcilePullReceiptLinesForHeaderAmount(
                pullReceiptSelectedIds,
                detailLines,
                totalAmount,
                pullReceiptLineAmounts,
            );
            if (reconciled.selectedItemIds.length === 0) {
                messageApi.warning(t(`${P}.pull.selectAtLeastOneLine`));
                return false;
            }
            if (Math.abs(reconciled.lineSum - totalAmount) > 0.009) {
                messageApi.warning(t(`${P}.pull.lineAmountMismatch`));
                return false;
            }
            const detailById = new Map(detailLines.map((row) => [row.purchase_receipt_item_id, row]));
            for (const id of reconciled.selectedItemIds) {
                const cap = Number(detailById.get(id)?.max_push_amount ?? 0);
                const amt = Number(reconciled.amounts[id] ?? 0);
                if (amt <= 0 || amt > cap + 0.009) {
                    messageApi.warning(t(`${P}.pull.lineExceedMax`));
                    return false;
                }
            }
            pullReceiptLines = reconciled.payload;
        }
        const sourceLabel =
            pullPreviewKind === 'purchase_order'
                ? pullFromPurchaseOrderAction.sourceLabel
                : pullFromPurchaseReceiptAction.sourceLabel;
        setPullSubmitting(true);
        try {
            const created = await payableService.createPayable({
                source_type: pullPreviewKind,
                source_id: pullPreviewSourceIds[0],
                source_code: pullPreviewData.source_code || '',
                pull_source_type: pullPreviewKind,
                pull_source_id: pullPreviewSourceIds[0],
                pull_source_ids:
                    pullPreviewKind === 'purchase_receipt' && pullPreviewSourceIds.length > 1
                        ? pullPreviewSourceIds
                        : undefined,
                supplier_id: Number(pullPreviewData.supplier_id || 0),
                supplier_name: pullPreviewData.supplier_name || '',
                total_amount: totalAmount,
                paid_amount: 0,
                remaining_amount: totalAmount,
                due_date: formatDateTime(values.due_date || dayjs().add(30, 'day'), 'YYYY-MM-DD'),
                business_date: formatDateTime(values.business_date || dayjs(), 'YYYY-MM-DD'),
                status: '未付款',
                review_status: '草稿',
                notes:
                    String(values.notes ?? '').trim() ||
                    t('app.kuaicaiwu.common.createdFromSourceNote', {
                        source: sourceLabel,
                        code: pullPreviewData.source_code,
                    }),
                attachments: normalizeDocumentAttachments(values.attachments),
                pull_receipt_lines: pullReceiptLines,
            });
            messageApi.success(t(`${P}.pullCreateSuccess`, { target: pullFromPurchaseOrderAction.targetLabel }));
            closeFormPageTo(created?.id);
            return true;
        } catch (e: any) {
            messageApi.error(
                e?.response?.data?.detail?.message || e?.response?.data?.detail || e?.message || t('common.createFailed'),
            );
            return false;
        } finally {
            setPullSubmitting(false);
        }
    };

    const pullPreviewMaxPush =
        Number(
            pullPreviewData?.max_push_total ??
                (pullPreviewData?.items || []).reduce(
                    (sum, row) => sum + Number(row.max_push_quantity ?? 0),
                    0,
                ),
        ) || 0;

    const pullFormInitialValues = useMemo(() => {
        if (!pullPreviewData || !pullPreviewKind) return undefined;
        const maxPush =
            Number(
                pullPreviewData.max_push_total ??
                    (pullPreviewData.items || []).reduce(
                        (sum, row) => sum + Number(row.max_push_quantity ?? 0),
                        0,
                    ),
            ) || 0;
        const sourceLabel =
            pullPreviewKind === 'purchase_order'
                ? pullFromPurchaseOrderAction.sourceLabel
                : pullFromPurchaseReceiptAction.sourceLabel;
        return {
            source_code: pullPreviewData.source_code,
            supplier_name: pullPreviewData.supplier_name,
            total_amount: maxPush > 0 ? maxPush : undefined,
            due_date: dayjs().add(30, 'day'),
            business_date: dayjs(),
            notes: t('app.kuaicaiwu.common.createdFromSourceNote', {
                source: sourceLabel,
                code: pullPreviewData.source_code,
            }),
        };
    }, [
        pullPreviewData,
        pullPreviewKind,
        pullFromPurchaseOrderAction.sourceLabel,
        pullFromPurchaseReceiptAction.sourceLabel,
        t,
    ]);

    // 取单预览的初值与明细行默认勾选每个页签只灌一次：后到的数据若再触发本 effect，
    // 会把用户已改的金额、已调整的行勾选冲回预览值
    const pullFormAppliedRef = useRef<string | null>(null);
    useEffect(() => {
        if (!isPullCreatePage || !pullFormInitialValues) return;
        if (pullFormAppliedRef.current === location.key) return;
        pullFormAppliedRef.current = location.key;
        const lines =
            pullPreviewKind === 'purchase_receipt'
                ? ((pullPreviewData?.detail_lines ?? []) as PullReceiptFinanceDetailLine[])
                : [];
        if (lines.length) {
            const { selectedItemIds, amounts } = initPullReceiptLineSelection(lines);
            setPullReceiptSelectedIds(selectedItemIds);
            setPullReceiptLineAmounts(amounts);
            const sum = sumPullReceiptLineAmounts(selectedItemIds, amounts);
            if (sum > 0) {
                createForm.setFieldsValue({ ...pullFormInitialValues, total_amount: sum });
                return;
            }
        }
        createForm.setFieldsValue(pullFormInitialValues);
    }, [isPullCreatePage, pullFormInitialValues, pullPreviewKind, pullPreviewData, createForm, location.key]);

    // 页签表单初始化：空白 / 复制新建灌默认值或源单初值，编辑取详情回填（与行内「更正」同一门禁）
    useEffect(() => {
        if (!isFormPage) {
            formPageInitRef.current = null;
            setEditingForForm(null);
            return;
        }
        if (isCreatePage) {
            const initKey = `create-${location.key}`;
            if (formPageInitRef.current === initKey) return;
            formPageInitRef.current = initKey;
            setEditingForForm(null);
            createForm.resetFields();
            if (pullDraft) {
                setPullPreviewKind(pullDraft.kind as PullPreviewKind);
                setPullPreviewSourceIds(pullDraft.sourceIds);
                setPullPreviewData(pullDraft.preview);
                return;
            }
            if (copySourceId > 0) {
                setFormPageLoading(true);
                void payableService
                    .getPayable(copySourceId)
                    .then((source) => {
                        createForm.setFieldsValue({
                            supplier_id: source.supplier_id,
                            total_amount: Number(source.total_amount),
                            business_date: dayjs(),
                            due_date: source.due_date ? dayjs(source.due_date) : dayjs().add(30, 'day'),
                            notes: source.notes,
                        });
                    })
                    .catch((error) => {
                        messageApi.error(error?.message || t('common.loadFailed'));
                        leavePayableFormPage();
                    })
                    .finally(() => setFormPageLoading(false));
            }
            return;
        }
        if (!isEditPage || editRouteId == null) return;
        const initKey = `edit-${editRouteId}`;
        if (formPageInitRef.current === initKey) return;
        formPageInitRef.current = initKey;
        setFormPageLoading(true);
        void payableService
            .getPayable(editRouteId)
            .then((detail) => {
                if (!canCorrectPayableRow(detail)) {
                    messageApi.error(t(`${P}.editNotAllowed`));
                    leavePayableFormPage();
                    return;
                }
                setEditingForForm(detail);
                createForm.setFieldsValue({
                    supplier_id: detail.supplier_id,
                    total_amount: detail.total_amount,
                    business_date: detail.business_date ? dayjs(detail.business_date) : dayjs(),
                    due_date: detail.due_date ? dayjs(detail.due_date) : undefined,
                    notes: detail.notes,
                });
            })
            .catch((error) => {
                messageApi.error(error?.message || t('common.loadFailed'));
                leavePayableFormPage();
            })
            .finally(() => setFormPageLoading(false));
    }, [
        copySourceId,
        createForm,
        editRouteId,
        isCreatePage,
        isEditPage,
        isFormPage,
        leavePayableFormPage,
        location.key,
        messageApi,
        pullDraft,
        t,
    ]);

    const pullTotalAmountWatch = Form.useWatch('total_amount', createForm);

    useEffect(() => {
        if (!isPullCreatePage || pullPreviewKind !== 'purchase_receipt' || !pullPreviewData) return;
        if (pullReceiptSelectedIds.length === 0) return;
        const target = Number(pullTotalAmountWatch || 0);
        if (!(target > 0)) return;
        const detailLines = (pullPreviewData.detail_lines ?? []) as PullReceiptFinanceDetailLine[];
        const currentSum = sumPullReceiptLineAmounts(pullReceiptSelectedIds, pullReceiptLineAmounts);
        if (Math.abs(currentSum - target) <= 0.009) return;
        const reconciled = reconcilePullReceiptLinesForHeaderAmount(
            pullReceiptSelectedIds,
            detailLines,
            target,
        );
        setPullReceiptLineAmounts(reconciled.amounts);
        if (reconciled.selectedItemIds.join(',') !== pullReceiptSelectedIds.join(',')) {
            setPullReceiptSelectedIds(reconciled.selectedItemIds);
        }
    }, [
        isPullCreatePage,
        pullPreviewKind,
        pullPreviewData,
        pullReceiptSelectedIds,
        pullReceiptLineAmounts,
        pullTotalAmountWatch,
    ]);

    const handlePayableFormFinish = async (values: any) => {
        setFormSubmitting(true);
        try {
            if (pullDraft) return await handlePullCreateSubmit(values);
            if (isEditPage) return await handleUpdate(values);
            return await handleCreate(values);
        } finally {
            setFormSubmitting(false);
        }
    };

    /** 页签顶栏的保存 / 提交：提交中忽略重复点击，避免连点建出两张单 */
    const submitPayableForm = (commit: boolean) => {
        if (formSubmitting || pullSubmitting) return;
        commitAfterSaveRef.current = commit;
        createForm.submit?.();
    };

    useSubmitShortcut(() => {
        commitAfterSaveRef.current = false;
        createForm.submit?.();
    }, isFormPage);

    const pullTableColumns: ProColumns<PayablePullCandidate>[] = useMemo(
        () => [
            { title: t(`${P}.pullCol.sourceCode`), dataIndex: 'code', width: 220, ellipsis: true },
            { title: t('app.kuaicaiwu.common.supplier'), dataIndex: 'supplier_name', width: 160, ellipsis: true },
            { title: t(`${P}.pullCol.sourceStatus`), dataIndex: 'source_status', width: 100, ellipsis: true },
            { title: t(`${P}.pullCol.sourceDate`), dataIndex: 'source_date', width: 120, ellipsis: true },
            { title: t(`${P}.pullCol.docAmount`), dataIndex: 'amount', valueType: 'money', width: 120, align: 'right' },
        ],
        [t],
    );

    const handleBatchDelete = async (keys: React.Key[]) => {
        try {
            for (const id of keys) {
                await payableService.deletePayable(Number(id));
            }
    messageApi.success(t('common.batchDeleteSuccess', { count: keys.length }));
            setSelectedRowKeys([]);
    actionRef.current?.reload();
        } catch (error: any) {
            messageApi.error(error?.message || t('common.deleteFailed'));
        }
    };

    const columns: ProColumns<Payable>[] = useMemo(() => [
        ...financeDocCodePartnerSearchColumns({
            docCodeLabel: t('app.kuaicaiwu.common.code'),
            docCodeField: 'payable_code',
            partnerLabel: t('app.kuaicaiwu.common.supplier', '供应商'),
            partnerIdField: 'supplier_id',
            partnerNameField: 'supplier_name',
            partnerOptions: supplierOptions,
        }),
        {
            title: t('app.kuaicaiwu.common.code'),
            key: 'finance_doc_partner_stacked',
            dataIndex: 'payable_code',
            width: 240,
            minWidth: 240,
            uniTableKeepWidth: true,
            uniTablePrimaryFlex: false,
            resizable: false,
            fixed: 'left',
            hideInSearch: true,
            sorter: true,
            ellipsis: false,
            render: (_, entity) => {
                const party = resolveDocumentStackedPartyPrimary(AP_FIELD, entity);
                return (
                <UniTableStackedPrimaryCell
                    primary={party?.primary ?? ''}
                    primaryContent={party?.primaryContent}
                    secondary={String(entity.payable_code ?? '')}
                    onSecondaryClick={() =>
                        navigate(`/apps/kuaicaiwu/finance-management/payables/${entity.id}`)
                    }
                    primaryExtra={
                        (() => {
                            const tags: React.ReactNode[] = [];
                            if (isPurchaseReturnOffsetPayable(entity)) {
                                tags.push(
                                    <MarkerTag key="offset" color="geekblue">
                                        {t(`${P}.offsetMarker`)}
                                    </MarkerTag>,
                                );
                            }
                            const refundExec = String(entity.refund_execution_status || '').trim();
                            if (refundExec === '部分退款' || refundExec === '全部退款') {
                                const { label, color } = renderRefundExecutionMarker(refundExec, t);
                                tags.push(
                                    <MarkerTag key="refund" color={color}>
                                        {label}
                                    </MarkerTag>,
                                );
                            }
                            if (tags.length === 0) return null;
                            return <span style={{ display: 'inline-flex', gap: 4, flexWrap: 'wrap' }}>{tags}</span>;
                        })()
                    }
                />
            );
            },
        },
        {
            title: t(`${P}.col.supplierName`),
            dataIndex: 'supplier_name',
            hideInTable: true,
        },
        {
            title: t(`${P}.col.sourceCode`),
            dataIndex: 'source_code',
            width: 140,
            minWidth: 140,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
            render: (_, record) => (
                <LinkedDocumentCode
                    documentType={record.source_type}
                    documentId={record.source_id}
                    code={record.source_code}
                />
            ),
        },
        {
            title: t(`${P}.col.invoiceStatus`),
            key: 'invoice_status',
            dataIndex: 'invoice_status',
            ...UNI_TABLE_MARKER_BADGE_COLUMN_DEFAULTS,
            hideInSearch: true,
            render: (_, record) => renderPayableInvoiceStatusTag(record.invoice_status, t),
        },
        {
            title: t(`${P}.col.totalAmount`),
            dataIndex: 'total_amount',
            align: 'right',
            width: 120,
            minWidth: 120,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
            sorter: true,
            render: (_, record) => {
                const amount = payableDisplayTotalAmount(record);
                const node = renderDocumentAmountDisplay(amount, AP_FIELD, 'total_amount');
                return amount < 0 ? <span style={{ color: '#cf1322' }}>{node}</span> : node;
            },
        },
        {
            title: t(`${P}.col.paidAmount`),
            dataIndex: 'paid_amount',
            valueType: 'money',
            align: 'right',
            width: 120,
            minWidth: 120,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
            sorter: true,
        },
        {
            title: t(`${P}.col.remainingAmount`),
            dataIndex: 'remaining_amount',
            valueType: 'money',
            align: 'right',
            width: 120,
            minWidth: 120,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
            sorter: true,
            render: (_, record) => (
                <span style={{ color: record.remaining_amount > 0 ? 'red' : 'inherit', fontWeight: 'bold' }}>
                    {record.remaining_amount != null
                        ? formatCurrencyAmount(record.remaining_amount)
                        : '-'}
                </span>
            ),
        },
        {
            title: t(`${P}.col.invoicedAmount`),
            dataIndex: 'invoiced_amount',
            valueType: 'money',
            align: 'right',
            width: 120,
            minWidth: 120,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
        },
        {
            title: t(`${P}.col.remainingInvoiceAmount`),
            dataIndex: 'remaining_invoice_amount',
            valueType: 'money',
            align: 'right',
            width: 120,
            minWidth: 120,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
            render: (_, record) => (
                <span
                    style={{
                        color: Number(record.remaining_invoice_amount ?? 0) > 0 ? '#1677ff' : 'inherit',
                        fontWeight: Number(record.remaining_invoice_amount ?? 0) > 0 ? 'bold' : 'normal',
                    }}
                >
                    {record.remaining_invoice_amount != null
                        ? formatCurrencyAmount(record.remaining_invoice_amount)
                        : '-'}
                </span>
            ),
        },
        {
            title: t('app.kuaicaiwu.payable.col.paymentMethod'),
            dataIndex: 'payment_method_code',
            width: 160,
            minWidth: 160,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
            ellipsis: true,
            render: (_, record) =>
                renderDocumentPaymentMethodDisplay(t, record as Parameters<typeof renderDocumentPaymentMethodDisplay>[1]),
        },
        {
            title: t(`${P}.col.paymentTerms`),
            dataIndex: 'payment_terms',
            width: 140,
            minWidth: 140,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
            ellipsis: true,
            render: (_, record) => record.payment_terms || '-',
        },
        {
            title: t('app.kuaicaiwu.common.businessDate'),
            key: 'finance_business_date',
            dataIndex: 'business_date',
            valueType: 'date',
            width: 120,
            minWidth: 120,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
            sorter: true,
        },
        {
            title: t('app.kuaicaiwu.common.businessDate'),
            dataIndex: 'business_date_range',
            valueType: 'dateRange',
            hideInTable: true,
            order: 20,
        },
        {
            title: t('app.kuaicaiwu.common.dueDate'),
            key: 'finance_due_date',
            dataIndex: 'due_date',
            valueType: 'date',
            width: 120,
            minWidth: 120,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
            sorter: true,
        },
        {
            title: t('app.kuaicaiwu.common.dueDate'),
            dataIndex: 'due_date_range',
            valueType: 'dateRange',
            hideInTable: true,
            order: 21,
        },
        {
            title: t('common.status'),
            dataIndex: 'status',
            hideInTable: true,
            order: 22,
            valueEnum: buildPayableStatusEnum(t),
        },
        {
            title: t('app.kuaicaiwu.common.reviewStatus'),
            dataIndex: 'review_status',
            hideInTable: true,
            order: 23,
            valueEnum: buildReviewStatusEnum(t),
        },
        {
            title: t('app.kuaizhizao.salesManagement.pushProgress.title'),
            dataIndex: 'payment_push_progress',
            ...DOCUMENT_PROGRESS_COLUMN_DEFAULTS,
            render: (_, record) => {
                const percent = payablePaymentPushPercent(record.paid_amount, record.total_amount);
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
        {
            title: t(`${P}.col.invoicePushProgress`),
            dataIndex: 'invoice_push_progress',
            ...DOCUMENT_PROGRESS_COLUMN_DEFAULTS,
            render: (_, record) => {
                const percent = payableInvoicePushPercent(record.invoiced_amount, record.total_amount);
                return (
                    <DocumentPushProgressBar
                        percent={percent}
                        tooltip={t(`${P}.col.invoicePushProgressTooltip`, {
                            percent: Math.round(percent),
                        })}
                    />
                );
            },
        },
        {
            title: t('common.remark'),
            dataIndex: 'notes',
            minWidth: 160,
            uniTableRemainderFlex: true,
            uniTablePrimaryFlex: true,
            resizable: false,
            hideInSearch: true,
            ellipsis: true,
            render: (_, record) => record.notes || '—',
        },
        ...financeDocCreatedUpdatedColumns<Payable>(t),
        ...(payableAuditColumn ? [payableAuditColumn] : []),
        {
            title: t('app.kuaicaiwu.common.lifecycle'),
            key: 'lifecycle',
            dataIndex: 'lifecycle_stage',
            fixed: 'right',
            hideInSearch: true,
            render: (_, record) => {
                const lc = getPayableLifecycle(record as unknown as Record<string, unknown>, t);
                return (
                    <UniLifecycle
                        percent={lc.percent}
                        stageName={lc.stageName}
                        status={lc.status}
                        subStages={lc.subStages}
                        showLabel
                        size="small"
                        showCircleTooltip={false}
                    />
                );
            },
        },
        {
            title: t('common.actions'),
            key: 'action',
            fixed: 'right',
            hideInSearch: true,
            uniActionRenderOptions: { directMax: 5, minPrimaryVisible: 4 },
            render: (_, record) => {
                const acts: React.ReactNode[] = [
                    <Button
                        key="det"
                        {...rowActionKind('read')}
                        onClick={() => navigate(`/apps/kuaicaiwu/finance-management/payables/${record.id}`)}
                    />,
                ];
                if (
                    !isPurchaseReturnOffsetPayable(record) &&
                    record.remaining_amount > 0 &&
                    record.capabilities?.push_payment?.allowed !== false &&
                    paymentPerms.canCreate
                ) {
                    acts.push(
                        <Button
                            key="pay"
                            {...rowActionMakePayment('skip')}
                            onClick={() =>
                                navigate('/apps/kuaicaiwu/finance-management/payments', {
                                    state: { pullPayableId: record.id },
                                })
                            }
                        />,
                    );
                }
                if (
                    !isPurchaseReturnOffsetPayable(record) &&
                    record.capabilities?.push_purchase_invoice?.allowed !== false &&
                    Number(record.remaining_invoice_amount ?? record.total_amount ?? 0) > 0 &&
                    purchaseInvoicePerms.canCreate
                ) {
                    acts.push(
                        <Button
                            key="invoice"
                            {...rowActionIssueInvoice('create')}
                            onClick={() =>
                                navigate('/apps/kuaicaiwu/finance-management/purchase-invoices', {
                                    state: { pullPayableId: record.id },
                                })
                            }
                        />,
                    );
                }
                if (canCorrectPayableRow(record) && payablePerms.canUpdate) {
                    acts.push(
                        <Button
                            key="ed"
                            {...rowActionKind('update')}
                            onClick={() => navigate(financeEditPath(PAYABLE_ROUTE, record.id))}
                        />,
                    );
                }
                return acts;
            },
        },
    ], [t, navigate, supplierOptions, paymentPerms, purchaseInvoicePerms, payablePerms, payableAuditColumn]);

    const alignedPayableColumns = useMemo(
        () => alignProColumns(columns, SALES_DOC_LIST_FIELD_RANK),
        [columns],
    );

    const refreshPayableFilterAmountTotals = useCallback(
        async (listParams: Record<string, string | number | boolean | undefined>) => {
            const requestId = ++payableAmountTotalsRequestRef.current;
            try {
                const summary = await payableService.summarizePayables(listParams);
                if (requestId !== payableAmountTotalsRequestRef.current) return;
                // 后端 Decimal 以字符串返回；footer 需要 number，显式转换不依赖隐式 coercion
                setPayableFilterAmountTotals({
                    total_amount: Number(summary.total_amount ?? 0),
                    paid_amount: Number(summary.paid_amount ?? 0),
                    remaining_amount: Number(summary.remaining_amount ?? 0),
                });
            } catch {
                if (requestId !== payableAmountTotalsRequestRef.current) return;
                setPayableFilterAmountTotals(undefined);
            }
        },
        [],
    );

    const payableTableSummary = useMemo(
        () =>
            buildUniReportSummaryFooter({
                columns: alignedPayableColumns,
                summaryFields: [...PAYABLE_LIST_AMOUNT_SUMMARY_FIELDS],
                pageData: tableRows as Record<string, unknown>[],
                globalSummary: payableFilterAmountTotals,
            }),
        [alignedPayableColumns, tableRows, payableFilterAmountTotals],
    );

    const formPageBusy = formPageLoading || formSubmitting || pullSubmitting;
    const pullDetailLines =
        pullPreviewKind === 'purchase_receipt'
            ? ((pullPreviewData?.detail_lines ?? []) as PullReceiptFinanceDetailLine[])
            : [];

    const payableFormPageHeader = (
        <>
            <Space align="center" size={8}>
                <Button
                    type="text"
                    icon={<ArrowLeftOutlined />}
                    aria-label={t('common.back')}
                    onClick={leavePayableFormPage}
                />
                <Typography.Title level={4} style={DOCUMENT_DETAIL_PAGE_TITLE_STYLE}>
                    {isCreatePage
                        ? t('app.kuaizhizao.menu.finance-management.payables.new')
                        : t('app.kuaizhizao.menu.finance-management.payables.edit')}
                </Typography.Title>
            </Space>
            <DocumentFormPageHeaderActions
                onCancel={leavePayableFormPage}
                onSaveDraft={() => submitPayableForm(false)}
                onPrimarySubmit={() => submitPayableForm(true)}
                isCreatePage={isCreatePage}
                showSaveDraft
                saveDraftLabel={t('common.save')}
                primaryCreateLabel={t('common.submit')}
                primarySaveLabel={t('common.submit')}
                primaryLoading={formPageBusy}
                saveDraftLoading={formPageBusy}
            />
        </>
    );

    if (isFormPage) {
        return (
            <DocumentFormPageLayout header={payableFormPageHeader}>
                <Spin spinning={formPageBusy}>
                    <div className="form-modal-content-inner">
                        {isPullCreatePage && !pullDraft ? (
                            <Alert type="error" showIcon title={t('app.kuaicaiwu.pullForm.draftMissing')} />
                        ) : (
                            <ProForm
                                form={createForm}
                                grid={false}
                                layout="vertical"
                                submitter={false}
                                onFinish={handlePayableFormFinish}
                                onFinishFailed={({ errorFields }) => {
                                    const first = errorFields?.[0];
                                    const errText = first?.errors?.filter(Boolean)[0];
                                    messageApi.error(
                                        errText || t('components.layoutTemplates.formModal.checkFormHint'),
                                    );
                                }}
                                scrollToFirstError={{ behavior: 'smooth', block: 'center' }}
                            >
                                <Row gutter={16}>
                                    {pullDraft ? (
                                        <>
                                            <Col span={8}>
                                                <ProFormText
                                                    name="source_code"
                                                    label={t(`${P}.pullCol.sourceCode`)}
                                                    readonly
                                                />
                                            </Col>
                                            <Col span={8}>
                                                <ProFormText
                                                    name="supplier_name"
                                                    label={t('app.kuaicaiwu.common.supplier')}
                                                    readonly
                                                />
                                            </Col>
                                        </>
                                    ) : (
                                        <Col span={8}>
                                            <ProFormSelect
                                                name="supplier_id"
                                                label={t('app.kuaicaiwu.common.supplier')}
                                                options={supplierOptions}
                                                rules={[{ required: true, message: t('app.kuaicaiwu.common.selectSupplier') }]}
                                                placeholder={t('app.kuaicaiwu.common.selectSupplier')}
                                            />
                                        </Col>
                                    )}
                                    <Col span={8}>
                                        <ProFormMoney
                                            name="total_amount"
                                            label={t(`${P}.col.amount`)}
                                            min={0.01}
                                            {...(pullDraft
                                                ? {
                                                      max: pullPreviewMaxPush,
                                                      rules: [{ required: true, message: t(`${P}.amountRequired`) }],
                                                  }
                                                : { rules: [{ required: true }] })}
                                        />
                                    </Col>
                                    <Col span={8}>
                                        <ProFormDatePicker
                                            name="business_date"
                                            label={t('app.kuaicaiwu.common.businessDate')}
                                            fieldProps={{ style: { width: '100%' } }}
                                        />
                                    </Col>
                                    <Col span={8}>
                                        <ProFormDatePicker
                                            name="due_date"
                                            label={t('app.kuaicaiwu.common.dueDate')}
                                            rules={[{ required: true }]}
                                            fieldProps={buildFutureDateShortcutFieldProps({
                                                getForm: () => createForm,
                                                fieldName: 'due_date',
                                                baseFieldName: 'business_date',
                                                t,
                                            })}
                                        />
                                    </Col>
                                    <Col span={24}>
                                        <ProFormTextArea name="notes" label={t('common.remark')} />
                                    </Col>
                                </Row>
                                {pullDraft && pullPreviewKind === 'purchase_receipt' ? (
                                    <div className={FINANCE_PULL_PREVIEW_DETAIL_CLASS}>
                                        <Typography.Paragraph strong className={FINANCE_PULL_PREVIEW_DETAIL_TITLE_CLASS}>
                                            {t(`${P}.pull.detailTitle`)}
                                        </Typography.Paragraph>
                                        {pullDetailLines.length > 0 ? (
                                            <div className={FINANCE_PULL_PREVIEW_DETAIL_TABLE_CLASS}>
                                                <Table<PullReceiptFinanceDetailLine>
                                                    size="small"
                                                    dataSource={pullDetailLines}
                                                    rowKey={pullReceiptDetailLineRowKey}
                                                    pagination={false}
                                                    scroll={{ x: 980 }}
                                                    rowSelection={{
                                                        selectedRowKeys: pullReceiptSelectedIdsAsRowKeys(pullReceiptSelectedIds),
                                                        onChange: (keys) => {
                                                            const ids = keys.map((k) => Number(k)).filter((id) => id > 0);
                                                            setPullReceiptSelectedIds(ids);
                                                            const sum = sumPullReceiptLineAmounts(ids, pullReceiptLineAmounts);
                                                            if (sum > 0) {
                                                                createForm.setFieldsValue({ total_amount: sum });
                                                            }
                                                        },
                                                        getCheckboxProps: (row) => ({
                                                            disabled: Number(row.max_push_amount ?? 0) <= 0,
                                                        }),
                                                    }}
                                                    columns={[
                                                        {
                                                            title: t(`${P}.pull.col.lineNo`),
                                                            dataIndex: 'line_no',
                                                            width: 56,
                                                            align: 'center',
                                                        },
                                                        {
                                                            title: t(`${P}.pull.col.materialCode`),
                                                            dataIndex: 'material_code',
                                                            width: 120,
                                                            ellipsis: true,
                                                        },
                                                        {
                                                            title: t(`${P}.pull.col.materialName`),
                                                            dataIndex: 'material_name',
                                                            width: 140,
                                                            ellipsis: true,
                                                        },
                                                        {
                                                            title: t(`${P}.pull.col.lineAmount`),
                                                            dataIndex: 'amount',
                                                            width: 100,
                                                            align: 'right',
                                                            render: (v: number) => formatPullMoney(v),
                                                        },
                                                        {
                                                            title: t(`${P}.pull.col.occupiedAmount`),
                                                            dataIndex: 'occupied_amount',
                                                            width: 100,
                                                            align: 'right',
                                                            render: (v: number) => formatPullMoney(v),
                                                        },
                                                        {
                                                            title: t(`${P}.pull.col.payableableAmount`),
                                                            dataIndex: 'max_push_amount',
                                                            width: 100,
                                                            align: 'right',
                                                            render: (v: number) => formatPullMoney(v),
                                                        },
                                                        {
                                                            title: t(`${P}.pull.col.thisPayableAmount`),
                                                            width: 130,
                                                            align: 'right',
                                                            render: (_, row) => {
                                                                const id = row.purchase_receipt_item_id;
                                                                const selected = pullReceiptSelectedIds.includes(id);
                                                                const cap = Number(row.max_push_amount ?? 0);
                                                                return (
                                                                    <InputNumber
                                                                        size="small"
                                                                        min={0}
                                                                        max={cap}
                                                                        precision={2}
                                                                        disabled={!selected || cap <= 0}
                                                                        value={pullReceiptLineAmounts[id]}
                                                                        onChange={(val) => {
                                                                            const next = Number(val ?? 0);
                                                                            const merged = { ...pullReceiptLineAmounts, [id]: next };
                                                                            setPullReceiptLineAmounts(merged);
                                                                            const sum = sumPullReceiptLineAmounts(
                                                                                pullReceiptSelectedIds,
                                                                                merged,
                                                                            );
                                                                            createForm.setFieldsValue({ total_amount: sum });
                                                                        }}
                                                                        style={{ width: '100%' }}
                                                                    />
                                                                );
                                                            },
                                                        },
                                                    ]}
                                                />
                                            </div>
                                        ) : (
                                            <Empty
                                                image={Empty.PRESENTED_IMAGE_SIMPLE}
                                                description={t(`${P}.pull.detailEmpty`)}
                                            />
                                        )}
                                    </div>
                                ) : null}
                                <DocumentAttachmentsField category="payable_attachments" />
                            </ProForm>
                        )}
                    </div>
                </Spin>
            </DocumentFormPageLayout>
        );
    }

    return (
        <>
        <ListPageTemplate>
            {(urlAgingFilters.aging_bucket || urlAgingFilters.overdue_only) ? (
                <Alert
                    type="info"
                    showIcon
                    closable={{ onClose: () => setSearchParams({}) }}
                    style={{ marginBottom: 16 }}
                    title={t('app.kuaicaiwu.financeUi.aging.listFilterActive', {
                        filter: agingFilterDescription,
                    })}
                />
            ) : null}
            <UniTable<Payable>
                headerTitle={t(`${P}.pageTitle`)}
        viewTypes={['table', 'help']}
          helpViewConfig={buildDocumentListHelpViewConfig(DOCUMENT_LIST_HELP_KEYS.payable)}
                actionRef={actionRef}
                columns={alignedPayableColumns}
                columnPersistenceId="apps.kuaicaiwu.pages.finance-management.payables.list-v8"
                summary={payableTableSummary}
                request={async (params, sort, _filter, searchFormValues, meta) => {
                    const { current, pageSize } = params;
                    const listParams = resolvePayableListParams(searchFormValues, sort, urlAgingFilters);
                    lastListParamsRef.current = listParams;
                    const apiParams: PayableListParams = {
                        skip: ((current || 1) - 1) * (pageSize || 20),
                        limit: pageSize || 20,
                        ...listParams,
                    };

                    try {
                        const res = await payableService.listPayables(apiParams);
                        // 预取下一页与首屏同筛选条件，合计不变：只在真正展示时刷新，避免重复请求
                        if (meta?.purpose !== 'prefetch') {
                            void refreshPayableFilterAmountTotals(listParams);
                        }
                        return {
                            data: res.items || [],
                            total: res.total || 0,
                            success: true,
                        };
                    } catch (error: any) {
                        messageApi.error(error?.message || t('app.kuaicaiwu.common.loadListFailed'));
                        return { data: [], total: 0, success: false };
                    }
                }}
                skipFuzzyPinyinClientFilter
                pinnedTabsField={FINANCE_DOC_PINNED_STATUS_FIELD}
                rowKey="id"
                showCreateButton={false}
                createButtonText={t(`${P}.createTitle`)}
                onCreate={() => navigate(financeCreatePath(PAYABLE_ROUTE))}
                toolBarRender={() => [
                    <UniPullCreateToolbar
                    key="create-payable-with-pull"
                    createIcon={<PlusOutlined />}
                    createLabel={t(`${P}.createTitle`)}
                    onCreate={() => navigate(financeCreatePath(PAYABLE_ROUTE))}
                        menuItems={[
                            ...buildKuaicaiwuPullCreateMenuItems([
                                {
                                    key: 'pull-from-purchase-order',
                                    actionKey: 'payable.pull_from_purchase_order',
                                    onClick: () => {
                                        pullFromPurchaseOrderQuery.openModal();
                                    },
                                },
                                {
                                    key: 'pull-from-purchase-receipt',
                                    actionKey: 'payable.pull_from_purchase_receipt',
                                    onClick: () => {
                                        pullFromPurchaseReceiptQuery.openModal();
                                    },
                                },
                            ]),
                            { type: 'divider', key: 'copy-selected-divider' },
                            {
                                key: 'copy-selected',
                                label: t(`${P}.copySelectedCreate`),
                                disabled:
                                    selectedRecordsForBatch.length !== 1
                                    || isPurchaseReturnOffsetPayable(selectedRecordsForBatch[0]),
                                onClick: () => {
                                    const row = selectedRecordsForBatch[0];
                                    if (!row || isPurchaseReturnOffsetPayable(row)) return;
                                    // 复制新建带 copy 参数：与已打开的空白新建页签各占一个页签
                                    navigate(`${financeCreatePath(PAYABLE_ROUTE)}?copy=${row.id}`);
                                },
                            },
                        ]}
                    />,
                ]}
                enableRowSelection
                rowSelectionGetCheckboxProps={(record) => ({
                    disabled:
                        isPurchaseReturnOffsetPayable(record) ||
                        record.capabilities?.delete?.allowed === false,
                })}
                selectedRowKeys={selectedRowKeys}
                onRowSelectionChange={setSelectedRowKeys}
                onTableDataChange={setTableRows}
                showDeleteButton
                deleteButtonText={t('common.delete')}
                onDelete={handleBatchDelete}
                deleteConfirmTitle={t('app.kuaicaiwu.common.confirmBatchDelete')}
                deleteConfirmDescription={(count) => t(`${P}.deleteConfirm`, { count })}
                toolBarActions={[
                    <UniBatchMenuButton
                        key="payable-submit"
                        selectedRowKeys={selectedRowKeys}
                        menuItems={payableToolbarAuditMenus.submitItems}
                        buttonText={t('common.submit')}
                    />,
                    <UniBatchMenuButton
                        key="payable-audit"
                        selectedRowKeys={selectedRowKeys}
                        menuItems={payableToolbarAuditMenus.auditItems}
                        buttonText={t('components.uniAction.audit')}
                    />,
                ]}
                toolBarActionsAfterDelete={[
                    <Button
                        key="merge-payment"
                        size="medium"
                        disabled={mergePaymentDisabled}
                        onClick={() => openMergeModal('merge_payment')}
                    >
                        {t('app.kuaicaiwu.mergeFinance.mergePayment')}
                    </Button>,
                    <Button
                        key="merge-purchase-invoice"
                        size="medium"
                        disabled={mergeInvoiceDisabled}
                        onClick={() => openMergeModal('merge_purchase_invoice')}
                    >
                        {t('app.kuaicaiwu.mergeFinance.mergePurchaseInvoice')}
                    </Button>,
                ]}
                toolBarActionsAfterBatch={[
                    <UniBatchMenuButton
                        key="payable-batch-actions"
                        selectedRowKeys={selectedRowKeys}
                        menuItems={payableToolbarBatchMenuItems}
                        buttonText={t('components.uniBatch.batchActions')}
                        appendAuditDetail={false}
                    />,
                ]}
                showAdvancedSearch={true}
                showImportButton
                onImport={async (data) => {
                    if (!data || data.length < 2) {
                        messageApi.warning(t('app.kuaicaiwu.common.importEmpty'));
                        return;
                    }
                    const headers = (data[0] || []).map((h: any) => String(h || '').trim());
                    const headerIndexMap = resolveFactoryImportHeaderIndexMap(
                        headers,
                        payableImportTemplate.importHeaderMap,
                    );
                    if (headerIndexMap.supplier === undefined || headerIndexMap.amount === undefined) {
                        messageApi.error(t(`${P}.importHeaderError`));
                        return;
                    }
                    const items: PayableCreateData[] = [];
                    const importRows = data.slice(2).filter((row: any[]) =>
                        row?.some((c: any) => c != null && String(c).trim() !== ''),
                    );
                    for (const row of importRows) {
                        const suppLabel = String(row[headerIndexMap.supplier] ?? '').trim();
                        const suppOpt = supplierOptions.find(o => (o.label || '').trim() === suppLabel) ?? supplierOptions.find(o => (o.label || '').includes(suppLabel));
                        const suppId = suppOpt?.value;
                        const amount = Number(row[headerIndexMap.amount]) || 0;
                        if (!suppId || amount <= 0) continue;
                        const today = formatDateTime(dayjs(), 'YYYY-MM-DD');
                        const dueDate =
                            headerIndexMap.dueDate !== undefined && row[headerIndexMap.dueDate]
                                ? formatDateTime(row[headerIndexMap.dueDate], 'YYYY-MM-DD')
                                : today;
                        const bizDate =
                            headerIndexMap.businessDate !== undefined && row[headerIndexMap.businessDate]
                                ? formatDateTime(row[headerIndexMap.businessDate], 'YYYY-MM-DD')
                                : today;
                        items.push({
                            source_type: '手工',
                            source_id: 0,
                            source_code: '手工',
                            supplier_id: suppId,
                            supplier_name: suppOpt?.label || suppLabel,
                            total_amount: amount,
                            paid_amount: 0,
                            remaining_amount: amount,
                            due_date: dueDate,
                            business_date: bizDate,
                            notes:
                              headerIndexMap.notes !== undefined && row[headerIndexMap.notes]
                                ? String(row[headerIndexMap.notes]).trim() || undefined
                                : undefined,
                            status: '未付款',
                            review_status: '草稿',
                        });
                    }
                    if (items.length === 0) {
                        messageApi.warning(t('app.kuaicaiwu.common.importNoValidRows'));
                        return;
                    }
                    const result = await importInChunksViaPerItemCreate({
                        items,
                        createOne: async (item, _index) => payableService.createPayable(item),
                        title: t(`${P}.importTitle`),
                        chunkSize: 100,
                        concurrency: 4,
                    });
                    if (result.successCount > 0) {
                        messageApi.success(t(`${P}.importSuccess`, { count: result.successCount }));
    actionRef.current?.reload();
                    }
                    if (result.failureCount > 0) {
                        messageApi.warning(t('app.kuaicaiwu.common.importPartialFail', { count: result.failureCount }));
                    }
                }}
                importHeaders={payableImportTemplate.importHeaders}
                importExampleRow={payableImportTemplate.importExampleRow}
                importColumnOptions={payableImportTemplate.importColumnOptions}
                importFieldMap={payableImportTemplate.importHeaderMap}
                showExportButton
                onExport={async (type, keys, pageData) => {
                    try {
                        let items: Payable[] =
                            type === 'currentPage' && pageData?.length
                                ? pageData
                                : await fetchAllListItems(
                                      (p) =>
                                          payableService.listPayables({
                                              ...p,
                                              ...lastListParamsRef.current,
                                          }),
                                      // 列表接口单页上限 200：按上限分批拉取，仍导出筛选结果全集
                                      { pageSize: PAYABLE_LIST_MAX_LIMIT },
                                  );
                        if (type === 'selected' && keys?.length) {
                            items = items.filter((d: Payable) => d.id != null && keys.includes(d.id));
                        }
                        if (items.length === 0) {
                            messageApi.warning(t('common.exportNoData'));
                            return;
                        }
                        await downloadRecordsAsXlsx(
                          items as Array<Record<string, unknown>>,
                          `payables-${todaySiteDateString()}.xlsx`,
                        );
                        messageApi.success(t('common.exportCountSuccess', { count: items.length }));
                    } catch (error: any) {
                        messageApi.error(error?.message || t('common.exportFailed'));
                    }
                }}
            />

            <UniPullQueryModal<PayablePullCandidate>
                open={pullFromPurchaseOrderQuery.open}
                title={pullFromPurchaseOrderAction.label}
                onCancel={pullFromPurchaseOrderQuery.closeModal}
                onOk={() => {
                    void pullFromPurchaseOrderQuery.handleConfirm();
                }}
                rowKey="id"
                columns={pullTableColumns}
                dataSource={pullFromPurchaseOrderQuery.dataSource}
                loading={pullFromPurchaseOrderQuery.loading}
                confirmLoading={pullFromPurchaseOrderQuery.confirmLoading}
                selectionType={pullFromPurchaseOrderQuery.selectionType}
                selectedRowKeys={pullFromPurchaseOrderQuery.selectedRowKeys}
                selectedRows={pullFromPurchaseOrderQuery.selectedRows}
                onSelectedRowKeysChange={pullFromPurchaseOrderQuery.handleSelectedRowKeysChange}
                isRowDisabled={pullFromPurchaseOrderQuery.isRowDisabled}
                searchDraft={pullFromPurchaseOrderQuery.searchDraft}
                onSearchDraftChange={pullFromPurchaseOrderQuery.setSearchDraft}
                onSearchApply={pullFromPurchaseOrderQuery.handleSearchApply}
                onSearchClear={pullFromPurchaseOrderQuery.handleSearchClear}
                appliedKeyword={pullFromPurchaseOrderQuery.appliedKeyword}
                searchPlaceholder={t(`${P}.pull.searchPlaceholder`)}
                page={pullFromPurchaseOrderQuery.page}
                pageSize={pullFromPurchaseOrderQuery.pageSize}
                total={pullFromPurchaseOrderQuery.total}
                onPageChange={pullFromPurchaseOrderQuery.handlePageChange}
                scopeOptions={pullFromPurchaseOrderQuery.scopeOptions}
                scope={pullFromPurchaseOrderQuery.scope}
                onScopeChange={pullFromPurchaseOrderQuery.handleScopeChange}
                pullQuery={pullFromPurchaseOrderQuery.pullQuery}
                okText={pullFromPurchaseOrderAction.targetLabel}
            />

            <UniPullQueryModal<PayablePullCandidate>
                open={pullFromPurchaseReceiptQuery.open}
                title={pullFromPurchaseReceiptAction.label}
                onCancel={pullFromPurchaseReceiptQuery.closeModal}
                onOk={() => {
                    void pullFromPurchaseReceiptQuery.handleConfirm();
                }}
                rowKey="id"
                columns={pullTableColumns}
                dataSource={pullFromPurchaseReceiptQuery.dataSource}
                loading={pullFromPurchaseReceiptQuery.loading}
                confirmLoading={pullFromPurchaseReceiptQuery.confirmLoading}
                selectionType={pullFromPurchaseReceiptQuery.selectionType}
                selectedRowKeys={pullFromPurchaseReceiptQuery.selectedRowKeys}
                selectedRows={pullFromPurchaseReceiptQuery.selectedRows}
                onSelectedRowKeysChange={pullFromPurchaseReceiptQuery.handleSelectedRowKeysChange}
                isRowDisabled={pullFromPurchaseReceiptQuery.isRowDisabled}
                searchDraft={pullFromPurchaseReceiptQuery.searchDraft}
                onSearchDraftChange={pullFromPurchaseReceiptQuery.setSearchDraft}
                onSearchApply={pullFromPurchaseReceiptQuery.handleSearchApply}
                onSearchClear={pullFromPurchaseReceiptQuery.handleSearchClear}
                appliedKeyword={pullFromPurchaseReceiptQuery.appliedKeyword}
                searchPlaceholder={t(`${P}.pull.searchPlaceholder`)}
                page={pullFromPurchaseReceiptQuery.page}
                pageSize={pullFromPurchaseReceiptQuery.pageSize}
                total={pullFromPurchaseReceiptQuery.total}
                onPageChange={pullFromPurchaseReceiptQuery.handlePageChange}
                scopeOptions={pullFromPurchaseReceiptQuery.scopeOptions}
                scope={pullFromPurchaseReceiptQuery.scope}
                onScopeChange={pullFromPurchaseReceiptQuery.handleScopeChange}
                pullQuery={pullFromPurchaseReceiptQuery.pullQuery}
                okText={pullFromPurchaseReceiptAction.targetLabel}
            />

            <MergeFinanceDocsModal
                open={mergeModalOpen}
                mode={mergeMode}
                sources={mergeSources}
                onOpenChange={setMergeModalOpen}
                onSuccess={() => {
                    setSelectedRowKeys([]);
    actionRef.current?.reload();
                }}
            />
        </ListPageTemplate>
        {payableAuditModal}
        </>
    );
};

export default PayableList;

/**
 * 采购/销售发票编辑弹窗（汇总 + 明细发票列表及详情页共用）。
 *
 * - 未审核且草稿/已驳回（含反审核后）：可编辑发票号码、开票日期、发票类型、税率、
 *   含税/不含税金额、优惠金额（采购）、备注与附件；
 *   选择「增值税普通发票」时自动将税率设为 0%。
 * - 已审核/已开票（或采购提交待审态）：仅可补全发票号码与附件（与后端 PUT 门禁一致）。
 * - 已作废/已红冲：列表入口隐藏，不打开本弹窗。
 */
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Form, Input, Typography } from 'antd';
import {
  ModalForm,
  ProFormDatePicker,
  ProFormDigit,
  ProFormField,
  ProFormItem,
  ProFormSelect,
  ProFormText,
  ProFormTextArea,
} from '@ant-design/pro-components';
import dayjs from 'dayjs';
import { useTranslation } from 'react-i18next';
import { TaxRatePercentInput } from '../../../../kuaizhizao/components/document-detail-table/documentDetailTable';
import { ThemedSegmented } from '../../../../../components/themed-segmented';
import { EMPTY_VALUE_PLACEHOLDER, formatAmount, formatDateTime, formatQuantity } from '../../../../../utils/format';
import { apiRequest } from '../../../../../services/api';
import { purchaseInvoiceService } from '../../../services/finance/purchase-invoice';
import { buildSalesDetailInvoicePullLineColumns } from './salesDetailInvoicePullLineColumns';
import type { PurchaseInvoiceLine } from '../../../types/finance/purchase-invoice';
import type { PullReceiptFinanceDetailLine } from '../../../../kuaizhizao/utils/pullReceiptFinanceLines';
import { AdaptiveScrollDetailTable } from '../../../../../components/uni-table-detail/UniTableDetail';
import { FormModalGridBlock } from '../../../../../components/layout-templates';
import { financeColFifth } from '../../../utils/financeFormLayout';
import { getCurrencySelectOptions } from '../../../utils/financeUiLabels';
import {
  FINANCE_PULL_PREVIEW_DETAIL_BETWEEN_FORM_CLASS,
  FINANCE_PULL_PREVIEW_DETAIL_TABLE_CLASS,
  FINANCE_PULL_PREVIEW_DETAIL_TITLE_CLASS,
} from './financePullPreviewLayout';
import './financePullPreview.less';
import {
  PURCHASE_DETAIL_INVOICE_LINE_TABLE_WIDTH,
  buildPurchaseDetailInvoicePullLineColumns,
} from './purchaseDetailInvoicePullLineColumns';
import {
  convertInvoiceAmountBetweenModes,
  invoiceInclFromExcl,
  quantizeMoney,
  recalcEnteredAmountOnTaxRateChange,
  resolveInvoiceAmountsForSubmit,
  resolveInvoiceFormTaxRatePercent,
  type InvoiceAmountInputMode,
} from '../../../utils/invoiceAmountInput';
import DocumentAttachmentsField from '../../../../kuaizhizao/components/DocumentAttachmentsField';
import {
  mapAttachmentsToUploadList,
  normalizeDocumentAttachments,
  type DocumentAttachmentFile,
} from '../../../../kuaizhizao/utils/documentAttachments';
import {
  INVOICE_TYPE_OPTIONS as PURCHASE_INVOICE_TYPE_OPTIONS,
  canEditPurchaseInvoice,
  faceInvoiceNumberForEdit,
  formatPurchaseInvoiceTypeZh,
} from '../../../utils/purchaseInvoiceUi';
import {
  INVOICE_TYPE_OPTIONS as SALES_INVOICE_TYPE_OPTIONS,
  canEditSalesInvoice,
  displaySalesInvoiceListCode,
  formatSalesInvoiceTypeZh,
} from '../../../utils/salesInvoiceUi';

export type InvoiceFaceEditKind = 'purchase' | 'sales';

export type PurchaseInvoiceFaceEditRecord = {
  id: number;
  invoice_code?: string | null;
  invoice_number?: string | null;
  invoice_date?: string | null;
  invoice_type?: string | null;
  currency?: string | null;
  status?: string | null;
  review_status?: string | null;
  tax_rate?: number | string | null;
  invoice_amount?: number | string | null;
  tax_amount?: number | string | null;
  total_amount?: number | string | null;
  discount_amount?: number | string | null;
  notes?: string | null;
  attachments?: unknown;
  supplier_name?: string | null;
  ledger_posting_mode?: string | null;
  payment_terms_days?: number | null;
  payment_due_date?: string | null;
};

export type InvoiceFaceEditSubmitPayload = {
  invoice_number?: string;
  invoice_date?: string;
  invoice_type?: string;
  currency?: string;
  tax_rate?: number;
  invoice_amount?: number;
  total_amount?: number;
  discount_amount?: number;
  notes?: string;
  payment_terms_days?: number | null;
  payment_due_date?: string | null;
  attachments: ReturnType<typeof normalizeDocumentAttachments>;
  line_invoice_numbers?: { id: number; invoice_number?: string }[];
};

export type InvoiceFaceEditSubmitMeta = {
  fullEditable: boolean;
};

type Props = {
  kind?: InvoiceFaceEditKind;
  record: PurchaseInvoiceFaceEditRecord | null;
  open: boolean;
  submitting?: boolean;
  /** 仅采购明细发票：挂上与新建相同的开票明细，汇总发票不要打开。 */
  purchaseDetailLines?: boolean;
  /** 销售明细编辑：明细只读，不回写行发票号码。 */
  salesDetailLines?: boolean;
  onClose: () => void;
  onFinish: (
    payload: InvoiceFaceEditSubmitPayload,
    meta: InvoiceFaceEditSubmitMeta,
  ) => boolean | void | Promise<boolean | void>;
};

function savedLineTaxRatePercent(raw: number | string): number {
  const rate = Number(raw);
  if (!Number.isFinite(rate)) return 0;
  return rate > 1 ? rate : rate * 100;
}

function savedPurchaseInvoiceLineToPullLine(item: PurchaseInvoiceLine): PullReceiptFinanceDetailLine {
  const excl = Number(item.amount) || 0;
  const tax = Number(item.tax_amount) || 0;
  const incl = Math.round((excl + tax) * 100) / 100;
  const qty = Number(item.quantity) || 0;
  return {
    line_no: item.id,
    purchase_receipt_item_id: item.id,
    material_code: '',
    material_name: item.item_name,
    material_spec: item.spec_model,
    unit: String(item.unit ?? ''),
    quantity: qty,
    unit_price: Number(item.unit_price) || 0,
    amount: excl,
    tax_rate: savedLineTaxRatePercent(item.tax_rate),
    tax_amount: tax,
    occupied_amount: 0,
    max_push_amount: incl,
    max_push_quantity: qty,
    source_unit_price_incl: qty > 0 && incl > 0 ? incl / qty : undefined,
  };
}

function PurchaseDetailInvoiceEditLines({
  invoiceId,
  open,
  headerInvoiceNumber,
  onNumbersChange,
  source = 'purchase',
}: {
  invoiceId: number;
  open: boolean;
  headerInvoiceNumber: string;
  onNumbersChange: (rows: { id: number; invoice_number?: string }[]) => void;
  source?: 'purchase' | 'sales';
}) {
  const { t } = useTranslation();
  const onNumbersChangeRef = useRef(onNumbersChange);
  onNumbersChangeRef.current = onNumbersChange;
  const [lines, setLines] = useState<PullReceiptFinanceDetailLine[]>([]);
  const [amounts, setAmounts] = useState<Record<number, number>>({});
  const [quantities, setQuantities] = useState<Record<number, number>>({});
  const [invoiceNumbers, setInvoiceNumbers] = useState<Record<number, string>>({});

  useEffect(() => {
    if (!open || !(invoiceId > 0)) {
      setLines([]);
      setAmounts({});
      setQuantities({});
      setInvoiceNumbers({});
      onNumbersChangeRef.current([]);
      return;
    }
    let cancelled = false;
    const load = source === 'sales'
      ? apiRequest<{ items?: PurchaseInvoiceLine[] }>(`/apps/kuaicaiwu/sales-invoices/${invoiceId}`)
      : purchaseInvoiceService.get(invoiceId);
    void load.then((detail) => {
      if (cancelled) return;
      const saved = detail.items ?? [];
      const mapped = saved.map(savedPurchaseInvoiceLineToPullLine);
      const nextAmounts: Record<number, number> = {};
      const nextQuantities: Record<number, number> = {};
      const nextNumbers: Record<number, string> = {};
      for (const item of saved) {
        const excl = Number(item.amount) || 0;
        const tax = Number(item.tax_amount) || 0;
        nextAmounts[item.id] = Math.round((excl + tax) * 100) / 100;
        nextQuantities[item.id] = Number(item.quantity) || 0;
        nextNumbers[item.id] = String(item.invoice_number ?? '');
      }
      setLines(mapped);
      setAmounts(nextAmounts);
      setQuantities(nextQuantities);
      setInvoiceNumbers(nextNumbers);
      onNumbersChangeRef.current(saved.map((item) => ({
        id: item.id,
        invoice_number: String(item.invoice_number ?? ''),
      })));
    });
    return () => {
      cancelled = true;
    };
  }, [open, invoiceId, source]);

  const selectedIds = useMemo(
    () => lines.map((row) => row.purchase_receipt_item_id),
    [lines],
  );

  const columns = useMemo(
    () => (source === 'sales' ? buildSalesDetailInvoicePullLineColumns : buildPurchaseDetailInvoicePullLineColumns)({
      t,
      pullReceiptSelectedIds: selectedIds,
      pullReceiptLineAmounts: amounts,
      setPullReceiptLineAmounts: setAmounts,
      pullReceiptLineQuantities: quantities,
      setPullReceiptLineQuantities: setQuantities,
      pullReceiptLineInvoiceNumbers: invoiceNumbers,
      setPullReceiptLineInvoiceNumbers: (updater) => {
        setInvoiceNumbers((prev) => {
          const next = typeof updater === 'function' ? updater(prev) : updater;
          onNumbersChangeRef.current(selectedIds.map((id) => ({
            id,
            invoice_number: next[id] ?? '',
          })));
          return next;
        });
      },
      invoiceNumberLineIds: selectedIds,
      headerInvoiceNumber,
      syncPullReceiptSumToInvoiceForm: () => {},
      formatMoney: (value) => formatAmount(value),
      formatPercent: (rate) => (
        rate != null && Number.isFinite(Number(rate)) ? `${Number(rate)}%` : EMPTY_VALUE_PLACEHOLDER
      ),
      formatQty: (qty) => (
        qty != null && Number.isFinite(Number(qty)) ? formatQuantity(qty) : EMPTY_VALUE_PLACEHOLDER
      ),
      amountsReadOnly: true,
      invoiceFieldsReadOnly: source === 'sales',
    }),
    [t, selectedIds, amounts, quantities, invoiceNumbers, headerInvoiceNumber, source],
  );

  if (lines.length === 0) return null;

  return (
    <FormModalGridBlock span={24}>
      <div className={FINANCE_PULL_PREVIEW_DETAIL_BETWEEN_FORM_CLASS}>
        <Typography.Paragraph strong className={FINANCE_PULL_PREVIEW_DETAIL_TITLE_CLASS}>
          {t('app.kuaicaiwu.purchaseInvoice.pull.detailTitle')}
        </Typography.Paragraph>
        <div className={`${FINANCE_PULL_PREVIEW_DETAIL_TABLE_CLASS} uni-table-detail`} style={{ marginBottom: 0 }}>
          <AdaptiveScrollDetailTable
            className="uni-detail-table"
            size="small"
            totalWidth={PURCHASE_DETAIL_INVOICE_LINE_TABLE_WIDTH}
            rowCount={lines.length}
            dataSource={lines}
            rowKey="purchase_receipt_item_id"
            pagination={false}
            columns={columns}
          />
        </div>
      </div>
    </FormModalGridBlock>
  );
}

function resolveNormalizedInvoiceType(
  kind: InvoiceFaceEditKind,
  raw: string | null | undefined,
): string {
  const formatted =
    kind === 'purchase' ? formatPurchaseInvoiceTypeZh(raw) : formatSalesInvoiceTypeZh(raw);
  if (!formatted || formatted === '—') return '增值税专用发票';
  return formatted;
}

function resolveInitialInclusiveAmount(
  record: PurchaseInvoiceFaceEditRecord,
  taxRatePercent: number,
): number | undefined {
  if (record.total_amount !== null && record.total_amount !== undefined && record.total_amount !== '') {
    const total = Number(record.total_amount);
    if (Number.isFinite(total) && total !== 0) {
      return quantizeMoney(total);
    }
  }
  if (record.invoice_amount !== null && record.invoice_amount !== undefined && record.invoice_amount !== '') {
    const excl = Number(record.invoice_amount);
    if (Number.isFinite(excl) && excl !== 0) {
      return invoiceInclFromExcl(excl, taxRatePercent);
    }
  }
  return undefined;
}

export const InvoiceFaceEditModal: React.FC<Props> = ({
  kind = 'purchase',
  record,
  open,
  submitting = false,
  purchaseDetailLines = false,
  salesDetailLines = false,
  onClose,
  onFinish,
}) => {
  const { t } = useTranslation();
  const [form] = Form.useForm();
  const taxRateRef = useRef<number>(13);
  const amountModeRef = useRef<InvoiceAmountInputMode>('tax_inclusive');
  const lineInvoiceNumbersRef = useRef<{ id: number; invoice_number?: string }[]>([]);
  const detailLayout = purchaseDetailLines && kind === 'purchase';
  const salesLineLayout = salesDetailLines && kind === 'sales';

  const fullEditable = useMemo(() => {
    if (!record) return false;
    return kind === 'purchase' ? canEditPurchaseInvoice(record) : canEditSalesInvoice(record);
  }, [kind, record]);

  const taxRateWatch = Form.useWatch('tax_rate', form);
  const amountModeWatch = Form.useWatch('amount_input_mode', form) as
    | InvoiceAmountInputMode
    | undefined;
  const invoiceAmountWatch = Form.useWatch('invoice_amount', form);
  const invoiceNumberWatch = Form.useWatch('invoice_number', form);

  useEffect(() => {
    if (!open || !record) return;
    const rate = resolveInvoiceFormTaxRatePercent(record.tax_rate, 13);
    const mode: InvoiceAmountInputMode = 'tax_inclusive';
    taxRateRef.current = rate;
    amountModeRef.current = mode;
    form.setFieldsValue({
      invoice_number: faceInvoiceNumberForEdit(record.invoice_number),
      invoice_date: record.invoice_date ? dayjs(record.invoice_date) : dayjs(),
      invoice_type: resolveNormalizedInvoiceType(kind, record.invoice_type),
      currency: record.currency || 'CNY',
      tax_rate: rate,
      amount_input_mode: mode,
      invoice_amount: resolveInitialInclusiveAmount(record, rate),
      discount_amount:
        record.discount_amount !== null && record.discount_amount !== undefined
          ? quantizeMoney(Number(record.discount_amount) || 0)
          : 0,
      notes: String(record.notes ?? ''),
      payment_terms_days: record.payment_terms_days ?? undefined,
      payment_due_date: record.payment_due_date ? dayjs(record.payment_due_date) : undefined,
      attachments: mapAttachmentsToUploadList(
        record.attachments as DocumentAttachmentFile[] | null | undefined,
      ),
    });
  }, [open, record, kind, form]);

  const applyRate = (nextRate: number) => {
    const prevRate = taxRateRef.current;
    const mode = (form.getFieldValue('amount_input_mode') || 'tax_inclusive') as InvoiceAmountInputMode;
    const current = Number(form.getFieldValue('invoice_amount')) || 0;
    if (current > 0) {
      form.setFieldValue(
        'invoice_amount',
        recalcEnteredAmountOnTaxRateChange(current, prevRate, nextRate, mode),
      );
    }
    taxRateRef.current = nextRate;
  };

  const applyMode = (nextMode: InvoiceAmountInputMode) => {
    const prevMode = amountModeRef.current;
    const taxRate = resolveInvoiceFormTaxRatePercent(form.getFieldValue('tax_rate'), 0);
    const current = Number(form.getFieldValue('invoice_amount')) || 0;
    if (current !== 0 && prevMode && prevMode !== nextMode) {
      form.setFieldValue(
        'invoice_amount',
        convertInvoiceAmountBetweenModes(current, taxRate, prevMode, nextMode),
      );
    }
    amountModeRef.current = nextMode;
  };

  const counterpartHint = useMemo(() => {
    if (!fullEditable) return undefined;
    const entered = Number(invoiceAmountWatch);
    if (!Number.isFinite(entered) || entered === 0) return undefined;
    const mode = amountModeWatch || 'tax_inclusive';
    const rate = resolveInvoiceFormTaxRatePercent(taxRateWatch, 0);
    const resolved = resolveInvoiceAmountsForSubmit(entered, rate, mode);
    if (mode === 'tax_inclusive') {
      return t('app.kuaicaiwu.purchaseInvoice.form.amountHintExcl', {
        amount: formatAmount(resolved.invoiceAmountExcl),
      });
    }
    return t('app.kuaicaiwu.purchaseInvoice.form.amountHintIncl', {
      amount: formatAmount(resolved.totalIncl),
    });
  }, [fullEditable, invoiceAmountWatch, amountModeWatch, taxRateWatch, t]);

  const modalTitle = useMemo(() => {
    const displayCode =
      record?.invoice_code
        ? kind === 'sales'
          ? displaySalesInvoiceListCode({ id: record.id, invoice_code: record.invoice_code })
          : record.invoice_code
        : '';
    return displayCode
      ? t('app.kuaicaiwu.invoice.documentTitle.edit', { code: displayCode })
      : t('app.kuaicaiwu.invoice.documentTitle.editPlain');
  }, [record, kind, fullEditable, t]);

  const invoiceTypeOptions =
    kind === 'purchase' ? PURCHASE_INVOICE_TYPE_OPTIONS : SALES_INVOICE_TYPE_OPTIONS;
  const attachmentCategory =
    kind === 'purchase' ? 'purchase_invoice_attachments' : 'sales_invoice_attachments';

  const handleFinish = async (values: Record<string, unknown>) => {
    if (!record) return false;
    const attachments = normalizeDocumentAttachments(
      values.attachments as DocumentAttachmentFile[] | null | undefined,
    );
    const trimmedNumber = String(values.invoice_number ?? '').trim();
    const lineInvoiceNumbers = detailLayout ? lineInvoiceNumbersRef.current : undefined;

    if (!fullEditable) {
      return await onFinish(
        {
          invoice_number: trimmedNumber,
          attachments,
          ...(lineInvoiceNumbers && lineInvoiceNumbers.length > 0
            ? { line_invoice_numbers: lineInvoiceNumbers }
            : {}),
        },
        { fullEditable: false },
      );
    }

    const rawDate = values.invoice_date;
    const invoiceDateStr = dayjs.isDayjs(rawDate)
      ? rawDate.format('YYYY-MM-DD')
      : formatDateTime(
          (rawDate as string | number | Date | null | undefined) || record.invoice_date || new Date(),
          'YYYY-MM-DD',
        );

    const payload: InvoiceFaceEditSubmitPayload = {
      invoice_date: invoiceDateStr,
      invoice_type: values.invoice_type ? String(values.invoice_type) : undefined,
      currency: values.currency ? String(values.currency) : undefined,
      notes: String(values.notes ?? '').trim(),
      attachments,
    };

    const hadRealNumber = faceInvoiceNumberForEdit(record.invoice_number) !== '';
    if (trimmedNumber || hadRealNumber) {
      payload.invoice_number = trimmedNumber;
    }

    const entered = Number(values.invoice_amount);
    const amountValid = Number.isFinite(entered) && (kind === 'sales' ? entered !== 0 : entered > 0);
    if (amountValid) {
      const taxRate = resolveInvoiceFormTaxRatePercent(values.tax_rate, 0);
      const mode = (values.amount_input_mode || 'tax_inclusive') as InvoiceAmountInputMode;
      const resolved = resolveInvoiceAmountsForSubmit(entered, taxRate, mode);
      payload.tax_rate = taxRate;
      payload.invoice_amount = resolved.invoiceAmountExcl;
      if (mode === 'tax_inclusive') {
        payload.total_amount = resolved.totalIncl;
      }
    }

    if (
      kind === 'purchase'
      && values.discount_amount !== null
      && values.discount_amount !== undefined
      && values.discount_amount !== ''
      && Number.isFinite(Number(values.discount_amount))
    ) {
      payload.discount_amount = quantizeMoney(Number(values.discount_amount));
    }
    if (lineInvoiceNumbers && lineInvoiceNumbers.length > 0) {
      payload.line_invoice_numbers = lineInvoiceNumbers;
    }
    if (kind === 'purchase') {
      payload.payment_terms_days = values.payment_terms_days == null || values.payment_terms_days === ''
        ? null
        : Number(values.payment_terms_days);
      payload.payment_due_date = values.payment_due_date
        ? (dayjs.isDayjs(values.payment_due_date)
          ? values.payment_due_date.format('YYYY-MM-DD')
          : formatDateTime(values.payment_due_date as string, 'YYYY-MM-DD'))
        : null;
    }

    return await onFinish(payload, { fullEditable: true });
  };

  const fieldCol = detailLayout ? financeColFifth : (fullEditable ? { span: 12 } : undefined);
  const ledgerModeLabel = record?.ledger_posting_mode === 'by_invoice'
    ? t('app.kuaicaiwu.partnerStatement.ledgerPostingMode.byInvoice')
    : record?.ledger_posting_mode === 'immediate'
      ? t('app.kuaicaiwu.partnerStatement.ledgerPostingMode.immediate')
      : '';
  const detailLineTable = (detailLayout || salesLineLayout) && record?.id ? (
    <PurchaseDetailInvoiceEditLines
      invoiceId={Number(record.id)}
      open={open}
      source={salesLineLayout ? 'sales' : 'purchase'}
      headerInvoiceNumber={String(invoiceNumberWatch ?? '')}
      onNumbersChange={(rows) => {
        if (detailLayout) lineInvoiceNumbersRef.current = rows;
      }}
    />
  ) : null;

  return (
    <ModalForm
      title={modalTitle}
      open={open}
      form={form}
      grid={fullEditable}
      rowProps={fullEditable ? { gutter: [16, 0] } : undefined}
      onOpenChange={(next) => {
        if (submitting) return;
        if (!next) {
          form.resetFields();
          onClose();
        }
      }}
      onFinish={handleFinish}
      width={(detailLayout || salesLineLayout) ? 1120 : (fullEditable ? 600 : 480)}
      modalProps={{ destroyOnHidden: true }}
      submitter={{ submitButtonProps: { loading: submitting } }}
    >
      {detailLayout && fullEditable ? (
        <>
          <ProFormSelect
            name="invoice_type"
            label={t('app.kuaicaiwu.purchaseInvoice.col.invoiceType')}
            colProps={fieldCol}
            options={invoiceTypeOptions}
            rules={[{ required: true }]}
            fieldProps={{
              onChange: (next: string) => {
                if (next === '增值税普通发票' && Number(form.getFieldValue('tax_rate') ?? NaN) !== 0) {
                  form.setFieldValue('tax_rate', 0);
                  applyRate(0);
                }
              },
            }}
          />
          <ProFormItem label={t('app.kuaicaiwu.common.supplier')} colProps={fieldCol}>
            <Input disabled value={record?.supplier_name || ''} placeholder={EMPTY_VALUE_PLACEHOLDER} />
          </ProFormItem>
          <ProFormItem label={t('app.kuaicaiwu.partnerStatement.ledgerPostingMode')} colProps={fieldCol}>
            <Input disabled value={ledgerModeLabel} placeholder={EMPTY_VALUE_PLACEHOLDER} />
          </ProFormItem>
          <ProFormDatePicker
            name="invoice_date"
            label={t('app.kuaicaiwu.common.invoiceDate')}
            tooltip={t('app.kuaicaiwu.common.invoiceDateTip')}
            colProps={fieldCol}
            rules={[
              {
                required: true,
                message: t('app.kuaicaiwu.purchaseInvoice.form.invoiceDateRequired'),
              },
            ]}
            fieldProps={{ style: { width: '100%' }, format: 'YYYY-MM-DD' }}
          />
          <ProFormDigit
            name="payment_terms_days"
            label={t('app.kuaicaiwu.purchaseInvoice.col.paymentTermsDays')}
            min={0}
            colProps={fieldCol}
            fieldProps={{ precision: 0, style: { width: '100%' } }}
          />
          <ProFormDatePicker
            name="payment_due_date"
            label={t('app.kuaicaiwu.purchaseInvoice.col.paymentDueDate')}
            colProps={fieldCol}
            fieldProps={{ style: { width: '100%' }, format: 'YYYY-MM-DD' }}
          />
        </>
      ) : null}
      <ProFormText
        name="invoice_number"
        label={t('app.kuaicaiwu.purchaseInvoice.col.invoiceNumber')}
        colProps={fieldCol}
        rules={
          fullEditable
            ? undefined
            : [
                {
                  required: true,
                  message: t('app.kuaicaiwu.purchaseInvoice.form.invoiceNumberRequired'),
                },
              ]
        }
        placeholder={t('app.kuaicaiwu.purchaseInvoice.form.invoiceNumberPlaceholder')}
      />
      {!fullEditable ? detailLineTable : null}
      {fullEditable ? (
        <>
          {detailLayout ? null : (
          <>
          <ProFormDatePicker
            name="invoice_date"
            label={t('app.kuaicaiwu.common.invoiceDate')}
            tooltip={t('app.kuaicaiwu.common.invoiceDateTip')}
            colProps={{ span: 12 }}
            rules={[
              {
                required: true,
                message: t('app.kuaicaiwu.purchaseInvoice.form.invoiceDateRequired'),
              },
            ]}
            fieldProps={{ style: { width: '100%' }, format: 'YYYY-MM-DD' }}
          />
          {kind === 'purchase' ? (
            <>
              <ProFormDigit
                name="payment_terms_days"
                label={t('app.kuaicaiwu.purchaseInvoice.col.paymentTermsDays')}
                min={0}
                colProps={fieldCol}
                fieldProps={{ precision: 0, style: { width: '100%' } }}
              />
              <ProFormDatePicker
                name="payment_due_date"
                label={t('app.kuaicaiwu.purchaseInvoice.col.paymentDueDate')}
                colProps={fieldCol}
                fieldProps={{ style: { width: '100%' }, format: 'YYYY-MM-DD' }}
              />
            </>
          ) : null}
          </>
          )}
          {detailLayout ? null : (
          <ProFormSelect
            name="invoice_type"
            label={t('app.kuaicaiwu.purchaseInvoice.col.invoiceType')}
            colProps={fieldCol}
            options={invoiceTypeOptions}
            rules={[{ required: true }]}
            fieldProps={{
              onChange: (next: string) => {
                if (next === '增值税普通发票' && Number(form.getFieldValue('tax_rate') ?? NaN) !== 0) {
                  form.setFieldValue('tax_rate', 0);
                  applyRate(0);
                }
              },
            }}
          />
          )}
          <ProFormSelect
            name="currency"
            label={t('app.kuaizhizao.warehouseInbound.field.currency')}
            colProps={fieldCol}
            options={getCurrencySelectOptions(t)}
            rules={[{ required: true, message: t('app.kuaicaiwu.gl.exchangeRate.currencyRequired') }]}
          />
          <ProFormField
            name="tax_rate"
            label={t('app.kuaicaiwu.purchaseInvoice.col.taxRate')}
            colProps={fieldCol}
            rules={[
              {
                required: true,
                message: t('app.kuaicaiwu.purchaseInvoice.form.taxRateRequired'),
              },
            ]}
            renderFormItem={(_, { value, onChange }) => (
              <TaxRatePercentInput
                value={value}
                onChange={(next) => {
                  const nextRate = resolveInvoiceFormTaxRatePercent(next, 0);
                  applyRate(nextRate);
                  onChange?.(nextRate);
                }}
              />
            )}
          />
          <ProFormField
            name="amount_input_mode"
            label={t('app.kuaicaiwu.purchaseInvoice.form.amountInputMode')}
            colProps={fieldCol}
            renderFormItem={(_, { value, onChange }) => (
              <ThemedSegmented
                className="form-field-segmented"
                style={{ width: 'fit-content', maxWidth: '100%' }}
                value={value || 'tax_inclusive'}
                options={[
                  {
                    label: t('app.kuaicaiwu.purchaseInvoice.form.amountModeExcl'),
                    value: 'tax_exclusive',
                  },
                  {
                    label: t('app.kuaicaiwu.purchaseInvoice.form.amountModeIncl'),
                    value: 'tax_inclusive',
                  },
                ]}
                onChange={(next) => {
                  const nextMode = next as InvoiceAmountInputMode;
                  applyMode(nextMode);
                  onChange?.(nextMode);
                }}
              />
            )}
          />
          {(detailLayout || salesLineLayout) ? detailLineTable : null}
          {detailLayout ? (
            <ProFormDigit
              name="discount_amount"
              label={t('app.kuaicaiwu.purchaseInvoice.form.discountAmount')}
              tooltip={t('app.kuaicaiwu.purchaseInvoice.form.discountAmountTip')}
              colProps={fieldCol}
              fieldProps={{
                precision: 2,
                style: { width: '100%' },
                min: Number.NEGATIVE_INFINITY,
              }}
            />
          ) : null}
          <ProFormDigit
            name="invoice_amount"
            label={
              (amountModeWatch || 'tax_inclusive') === 'tax_exclusive'
                ? t('app.kuaicaiwu.purchaseInvoice.form.amountModeExcl')
                : t('app.kuaicaiwu.purchaseInvoice.form.amountModeIncl')
            }
            colProps={fieldCol}
            min={kind === 'purchase' ? 0 : undefined}
            extra={counterpartHint}
            rules={[
              {
                required: true,
                message: t('app.kuaicaiwu.purchaseInvoice.form.amountFullRequired'),
              },
              {
                validator: async (_, val) => {
                  const n = Number(val);
                  if (!Number.isFinite(n)) return;
                  if (kind === 'purchase' && n <= 0) {
                    throw new Error(t('app.kuaicaiwu.purchaseInvoice.amountRequired'));
                  }
                  if (kind === 'sales' && n === 0) {
                    throw new Error(t('app.kuaicaiwu.purchaseInvoice.form.amountFullRequired'));
                  }
                },
              },
            ]}
            fieldProps={{ precision: 2, style: { width: '100%' } }}
          />
          {kind === 'purchase' && !detailLayout ? (
            <ProFormDigit
              name="discount_amount"
              label={t('app.kuaicaiwu.purchaseInvoice.form.discountAmount')}
              tooltip={t('app.kuaicaiwu.purchaseInvoice.form.discountAmountTip')}
              colProps={fieldCol}
              fieldProps={{
                precision: 2,
                style: { width: '100%' },
                min: Number.NEGATIVE_INFINITY,
              }}
            />
          ) : null}
          <ProFormTextArea
            name="notes"
            label={t('common.remark')}
            colProps={{ span: 24 }}
            fieldProps={{ rows: 2 }}
          />
        </>
      ) : null}
      <DocumentAttachmentsField category={attachmentCategory} />
    </ModalForm>
  );
};

export const PurchaseInvoiceFaceEditModal = InvoiceFaceEditModal;
export default InvoiceFaceEditModal;

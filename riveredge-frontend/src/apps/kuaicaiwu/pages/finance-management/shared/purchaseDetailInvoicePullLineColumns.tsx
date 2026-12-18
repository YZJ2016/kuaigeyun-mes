import type { Dispatch, SetStateAction } from 'react';
import { useState } from 'react';
import type { TableColumnsType } from 'antd';
import { Button, Input, InputNumber, Popover, Space } from 'antd';
import type { TFunction } from 'i18next';
import { QuantityWithUnitDisplay } from '../../../../../components/quantity-with-unit';
import { getCachedNumericPrecisionPlaces } from '../../../../../hooks/useNumericPrecision';
import { EMPTY_VALUE_PLACEHOLDER } from '../../../../../utils/format';
import type { PullReceiptFinanceDetailLine } from '../../../../kuaizhizao/utils/pullReceiptFinanceLines';
import {
  quantizePullLineQuantity,
  sumPullReceiptLineAmounts,
} from '../../../../kuaizhizao/utils/pullReceiptFinanceLines';

const P = 'app.kuaicaiwu.purchaseInvoice';
const PAGE = 'app.kuaicaiwu.purchaseDetailInvoice';

/** 标准列组宽度之和，供横向滚动在超出容器时才出现。 */
export const PURCHASE_DETAIL_INVOICE_LINE_TABLE_WIDTH = 2432;

export type BuildPurchaseDetailPullLineColumnsArgs = {
  t: TFunction;
  pullReceiptSelectedIds: number[];
  pullReceiptLineAmounts: Record<number, number>;
  setPullReceiptLineAmounts: Dispatch<SetStateAction<Record<number, number>>>;
  pullReceiptLineQuantities: Record<number, number>;
  setPullReceiptLineQuantities: Dispatch<SetStateAction<Record<number, number>>>;
  pullReceiptLineInvoiceNumbers: Record<number, string>;
  setPullReceiptLineInvoiceNumbers: Dispatch<SetStateAction<Record<number, string>>>;
  invoiceNumberLineIds: number[];
  headerInvoiceNumber: string;
  syncPullReceiptSumToInvoiceForm: (sumIncl: number) => void;
  formatMoney: (value: number) => string;
  formatPercent: (rate?: number) => string;
  formatQty: (qty?: number) => string;
  /** 编辑已保存发票时数量和金额只读，只改行发票号码。 */
  amountsReadOnly?: boolean;
  /** 列文案命名空间，销售明细复用同一列序时传入。 */
  columnPage?: string;
  /** 行税率（百分比）。传入 setter 后税率可改、可批量。 */
  lineTaxRatePercent?: Record<number, number>;
  setLineTaxRatePercent?: Dispatch<SetStateAction<Record<number, number>>>;
  /** 销售明细编辑：发票号码和税率也只读。 */
  invoiceFieldsReadOnly?: boolean;
};

function textOrBlank(value: unknown): string {
  const text = String(value ?? '').trim();
  return text || EMPTY_VALUE_PLACEHOLDER;
}

function InvoiceNumberBatchTitle({
  t,
  columnPage,
  lineIds,
  onFill,
}: {
  t: TFunction;
  columnPage: string;
  lineIds: number[];
  onFill: (lineIds: number[], value: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState('');
  const apply = () => {
    const value = draft.trim();
    if (!value || lineIds.length === 0) return;
    onFill(lineIds, value);
    setOpen(false);
  };
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
      <span>{t(`${columnPage}.pull.col.lineInvoiceNumber`)}</span>
      <Popover
        trigger="click"
        open={open}
        onOpenChange={(next) => {
          setOpen(next);
          if (next) setDraft('');
        }}
        content={(
          <Space.Compact>
            <Input
              size="small"
              value={draft}
              maxLength={100}
              placeholder={t(`${columnPage}.pull.batchInvoiceNumberPlaceholder`)}
              onChange={(e) => setDraft(e.target.value)}
              onPressEnter={apply}
              style={{ width: 160 }}
            />
            <Button type="primary" size="small" onClick={apply}>
              {t(`${columnPage}.pull.batchInvoiceNumberApply`)}
            </Button>
          </Space.Compact>
        )}
      >
        <Button type="link" size="small" style={{ padding: 0, height: 'auto' }}>
          {t(`${columnPage}.pull.batchInvoiceNumber`)}
        </Button>
      </Popover>
    </span>
  );
}

function materialLabel(row: PullReceiptFinanceDetailLine): string {
  const code = String(row.material_code ?? '').trim();
  const name = String(row.material_name ?? '').trim();
  if (code && name && code !== name) return `${code} ${name}`;
  return name || code || EMPTY_VALUE_PLACEHOLDER;
}

function TaxRateBatchTitle({
  t,
  columnPage,
  lineIds,
  onFill,
}: {
  t: TFunction;
  columnPage: string;
  lineIds: number[];
  onFill: (lineIds: number[], value: number) => void;
}) {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<number | null>(null);
  const apply = () => {
    if (draft == null || !Number.isFinite(draft) || lineIds.length === 0) return;
    onFill(lineIds, draft);
    setOpen(false);
  };
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
      <span>{t(`${P}.col.taxRate`)}</span>
      <Popover
        trigger="click"
        open={open}
        onOpenChange={(next) => {
          setOpen(next);
          if (next) setDraft(null);
        }}
        content={(
          <Space.Compact>
            <InputNumber
              size="small"
              min={0}
              max={100}
              value={draft ?? undefined}
              placeholder={t(`${columnPage}.pull.batchTaxRatePlaceholder`)}
              onChange={(value) => setDraft(value == null ? null : Number(value))}
              style={{ width: 88 }}
            />
            <Button type="primary" size="small" onClick={apply}>
              {t(`${columnPage}.pull.batchTaxRateApply`)}
            </Button>
          </Space.Compact>
        )}
      >
        <Button type="link" size="small" style={{ padding: 0, height: 'auto' }}>
          {t(`${columnPage}.pull.batchTaxRate`)}
        </Button>
      </Popover>
    </span>
  );
}

function splitInclusive(incl: number, taxRatePercent: number): { excl: number; tax: number } {
  const rate = Number(taxRatePercent) || 0;
  const excl = Math.round((incl / (1 + rate / 100)) * 100) / 100;
  const tax = Math.round((incl - excl) * 100) / 100;
  return { excl, tax };
}

export function buildPurchaseDetailInvoicePullLineColumns(
  args: BuildPurchaseDetailPullLineColumnsArgs,
): TableColumnsType<PullReceiptFinanceDetailLine> {
  const {
    t,
    pullReceiptSelectedIds,
    pullReceiptLineAmounts,
    setPullReceiptLineAmounts,
    pullReceiptLineQuantities,
    setPullReceiptLineQuantities,
    pullReceiptLineInvoiceNumbers,
    setPullReceiptLineInvoiceNumbers,
    invoiceNumberLineIds,
    headerInvoiceNumber,
    syncPullReceiptSumToInvoiceForm,
    formatMoney,
    formatPercent,
    formatQty,
    amountsReadOnly = false,
    columnPage = PAGE,
    lineTaxRatePercent,
    setLineTaxRatePercent,
    invoiceFieldsReadOnly = false,
  } = args;
  const taxEditable = Boolean(setLineTaxRatePercent) && !invoiceFieldsReadOnly;

  const rateOf = (row: PullReceiptFinanceDetailLine) => {
    const id = row.purchase_receipt_item_id;
    const edited = lineTaxRatePercent?.[id];
    if (edited != null && Number.isFinite(Number(edited))) return Number(edited);
    return Number(row.tax_rate ?? 0);
  };

  const invoiceNumberColumn: TableColumnsType<PullReceiptFinanceDetailLine>[number] = {
    title: invoiceFieldsReadOnly ? t(`${columnPage}.pull.col.lineInvoiceNumber`) : (
      <InvoiceNumberBatchTitle
        t={t}
        columnPage={columnPage}
        lineIds={invoiceNumberLineIds}
        onFill={(ids, value) => {
          setPullReceiptLineInvoiceNumbers((prev) => {
            const next = { ...prev };
            for (const id of ids) next[id] = value;
            return next;
          });
        }}
      />
    ),
    width: 168,
    render: (_: unknown, row: PullReceiptFinanceDetailLine) => {
      const id = row.purchase_receipt_item_id;
      if (!pullReceiptSelectedIds.includes(id)) {
        return EMPTY_VALUE_PLACEHOLDER;
      }
      const value = pullReceiptLineInvoiceNumbers[id] ?? headerInvoiceNumber ?? '';
      if (invoiceFieldsReadOnly) return textOrBlank(value);
      return (
        <Input
          size="small"
          value={value}
          maxLength={100}
          onChange={(e) => {
            setPullReceiptLineInvoiceNumbers((prev) => ({ ...prev, [id]: e.target.value }));
          }}
        />
      );
    },
  };

  return [
    {
      title: t(`${columnPage}.pull.col.material`),
      width: 180,
      ellipsis: true,
      render: (_: unknown, row) => materialLabel(row),
    },
    {
      title: t(`${columnPage}.pull.col.materialSpec`),
      dataIndex: 'material_spec',
      width: 120,
      ellipsis: true,
      render: (value: string | null | undefined) => textOrBlank(value),
    },
    {
      title: t(`${columnPage}.pull.col.invoiceQuantity`),
      width: 148,
      align: 'right',
      render: (_, row) => {
        const id = row.purchase_receipt_item_id;
        const selected = pullReceiptSelectedIds.includes(id);
        const qty = pullReceiptLineQuantities[id];
        const unit = row.unit;
        if (!selected) return EMPTY_VALUE_PLACEHOLDER;
        if (amountsReadOnly) {
          return <QuantityWithUnitDisplay quantity={qty} unit={unit} />;
        }
        const cap = Number(row.max_push_amount ?? 0);
        const maxQty = Number(row.max_push_quantity ?? row.quantity ?? 0);
        return (
          <InputNumber
            size="small"
            min={0}
            max={maxQty > 0 ? maxQty : undefined}
            disabled={cap <= 0}
            value={qty}
            addonAfter={unit ? String(unit) : undefined}
            onChange={(val) => {
              const nextQty = quantizePullLineQuantity(Number(val ?? 0));
              setPullReceiptLineQuantities((prev) => ({ ...prev, [id]: nextQty }));
            }}
            precision={getCachedNumericPrecisionPlaces('quantity')}
            style={{ width: '100%' }}
          />
        );
      },
    },
    {
      title: t(`${columnPage}.pull.col.warehouse`),
      dataIndex: 'warehouse_name',
      width: 96,
      ellipsis: true,
      render: (value: string | undefined) => textOrBlank(value),
    },
    {
      title: t(`${columnPage}.pull.col.location`),
      dataIndex: 'location_code',
      width: 88,
      ellipsis: true,
      render: (value: string | undefined) => textOrBlank(value),
    },
    {
      title: t(`${columnPage}.pull.col.batchNumber`),
      dataIndex: 'batch_number',
      width: 96,
      ellipsis: true,
      render: (value: string | undefined) => textOrBlank(value),
    },
    {
      title: t(`${columnPage}.pull.col.invoiceUnitPrice`),
      width: 96,
      align: 'right',
      render: (_, row) => {
        const id = row.purchase_receipt_item_id;
        if (!pullReceiptSelectedIds.includes(id)) return EMPTY_VALUE_PLACEHOLDER;
        const incl = Number(pullReceiptLineAmounts[id] ?? 0);
        const qty = Number(pullReceiptLineQuantities[id] ?? 0);
        if (!(qty > 0) || !(incl > 0)) return EMPTY_VALUE_PLACEHOLDER;
        return formatMoney(incl / qty);
      },
    },
    {
      title: taxEditable && setLineTaxRatePercent ? (
        <TaxRateBatchTitle
          t={t}
          columnPage={columnPage}
          lineIds={invoiceNumberLineIds}
          onFill={(ids, value) => {
            setLineTaxRatePercent((prev) => {
              const next = { ...prev };
              for (const id of ids) next[id] = value;
              return next;
            });
          }}
        />
      ) : t(`${P}.col.taxRate`),
      width: taxEditable ? 120 : 72,
      align: 'right',
      render: (_: unknown, row) => {
        const id = row.purchase_receipt_item_id;
        const rate = rateOf(row);
        if (!taxEditable || !setLineTaxRatePercent || !pullReceiptSelectedIds.includes(id)) {
          return formatPercent(rate);
        }
        return (
          <InputNumber
            size="small"
            min={0}
            max={100}
            value={rate}
            onChange={(value) => {
              const nextRate = Number(value ?? 0);
              setLineTaxRatePercent((prev) => ({ ...prev, [id]: nextRate }));
            }}
            style={{ width: '100%' }}
          />
        );
      },
    },
    {
      title: t(`${columnPage}.pull.col.untaxedAmount`),
      width: 104,
      align: 'right',
      render: (_, row) => {
        const id = row.purchase_receipt_item_id;
        if (!pullReceiptSelectedIds.includes(id)) return EMPTY_VALUE_PLACEHOLDER;
        const incl = Number(pullReceiptLineAmounts[id] ?? 0);
        if (!(incl > 0)) return EMPTY_VALUE_PLACEHOLDER;
        return formatMoney(splitInclusive(incl, rateOf(row)).excl);
      },
    },
    {
      title: t(`${columnPage}.pull.col.taxAmount`),
      width: 96,
      align: 'right',
      render: (_, row) => {
        const id = row.purchase_receipt_item_id;
        if (!pullReceiptSelectedIds.includes(id)) return EMPTY_VALUE_PLACEHOLDER;
        const incl = Number(pullReceiptLineAmounts[id] ?? 0);
        if (!(incl > 0)) return EMPTY_VALUE_PLACEHOLDER;
        return formatMoney(splitInclusive(incl, rateOf(row)).tax);
      },
    },
    {
      title: t(`${columnPage}.pull.col.thisInvoiceAmount`),
      width: 120,
      align: 'right',
      render: (_, row) => {
        const id = row.purchase_receipt_item_id;
        const selected = pullReceiptSelectedIds.includes(id);
        if (!selected) return EMPTY_VALUE_PLACEHOLDER;
        const incl = Number(pullReceiptLineAmounts[id] ?? 0);
        if (amountsReadOnly) {
          return incl > 0 ? formatMoney(incl) : EMPTY_VALUE_PLACEHOLDER;
        }
        const cap = Number(row.max_push_amount ?? 0);
        return (
          <InputNumber
            size="small"
            min={0}
            max={cap}
            precision={2}
            disabled={cap <= 0}
            value={pullReceiptLineAmounts[id]}
            onChange={(val) => {
              const next = Number(val ?? 0);
              setPullReceiptLineAmounts((prev) => {
                const merged = { ...prev, [id]: next };
                const sum = sumPullReceiptLineAmounts(pullReceiptSelectedIds, merged);
                syncPullReceiptSumToInvoiceForm(sum);
                return merged;
              });
            }}
            style={{ width: '100%' }}
          />
        );
      },
    },
    {
      title: t(`${columnPage}.pull.col.sourceDocCode`),
      dataIndex: 'source_doc_code',
      width: 148,
      ellipsis: true,
      render: (value: string | undefined) => textOrBlank(value),
    },
    {
      title: t(`${columnPage}.pull.col.sourceQuantity`),
      dataIndex: 'quantity',
      width: 88,
      align: 'right',
      render: (value: number) => formatQty(value),
    },
    {
      title: t(`${columnPage}.pull.col.invoicedQuantity`),
      dataIndex: 'invoiced_quantity',
      width: 88,
      align: 'right',
      render: (value: number | undefined) => formatQty(value),
    },
    {
      title: t(`${columnPage}.pull.col.receivableQuantity`),
      dataIndex: 'max_push_quantity',
      width: 88,
      align: 'right',
      render: (value: number) => formatQty(value),
    },
    {
      title: t(`${columnPage}.pull.col.sourceUnitPrice`),
      width: 96,
      align: 'right',
      render: (_, row) => {
        const price = Number(row.source_unit_price_incl ?? row.unit_price ?? 0);
        return price > 0 ? formatMoney(price) : EMPTY_VALUE_PLACEHOLDER;
      },
    },
    {
      title: t(`${columnPage}.pull.col.sourceGrossAmount`),
      dataIndex: 'gross_amount',
      width: 104,
      align: 'right',
      render: (value: number | undefined) => (
        value != null && Number(value) !== 0 ? formatMoney(Number(value)) : EMPTY_VALUE_PLACEHOLDER
      ),
    },
    {
      title: t(`${columnPage}.pull.col.receivableAmount`),
      dataIndex: 'max_push_amount',
      width: 104,
      align: 'right',
      render: (value: number) => (Number(value) > 0 ? formatMoney(value) : EMPTY_VALUE_PLACEHOLDER),
    },
    {
      title: t(`${columnPage}.pull.col.occupiedAmount`),
      dataIndex: 'occupied_amount',
      width: 96,
      align: 'right',
      render: (value: number) => (Number(value) > 0 ? formatMoney(value) : EMPTY_VALUE_PLACEHOLDER),
    },
    {
      title: t(`${columnPage}.pull.col.secondarySourceQuantity`),
      dataIndex: 'secondary_source_quantity',
      width: 96,
      align: 'right',
      render: (value: number | null | undefined) =>
        value != null && Number(value) > 0 ? formatQty(Number(value)) : EMPTY_VALUE_PLACEHOLDER,
    },
    invoiceNumberColumn,
    {
      title: t(`${columnPage}.pull.col.lineRemark`),
      dataIndex: 'line_notes',
      width: 140,
      ellipsis: true,
      render: (value: string | null | undefined) => textOrBlank(value),
    },
  ];
}

import React, { useMemo, useState } from 'react';
import { Checkbox, Input, Tooltip, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import type { TFunction } from 'i18next';
import { formatBusinessDateOnly, formatCurrencyPrice } from '../../../utils/format';
import type { PartnerStatementLine } from '../services/finance/partnerStatement';
import { renderFinanceHierarchyDocType } from './partnerStatementLineDisplay';
import {
  partnerStatementLineCanCloseReconciliation,
  partnerStatementMoney,
} from './partnerStatementAmountUtils';
import { isPartnerStatementFinanceVoucherLine } from './financeVoucherDocType';

const PS = 'app.kuaicaiwu.partnerStatement';

export type PartnerStatementPartnerKind = 'Customer' | 'Supplier' | 'Outsource';

function resolveMaterialQuantityTitle(t: TFunction, kind?: PartnerStatementPartnerKind) {
  if (kind === 'Customer') return t(`${PS}.lineDetail.salesDeliveryQuantity`);
  if (kind === 'Outsource') return t(`${PS}.lineDetail.outsourceQuantity`);
  return t(`${PS}.lineDetail.purchaseQuantity`);
}

function resolveMaterialUnitPriceInclTitle(t: TFunction, kind?: PartnerStatementPartnerKind) {
  if (kind === 'Customer') return t(`${PS}.lineDetail.salesDeliveryUnitPriceIncl`);
  if (kind === 'Outsource') return t(`${PS}.lineDetail.outsourceUnitPriceIncl`);
  return t(`${PS}.lineDetail.purchaseUnitPriceIncl`);
}

function resolveMaterialUnitPriceExclTitle(t: TFunction, kind?: PartnerStatementPartnerKind) {
  if (kind === 'Customer') return t(`${PS}.lineDetail.salesDeliveryUnitPriceExcl`);
  if (kind === 'Outsource') return t(`${PS}.lineDetail.outsourceUnitPriceExcl`);
  return t(`${PS}.lineDetail.purchaseUnitPriceExcl`);
}

export type PartnerStatementLineColumnOptions = {
  t: TFunction;
  editable?: boolean;
  /** 客户/供应商/外协：物料数量、单价列文案与展开明细一致 */
  partnerKind?: PartnerStatementPartnerKind;
  /** 物料明细行平铺展示时追加物料/数量/单价列 */
  materialDetailMode?: boolean;
  onStatementAmountChange?: (lineKey: string, amount: number) => void;
  onReconciliationCompleteChange?: (lineKey: string, complete: boolean) => void;
  lineKey?: (line: PartnerStatementLine, index: number) => string;
  onDocCodeClick?: (line: PartnerStatementLine) => void;
};

function formatAmountSeed(value: number): string {
  if (!Number.isFinite(value)) return '';
  return String(value);
}

function finiteNumber(value: unknown): number | null {
  if (value == null || value === '') return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
}

/**
 * 双单价唯一读取顺序：对账行快照 canonical 字段 → 来源行已存 display/unit 字段。
 * 销售旧快照只有一个出库单价，该列历史含义是含税价；有行税率才拆出另一口径。
 * 工序委外单价随 price_type；历史快照缺 price_type 时按默认含税口径只填含税侧。
 * 缺失保持 null，页面和打印都显示「—」，不把缺省值猜成 0。
 */
export function resolvePartnerStatementLineUnitPrices(
  row: PartnerStatementLine,
): { incl: number | null; excl: number | null } {
  let incl = finiteNumber(row.unit_price_incl);
  let excl = finiteNumber(row.unit_price_excl);
  const stored = finiteNumber(row.unit_price);
  const display = finiteNumber(row.display_unit_price);
  const sourceType = String((row as { source_doc_type?: string }).source_doc_type || '');
  const priceType = String(row.price_type || '');
  const taxRate = finiteNumber(row.tax_rate);

  if (incl == null && display != null) incl = display;
  if (excl == null && sourceType === 'purchase_receipt') excl = stored;
  if (excl == null && priceType === 'tax_exclusive') excl = stored;
  if (incl == null && priceType === 'tax_inclusive') incl = stored;
  if (sourceType === 'outsource_material_receipt') {
    if (incl == null) incl = stored;
    if (excl == null) excl = stored;
  } else if (sourceType.startsWith('outsource')) {
    if (priceType === 'tax_exclusive') {
      if (excl == null) excl = stored;
    } else if (incl == null) {
      incl = stored;
    }
  }
  // 未税口径下 unit_price 是未税价，不能回填进含税列；含税侧由下方税率换算或保持空。
  if (incl == null && sourceType === 'sales_delivery' && priceType !== 'tax_exclusive') incl = stored;
  if (excl == null && incl != null && taxRate != null && taxRate !== -100) {
    excl = incl / (1 + taxRate / 100);
  }
  if (incl == null && excl != null && taxRate != null) {
    incl = excl * (1 + taxRate / 100);
  }
  return { incl, excl };
}

/**
 * 未聚焦：展示值唯一来自 props（行上的 statement_amount）。
 * 聚焦：仅草稿字符串；失焦交回父级 patch + recalc。禁止 useEffect 从父级回写子 state。
 */
function PartnerStatementAmountInput({
  value,
  onCommit,
}: {
  value: number;
  onCommit: (amount: number) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState('');

  const displayValue = editing ? draft : formatAmountSeed(value);

  const finishEdit = (raw: string) => {
    setEditing(false);
    const next = Number(String(raw).replace(/,/g, '').trim());
    if (!Number.isFinite(next) || next <= 0) {
      return;
    }
    if (Math.abs(next - value) > 1e-9) {
      onCommit(next);
    }
  };

  return (
    <Input
      size="small"
      inputMode="decimal"
      value={displayValue}
      style={{ width: '100%', textAlign: 'right' }}
      onClick={(e) => e.stopPropagation()}
      onMouseDown={(e) => e.stopPropagation()}
      onFocus={(e) => {
        setDraft(formatAmountSeed(value));
        setEditing(true);
        e.target.select();
      }}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={(e) => finishEdit(e.target.value)}
      onPressEnter={(e) => {
        (e.target as HTMLInputElement).blur();
      }}
    />
  );
}

const renderMoneyOrDash = (value: unknown) => {
  const n = finiteNumber(value);
  return n == null ? '—' : partnerStatementMoney(n);
};

const renderPriceOrDash = (value: number | null) =>
  value == null ? '—' : formatCurrencyPrice(value);

export function usePartnerStatementLineColumns(
  options: PartnerStatementLineColumnOptions,
): ColumnsType<PartnerStatementLine> {
  const {
    t,
    editable,
    materialDetailMode,
    partnerKind,
    onStatementAmountChange,
    onReconciliationCompleteChange,
    lineKey,
    onDocCodeClick,
  } = options;

  return useMemo(
    () => {
      const materialColumns: ColumnsType<PartnerStatementLine> = materialDetailMode
        ? [
            {
              title: t(`${PS}.lineDetail.materialCode`),
              dataIndex: 'material_code',
              width: 112,
              ellipsis: true,
              render: (v: string | undefined) => (v && String(v).trim() ? v : '—'),
            },
            {
              title: t(`${PS}.lineDetail.materialName`),
              dataIndex: 'material_name',
              width: 140,
              ellipsis: true,
              render: (v: string | undefined) => (v && String(v).trim() ? v : '—'),
            },
            {
              title: t(`${PS}.lineDetail.materialSpec`),
              dataIndex: 'material_spec',
              width: 100,
              ellipsis: true,
              render: (v: string | null | undefined) => (v && String(v).trim() ? v : '—'),
            },
            {
              title: resolveMaterialQuantityTitle(t, partnerKind),
              dataIndex: 'quantity',
              width: 88,
              align: 'right' as const,
              render: (v: number | null | undefined) => (v == null ? '—' : String(v)),
            },
            {
              title: resolveMaterialUnitPriceInclTitle(t, partnerKind),
              key: 'unit_price_incl',
              width: 106,
              align: 'right' as const,
              render: (_: unknown, row: PartnerStatementLine) =>
                renderPriceOrDash(resolvePartnerStatementLineUnitPrices(row).incl),
            },
            {
              title: resolveMaterialUnitPriceExclTitle(t, partnerKind),
              key: 'unit_price_excl',
              width: 106,
              align: 'right' as const,
              render: (_: unknown, row: PartnerStatementLine) =>
                renderPriceOrDash(resolvePartnerStatementLineUnitPrices(row).excl),
            },
          ]
        : [];

      const partnerTextColumn: ColumnsType<PartnerStatementLine>[number] =
        partnerKind === 'Customer'
          ? {
              title: t('app.kuaizhizao.salesOrder.customerOrderNo'),
              dataIndex: 'customer_order_no',
              width: 150,
              ellipsis: true,
              render: (_: unknown, row: PartnerStatementLine) => {
                const value = row.customer_order_no;
                return value && String(value).trim() ? value : '—';
              },
            }
          : {
              title: t(`${PS}.col.summary`),
              dataIndex: 'summary',
              width: 180,
              ellipsis: true,
              render: (v: string | null | undefined) => (v && String(v).trim() ? v : '—'),
            };

      return [
        { title: t(`${PS}.col.date`), dataIndex: 'date', width: 110 },
        {
          title: t(`${PS}.col.docType`),
          dataIndex: 'doc_type',
          width: 120,
          render: (v: string, record: PartnerStatementLine) => renderFinanceHierarchyDocType(v, record),
        },
        {
          title: t(`${PS}.col.docCode`),
          dataIndex: 'doc_code',
          width: 140,
          ellipsis: true,
          render: (value: string, record: PartnerStatementLine) => {
            if (onDocCodeClick && isPartnerStatementFinanceVoucherLine(record)) {
              return (
                <Typography.Link onClick={() => onDocCodeClick(record)}>
                  {value || '—'}
                </Typography.Link>
              );
            }
            return value || '—';
          },
        },
        partnerTextColumn,
        {
          title: t(`${PS}.col.invoiceDate`),
          dataIndex: 'invoice_date',
          width: 110,
          render: (v: string | null | undefined) => formatBusinessDateOnly(v, '—'),
        },
        {
          title: t(`${PS}.col.taxRate`),
          dataIndex: 'tax_rate',
          width: 90,
          align: 'right' as const,
          render: (v: number | null | undefined) => (v == null ? '—' : String(v)),
        },
        ...materialColumns,
        {
          title: t(`${PS}.col.untaxedAmount`),
          dataIndex: 'untaxed_amount',
          width: 110,
          align: 'right' as const,
          render: renderMoneyOrDash,
        },
        {
          title: t(`${PS}.col.taxAmount`),
          dataIndex: 'tax_amount',
          width: 100,
          align: 'right' as const,
          render: renderMoneyOrDash,
        },
        {
          title: t(`${PS}.col.amountIncludingTax`),
          dataIndex: 'amount_including_tax',
          width: 110,
          align: 'right' as const,
          render: renderMoneyOrDash,
        },
        {
          title: t(`${PS}.col.docAmount`),
          dataIndex: 'doc_amount',
          width: 110,
          align: 'right' as const,
          render: (_: unknown, row: PartnerStatementLine) =>
            renderMoneyOrDash(row.doc_amount ?? row.debit ?? row.credit),
        },
        {
          title: t(`${PS}.col.priorStatedAmount`),
          dataIndex: 'prior_stated_amount',
          width: 110,
          align: 'right' as const,
          render: renderMoneyOrDash,
        },
        {
          title: t(`${PS}.col.remainingAmount`),
          dataIndex: 'remaining_amount',
          width: 110,
          align: 'right' as const,
          render: renderMoneyOrDash,
        },
        {
          title: t(`${PS}.col.statementAmount`),
          dataIndex: 'statement_amount',
          width: 140,
          align: 'right' as const,
          onCell: () => ({
            onClick: (e: React.MouseEvent) => e.stopPropagation(),
          }),
          render: (_: unknown, row: PartnerStatementLine, index: number) => {
            const rawValue = row.statement_amount ?? row.debit ?? row.credit;
            const value = Number(rawValue ?? 0);
            if (!editable) {
              return renderMoneyOrDash(rawValue);
            }
            const key = lineKey ? lineKey(row, index) : `${row.doc_code}-${index}`;
            return (
              <PartnerStatementAmountInput
                value={value}
                onCommit={(amount) => onStatementAmountChange?.(key, amount)}
              />
            );
          },
        },
        {
          title: t(`${PS}.col.reconciliationComplete`),
          dataIndex: 'reconciliation_complete',
          width: 108,
          align: 'center' as const,
          onCell: () => ({
            onClick: (e: React.MouseEvent) => e.stopPropagation(),
          }),
          render: (_: unknown, row: PartnerStatementLine, index: number) => {
            const checked = Boolean(row.reconciliation_complete);
            const canToggle = partnerStatementLineCanCloseReconciliation(row) || checked;
            if (!editable) {
              return checked ? t(`${PS}.reconciliationComplete.yes`) : t(`${PS}.reconciliationComplete.no`);
            }
            const key = lineKey ? lineKey(row, index) : `${row.doc_code}-${index}`;
            const box = (
              <Checkbox
                checked={checked}
                disabled={!canToggle}
                onChange={(e) =>
                  onReconciliationCompleteChange?.(key, e.target.checked)
                }
              />
            );
            return (
              <Tooltip title={t(`${PS}.col.reconciliationCompleteHint`)}>
                {box}
              </Tooltip>
            );
          },
        },
      ];
    },
    [
      editable,
      lineKey,
      materialDetailMode,
      partnerKind,
      onDocCodeClick,
      onReconciliationCompleteChange,
      onStatementAmountChange,
      t,
    ],
  );
}

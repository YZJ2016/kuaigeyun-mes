import type { Dispatch, SetStateAction } from 'react';
import type { TableColumnsType } from 'antd';
import type { TFunction } from 'i18next';
import type { PullReceiptFinanceDetailLine } from '../../../../kuaizhizao/utils/pullReceiptFinanceLines';
import { buildPurchaseDetailInvoicePullLineColumns } from './purchaseDetailInvoicePullLineColumns';

const PAGE = 'app.kuaicaiwu.salesDetailInvoice';

export type BuildSalesDetailPullLineColumnsArgs = {
  t: TFunction;
  pullReceiptSelectedIds: number[];
  pullReceiptLineAmounts: Record<number, number>;
  setPullReceiptLineAmounts: Dispatch<SetStateAction<Record<number, number>>>;
  pullReceiptLineQuantities: Record<number, number>;
  setPullReceiptLineQuantities: Dispatch<SetStateAction<Record<number, number>>>;
  pullReceiptLineInvoiceNumbers: Record<number, string>;
  setPullReceiptLineInvoiceNumbers: Dispatch<SetStateAction<Record<number, string>>>;
  invoiceNumberLineIds?: number[];
  headerInvoiceNumber: string;
  syncPullReceiptSumToInvoiceForm: (sumIncl: number) => void;
  formatMoney: (value: number) => string;
  formatPercent: (rate?: number) => string;
  formatQty: (qty?: number) => string;
  lineTaxRatePercent?: Record<number, number>;
  setLineTaxRatePercent?: Dispatch<SetStateAction<Record<number, number>>>;
  amountsReadOnly?: boolean;
  invoiceFieldsReadOnly?: boolean;
};

/** 销售明细开票列与采购明细标准列组同一顺序，税率在行上维护。 */
export function buildSalesDetailInvoicePullLineColumns(
  args: BuildSalesDetailPullLineColumnsArgs,
): TableColumnsType<PullReceiptFinanceDetailLine> {
  return buildPurchaseDetailInvoicePullLineColumns({
    ...args,
    columnPage: PAGE,
    invoiceNumberLineIds: args.invoiceNumberLineIds ?? args.pullReceiptSelectedIds,
  });
}

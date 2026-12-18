import dayjs, { type Dayjs } from 'dayjs';

/** 与 purchase_invoice_payment_due.suggest_payment_due_date 同一日历日规则。 */
export function suggestPurchaseInvoiceDueDate(args: {
  termsDays?: number | null;
  ledgerPostingMode?: string | null;
  invoiceDate?: Dayjs | string | null;
  settlementClosingDate?: Dayjs | string | null;
  fromPartnerStatement: boolean;
}): Dayjs | null {
  if (args.termsDays == null || !Number.isFinite(Number(args.termsDays))) return null;
  const mode = String(args.ledgerPostingMode || '').trim();
  if (mode === 'immediate') return null;
  const start = args.fromPartnerStatement
    ? args.settlementClosingDate
    : mode === 'by_invoice'
      ? args.invoiceDate
      : null;
  if (!start) return null;
  const parsed = dayjs(start);
  if (!parsed.isValid()) return null;
  return parsed.add(Number(args.termsDays), 'day');
}

export const UNI_REPORT_SUMMARY_SCALE = 1_000_000;
export const UNI_REPORT_SUMMARY_MAX_FRACTION_DIGITS = 6;

/** 与 ProTable `valueType: 'money'`（pro-field Money / zh-Hans-CN + CNY）同一套，含币种符号 */
const REPORT_MONEY_INTL = new Intl.NumberFormat('zh-Hans-CN', {
  currency: 'CNY',
  style: 'currency',
});

export function formatUniReportSummaryValue(value: number, format?: string, precision?: number): string {
  if (Number.isNaN(value)) return '-';
  if (format === 'money') {
    return REPORT_MONEY_INTL.format(value);
  }
  if (format === 'percent') {
    return `${(value * 100).toFixed(precision ?? 2)}%`;
  }
  return value.toLocaleString('zh-CN', {
    minimumFractionDigits: 0,
    maximumFractionDigits: precision ?? UNI_REPORT_SUMMARY_MAX_FRACTION_DIGITS,
  });
}

export function sumUniReportPageField(data: Record<string, unknown>[], field: string): number {
  return (
    data.reduce((accUnits, row) => {
      const v = row[field];
      const n = typeof v === 'number' ? v : parseFloat(String(v ?? ''));
      return accUnits + (Number.isFinite(n) ? Math.round(n * UNI_REPORT_SUMMARY_SCALE) : 0);
    }, 0) / UNI_REPORT_SUMMARY_SCALE
  );
}

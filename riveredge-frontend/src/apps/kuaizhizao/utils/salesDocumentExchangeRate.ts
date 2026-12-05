/** 销售单据表头汇率提交前归一（报价 / 合同共用；销售订单页为同口径的内联实现）。 */

export function resolveSalesDocumentExchangeRate(args: {
  /** 调用方须传非空币种（没选时用默认币种补上） */
  currencyCode: unknown;
  exchangeRate: unknown;
  /** 本位币（总账账簿设置，未取到时取系统默认币种） */
  baseCurrency: string;
}): number | null {
  const currency = String(args.currencyCode ?? '').trim().toUpperCase();
  // 本位币恒为 1，不看表单里填的数；其余一律要求正数汇率
  if (currency === args.baseCurrency.trim().toUpperCase()) return 1;
  const rate = Number(args.exchangeRate);
  if (!Number.isFinite(rate) || rate <= 0) return null;
  return rate;
}

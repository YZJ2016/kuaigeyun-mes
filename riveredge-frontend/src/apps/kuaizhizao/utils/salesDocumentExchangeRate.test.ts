import { describe, expect, it } from 'vitest';

import { resolveSalesDocumentExchangeRate } from './salesDocumentExchangeRate';

describe('resolveSalesDocumentExchangeRate', () => {
  it('本位币恒为 1，不看表单里填的数', () => {
    expect(
      resolveSalesDocumentExchangeRate({
        currencyCode: 'cny',
        exchangeRate: 7.1,
        baseCurrency: 'CNY',
      }),
    ).toBe(1);
  });

  it('外币返回表单汇率', () => {
    expect(
      resolveSalesDocumentExchangeRate({
        currencyCode: 'USD',
        exchangeRate: '7.1234',
        baseCurrency: 'CNY',
      }),
    ).toBe(7.1234);
  });

  it('外币汇率缺失、为 0 或非数时返回 null，由调用方拦截', () => {
    for (const bad of [undefined, null, '', 0, -1, 'abc', Number.NaN]) {
      expect(
        resolveSalesDocumentExchangeRate({
          currencyCode: 'USD',
          exchangeRate: bad,
          baseCurrency: 'CNY',
        }),
      ).toBeNull();
    }
  });
});

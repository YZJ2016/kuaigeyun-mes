/**
 * 销售单据表头汇率（报价、合同共用）。
 * 本位币固定为 1 且不可改；外币必填，切换币种或单据日期时按日期从汇率表带出。
 */
import React, { useCallback, useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ProFormDependency, ProFormDigit } from '@ant-design/pro-components';
import { useTranslation } from 'react-i18next';
import { useConfigStore } from '../../../../../stores/configStore';
import { glService } from '../../../../kuaicaiwu/services/gl';
import { exchangeRateService } from '../../../../kuaicaiwu/services/exchange-rate';
import { toApiDateString } from '../../../../../utils/formDate';
import { resolveSalesDocumentExchangeRate } from '../../../utils/salesDocumentExchangeRate';

export { resolveSalesDocumentExchangeRate };

/** 本位币：总账账簿设置，未取到时取系统默认币种 */
export function useSalesDocumentBaseCurrency(): string {
  const defaultCurrency = useConfigStore((s) => {
    const c = s.configs.default_currency;
    return typeof c === 'string' && c.trim() !== '' ? c.trim() : 'CNY';
  });
  const { data: glBookSettings } = useQuery({
    queryKey: ['kuaicaiwu-gl-book-settings'],
    queryFn: () => glService.getSettings(),
    staleTime: 10 * 60 * 1000,
  });
  return useMemo(() => {
    const fromGl = (glBookSettings?.base_currency as string | undefined)?.trim();
    return fromGl || defaultCurrency;
  }, [glBookSettings, defaultCurrency]);
}

export function useApplySalesDocumentExchangeRate(options: {
  formRef: React.MutableRefObject<any>;
  baseCurrency: string;
  /** 汇率适用日期取自哪个表头字段（报价日期 / 签订日期） */
  dateField: string;
  defaultCurrency: string;
}) {
  const { formRef, baseCurrency, dateField, defaultCurrency } = options;
  return useCallback(
    async (currencyCode?: unknown) => {
      const form = formRef.current;
      if (!form) return;
      // 切换币种时传下拉回调值；改单据日期时不传，读表单里的币种
      const currency = String(currencyCode ?? form.getFieldValue('currency_code') ?? defaultCurrency)
        .trim()
        .toUpperCase();
      const base = baseCurrency.trim().toUpperCase();
      if (currency === base) {
        form.setFieldValue('exchange_rate', 1);
        return;
      }
      const asOf = toApiDateString(form.getFieldValue(dateField));
      if (!asOf) return;
      try {
        const res = await exchangeRateService.lookup({ currency_code: currency, as_of_date: asOf });
        if (res.found && res.rate != null) {
          form.setFieldValue('exchange_rate', Number(res.rate));
        }
      } catch {
        /* 汇率表无维护记录或无查询权限时不覆盖已填汇率，由用户手填 */
      }
    },
    [baseCurrency, dateField, defaultCurrency, formRef],
  );
}

/** 提交前归一：本位币恒为 1；外币必须是正数，不合法返回 null */
export const SalesDocumentExchangeRateField: React.FC<{ baseCurrency: string }> = ({ baseCurrency }) => {
  const { t } = useTranslation();
  return (
    <ProFormDependency name={['currency_code']}>
      {({ currency_code }) => {
        const code = String(currency_code ?? baseCurrency).trim().toUpperCase();
        const isBaseCurrency = code === baseCurrency.trim().toUpperCase();
        return (
          <ProFormDigit
            name="exchange_rate"
            label={t('app.kuaizhizao.salesOrder.exchangeRate')}
            tooltip={t('app.kuaizhizao.salesOrder.exchangeRateHint')}
            initialValue={1}
            min={0.0001}
            max={9999.9999}
            fieldProps={{ precision: 4, disabled: isBaseCurrency }}
            rules={
              isBaseCurrency
                ? []
                : [{ required: true, message: t('app.kuaizhizao.salesOrder.exchangeRateRequired') }]
            }
          />
        );
      }}
    </ProFormDependency>
  );
};

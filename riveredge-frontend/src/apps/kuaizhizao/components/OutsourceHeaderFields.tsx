/**
 * 委外工单 / 工序委外表头补全字段的表单件（两张单据的新建 / 编辑表单共用）。
 *
 * 口径与后端建单一致（riveredge-backend utils/outsource_document_header.py）：
 * - 单据日期没填取建单当天；需求日期随需求行 / 来源工单带，或建单时填；
 * - 币种缺省单据本币（站点本币，缺省 CNY），本币汇率固定 1 且不可改，外币必填；
 * - 价格类型默认含税；填了税率才按价格类型拆未税金额 / 税额，没填显示「未填税率，不拆分」；
 * - 供应商联系人、经办部门：选中供应商 / 传了部门才改，清空后保存即清空；
 * - 优先级取工单优先级字典：委外工单没传随销售订单，工序委外没传取来源工单。
 */

import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Col, Form, theme as AntdTheme, type ColProps } from 'antd';
import { ProFormDatePicker, ProFormDigit, ProFormItem, ProFormSelect, ProFormText } from '@ant-design/pro-components';
import type { TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';
import dayjs from 'dayjs';
import { UniDropdown } from '../../../components/uni-dropdown';
import { AmountDisplay } from '../../../components/permission';
import { getPopupContainerInModal } from '../../../utils/modalEventIsolation';
import { useConfigStore } from '../../../stores/configStore';
import { MarkerTag } from '../../../constants/statusBadges';
import { getDataDictionaryByCode, getDictionaryItemList, type DictionaryItem } from '../../../services/dataDictionary';
import { mapSystemDictionaryItemOptions } from '../../../utils/systemDictionaryI18n';
import { formDateFormItemProps } from '../../../utils/formDate';
import { calcDocumentLineAmounts } from '../utils/documentLineAmounts';
import {
  DEFAULT_PURCHASE_PRICE_TYPE,
  DEFAULT_PURCHASE_TAX_RATE_PERCENT,
} from '../pages/purchase-management/shared/purchasePriceType';
import { useWarehouseDepartmentOptions } from '../pages/warehouse-management/shared/warehouseDepartmentOptions';

const FULL_WIDTH = { width: '100%' } as const;

/** 表头快照文本：去首尾空白，空值显示「-」 */
export function outsourceHeaderText(value: unknown): string {
  const text = String(value ?? '').trim();
  return text || '-';
}

/** 表头快照文本：去首尾空白，空值归 undefined（供表单回填） */
export function outsourceFormText(value: unknown): string | undefined {
  const text = String(value ?? '').trim();
  return text || undefined;
}

/** 表头日期（YYYY-MM-DD 或带时间的 ISO 串）取日期部分 */
export function outsourceDateText(value: unknown): string {
  const text = String(value ?? '').trim();
  return text ? text.slice(0, 10) : '-';
}

/** 站点本币（缺省 CNY）：表单币种缺省值 */
export function useDocumentDefaultCurrency(): string {
  return useConfigStore((s) => {
    const c = s.configs.default_currency;
    return typeof c === 'string' && c.trim() !== '' ? c.trim().toUpperCase() : 'CNY';
  });
}

/** 币种字典（CURRENCY）下拉选项，进入表单时按需取一次 */
export function useDocumentCurrencyOptions(enabled: boolean): {
  options: Array<{ label: string; value: string }>;
  loading: boolean;
} {
  const [options, setOptions] = useState<Array<{ label: string; value: string }>>([]);
  const [loading, setLoading] = useState(false);
  const loadedRef = useRef(false);
  useEffect(() => {
    if (!enabled || loadedRef.current) return undefined;
    let cancelled = false;
    setLoading(true);
    void (async () => {
      try {
        const dict = await getDataDictionaryByCode('CURRENCY');
        const items = await getDictionaryItemList(dict.uuid, true);
        if (cancelled) return;
        loadedRef.current = true;
        setOptions(
          [...items]
            .sort((a, b) => a.sort_order - b.sort_order)
            .map((it) => ({ label: it.label, value: it.value })),
        );
      } catch {
        /* 币种字典取不到时下拉留空，已选币种按原值显示；下次进入表单再取 */
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [enabled]);
  return { options, loading };
}

export function buildOutsourcePriceTypeOptions(t: TFunction): Array<{ value: string; label: string }> {
  return [
    { value: 'tax_inclusive', label: t('app.kuaizhizao.outsourceHeader.priceTaxInclusive') },
    { value: 'tax_exclusive', label: t('app.kuaizhizao.outsourceHeader.priceTaxExclusive') },
  ];
}

/** 价格类型文案（接口未落值的旧数据按含税，与后端响应口径一致） */
export function outsourcePriceTypeText(t: TFunction, value: unknown): string {
  return value === 'tax_exclusive'
    ? t('app.kuaizhizao.outsourceHeader.priceTaxExclusive')
    : t('app.kuaizhizao.outsourceHeader.priceTaxInclusive');
}

/** 表单里的只读格：与输入框同高同底色 */
export const OutsourceReadonlyFieldBox: React.FC<{ children?: React.ReactNode }> = ({ children }) => {
  const { token } = AntdTheme.useToken();
  return (
    <div
      style={{
        width: '100%',
        minHeight: 32,
        padding: '4px 11px',
        display: 'flex',
        alignItems: 'center',
        border: `1px solid ${token.colorBorder}`,
        borderRadius: token.borderRadius,
        background: token.colorFillAlter,
      }}
    >
      {children}
    </div>
  );
};

/**
 * 汇率：本币固定 1 且不可改，外币必填。
 * 须在 ProForm 内用 Form.useWatch，勿用 ProFormDependency 包 colProps（会打断栅格导致左侧裁切）。
 */
export const OutsourceExchangeRateField: React.FC<{ colProps: ColProps }> = ({ colProps }) => {
  const { t } = useTranslation();
  const defaultCurrency = useDocumentDefaultCurrency();
  const currency = Form.useWatch('currency');
  const isBaseCurrency = String(currency ?? defaultCurrency).trim().toUpperCase() === 'CNY';
  return (
    <ProFormDigit
      name="exchange_rate"
      label={t('app.kuaizhizao.outsourceHeader.exchangeRate')}
      initialValue={1}
      min={0.0001}
      max={9999.9999}
      fieldProps={{ precision: 4, disabled: isBaseCurrency, style: FULL_WIDTH }}
      rules={
        isBaseCurrency ? [] : [{ required: true, message: t('app.kuaizhizao.outsourceHeader.exchangeRateRequired') }]
      }
      colProps={colProps}
    />
  );
};

/** 币种 / 汇率 / 价格类型 / 税率（表单字段名即接口字段名） */
export const OutsourcePriceFields: React.FC<{ colProps: ColProps }> = ({ colProps }) => {
  const { t } = useTranslation();
  const defaultCurrency = useDocumentDefaultCurrency();
  const form = Form.useFormInstance();
  const { options: currencyOptions, loading: currencyLoading } = useDocumentCurrencyOptions(true);
  return (
    <>
      <ProFormSelect
        name="currency"
        label={t('app.kuaizhizao.outsourceHeader.currency')}
        placeholder={t('app.kuaizhizao.outsourceHeader.currencyPlaceholder')}
        initialValue={defaultCurrency}
        options={currencyOptions}
        fieldProps={{
          showSearch: true,
          loading: currencyLoading,
          optionFilterProp: 'label',
          style: FULL_WIDTH,
          onChange: (value) => {
            // 切回本币时汇率归 1
            if (String(value ?? '').trim().toUpperCase() === 'CNY') {
              form.setFieldValue('exchange_rate', 1);
            }
          },
        }}
        colProps={colProps}
      />
      <OutsourceExchangeRateField colProps={colProps} />
      <ProFormSelect
        name="price_type"
        label={t('app.kuaizhizao.outsourceHeader.priceType')}
        initialValue={DEFAULT_PURCHASE_PRICE_TYPE}
        options={buildOutsourcePriceTypeOptions(t)}
        fieldProps={{ style: FULL_WIDTH }}
        colProps={colProps}
      />
      <ProFormDigit
        name="tax_rate"
        label={t('app.kuaizhizao.outsourceHeader.taxRate')}
        placeholder={t('app.kuaizhizao.outsourceHeader.taxRatePlaceholder')}
        initialValue={DEFAULT_PURCHASE_TAX_RATE_PERCENT}
        min={0}
        max={100}
        fieldProps={{ precision: 2, style: FULL_WIDTH }}
        colProps={colProps}
      />
    </>
  );
};

/** 未税金额 / 税额只读展示：填了税率才按价格类型拆分，没填显示「未填税率，不拆分」（不按 0% 税率拆） */
export const OutsourceTaxAmountFields: React.FC<{
  resource: string;
  quantityName: string;
  unitPriceName: string;
  colProps: ColProps;
}> = ({ resource, quantityName, unitPriceName, colProps }) => {
  const { t } = useTranslation();
  const quantity = Form.useWatch(quantityName);
  const unitPrice = Form.useWatch(unitPriceName);
  const taxRate = Form.useWatch('tax_rate');
  const priceType = Form.useWatch('price_type');
  const amounts =
    taxRate != null && taxRate !== ''
      ? calcDocumentLineAmounts(quantity, unitPrice, taxRate, priceType || DEFAULT_PURCHASE_PRICE_TYPE)
      : null;
  const renderAmount = (fieldName: 'net_amount' | 'tax_amount', value: number | undefined) => (
    <Col {...colProps}>
      <Form.Item label={t(fieldName === 'net_amount' ? 'app.kuaizhizao.outsourceHeader.netAmount' : 'app.kuaizhizao.outsourceHeader.taxAmount')}>
        <OutsourceReadonlyFieldBox>
          {amounts ? (
            <AmountDisplay resource={resource} fieldName={fieldName} value={value ?? 0} />
          ) : (
            t('app.kuaizhizao.outsourceHeader.taxRateEmptyHint')
          )}
        </OutsourceReadonlyFieldBox>
      </Form.Item>
    </Col>
  );
  return (
    <>
      {renderAmount('net_amount', amounts?.excl)}
      {renderAmount('tax_amount', amounts?.tax)}
    </>
  );
};

/** 供应商联系人 / 电话（选中供应商时由 applySupplierFormFieldsWhenSelected 回填，可改） */
export const OutsourceSupplierContactFields: React.FC<{ t: TFunction; colProps: ColProps }> = ({ t, colProps }) => (
  <>
    <ProFormText
      name="supplier_contact"
      label={t('app.kuaizhizao.outsourceHeader.supplierContact')}
      placeholder={t('app.kuaizhizao.outsourceHeader.supplierContactPlaceholder')}
      fieldProps={FULL_WIDTH}
      colProps={colProps}
    />
    <ProFormText
      name="supplier_phone"
      label={t('app.kuaizhizao.outsourceHeader.supplierPhone')}
      placeholder={t('app.kuaizhizao.outsourceHeader.supplierPhonePlaceholder')}
      fieldProps={FULL_WIDTH}
      colProps={colProps}
    />
  </>
);

/** 单据日期（缺省建单当天）；withRequiredDate 时带需求日期 */
export const OutsourceDateFields: React.FC<{ t: TFunction; colProps: ColProps; withRequiredDate?: boolean }> = ({
  t,
  colProps,
  withRequiredDate,
}) => (
  <>
    <ProFormDatePicker
      name="order_date"
      label={t('app.kuaizhizao.outsourceHeader.orderDate')}
      formItemProps={formDateFormItemProps}
      fieldProps={{ allowClear: false, style: FULL_WIDTH }}
      initialValue={dayjs()}
      colProps={colProps}
    />
    {withRequiredDate ? (
      <ProFormDatePicker
        name="required_date"
        label={t('app.kuaizhizao.outsourceHeader.requiredDate')}
        placeholder={t('app.kuaizhizao.outsourceHeader.requiredDatePlaceholder')}
        formItemProps={formDateFormItemProps}
        fieldProps={{ style: FULL_WIDTH }}
        colProps={colProps}
      />
    ) : null}
  </>
);

/** 经办部门（部门树扁平化下拉；清空后保存即清空） */
export const OutsourceDepartmentField: React.FC<{ colProps: ColProps }> = ({ colProps }) => {
  const { t } = useTranslation();
  const departmentOptions = useWarehouseDepartmentOptions(true);
  return (
    <Col {...colProps}>
      <ProFormItem
        name="department_id"
        label={t('field.document.department')}
        normalize={(v) => (typeof v === 'number' && v > 0 ? v : undefined)}
      >
        <UniDropdown
          placeholder={t('app.kuaizhizao.warehouseCommon.selectDepartment')}
          showSearch
          allowClear
          loading={departmentOptions.loading}
          options={departmentOptions.options}
          getPopupContainer={getPopupContainerInModal}
          style={FULL_WIDTH}
        />
      </ProFormItem>
    </Col>
  );
};

const PRIORITY_BADGE: Record<string, { color: string; key: string }> = {
  low: { color: 'default', key: 'app.kuaizhizao.outsourceWorkOrder.priorityLow' },
  normal: { color: 'blue', key: 'app.kuaizhizao.outsourceWorkOrder.priorityNormal' },
  high: { color: 'orange', key: 'app.kuaizhizao.outsourceWorkOrder.priorityHigh' },
  urgent: { color: 'red', key: 'app.kuaizhizao.outsourceWorkOrder.priorityUrgent' },
};

/** 优先级下拉（选项由页面经 useOutsourcePriorityOptions 取好后传入；initialValue 给新建时的来源单据优先级） */
export const OutsourcePriorityField: React.FC<{
  t: TFunction;
  colProps: ColProps;
  options: Array<{ label: string; value: string }>;
  loading: boolean;
  initialValue?: string;
}> = ({ t, colProps, options, loading, initialValue }) => (
  <ProFormSelect
    name="priority"
    label={t('app.kuaizhizao.outsourceWorkOrder.fieldPriority')}
    placeholder={t('app.kuaizhizao.outsourceWorkOrder.placeholderPriority')}
    initialValue={initialValue}
    options={options}
    fieldProps={{ showSearch: true, allowClear: true, loading, optionFilterProp: 'label', style: FULL_WIDTH }}
    colProps={colProps}
  />
);

/** 优先级标签：没有值按「正常」（与工单优先级的缺省一致） */
export function outsourcePriorityTag(t: TFunction, priority?: string): React.ReactNode {
  const badge = PRIORITY_BADGE[priority || 'normal'] ?? PRIORITY_BADGE.normal;
  return <MarkerTag color={badge.color}>{t(badge.key)}</MarkerTag>;
}

/** 优先级下拉选项与搜索枚举：取工单优先级字典（WORK_ORDER_PRIORITY），委外工单 / 工序委外同一来源 */
export function useOutsourcePriorityOptions(t: TFunction): {
  options: Array<{ label: string; value: string }>;
  searchValueEnum: Record<string, { text: string }>;
  loading: boolean;
} {
  const [options, setOptions] = useState<Array<{ label: string; value: string }>>([]);
  const [loading, setLoading] = useState(false);
  useEffect(() => {
    const fallbackItems: Pick<DictionaryItem, 'value' | 'label' | 'is_system_managed' | 'sort_order'>[] = [
      { value: 'low', label: '低', is_system_managed: true, sort_order: 0 },
      { value: 'normal', label: '正常', is_system_managed: true, sort_order: 1 },
      { value: 'high', label: '高', is_system_managed: true, sort_order: 2 },
      { value: 'urgent', label: '紧急', is_system_managed: true, sort_order: 3 },
    ];
    let cancelled = false;
    setLoading(true);
    void (async () => {
      try {
        const dict = await getDataDictionaryByCode('WORK_ORDER_PRIORITY');
        const items = await getDictionaryItemList(dict.uuid, true);
        const sorted = [...items].sort((a, b) => a.sort_order - b.sort_order);
        if (!cancelled) setOptions(mapSystemDictionaryItemOptions('WORK_ORDER_PRIORITY', sorted, t));
      } catch {
        if (!cancelled) {
          setOptions(mapSystemDictionaryItemOptions('WORK_ORDER_PRIORITY', fallbackItems as DictionaryItem[], t));
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [t]);
  const searchValueEnum = useMemo(
    () => Object.fromEntries(options.map((opt) => [opt.value, { text: opt.label }])),
    [options],
  );
  return { options, searchValueEnum, loading };
}

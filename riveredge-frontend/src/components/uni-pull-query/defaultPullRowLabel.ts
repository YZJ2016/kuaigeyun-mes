import type { TFunction } from 'i18next';

import {
  partnerDefaultPaymentMethodLabel,
  partnerSettlementTermsLabel,
} from '../../apps/master-data/utils/partner-static-labels';
import { getLocalizedCurrencyLabel } from '../../utils/systemDictionaryLabels';

const PRIORITY_FIELDS = [
  'source_code',
  'quotation_code',
  'review_code',
  'contract_code',
  'order_code',
  'work_order_code',
  'ticket_code',
  'document_code',
  'code',
  'name',
] as const;

function readText(row: Record<string, unknown>, field: string): string {
  const direct = String(row[field] ?? '').trim();
  if (direct) return direct;
  const camel = field.replace(/_([a-z])/g, (_, ch: string) => ch.toUpperCase());
  if (camel !== field) {
    return String(row[camel] ?? '').trim();
  }
  return '';
}

function isInternalIdField(field: string): boolean {
  return field === 'id' || field.endsWith('_id') || field.endsWith('Id');
}

function isBusinessCodeField(field: string): boolean {
  return field === 'code' || field.endsWith('_code') || field.endsWith('Code');
}

/**
 * *_code 结尾但表示枚举编码（付款方式 / 结算方式 / 币种）而非单据编号的字段。
 * 命中时走现有中文枚举 / 字典译文；编码未覆盖时保持原样展示，不编造译文。
 */
const CODED_ENUM_LABEL_RESOLVERS: Record<string, (t: TFunction, code: string) => string> = {
  payment_method_code: (t, code) => partnerDefaultPaymentMethodLabel(t, code),
  paymentMethodCode: (t, code) => partnerDefaultPaymentMethodLabel(t, code),
  settlement_terms_code: (t, code) => partnerSettlementTermsLabel(t, code),
  settlementTermsCode: (t, code) => partnerSettlementTermsLabel(t, code),
  currency_code: (t, code) => getLocalizedCurrencyLabel(code, t),
  currencyCode: (t, code) => getLocalizedCurrencyLabel(code, t),
};

/**
 * 取单已选预览：只显示业务单号 / 名称，禁止回退内部 id。
 * 枚举编码字段显示现有中文枚举，不当作单据编号原样露出编码。
 */
export function defaultPullRowLabel(record: object, t: TFunction): string {
  const row = record as Record<string, unknown>;
  for (const field of PRIORITY_FIELDS) {
    const value = readText(row, field);
    if (value) return value;
  }
  for (const field of Object.keys(row)) {
    if (isInternalIdField(field) || !isBusinessCodeField(field)) continue;
    const value = readText(row, field);
    if (!value) continue;
    const resolveEnumLabel = CODED_ENUM_LABEL_RESOLVERS[field];
    if (resolveEnumLabel) {
      const label = resolveEnumLabel(t, value);
      if (label) return label;
      continue;
    }
    return value;
  }
  return '';
}

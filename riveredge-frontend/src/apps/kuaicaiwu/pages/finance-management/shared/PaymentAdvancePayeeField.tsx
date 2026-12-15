import React from 'react';
import { Form, Input } from 'antd';
import { ProFormDependency, ProFormSelect } from '@ant-design/pro-components';
import { useTranslation } from 'react-i18next';
import { financeColHalf } from '../../../utils/financeFormLayout';
import { EMPLOYEE_ADVANCE_PAYMENT_METHOD } from '../../../utils/financeSharedOptions';
import {
  referenceDisplayToIdOptions,
  searchReferenceDisplay,
} from '../../../../../utils/referenceDisplay';

const P = 'app.kuaicaiwu.payment';
const PAYEE_PAGE_SIZE = 20;

type PaymentAdvancePayeeFieldProps = {
  methodField?: string;
  payeeIdField?: string;
  /** 与领款人 id 一起保存的姓名。默认由 id 字段名推导。 */
  payeeNameField?: string;
  hostResource?: string;
  /** 付款申请等 Row/Col 表单不传 colProps */
  colProps?: typeof financeColHalf | false;
  onPicked?: (payeeId: number | undefined, payeeName: string | undefined) => void;
};

function defaultPayeeNameField(payeeIdField: string): string {
  if (payeeIdField.endsWith('_id')) {
    return `${payeeIdField.slice(0, -3)}_name`;
  }
  if (payeeIdField.endsWith('Id')) {
    return `${payeeIdField.slice(0, -2)}Name`;
  }
  return `${payeeIdField}_name`;
}

function optionLabel(option: { label?: unknown } | { label?: unknown }[] | undefined): string | undefined {
  const picked = Array.isArray(option) ? option[0] : option;
  const label = picked?.label == null ? '' : String(picked.label).trim();
  return label || undefined;
}

/** 付款方式选「员工垫付」时必填领款人。每次远端查询 20 条，已选姓名不在本页时仍显示。 */
export function PaymentAdvancePayeeField({
  methodField = 'payment_method',
  payeeIdField = 'advance_payee_id',
  payeeNameField,
  hostResource,
  colProps = financeColHalf,
  onPicked,
}: PaymentAdvancePayeeFieldProps) {
  const { t } = useTranslation();
  const form = Form.useFormInstance();
  const nameField = payeeNameField ?? defaultPayeeNameField(payeeIdField);
  const payeeId = Form.useWatch(payeeIdField, form);
  const payeeName = Form.useWatch(nameField, form);

  return (
    <ProFormDependency name={[methodField]} formItemProps={{ style: { marginBottom: 0 } }}>
      {(depValues) => {
        const method = depValues[methodField];
        if (method !== EMPLOYEE_ADVANCE_PAYMENT_METHOD) {
          return null;
        }
        return (
          <>
            <ProFormSelect
              name={payeeIdField}
              label={t(`${P}.advancePayee`)}
              rules={[{ required: true, message: t(`${P}.advancePayeeRequired`) }]}
              showSearch
              debounceTime={300}
              params={{
                payeeId: payeeId ?? '',
                payeeName: payeeName ?? '',
                hostResource: hostResource ?? '',
              }}
              request={async ({ keyWords }) => {
                const keyword = typeof keyWords === 'string' ? keyWords.trim() : '';
                const res = await searchReferenceDisplay({
                  resource: 'system:user',
                  hostResource,
                  keyword: keyword || undefined,
                  pageSize: PAYEE_PAGE_SIZE,
                  isActive: true,
                });
                const options = referenceDisplayToIdOptions(res.items);
                const currentId = form.getFieldValue(payeeIdField);
                const currentName = String(form.getFieldValue(nameField) ?? '').trim();
                if (
                  currentId != null
                  && currentId !== ''
                  && currentName
                  && !options.some((option) => Number(option.value) === Number(currentId))
                ) {
                  options.unshift({ value: Number(currentId), label: currentName });
                }
                return options;
              }}
              fieldProps={{
                filterOption: false,
                allowClear: true,
                onChange: (value: unknown, option) => {
                  const id =
                    value != null && value !== '' && Number.isFinite(Number(value))
                      ? Number(value)
                      : undefined;
                  const label = id == null ? undefined : optionLabel(option);
                  form.setFieldValue(nameField, label);
                  onPicked?.(id, label);
                },
              }}
              {...(colProps === false ? {} : { colProps: colProps || financeColHalf })}
            />
            <Form.Item name={nameField} hidden>
              <Input />
            </Form.Item>
          </>
        );
      }}
    </ProFormDependency>
  );
}

export function resolveAdvancePayeeName(
  payeeId: unknown,
  userOptions: Array<{ label: string; value: number | string }>,
): string | undefined {
  if (payeeId == null || payeeId === '') {
    return undefined;
  }
  const label = userOptions.find((o) => o.value === payeeId)?.label;
  return label ? String(label).trim() : undefined;
}

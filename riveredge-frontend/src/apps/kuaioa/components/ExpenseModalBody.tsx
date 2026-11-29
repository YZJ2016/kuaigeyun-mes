import React, { useEffect, useMemo, useState } from 'react';
import { Button, Form, Input, InputNumber, Select, Space, Tooltip } from 'antd';
import type { FormInstance } from 'antd';
import type { UploadFile } from 'antd/es/upload/interface';
import { MinusCircleOutlined, PlusOutlined, CopyOutlined } from '@ant-design/icons';
import { ProFormSelect, ProFormText, ProFormTextArea } from '@ant-design/pro-components';
import { useTranslation } from 'react-i18next';
import { FormModalGridBlock } from '../../../components/layout-templates';
import FileUploadComponent from '../../../components/file-upload';
import {
  customFieldFileValueToUploadFiles,
  extractUploadFileUuids,
} from '../../../components/custom-fields/customFieldFileUtils';
import { getDepartmentTree } from '../../../services/department';
import { flattenDepartmentOptions } from '../utils/oaLookupFields';
import { OaDepartmentSelect } from './OaLookupField';
import { buildExpenseTypeOptions } from '../utils/oaFormEnums';

type Props = {
  form: FormInstance;
};

type ExpenseLineValue = {
  department_name?: string;
  content?: string;
  amount?: number | string;
};

const ExpenseAttachmentField: React.FC<{
  value?: unknown;
  onChange?: (value: string[]) => void;
}> = ({ value, onChange }) => {
  const [fileList, setFileList] = useState<UploadFile[]>([]);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      const files = await customFieldFileValueToUploadFiles(value);
      if (!cancelled) setFileList(files);
    })();
    return () => {
      cancelled = true;
    };
  }, [value]);

  return (
    <FileUploadComponent
      category="kuaioa_expense_vouchers"
      multiple
      accept=".pdf,.jpg,.jpeg,.png,.gif,.webp,.doc,.docx,.xls,.xlsx,.zip,.rar"
      value={fileList}
      onChange={(next) => {
        setFileList(next);
        onChange?.(extractUploadFileUuids(next));
      }}
    />
  );
};

const ExpenseModalBody: React.FC<Props> = ({ form }) => {
  const { t } = useTranslation();
  const expenseTypeOptions = useMemo(() => buildExpenseTypeOptions(t), [t]);
  const [deptOptions, setDeptOptions] = useState<Array<{ label: string; value: string }>>([]);
  const lines = (Form.useWatch('lines', form) as ExpenseLineValue[] | undefined) ?? [];

  useEffect(() => {
    let cancelled = false;
    void getDepartmentTree({ host_resource: 'kuaioa:expense' })
      .then((res) => {
        if (!cancelled) setDeptOptions(flattenDepartmentOptions(res.items ?? []));
      })
      .catch(() => {
        void getDepartmentTree()
          .then((res) => {
            if (!cancelled) setDeptOptions(flattenDepartmentOptions(res.items ?? []));
          })
          .catch(() => undefined);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const totalAmount = useMemo(
    () =>
      lines.reduce((sum, line) => {
        const amount = Number(line?.amount);
        return sum + (Number.isFinite(amount) ? amount : 0);
      }, 0),
    [lines],
  );

  return (
    <>
      <ProFormText
        name="title"
        label={t('app.kuaioa.expense.title')}
        rules={[{ required: true, message: t('app.kuaioa.common.required') }]}
        colProps={{ span: 12 }}
      />
      <ProFormText
        name="company_name"
        label={t('app.kuaioa.expense.companyName')}
        rules={[{ required: true, message: t('app.kuaioa.common.required') }]}
        colProps={{ span: 12 }}
      />
      <ProFormSelect
        name="expense_type"
        label={t('app.kuaioa.expense.expenseType')}
        rules={[{ required: true, message: t('app.kuaioa.common.required') }]}
        colProps={{ span: 12 }}
        options={expenseTypeOptions}
      />
      <ProFormText
        name="payee"
        label={t('app.kuaioa.expense.payee')}
        rules={[{ required: true, message: t('app.kuaioa.common.required') }]}
        colProps={{ span: 12 }}
      />
      <OaDepartmentSelect
        name="department_name"
        label={t('app.kuaioa.common.department')}
        colProps={{ span: 12 }}
        hostResource="kuaioa:expense"
      />
      <FormModalGridBlock span={24}>
        <Form.Item label={t('app.kuaioa.expense.lines')} required style={{ marginBottom: 8 }}>
          <Form.List
            name="lines"
            rules={[
              {
                validator: async (_, value) => {
                  if (!Array.isArray(value) || !value.length) {
                    throw new Error(t('app.kuaioa.expense.linesRequired'));
                  }
                },
              },
            ]}
          >
            {(fields, { add, remove }, { errors }) => (
              <>
                {fields.map(({ key, name, ...restField }) => (
                  <Space key={key} style={{ display: 'flex', marginBottom: 8 }} align="baseline">
                    <Form.Item {...restField} name={[name, 'department_name']} noStyle>
                      <Select
                        allowClear
                        showSearch
                        optionFilterProp="label"
                        placeholder={t('app.kuaioa.expense.department')}
                        options={deptOptions}
                        style={{ width: 200 }}
                      />
                    </Form.Item>
                    <Form.Item
                      {...restField}
                      name={[name, 'content']}
                      rules={[{ required: true, message: t('app.kuaioa.common.required') }]}
                      noStyle
                    >
                      <Input
                        placeholder={t('app.kuaioa.expense.content')}
                        style={{ width: 320 }}
                      />
                    </Form.Item>
                    <Form.Item
                      {...restField}
                      name={[name, 'amount']}
                      rules={[{ required: true, message: t('app.kuaioa.common.required') }]}
                      noStyle
                    >
                      <InputNumber
                        placeholder={t('app.kuaioa.expense.amount')}
                        min={0}
                        precision={2}
                        style={{ width: 140 }}
                      />
                    </Form.Item>
                    <Tooltip title={t('app.kuaioa.expense.copyLine')}>
                      <CopyOutlined
                        onClick={() => {
                          const current = form.getFieldValue(['lines', name]) as ExpenseLineValue | undefined;
                          add({ ...(current ?? {}) });
                        }}
                      />
                    </Tooltip>
                    {fields.length > 1 ? (
                      <MinusCircleOutlined onClick={() => remove(name)} />
                    ) : null}
                  </Space>
                ))}
                <Button type="dashed" onClick={() => add()} block icon={<PlusOutlined />}>
                  {t('app.kuaioa.expense.addLine')}
                </Button>
                <Form.ErrorList errors={errors} />
              </>
            )}
          </Form.List>
        </Form.Item>
        <div style={{ marginTop: 4, textAlign: 'right' }}>
          {t('app.kuaioa.expense.totalAmount')}：{totalAmount.toFixed(2)} {t('app.kuaioa.expense.yuan')}
        </div>
      </FormModalGridBlock>
      <FormModalGridBlock span={24}>
        <Form.Item name="attachment_uuids" label={t('app.kuaioa.expense.vouchers')}>
          <ExpenseAttachmentField />
        </Form.Item>
      </FormModalGridBlock>
      <ProFormTextArea
        name="notes"
        label={t('common.remark')}
        colProps={{ span: 24 }}
        fieldProps={{ rows: 2 }}
      />
    </>
  );
};

export default ExpenseModalBody;

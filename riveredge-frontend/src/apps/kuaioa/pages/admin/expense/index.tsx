import React, { useEffect, useMemo, useState } from 'react';
import { Table } from 'antd';
import type { UploadFile } from 'antd/es/upload/interface';
import { useTranslation } from 'react-i18next';
import { MODAL_CONFIG } from '../../../../../components/layout-templates';
import { getFileDownloadUrlWithToken } from '../../../../../services/file';
import { customFieldFileValueToUploadFiles } from '../../../../../components/custom-fields/customFieldFileUtils';
import KuaioaCrudListPage from '../../../components/KuaioaCrudListPage';
import ExpenseModalBody from '../../../components/ExpenseModalBody';
import {
  createExpenseRequest,
  deleteExpenseRequest,
  getExpenseRequest,
  listExpenseRequests,
  updateExpenseRequest,
} from '../../../services/expense';
import { buildExpenseTypeOptions, buildOaApprovalStatusEnum } from '../../../utils/oaFormEnums';

type ExpenseLineRow = {
  department_name?: string | null;
  content?: string;
  amount?: string | number;
};

const VoucherLinks: React.FC<{ uuids: unknown }> = ({ uuids }) => {
  const { t } = useTranslation();
  const [files, setFiles] = useState<UploadFile[]>([]);

  useEffect(() => {
    let cancelled = false;
    void customFieldFileValueToUploadFiles(uuids).then((list) => {
      if (!cancelled) setFiles(list);
    });
    return () => {
      cancelled = true;
    };
  }, [uuids]);

  if (!files.length) return <span>-</span>;
  return (
    <>
      {files.map((file, index) => (
        <div key={file.uid || index}>
          <a
            href="#"
            onClick={(event) => {
              event.preventDefault();
              void getFileDownloadUrlWithToken(String(file.uid)).then((url) => {
                window.open(url, '_blank', 'noopener,noreferrer');
              });
            }}
          >
            {file.name || t('app.kuaioa.common.viewAttachment')}
          </a>
        </div>
      ))}
    </>
  );
};

const ExpensePage: React.FC = () => {
  const { t } = useTranslation();
  const statusEnum = useMemo(() => buildOaApprovalStatusEnum(t), [t]);
  const expenseTypeOptions = useMemo(() => buildExpenseTypeOptions(t), [t]);

  return (
    <KuaioaCrudListPage
      createButtonKey="app.kuaioa.expense.createButton"
      resource="kuaioa:expense"
      codeField="request_code"
      nameField="title"
      autoGenerateCode
      modalWidth={MODAL_CONFIG.LARGE_WIDTH}
      statusEnum={statusEnum}
      statusPresentation="lifecycle"
      detailVariant="approval"
      getDetailFn={getExpenseRequest}
      auditWorkflow={{
        entityType: 'kuaioa_expense',
        resourcePrefix: 'kuaioa:expense',
        auditNodeKey: 'kuaioa_expense',
        entityNameKey: 'app.kuaioa.expense.entityName',
      }}
      fields={[
        { name: 'request_code', labelKey: 'app.kuaioa.expense.code', width: 150 },
        { name: 'title', labelKey: 'app.kuaioa.expense.title', required: true, width: 180 },
        { name: 'company_name', labelKey: 'app.kuaioa.expense.companyName', required: true, width: 160 },
        {
          name: 'expense_type',
          labelKey: 'app.kuaioa.expense.expenseType',
          width: 100,
          required: true,
          type: 'select',
          options: expenseTypeOptions,
        },
        { name: 'payee', labelKey: 'app.kuaioa.expense.payee', required: true, width: 100 },
        {
          name: 'total_amount',
          labelKey: 'app.kuaioa.expense.totalAmount',
          width: 110,
          hideInForm: true,
          type: 'number' as const,
        },
        { name: 'department_name', labelKey: 'app.kuaioa.common.department', width: 120 },
        { name: 'applicant_name', labelKey: 'app.kuaioa.common.applicant', width: 100 },
        { name: 'status', labelKey: 'common.status', width: 100 },
        { name: 'attachment_uuids', labelKey: 'app.kuaioa.expense.vouchers', hideInTable: true, hideInDetail: true, hideInForm: true },
        { name: 'lines', labelKey: 'app.kuaioa.expense.lines', hideInTable: true, hideInDetail: true, hideInForm: true },
        { name: 'notes', labelKey: 'common.remark', hideInTable: true, type: 'textarea' },
      ]}
      listFn={listExpenseRequests}
      createFn={createExpenseRequest}
      updateFn={updateExpenseRequest}
      deleteFn={deleteExpenseRequest}
      renderModalBody={(form) => (
        <ExpenseModalBody form={form} />
      )}
      renderDetailBody={(record) => {
        const lines = Array.isArray(record.lines) ? (record.lines as ExpenseLineRow[]) : [];
        return (
          <>
            <Table<ExpenseLineRow>
              size="small"
              rowKey={(_, index) => String(index)}
              pagination={false}
              dataSource={lines}
              columns={[
                {
                  title: t('app.kuaioa.expense.department'),
                  dataIndex: 'department_name',
                  width: 200,
                  render: (value: string | null) => value || '-',
                },
                { title: t('app.kuaioa.expense.content'), dataIndex: 'content' },
                {
                  title: t('app.kuaioa.expense.amount'),
                  dataIndex: 'amount',
                  width: 140,
                  align: 'right',
                  render: (value: string | number) => `${value} ${t('app.kuaioa.expense.yuan')}`,
                },
              ]}
            />
            <div style={{ marginTop: 8 }}>
              <span style={{ marginRight: 12 }}>{t('app.kuaioa.expense.vouchers')}:</span>
              <VoucherLinks uuids={record.attachment_uuids} />
            </div>
          </>
        );
      }}
      detailBodyTitleKey="app.kuaioa.expense.lines"
    />
  );
};

export default ExpensePage;

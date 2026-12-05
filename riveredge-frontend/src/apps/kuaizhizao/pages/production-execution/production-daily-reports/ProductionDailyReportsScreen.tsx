/**
 * 生产日报录入（R-13）：列表与新建/编辑（已提交为只读详情）页签共用同一实现
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useLocation, useNavigate } from 'react-router-dom';
import type { ActionType, ProColumns, ProFormInstance } from '@ant-design/pro-components';
import {
  ProForm,
  ProFormDatePicker,
  ProFormDependency,
  ProFormSelect,
  ProFormText,
  ProFormTextArea,
  ProFormDigit,
} from '@ant-design/pro-components';
import { App, Button, Space, Spin, Typography } from 'antd';
import { ArrowLeftOutlined } from '@ant-design/icons';
import dayjs from 'dayjs';
import { UniTable } from '../../../../../components/uni-table';
import {
  UniTableStackedPrimaryCell,
  UNI_TABLE_STACKED_PRIMARY_COLUMN_DEFAULTS,
} from '../../../../../components/uni-table/stackedPrimaryColumn';
import { rowActionKind } from '../../../../../components/uni-action';
import {
  DOCUMENT_DETAIL_PAGE_TITLE_STYLE,
  DocumentFormPageHeaderActions,
  DocumentFormPageLayout,
  ListPageTemplate,
} from '../../../../../components/layout-templates';
import { useLeaveFormTab } from '../../../../../components/uni-tabs/navigateClosingTab';
import { useSubmitShortcut } from '../../../../../hooks/useSubmitShortcut';
import { useResourcePermissions } from '../../../../../hooks/useResourcePermissions';
import { getApiErrorMessage } from '../../../../../utils/errorHandler';
import { pickListSearchKeyword, pickSearchString } from '../../../../../utils/tableQueryKey';
import { StatusTag } from '../../../../../constants/statusBadges';
import { buildDocumentAuditColumns } from '../../shared/documentAuditColumns';
import {
  alignProColumns,
  GLOBAL_DOC_LIST_FIELD_RANK,
} from '../../sales-management/shared/documentFieldAlignment';
import {
  productionDailyReportApi,
  productionDailyTemplateApi,
  type ProductionDailyFieldDef,
  type ProductionDailyReport,
  type ProductionDailyTemplate,
} from '../../../services/production-daily';
import {
  PRODUCTION_DAILY_REPORT_LIST_PATH,
  productionDailyReportCreatePath,
  productionDailyReportEditPath,
} from './productionDailyReportPaths';

const RESOURCE = 'kuaizhizao:production-daily';

const ProductionDailyReportsPage: React.FC = () => {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const navigate = useNavigate();
  const location = useLocation();
  const editRouteMatch = location.pathname.match(/\/production-daily-reports\/(\d+)\/edit$/);
  const editRouteId = editRouteMatch ? Number(editRouteMatch[1]) : null;
  const isEditPage =
    editRouteId != null && Number.isFinite(editRouteId) && editRouteId > 0;
  const isCreatePage = location.pathname.endsWith('/production-daily-reports/new');
  const isFormPage = isCreatePage || isEditPage;
  const leaveReportFormPage = useLeaveFormTab(PRODUCTION_DAILY_REPORT_LIST_PATH);
  const formPageInitRef = useRef<string | null>(null);
  const perms = useResourcePermissions(RESOURCE);
  const actionRef = useRef<ActionType>();
  const formRef = useRef<ProFormInstance>();
  const tableRowsRef = useRef<ProductionDailyReport[]>([]);
  const [templates, setTemplates] = useState<ProductionDailyTemplate[]>([]);
  const [templatesLoaded, setTemplatesLoaded] = useState(false);
  // 动态字段按所选模板派生：模板晚于日报到达时字段不会丢
  const [selectedTemplateId, setSelectedTemplateId] = useState<number | undefined>();
  const [formPageLoading, setFormPageLoading] = useState(false);
  const [formSubmitting, setFormSubmitting] = useState(false);
  const [editingForForm, setEditingForForm] = useState<ProductionDailyReport | null>(null);

  useEffect(() => {
    void (async () => {
      try {
        const res = await productionDailyTemplateApi.list({ active_only: true });
        setTemplates(res.items);
      } catch (error) {
        setTemplates([]);
        message.error(getApiErrorMessage(error, t('common.loadFailed')));
      } finally {
        setTemplatesLoaded(true);
      }
    })();
  }, [message, t]);

  const templateOptions = useMemo(
    () => templates.map((tpl) => ({ label: tpl.template_name, value: tpl.id })),
    [templates],
  );

  const activeSchema = useMemo<ProductionDailyFieldDef[]>(
    () => templates.find((x) => x.id === selectedTemplateId)?.field_schema ?? [],
    [selectedTemplateId, templates],
  );

  const handleCreate = useCallback(() => {
    navigate(productionDailyReportCreatePath());
  }, [navigate]);

  useEffect(() => {
    if (!isFormPage) {
      formPageInitRef.current = null;
      setEditingForForm(null);
      return;
    }
    if (isCreatePage) {
      // 默认日报类型取第一个启用模板，须等模板加载完再灌初值
      if (!templatesLoaded) return;
      const initKey = `create-${location.key}`;
      if (formPageInitRef.current === initKey) return;
      formPageInitRef.current = initKey;
      setEditingForForm(null);
      const first = templates[0];
      setSelectedTemplateId(first?.id);
      formRef.current?.resetFields();
      formRef.current?.setFieldsValue({
        template_id: first?.id,
        report_date: dayjs(),
        field_values: {},
      });
      return;
    }
    if (!isEditPage || editRouteId == null) return;
    const initKey = `edit-${editRouteId}`;
    if (formPageInitRef.current === initKey) return;
    formPageInitRef.current = initKey;
    setFormPageLoading(true);
    void productionDailyReportApi
      .get(editRouteId)
      .then((row) => {
        setEditingForForm(row);
        setSelectedTemplateId(row.template_id);
        formRef.current?.setFieldsValue({
          ...row,
          report_date: row.report_date ? dayjs(row.report_date) : undefined,
          field_values: row.field_values || {},
        });
      })
      .catch((error: unknown) => {
        message.error(getApiErrorMessage(error, t('common.loadFailed')));
        leaveReportFormPage();
      })
      .finally(() => setFormPageLoading(false));
  }, [
    editRouteId,
    isCreatePage,
    isEditPage,
    isFormPage,
    leaveReportFormPage,
    location.key,
    message,
    t,
    templates,
    templatesLoaded,
  ]);

  const columns = useMemo<ProColumns<ProductionDailyReport>[]>(
    () =>
      alignProColumns(
        [
          {
            title: t('app.kuaizhizao.productionDaily.reportCode'),
            dataIndex: 'code',
            width: 150,
            ...UNI_TABLE_STACKED_PRIMARY_COLUMN_DEFAULTS,
            render: (_, record) => (
              <UniTableStackedPrimaryCell
                primary={record.template_name}
                secondary={record.code}
              />
            ),
          },
          {
            title: t('app.kuaizhizao.productionDaily.reportDate'),
            dataIndex: 'report_date',
            valueType: 'date',
            width: 120,
          },
          {
            title: t('app.kuaizhizao.productionDaily.teamName'),
            dataIndex: 'team_name',
            width: 120,
            ellipsis: true,
          },
          {
            title: t('app.kuaizhizao.productionDaily.templateName'),
            dataIndex: 'template_name',
            width: 140,
            ellipsis: true,
            hideInTable: true,
          },
          {
            title: t('common.status'),
            dataIndex: 'status',
            key: 'lifecycle',
            fixed: 'right',
            width: 100,
            render: (_, record) => (
              <StatusTag color={record.status === 'submitted' ? 'success' : 'default'}>
                {record.status === 'submitted'
                  ? t('app.kuaizhizao.productionDaily.status.submitted')
                  : t('app.kuaizhizao.productionDaily.status.draft')}
              </StatusTag>
            ),
          },
          ...buildDocumentAuditColumns(t),
          {
            title: t('common.action'),
            valueType: 'option',
            fixed: 'right',
            render: (_, record) => {
              const openPage = () => navigate(productionDailyReportEditPath(record.id));
              const actions =
                record.status === 'draft' && perms.canUpdate
                  ? [
                      <Button key="edit" {...rowActionKind('update')} onClick={openPage} />,
                    ]
                  : [
                      <Button key="read" {...rowActionKind('read')} onClick={openPage} />,
                    ];
              if (record.status === 'draft' && perms.canUpdate) {
                actions.push(
                  <Button
                    key="submit"
                    {...rowActionKind('submit')}
                    onClick={async () => {
                      try {
                        await productionDailyReportApi.submit(record.id);
                        message.success(t('common.success'));
                        actionRef.current?.reload();
                      } catch (error) {
                        message.error(getApiErrorMessage(error, t('common.failed')));
                      }
                    }}
                  />,
                );
              }
              return actions;
            },
          },
        ],
        GLOBAL_DOC_LIST_FIELD_RANK,
      ),
    [navigate, perms.canUpdate, t],
  );

  const submittedLocked = editingForForm?.status === 'submitted';

  const handleSubmit = async (values: Record<string, unknown>) => {
    const payload = {
      template_id: values.template_id,
      report_date: values.report_date
        ? dayjs(values.report_date as string).format('YYYY-MM-DD')
        : undefined,
      team_name: values.team_name,
      shift_name: values.shift_name,
      workshop_name: values.workshop_name,
      plant_name: values.plant_name,
      field_values: values.field_values || {},
      remarks: values.remarks,
      submit: false,
    };
    try {
      setFormSubmitting(true);
      if (isEditPage && editingForForm) {
        await productionDailyReportApi.update(editingForForm.id, payload);
      } else {
        await productionDailyReportApi.create(payload);
      }
      message.success(t('common.saveSuccess'));
      leaveReportFormPage();
      actionRef.current?.reload();
    } catch (error) {
      message.error(getApiErrorMessage(error, t('common.saveFailed')));
    } finally {
      setFormSubmitting(false);
    }
  };

  useSubmitShortcut(
    () => void formRef.current?.submit?.(),
    isFormPage && !submittedLocked,
  );

  const renderDynamicFields = () =>
    activeSchema.map((field) => {
      const name = ['field_values', field.key];
      const label = field.label;
      const required = !!field.required && !submittedLocked;
      if (field.type === 'number') {
        return (
          <ProFormDigit
            key={field.key}
            name={name}
            label={label}
            rules={required ? [{ required: true }] : undefined}
            colProps={{ span: 12 }}
            disabled={submittedLocked}
          />
        );
      }
      if (field.type === 'textarea') {
        return (
          <ProFormTextArea
            key={field.key}
            name={name}
            label={label}
            rules={required ? [{ required: true }] : undefined}
            colProps={{ span: 24 }}
            disabled={submittedLocked}
          />
        );
      }
      if (field.type === 'select') {
        return (
          <ProFormSelect
            key={field.key}
            name={name}
            label={label}
            rules={required ? [{ required: true }] : undefined}
            options={(field.options || []).map((o) => ({ label: o, value: o }))}
            colProps={{ span: 12 }}
            disabled={submittedLocked}
          />
        );
      }
      return (
        <ProFormText
          key={field.key}
          name={name}
          label={label}
          rules={required ? [{ required: true }] : undefined}
          colProps={{ span: 12 }}
          disabled={submittedLocked}
        />
      );
    });

  if (isFormPage) {
    return (
      <DocumentFormPageLayout
        header={
          <>
            <Space align="center" size={8}>
              <Button
                type="text"
                icon={<ArrowLeftOutlined />}
                aria-label={t('common.back')}
                onClick={leaveReportFormPage}
              />
              <Typography.Title level={4} style={DOCUMENT_DETAIL_PAGE_TITLE_STYLE}>
                {isCreatePage
                  ? t('app.kuaizhizao.menu.production-execution.production-daily-reports.new')
                  : submittedLocked
                    ? t('app.kuaizhizao.productionDaily.detailTitle')
                    : t('app.kuaizhizao.menu.production-execution.production-daily-reports.edit')}
              </Typography.Title>
            </Space>
            {submittedLocked ? null : (
              <DocumentFormPageHeaderActions
                onCancel={leaveReportFormPage}
                onSaveDraft={() => void formRef.current?.submit?.()}
                onPrimarySubmit={() => void formRef.current?.submit?.()}
                isCreatePage={isCreatePage}
                showSaveDraft={false}
                showCommitSubmit={false}
                canSubmitAfterSave={false}
                primaryLoading={formPageLoading || formSubmitting}
              />
            )}
          </>
        }
      >
        <Spin spinning={formPageLoading || formSubmitting}>
          <div className="form-modal-content-inner">
            <ProForm
              formRef={formRef}
              grid
              layout="vertical"
              submitter={false}
              onFinish={handleSubmit}
              onFinishFailed={({ errorFields }) => {
                const first = errorFields?.[0];
                const errText = first?.errors?.filter(Boolean)[0];
                message.error(
                  errText || t('components.layoutTemplates.formModal.checkFormHint'),
                );
              }}
              scrollToFirstError={{ behavior: 'smooth', block: 'center' }}
            >
              <ProFormSelect
                name="template_id"
                label={t('app.kuaizhizao.productionDaily.templateName')}
                options={templateOptions}
                rules={[{ required: true }]}
                disabled={!!editingForForm}
                colProps={{ span: 12 }}
                fieldProps={{
                  onChange: (value: number) => {
                    setSelectedTemplateId(value);
                  },
                }}
              />
              <ProFormDatePicker
                name="report_date"
                label={t('app.kuaizhizao.productionDaily.reportDate')}
                rules={[{ required: true }]}
                colProps={{ span: 12 }}
                disabled={submittedLocked}
              />
              <ProFormText
                name="team_name"
                label={t('app.kuaizhizao.productionDaily.teamName')}
                colProps={{ span: 12 }}
                disabled={submittedLocked}
              />
              <ProFormText
                name="shift_name"
                label={t('app.kuaizhizao.productionDaily.shiftName')}
                colProps={{ span: 12 }}
                disabled={submittedLocked}
              />
              <ProFormText
                name="workshop_name"
                label={t('app.kuaizhizao.productionDaily.workshopName')}
                colProps={{ span: 12 }}
                disabled={submittedLocked}
              />
              <ProFormText
                name="plant_name"
                label={t('app.kuaizhizao.productionDaily.plantName')}
                colProps={{ span: 12 }}
                disabled={submittedLocked}
              />
              <ProFormDependency name={['template_id']}>
                {() => <>{renderDynamicFields()}</>}
              </ProFormDependency>
              <ProFormTextArea
                name="remarks"
                label={t('common.remark')}
                colProps={{ span: 24 }}
                disabled={submittedLocked}
              />
            </ProForm>
          </div>
        </Spin>
      </DocumentFormPageLayout>
    );
  }

  return (
    <ListPageTemplate>
      <UniTable<ProductionDailyReport>
        actionRef={actionRef}
        rowKey="id"
        headerTitle={t('app.kuaizhizao.menu.production-execution.production-daily-reports')}
        permissionResource={RESOURCE}
        columnPersistenceId="apps.kuaizhizao.production-daily-report.list-v2"
        showAdvancedSearch
        columns={columns}
        onTableDataChange={(rows) => {
          tableRowsRef.current = rows;
        }}
        toolBarRender={() => [
          perms.canCreate ? (
            <Button key="create" type="primary" onClick={handleCreate}>
              {t('app.kuaizhizao.productionDaily.createReportButton')}
            </Button>
          ) : null,
        ]}
        skipFuzzyPinyinClientFilter
        request={async (params, _sort, _filter, searchFormValues) => {
          const res = await productionDailyReportApi.list({
            keyword: pickListSearchKeyword(searchFormValues),
            template_code: pickSearchString(searchFormValues, 'template_code'),
            team_name: pickSearchString(searchFormValues, 'team_name'),
            skip: ((params.current || 1) - 1) * (params.pageSize || 20),
            limit: params.pageSize || 20,
          });
          return { data: res.items, success: true, total: res.total };
        }}
        rowActionKind={rowActionKind}
      />
    </ListPageTemplate>
  );
};

export default ProductionDailyReportsPage;

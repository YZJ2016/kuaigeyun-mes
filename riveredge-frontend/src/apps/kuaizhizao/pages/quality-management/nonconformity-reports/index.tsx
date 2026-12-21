import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ActionType,
  ProColumns,
  ProForm,
  ProFormDatePicker,
  ProFormInstance,
  ProFormItem,
  ProFormSelect,
  ProFormText,
  ProFormTextArea,
} from '@ant-design/pro-components';
import { App, Button, Col, Empty, Row, Space, Spin, Tooltip, Typography } from 'antd';
import { ArrowLeftOutlined, PlusOutlined } from '@ant-design/icons';
import { useTranslation } from 'react-i18next';
import { useLocation, useNavigate } from 'react-router-dom';
import CodeField from '../../../../../components/code-field';
import { UniTable } from '../../../../../components/uni-table';
import { rowActionKind } from '../../../../../components/uni-action';
import {
  DOCUMENT_DETAIL_PAGE_TITLE_STYLE,
  DocumentFormPageHeaderActions,
  DocumentFormPageLayout,
  ListPageTemplate,
} from '../../../../../components/layout-templates';
import { useLeaveFormTab } from '../../../../../components/uni-tabs/navigateClosingTab';
import { useSubmitShortcut } from '../../../../../hooks/useSubmitShortcut';
import PermissionGuard from '../../../../../components/permission/PermissionGuard';
import { useResourcePermissions } from '../../../../../hooks/useResourcePermissions';
import { useNewShortcut } from '../../../../../hooks/useNewShortcut';
import { alignProColumns, GLOBAL_DOC_LIST_FIELD_RANK } from '../../sales-management/shared/documentFieldAlignment';
import { formatBusinessDateOnly } from '../../../../../utils/format';
import { renderDocumentStatusTag } from '../../../../../utils/documentLifecycleStatusTag';
import { MarkerTag } from '../../../../../constants/statusBadges';
import { pickListSearchKeyword, pickSearchString } from '../../../../../utils/tableQueryKey';
import { qualityQmsApi, QmsNonconformityReport } from '../../../services/quality-qms';
import QmsClauseSelect from '../qms/QmsClauseSelect';
import {
  QMS_NC_SEVERITY_OPTIONS,
  QMS_NC_SOURCE_OPTIONS,
  QMS_NC_STATUS_OPTIONS,
} from '../qms/qmsMeta';
import {
  NONCONFORMITY_REPORT_LIST_PATH,
  nonconformityReportCreatePath,
  nonconformityReportEditPath,
  parseNcSourceSeed,
} from './nonconformityReportPaths';

const RESOURCE = 'kuaizhizao:quality-management-nonconformity-reports';

const NonconformityReportsPage: React.FC = () => {
  const { t } = useTranslation();
  const { message: messageApi } = App.useApp();
  const navigate = useNavigate();
  const location = useLocation();
  const editRouteMatch = location.pathname.match(/\/nonconformity-reports\/(\d+)\/edit$/);
  const editRouteId = editRouteMatch ? Number(editRouteMatch[1]) : null;
  const isEditPage =
    editRouteId != null && Number.isFinite(editRouteId) && editRouteId > 0;
  const isCreatePage = location.pathname.endsWith('/nonconformity-reports/new');
  const isFormPage = isCreatePage || isEditPage;
  const leaveNcReportFormPage = useLeaveFormTab(NONCONFORMITY_REPORT_LIST_PATH);
  const formPageInitRef = useRef<string | null>(null);
  const actionRef = useRef<ActionType>(null);
  const formRef = useRef<ProFormInstance>();
  const tableRowsRef = useRef<QmsNonconformityReport[]>([]);
  const [formPageLoading, setFormPageLoading] = useState(false);
  const [formSubmitting, setFormSubmitting] = useState(false);
  const [editingForForm, setEditingForForm] = useState<QmsNonconformityReport | null>(null);
  const { canCreate, canUpdate, canDelete, canAction } = useResourcePermissions(RESOURCE);
  const { canCreate: canCreateCa } = useResourcePermissions(
    'kuaizhizao:quality-management-corrective-actions',
  );
  const canClose = !!canAction?.('close');

  const statusEnum = useMemo(
    () => Object.fromEntries(QMS_NC_STATUS_OPTIONS.map((o) => [o.value, { text: t(o.labelKey) }])),
    [t],
  );
  const severityEnum = useMemo(
    () => Object.fromEntries(QMS_NC_SEVERITY_OPTIONS.map((o) => [o.value, { text: t(o.labelKey) }])),
    [t],
  );
  const sourceEnum = useMemo(
    () => Object.fromEntries(QMS_NC_SOURCE_OPTIONS.map((o) => [o.value, { text: t(o.labelKey) }])),
    [t],
  );

  const handleCreate = useCallback(() => {
    navigate(nonconformityReportCreatePath());
  }, [navigate]);
  useNewShortcut(isFormPage || !canCreate ? undefined : handleCreate);

  useEffect(() => {
    if (!isFormPage) {
      formPageInitRef.current = null;
      setEditingForForm(null);
      return;
    }
    if (isCreatePage) {
      const initKey = `create-${location.key}`;
      if (formPageInitRef.current === initKey) return;
      formPageInitRef.current = initKey;
      setEditingForForm(null);
      const seed = parseNcSourceSeed(location.search);
      formRef.current?.resetFields();
      // 来源单据 ID 不是表单项：带来源开出时由提交逻辑按地址栏补上
      formRef.current?.setFieldsValue({
        status: 'open',
        severity: 'general',
        source_type: seed?.sourceType ?? 'internal_audit',
        ...(seed?.sourceCode ? { source_code: seed.sourceCode } : {}),
      });
      return;
    }
    if (!isEditPage || editRouteId == null) return;
    const initKey = `edit-${editRouteId}`;
    if (formPageInitRef.current === initKey) return;
    formPageInitRef.current = initKey;
    setFormPageLoading(true);
    void qualityQmsApi.nonconformityReports
      .get(editRouteId)
      .then((detail) => {
        setEditingForForm(detail);
        formRef.current?.setFieldsValue(detail);
      })
      .catch((e: { message?: string }) => {
        messageApi.error(e?.message || t('common.loadFailed'));
        leaveNcReportFormPage();
      })
      .finally(() => setFormPageLoading(false));
  }, [
    editRouteId,
    isCreatePage,
    isEditPage,
    isFormPage,
    leaveNcReportFormPage,
    location.key,
    location.search,
    messageApi,
    t,
  ]);

  const columns: ProColumns<QmsNonconformityReport>[] = useMemo(
    () =>
      alignProColumns(
        [
          {
            title: t('app.kuaizhizao.quality.qms.ncReportCode'),
            dataIndex: 'report_code',
            width: 140,
            minWidth: 140,
            uniTableKeepWidth: true,
            resizable: false,
            copyable: true,
            hideInSearch: true,
          },
          {
            title: t('app.kuaizhizao.quality.qms.ncFact'),
            dataIndex: 'fact',
            minWidth: 220,
            uniTablePrimaryFlex: true,
            uniTableRemainderFlex: true,
            resizable: false,
            ellipsis: true,
            hideInSearch: true,
          },
          {
            title: t('app.kuaizhizao.quality.qms.keyword'),
            dataIndex: 'keyword',
            hideInTable: true,
          },
          {
            title: t('app.kuaizhizao.quality.qms.ncSource.label'),
            dataIndex: 'source_type',
            width: 110,
            minWidth: 110,
            uniTableKeepWidth: true,
            resizable: false,
            valueEnum: sourceEnum,
          },
          {
            title: t('app.kuaizhizao.quality.qms.ncSource.code'),
            dataIndex: 'source_code',
            width: 140,
            minWidth: 140,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
          },
          {
            title: t('app.kuaizhizao.quality.qms.clauseLabel'),
            dataIndex: 'clause_label',
            width: 140,
            minWidth: 140,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
            ellipsis: true,
            render: (_, row) => row.clause_label || '-',
          },
          {
            title: t('app.kuaizhizao.quality.qms.ncSeverity.label'),
            dataIndex: 'severity',
            width: 88,
            minWidth: 88,
            uniTableKeepWidth: true,
            resizable: false,
            valueEnum: severityEnum,
            render: (_, row) => (
              <MarkerTag color={row.severity === 'severe' ? 'error' : 'default'}>
                {severityEnum[row.severity]?.text || row.severity}
              </MarkerTag>
            ),
          },
          {
            title: t('app.kuaizhizao.quality.qms.ncDueOn'),
            dataIndex: 'due_on',
            width: 120,
            minWidth: 120,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
            render: (_, row) => formatBusinessDateOnly(row.due_on) || '-',
          },
          {
            title: t('common.status'),
            key: 'lifecycle',
            dataIndex: 'status',
            fixed: 'right',
            valueEnum: statusEnum,
            render: (_, row) =>
              renderDocumentStatusTag(
                statusEnum[row.status]?.text || row.status || '-',
                row.status || undefined,
              ),
          },
          {
            title: t('common.actions'),
            key: 'option',
            fixed: 'right',
            hideInSearch: true,
            render: (_, row) => [
              canUpdate ? (
                <Button
                  key="edit"
                  {...rowActionKind('update')}
                  onClick={() => navigate(nonconformityReportEditPath(row.id))}
                />
              ) : null,
              canCreateCa &&
              row.status !== 'closed' &&
              row.severity !== 'observation' &&
              !row.capa_code ? (
                <Button
                  key="gen-ca"
                  type="link"
                  size="small"
                  onClick={async () => {
                    try {
                      await qualityQmsApi.correctiveActions.fromSource({
                        source_type: 'nonconformity_report',
                        source_id: row.id,
                        problem_summary: row.fact,
                        cause: row.cause || undefined,
                        correction: row.correction || undefined,
                        due_on: row.due_on || undefined,
                      });
                      messageApi.success(t('app.kuaizhizao.quality.qms.messages.caCreatedFromSource'));
                      actionRef.current?.reload();
                    } catch (e: any) {
                      messageApi.error(e?.message || t('common.saveFailed'));
                    }
                  }}
                >
                  {t('app.kuaizhizao.quality.qms.actions.generateCa')}
                </Button>
              ) : null,
              canClose && row.status !== 'closed' ? (
                <Button
                  key="close"
                  {...rowActionKind('close')}
                  onClick={async () => {
                    if (!row.verification_conclusion) {
                      messageApi.warning(t('app.kuaizhizao.quality.qms.messages.ncCloseNeedVerify'));
                      navigate(nonconformityReportEditPath(row.id));
                      return;
                    }
                    if (
                      (row.severity === 'severe' || row.severity === 'general') &&
                      !row.capa_code
                    ) {
                      messageApi.warning(t('app.kuaizhizao.quality.qms.messages.ncCloseNeedCa'));
                      return;
                    }
                    await qualityQmsApi.nonconformityReports.close(row.id, {
                      verification_conclusion: row.verification_conclusion,
                      verifier_name: row.verifier_name,
                      verified_on: row.verified_on,
                    });
                    messageApi.success(t('app.kuaizhizao.quality.qms.messages.ncClosed'));
                    actionRef.current?.reload();
                  }}
                >
                  {t('app.kuaizhizao.quality.qms.actions.closeNc')}
                </Button>
              ) : null,
            ],
          },
        ],
        GLOBAL_DOC_LIST_FIELD_RANK,
      ),
    [
      canClose,
      canCreateCa,
      canUpdate,
      messageApi,
      navigate,
      severityEnum,
      sourceEnum,
      statusEnum,
      t,
    ],
  );

  const handleSubmit = async (values: Record<string, unknown>) => {
    try {
      setFormSubmitting(true);
      const payload = { ...values };
      const seed = isCreatePage ? parseNcSourceSeed(location.search) : null;
      if (seed) {
        // 从别的单据开出：来源与初始状态以地址栏为准（与原开出弹窗一致）
        Object.assign(payload, {
          source_type: seed.sourceType,
          source_id: seed.sourceId,
          source_code: seed.sourceCode,
          status: 'open',
        });
      }
      if (isEditPage && editingForForm?.id) {
        const locked =
          editingForForm.source_type === 'internal_audit' &&
          editingForForm.checklist_item_id != null;
        if (locked) {
          delete payload.source_type;
          delete payload.source_id;
          delete payload.source_code;
          delete payload.clause_id;
        }
        if (payload.status === 'closed') {
          await qualityQmsApi.nonconformityReports.close(editingForForm.id, payload);
        } else {
          await qualityQmsApi.nonconformityReports.update(editingForForm.id, payload);
        }
      } else {
        await qualityQmsApi.nonconformityReports.create(payload);
      }
      messageApi.success(t('common.saveSuccess'));
      leaveNcReportFormPage();
      actionRef.current?.reload();
    } catch (e: any) {
      messageApi.error(e?.message || t('common.saveFailed'));
    } finally {
      setFormSubmitting(false);
    }
  };

  useSubmitShortcut(() => void formRef.current?.submit?.(), isFormPage);

  const ncReportFormPageHeader = (
    <>
      <Space align="center" size={8}>
        <Button
          type="text"
          icon={<ArrowLeftOutlined />}
          aria-label={t('common.back')}
          onClick={leaveNcReportFormPage}
        />
        <Typography.Title level={4} style={DOCUMENT_DETAIL_PAGE_TITLE_STYLE}>
          {isCreatePage
            ? t('app.kuaizhizao.menu.quality-management.nonconformity-reports.new')
            : t('app.kuaizhizao.menu.quality-management.nonconformity-reports.edit')}
        </Typography.Title>
      </Space>
      <DocumentFormPageHeaderActions
        onCancel={leaveNcReportFormPage}
        onSaveDraft={() => void formRef.current?.submit?.()}
        onPrimarySubmit={() => void formRef.current?.submit?.()}
        isCreatePage={isCreatePage}
        showSaveDraft={false}
        showCommitSubmit={false}
        canSubmitAfterSave={false}
        primaryLoading={formPageLoading || formSubmitting}
      />
    </>
  );

  const ncReportFormFields = (
    <Row gutter={16}>
      <Col span={8}>
        <CodeField
          name="report_code"
          label={t('app.kuaizhizao.quality.qms.ncReportCode')}
          pageCode="kuaizhizao-quality-nonconformity-report"
          documentId={editingForForm?.id}
          autoGenerateOnCreate={isCreatePage}
        />
      </Col>
      <Col span={8}>
        <ProFormSelect
          name="source_type"
          label={t('app.kuaizhizao.quality.qms.ncSource.label')}
          options={QMS_NC_SOURCE_OPTIONS.map((o) => ({ value: o.value, label: t(o.labelKey) }))}
          rules={[{ required: true }]}
          disabled={!!editingForForm?.checklist_item_id}
        />
      </Col>
      <Col span={8}>
        <ProFormText
          name="source_code"
          label={t('app.kuaizhizao.quality.qms.ncSource.code')}
          disabled={!!editingForForm?.checklist_item_id}
        />
      </Col>
      <Col span={8}>
        <ProFormSelect
          name="severity"
          label={t('app.kuaizhizao.quality.qms.ncSeverity.label')}
          options={QMS_NC_SEVERITY_OPTIONS.map((o) => ({ value: o.value, label: t(o.labelKey) }))}
          rules={[{ required: true }]}
        />
      </Col>
      <Col span={8}>
        <ProFormSelect
          name="status"
          label={t('common.status')}
          options={QMS_NC_STATUS_OPTIONS.map((o) => ({ value: o.value, label: t(o.labelKey) }))}
          rules={[{ required: true }]}
        />
      </Col>
      <Col span={8}>
        <ProFormText name="responsible_dept" label={t('app.kuaizhizao.quality.qms.ncResponsibleDept')} />
      </Col>
      <Col span={12}>
        <ProFormItem name="clause_id" label={t('app.kuaizhizao.quality.qms.clauseLabel')}>
          <QmsClauseSelect disabled={!!editingForForm?.checklist_item_id} />
        </ProFormItem>
      </Col>
      <Col span={12}>
        <ProFormDatePicker name="due_on" label={t('app.kuaizhizao.quality.qms.ncDueOn')} />
      </Col>
      <Col span={24}>
        <ProFormTextArea
          name="fact"
          label={t('app.kuaizhizao.quality.qms.ncFact')}
          rules={[{ required: true }]}
          fieldProps={{ rows: 3 }}
        />
      </Col>
      <Col span={24}>
        <ProFormTextArea name="cause" label={t('app.kuaizhizao.quality.qms.ncCause')} fieldProps={{ rows: 2 }} />
      </Col>
      <Col span={24}>
        <ProFormTextArea
          name="correction"
          label={t('app.kuaizhizao.quality.qms.ncCorrection')}
          fieldProps={{ rows: 2 }}
        />
      </Col>
      <Col span={24}>
        <ProFormTextArea
          name="corrective_action"
          label={t('app.kuaizhizao.quality.qms.ncCorrectiveAction')}
          fieldProps={{ rows: 2 }}
        />
      </Col>
      <Col span={8}>
        <ProFormText name="verifier_name" label={t('app.kuaizhizao.quality.qms.ncVerifier')} />
      </Col>
      <Col span={8}>
        <ProFormDatePicker name="verified_on" label={t('app.kuaizhizao.quality.qms.ncVerifiedOn')} />
      </Col>
      <Col span={24}>
        <ProFormTextArea
          name="verification_conclusion"
          label={t('app.kuaizhizao.quality.qms.ncVerificationConclusion')}
          fieldProps={{ rows: 2 }}
        />
      </Col>
      <Col span={12}>
        <ProFormText
          name="capa_code"
          label={t('app.kuaizhizao.quality.qms.ncCapaCode')}
          disabled
        />
      </Col>
      <Col span={24}>
        <ProFormTextArea name="remarks" label={t('common.remark')} fieldProps={{ rows: 2 }} />
      </Col>
    </Row>
  );

  if (isFormPage) {
    return (
      <PermissionGuard
        permission="kuaizhizao:quality-management-nonconformity-reports:read"
        fallback={<Empty description={t('app.kuaizhizao.quality.qms.noPermission')} style={{ marginTop: 120 }} />}
      >
        <DocumentFormPageLayout header={ncReportFormPageHeader}>
          <Spin spinning={formPageLoading || formSubmitting}>
            <div className="form-modal-content-inner">
              <ProForm
                formRef={formRef}
                grid={false}
                layout="vertical"
                submitter={false}
                onFinish={handleSubmit}
                onFinishFailed={({ errorFields }) => {
                  const first = errorFields?.[0];
                  const errText = first?.errors?.filter(Boolean)[0];
                  messageApi.error(
                    errText || t('components.layoutTemplates.formModal.checkFormHint'),
                  );
                }}
                scrollToFirstError={{ behavior: 'smooth', block: 'center' }}
              >
                {ncReportFormFields}
              </ProForm>
            </div>
          </Spin>
        </DocumentFormPageLayout>
      </PermissionGuard>
    );
  }

  return (
    <PermissionGuard
      permission="kuaizhizao:quality-management-nonconformity-reports:read"
      fallback={<Empty description={t('app.kuaizhizao.quality.qms.noPermission')} style={{ marginTop: 120 }} />}
    >
      <ListPageTemplate>
        <UniTable<QmsNonconformityReport>
          headerTitle={t('app.kuaizhizao.menu.quality-management.nonconformity-reports')}
          actionRef={actionRef}
          rowKey="id"
          columns={columns}
          showAdvancedSearch
          columnPersistenceId="apps.kuaizhizao.pages.quality-management.nonconformity-reports-width-v1"
          skipFuzzyPinyinClientFilter
          toolBarRender={() =>
            canCreate
              ? [
                  <Tooltip key="add" title={t('common.shortcutNewHover')}>
                    <Button type="primary" icon={<PlusOutlined />} onClick={handleCreate}>
                      {t('app.kuaizhizao.quality.qms.createNcReport')}
                    </Button>
                  </Tooltip>,
                ]
              : []
          }
          enableRowSelection={canDelete}
          showDeleteButton={canDelete}
          deleteButtonText={t('common.delete')}
          onTableDataChange={(rows) => {
            tableRowsRef.current = rows;
          }}
          onDelete={async (keys) => {
            await Promise.all(
              keys.map((key) => qualityQmsApi.nonconformityReports.delete(Number(key))),
            );
            messageApi.success(t('common.batchDeleteSuccess', { count: keys.length }));
            actionRef.current?.reload();
          }}
          request={async (params, _sort, _filter, searchFormValues) => {
            const pageSize = params.pageSize || 20;
            const skip = ((params.current || 1) - 1) * pageSize;
            const res = await qualityQmsApi.nonconformityReports.list({
              skip,
              limit: pageSize,
              keyword: pickListSearchKeyword(searchFormValues),
              status: pickSearchString(searchFormValues, 'status'),
              source_type: pickSearchString(searchFormValues, 'source_type'),
            });
            return { success: true, data: res.items || [], total: res.total || 0 };
          }}
        />
      </ListPageTemplate>
    </PermissionGuard>
  );
};

export default NonconformityReportsPage;

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ActionType,
  ProColumns,
  ProForm,
  ProFormDateTimePicker,
  ProFormDependency,
  ProFormInstance,
  ProFormItem,
  ProFormSelect,
  ProFormText,
  ProFormTextArea,
} from '@ant-design/pro-components';
import { App, Button, Col, Empty, Row, Space, Spin, Typography, Alert } from 'antd';
import { ArrowLeftOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { useLocation, useNavigate } from 'react-router-dom';
import CodeField from '../../../../../components/code-field';
import { UniTable } from '../../../../../components/uni-table';
import { rowActionKind } from '../../../../../components/uni-action';
import {
  DetailDrawerSection,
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
import { withSingleNewShortcutHint } from '../../../../../utils/globalNewShortcut';
import { alignProColumns, GLOBAL_DOC_LIST_FIELD_RANK } from '../../sales-management/shared/documentFieldAlignment';
import { formatDateTimeBySiteSetting } from '../../../../../utils/format';
import { renderDocumentStatusTag } from '../../../../../utils/documentLifecycleStatusTag';
import { pickListSearchKeyword, pickSearchString } from '../../../../../utils/tableQueryKey';
import DocumentAttachmentsField from '../../../components/DocumentAttachmentsField';
import { mapAttachmentsToUploadList, normalizeDocumentAttachments } from '../../../utils/documentAttachments';
import {
  qualityQmsApi,
  QmsInternalAudit,
} from '../../../services/quality-qms';
import QmsFindingLinksField, { mergeFindingLinks, splitFindingLinks } from '../qms/QmsFindingLinksField';
import {
  parseEvidenceLinksText,
  stringifyEvidenceLinks,
  QMS_AUDIT_STATUS_OPTIONS,
} from '../qms/qmsMeta';
import QmsClauseSelect from '../qms/QmsClauseSelect';
import InternalAuditChecklistPanel from './InternalAuditChecklistPanel';
import { buildDocumentListHelpViewConfig, DOCUMENT_LIST_HELP_KEYS } from '../../../../../components/page-help-wiki';
import { useCustomFields } from '../../../../../hooks/useCustomFields';
import { useCustomFieldsForList } from '../../../../../hooks/useCustomFieldsForList';
import { CustomFieldsFormSection } from '../../../../../components/custom-fields';
import {
  INTERNAL_AUDIT_LIST_PATH,
  internalAuditCreatePath,
  internalAuditEditPath,
} from './internalAuditPaths';

const RESOURCE = 'kuaizhizao:quality-management-internal-audits';
const INTERNAL_AUDIT_CUSTOM_FIELD_TABLE = 'apps_kuaizhizao_qms_internal_audits';
const ANNUAL_PLANS_PATH = '/apps/kuaizhizao/quality-management/internal-audit-annual-plans';

const InternalAuditsPage: React.FC = () => {
  const { t } = useTranslation();
  const { message: messageApi } = App.useApp();
  const navigate = useNavigate();
  const location = useLocation();
  const editRouteMatch = location.pathname.match(/\/internal-audits\/(\d+)\/edit$/);
  const editRouteId = editRouteMatch ? Number(editRouteMatch[1]) : null;
  const isEditPage =
    editRouteId != null && Number.isFinite(editRouteId) && editRouteId > 0;
  const isCreatePage = location.pathname.endsWith('/internal-audits/new');
  const isFormPage = isCreatePage || isEditPage;
  const leaveAuditFormPage = useLeaveFormTab(INTERNAL_AUDIT_LIST_PATH);
  const formPageInitRef = useRef<string | null>(null);
  const actionRef = useRef<ActionType>(null);
  const formRef = useRef<ProFormInstance>();
  const tableRowsRef = useRef<QmsInternalAudit[]>([]);
  const [formPageLoading, setFormPageLoading] = useState(false);
  const [formSubmitting, setFormSubmitting] = useState(false);
  const [editingForForm, setEditingForForm] = useState<QmsInternalAudit | null>(null);
  const [findingNcIds, setFindingNcIds] = useState<number[]>([]);
  const [finding8dIds, setFinding8dIds] = useState<number[]>([]);
  const findingLinkCacheRef = useRef(new Map<string, import('../../../services/quality-qms').QmsEvidenceLink>());
  const { canCreate, canUpdate, canDelete, canAction } = useResourcePermissions(RESOURCE);
  const canClose = !!canAction?.('close');

  const {
    customFields: auditFormCustomFields,
    customFieldValues: auditFormCustomFieldValues,
    loadFieldValues: loadAuditFormFieldValues,
    extractFormValues: extractAuditFormValues,
    saveCustomFieldValues: saveAuditCustomFieldValues,
    resetFieldValues: resetAuditFormFieldValues,
  } = useCustomFields({
    tableName: INTERNAL_AUDIT_CUSTOM_FIELD_TABLE,
    loadWhenOpen: true,
    open: isFormPage,
  });

  const {
    customFields: auditListCustomFields,
    generateCustomFieldColumns: generateAuditCustomFieldColumns,
    enrichRecordsWithCustomFields: enrichAuditRecordsWithCustomFields,
  } = useCustomFieldsForList<QmsInternalAudit>({ tableName: INTERNAL_AUDIT_CUSTOM_FIELD_TABLE });

  const statusEnum = useMemo(
    () =>
      Object.fromEntries(QMS_AUDIT_STATUS_OPTIONS.map((o) => [o.value, { text: t(o.labelKey) }])),
    [t],
  );

  const { data: standardsEnvelope } = useQuery({
    queryKey: ['qms-standards'],
    queryFn: () => qualityQmsApi.standards.list({ limit: 200 }),
  });

  const plansQuery = useQuery({
    queryKey: ['qms-internal-audit-annual-plans'],
    queryFn: () => qualityQmsApi.annualPlans.list({ limit: 200 }),
  });
  const plansEnvelope = plansQuery.data;

  const standardValueEnum = useMemo(() => {
    const items = standardsEnvelope?.items ?? [];
    return Object.fromEntries(items.map((s) => [s.id, { text: s.code }]));
  }, [standardsEnvelope?.items]);

  const planOptions = useMemo(
    () =>
      (plansEnvelope?.items ?? []).map((p) => ({
        value: p.id,
        label: `${p.plan_year}${p.lead_auditor ? ` / ${p.lead_auditor}` : ''}`,
      })),
    [plansEnvelope?.items],
  );

  const handleCreate = useCallback(() => {
    if (!(plansEnvelope?.items?.length)) {
      messageApi.warning(t('app.kuaizhizao.quality.qms.annualPlan.requiredFirst'));
      navigate(ANNUAL_PLANS_PATH);
      return;
    }
    navigate(internalAuditCreatePath());
  }, [messageApi, navigate, plansEnvelope?.items, t]);

  useEffect(() => {
    if (!isFormPage) {
      formPageInitRef.current = null;
      setEditingForForm(null);
      return;
    }
    if (isCreatePage) {
      // 默认年度计划取第一条，须等年度计划加载完再灌初值
      if (!plansQuery.isSuccess) return;
      const initKey = `create-${location.key}`;
      if (formPageInitRef.current === initKey) return;
      formPageInitRef.current = initKey;
      setEditingForForm(null);
      resetAuditFormFieldValues();
      formRef.current?.resetFields();
      formRef.current?.setFieldsValue({
        status: 'planned',
        annual_plan_id: plansEnvelope?.items?.[0]?.id,
        training_refs_text: '[]',
        calibration_refs_text: '[]',
        attachments: [],
      });
      setFindingNcIds([]);
      setFinding8dIds([]);
      return;
    }
    if (!isEditPage || editRouteId == null) return;
    const initKey = `edit-${editRouteId}`;
    if (formPageInitRef.current === initKey) return;
    formPageInitRef.current = initKey;
    setFormPageLoading(true);
    void qualityQmsApi.internalAudits
      .get(editRouteId)
      .then(async (row) => {
        const split = splitFindingLinks(row.finding_links);
        const customFormValues = await loadAuditFormFieldValues(row.id);
        setEditingForForm(row);
        setFindingNcIds(split.ncIds);
        setFinding8dIds(split.eightDIds);
        formRef.current?.setFieldsValue({
          ...row,
          training_refs_text: stringifyEvidenceLinks(row.training_refs),
          calibration_refs_text: stringifyEvidenceLinks(row.calibration_refs),
          attachments: mapAttachmentsToUploadList(row.attachments as any),
          ...customFormValues,
        });
      })
      .catch((e: { message?: string }) => {
        messageApi.error(e?.message || t('common.loadFailed'));
        leaveAuditFormPage();
      })
      .finally(() => setFormPageLoading(false));
  }, [
    editRouteId,
    isCreatePage,
    isEditPage,
    isFormPage,
    leaveAuditFormPage,
    loadAuditFormFieldValues,
    location.key,
    messageApi,
    plansEnvelope?.items,
    plansQuery.isSuccess,
    resetAuditFormFieldValues,
    t,
  ]);

  useNewShortcut(isFormPage || !canCreate ? undefined : handleCreate);

  const columns: ProColumns<QmsInternalAudit>[] = useMemo(() => {
    const customFieldColumns = generateAuditCustomFieldColumns();
    return alignProColumns(
        [
          {
            title: t('app.kuaizhizao.quality.qms.auditCode'),
            dataIndex: 'audit_code',
            width: 140,
            minWidth: 140,
            uniTableKeepWidth: true,
            resizable: false,
            copyable: true,
            hideInSearch: true,
          },
          {
            title: t('app.kuaizhizao.quality.qms.title'),
            dataIndex: 'title',
            minWidth: 200,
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
            title: t('app.kuaizhizao.quality.qms.annualPlan.year'),
            dataIndex: 'annual_plan_year',
            width: 88,
            minWidth: 88,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
            render: (_, row) => row.annual_plan_year ?? '-',
          },
          {
            title: t('app.kuaizhizao.quality.qms.applicableStandard'),
            dataIndex: 'standard_id',
            width: 120,
            minWidth: 120,
            uniTableKeepWidth: true,
            resizable: false,
            valueEnum: standardValueEnum,
            render: (_, row) =>
              (row.standard_id != null && standardValueEnum[row.standard_id]?.text) || '-',
          },
          {
            title: t('app.kuaizhizao.quality.qms.leadAuditor'),
            dataIndex: 'lead_auditor',
            width: 100,
            minWidth: 100,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
          },
          {
            title: t('app.kuaizhizao.quality.qms.plannedDate'),
            dataIndex: 'planned_date',
            width: 140,
            minWidth: 140,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
            render: (_, row) => formatDateTimeBySiteSetting(row.planned_date) || '-',
          },
          {
            title: t('app.kuaizhizao.quality.qms.openNcCount'),
            dataIndex: 'open_nc_count',
            width: 96,
            minWidth: 96,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
            render: (_, row) => row.open_nc_count ?? 0,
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
          ...customFieldColumns,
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
                  onClick={() => navigate(internalAuditEditPath(row.id as number))}
                />
              ) : null,
            ],
          },
        ],
        GLOBAL_DOC_LIST_FIELD_RANK,
      );
  }, [
    auditListCustomFields,
    canUpdate,
    generateAuditCustomFieldColumns,
    navigate,
    standardValueEnum,
    statusEnum,
    t,
  ]);

  const handleSubmit = async (values: Record<string, unknown>) => {
    try {
      setFormSubmitting(true);
      const { customData, standardValues } = extractAuditFormValues(values);
      if (standardValues.status === 'closed' && (editingForForm?.open_nc_count || 0) > 0) {
        messageApi.error(
          t('app.kuaizhizao.quality.qms.messages.auditCloseBlocked', {
            count: editingForForm?.open_nc_count,
          }),
        );
        return;
      }
      if (standardValues.status === 'closed' && !canClose && !canUpdate) {
        messageApi.error(t('common.noPermission'));
        return;
      }
      const payload = {
        ...standardValues,
        finding_links: mergeFindingLinks(findingNcIds, finding8dIds, findingLinkCacheRef.current),
        training_refs: parseEvidenceLinksText(standardValues.training_refs_text),
        calibration_refs: parseEvidenceLinksText(standardValues.calibration_refs_text),
        attachments: normalizeDocumentAttachments(standardValues.attachments),
      };
      delete (payload as any).training_refs_text;
      delete (payload as any).calibration_refs_text;
      delete (payload as any).checklist;
      delete (payload as any).findings;
      if (isEditPage && editingForForm?.id) {
        await qualityQmsApi.internalAudits.update(editingForForm.id, payload);
        await saveAuditCustomFieldValues(editingForForm.id, customData);
      } else {
        const created = await qualityQmsApi.internalAudits.create(payload);
        if (created?.id != null) {
          await saveAuditCustomFieldValues(created.id, customData);
        }
      }
      messageApi.success(t('common.saveSuccess'));
      resetAuditFormFieldValues();
      leaveAuditFormPage();
      actionRef.current?.reload();
    } catch (e: any) {
      messageApi.error(e?.message || t('common.saveFailed'));
    } finally {
      setFormSubmitting(false);
    }
  };

  useSubmitShortcut(() => void formRef.current?.submit?.(), isFormPage);

  const auditFormPageHeader = (
    <>
      <Space align="center" size={8}>
        <Button
          type="text"
          icon={<ArrowLeftOutlined />}
          aria-label={t('common.back')}
          onClick={leaveAuditFormPage}
        />
        <Typography.Title level={4} style={DOCUMENT_DETAIL_PAGE_TITLE_STYLE}>
          {isCreatePage
            ? t('app.kuaizhizao.menu.quality-management.internal-audits.new')
            : t('app.kuaizhizao.menu.quality-management.internal-audits.edit')}
        </Typography.Title>
      </Space>
      <DocumentFormPageHeaderActions
        onCancel={leaveAuditFormPage}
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

  if (isFormPage) {
    return (
      <PermissionGuard
        permission="kuaizhizao:quality-management-internal-audits:read"
        fallback={<Empty description={t('app.kuaizhizao.quality.qms.noPermission')} style={{ marginTop: 120 }} />}
      >
        <DocumentFormPageLayout header={auditFormPageHeader}>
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
                <DetailDrawerSection titleAccent title={t('app.uniDetail.sectionBasic')}>
                  <Row gutter={16}>
                    <Col span={8}>
                      <CodeField
                        name="audit_code"
                        label={t('app.kuaizhizao.quality.qms.auditCode')}
                        pageCode="kuaizhizao-quality-internal-audit"
                        documentId={editingForForm?.id}
                        autoGenerateOnCreate={isCreatePage}
                      />
                    </Col>
                    <Col span={8}>
                      <ProFormText name="title" label={t('app.kuaizhizao.quality.qms.title')} rules={[{ required: true }]} />
                    </Col>
                    <Col span={8}>
                      <ProFormSelect
                        name="annual_plan_id"
                        label={t('app.kuaizhizao.quality.qms.annualPlan.label')}
                        options={planOptions}
                        rules={[{ required: true, message: t('app.kuaizhizao.quality.qms.annualPlan.required') }]}
                      />
                    </Col>
                    <Col span={8}>
                      <ProFormSelect
                        name="status"
                        label={t('common.status')}
                        options={QMS_AUDIT_STATUS_OPTIONS.map((o) => ({ value: o.value, label: t(o.labelKey) }))}
                        rules={[{ required: true }]}
                      />
                    </Col>
                    <Col span={8}>
                      <ProFormText name="audit_scope" label={t('app.kuaizhizao.quality.qms.auditScope')} />
                    </Col>
                    <Col span={8}>
                      <ProFormSelect
                        name="standard_id"
                        label={t('app.kuaizhizao.quality.qms.auditStandard')}
                        options={(standardsEnvelope?.items ?? []).map((s) => ({
                          value: s.id,
                          label: `${s.code} ${s.name}`,
                        }))}
                      />
                    </Col>
                    <Col span={16}>
                      <ProFormDependency name={['standard_id']}>
                        {({ standard_id }) => (
                          <ProFormItem name="clause_ids" label={t('app.kuaizhizao.quality.qms.clauseLabel')}>
                            <QmsClauseSelect
                              standardId={standard_id}
                              multiple
                              disabled={!standard_id}
                            />
                          </ProFormItem>
                        )}
                      </ProFormDependency>
                    </Col>
                    <Col span={8}>
                      <ProFormText name="lead_auditor" label={t('app.kuaizhizao.quality.qms.leadAuditor')} />
                    </Col>
                    <Col span={8}>
                      <ProFormDateTimePicker name="planned_date" label={t('app.kuaizhizao.quality.qms.plannedDate')} />
                    </Col>
                    <Col span={8}>
                      <ProFormDateTimePicker name="completed_date" label={t('app.kuaizhizao.quality.qms.completedDate')} />
                    </Col>
                    <Col span={24}>
                      <ProFormTextArea name="audit_team" label={t('app.kuaizhizao.quality.qms.auditTeam')} fieldProps={{ rows: 2 }} />
                    </Col>
                    {editingForForm?.checklist || editingForForm?.findings ? (
                      <Col span={24}>
                        <Alert
                          type="info"
                          showIcon
                          style={{ marginBottom: 8 }}
                          title={t('app.kuaizhizao.quality.qms.checklist.legacyReadonly')}
                        />
                        {editingForForm.checklist ? (
                          <ProFormTextArea
                            name="checklist"
                            label={t('app.kuaizhizao.quality.qms.checklist')}
                            fieldProps={{ rows: 2, readOnly: true }}
                          />
                        ) : null}
                        {editingForForm.findings ? (
                          <ProFormTextArea
                            name="findings"
                            label={t('app.kuaizhizao.quality.qms.findings')}
                            fieldProps={{ rows: 2, readOnly: true }}
                          />
                        ) : null}
                      </Col>
                    ) : null}
                    <Col span={24}>
                      <ProFormTextArea name="conclusion" label={t('app.kuaizhizao.quality.qms.conclusion')} fieldProps={{ rows: 2 }} />
                    </Col>
                    <Col span={24}>
                      <QmsFindingLinksField
                        ncIds={findingNcIds}
                        eightDIds={finding8dIds}
                        onChange={(links) => {
                          const split = splitFindingLinks(links);
                          setFindingNcIds(split.ncIds);
                          setFinding8dIds(split.eightDIds);
                          for (const link of links) {
                            findingLinkCacheRef.current.set(`${link.ref_type}:${link.ref_id}`, link);
                          }
                        }}
                      />
                    </Col>
                    <Col span={24}>
                      <ProFormTextArea
                        name="training_refs_text"
                        label={t('app.kuaizhizao.quality.qms.trainingRefs')}
                        tooltip={t('app.kuaizhizao.quality.qms.crossAppRefsHint')}
                        fieldProps={{ rows: 2 }}
                      />
                    </Col>
                    <Col span={24}>
                      <ProFormTextArea
                        name="calibration_refs_text"
                        label={t('app.kuaizhizao.quality.qms.calibrationRefs')}
                        tooltip={t('app.kuaizhizao.quality.qms.crossAppRefsHint')}
                        fieldProps={{ rows: 2 }}
                      />
                    </Col>
                  </Row>
                </DetailDrawerSection>
                <DetailDrawerSection titleAccent title={t('app.kuaizhizao.quality.qms.checklist.rows')}>
                  {editingForForm?.id ? (
                    <ProFormDependency name={['standard_id', 'status']}>
                      {({ standard_id, status }) => (
                          <InternalAuditChecklistPanel
                            auditId={editingForForm.id}
                            standardId={standard_id}
                          canUpdate={canUpdate}
                          readOnly={status === 'closed'}
                          onChanged={() => actionRef.current?.reload()}
                        />
                      )}
                    </ProFormDependency>
                  ) : (
                    <Alert
                      type="info"
                      showIcon
                      title={t('app.kuaizhizao.quality.qms.checklist.saveFirst')}
                    />
                  )}
                  <Row gutter={16}>
                    <CustomFieldsFormSection
                      customFields={auditFormCustomFields}
                      customFieldValues={auditFormCustomFieldValues}
                      gridColumns={3}
                      embedInParentRow
                    />
                    <Col span={24}>
                      <ProFormTextArea name="remarks" label={t('common.remark')} fieldProps={{ rows: 2 }} />
                    </Col>
                  </Row>
                </DetailDrawerSection>
                <DetailDrawerSection
                  titleAccent
                  title={t('app.uniDetail.sectionAttachments')}
                  marginBottom={0}
                >
                  <DocumentAttachmentsField category="qms_internal_audit_attachments" label={false} />
                </DetailDrawerSection>
              </ProForm>
            </div>
          </Spin>
        </DocumentFormPageLayout>
      </PermissionGuard>
    );
  }

  return (
    <PermissionGuard
      permission="kuaizhizao:quality-management-internal-audits:read"
      fallback={<Empty description={t('app.kuaizhizao.quality.qms.noPermission')} style={{ marginTop: 120 }} />}
    >
      <ListPageTemplate>
        <UniTable<QmsInternalAudit>
          viewTypes={['table', 'help']}
          helpViewConfig={buildDocumentListHelpViewConfig(DOCUMENT_LIST_HELP_KEYS.internalAudit)}
          headerTitle={t('app.kuaizhizao.menu.quality-management.internal-audits')}
          actionRef={actionRef}
          rowKey="id"
          columns={columns}
          showAdvancedSearch
          columnPersistenceId="apps.kuaizhizao.pages.quality-management.internal-audits-cf-v1"
          skipFuzzyPinyinClientFilter
          showCreateButton={canCreate}
          createButtonText={withSingleNewShortcutHint(t('app.kuaizhizao.quality.qms.createAudit'))}
          onCreate={handleCreate}
          enableRowSelection={canDelete}
          showDeleteButton={canDelete}
          deleteButtonText={t('common.delete')}
          onTableDataChange={(rows) => {
            tableRowsRef.current = rows;
          }}
          onDelete={async (keys) => {
            await Promise.all(keys.map((key) => qualityQmsApi.internalAudits.delete(Number(key))));
            messageApi.success(t('common.batchDeleteSuccess', { count: keys.length }));
            actionRef.current?.reload();
          }}
          request={async (params, _sort, _filter, searchFormValues, meta) => {
            const pageSize = params.pageSize || 20;
            const skip = ((params.current || 1) - 1) * pageSize;
            const standardIdRaw = pickSearchString(searchFormValues, 'standard_id');
            const res = await qualityQmsApi.internalAudits.list({
              skip,
              limit: pageSize,
              keyword: pickListSearchKeyword(searchFormValues),
              status: pickSearchString(searchFormValues, 'status'),
              standard_id:
                standardIdRaw != null && Number.isFinite(Number(standardIdRaw))
                  ? Number(standardIdRaw)
                  : undefined,
            });
            const rows = res.items || [];
            const enriched =
              meta?.purpose === 'prefetch'
                ? rows
                : await enrichAuditRecordsWithCustomFields(rows);
            return { success: true, data: enriched, total: res.total || 0 };
          }}
        />
      </ListPageTemplate>
    </PermissionGuard>
  );
};

export default InternalAuditsPage;

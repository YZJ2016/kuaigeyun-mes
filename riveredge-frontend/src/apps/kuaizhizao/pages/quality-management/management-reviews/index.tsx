import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ActionType,
  ProColumns,
  ProForm,
  ProFormDateTimePicker,
  ProFormInstance,
  ProFormSelect,
  ProFormText,
  ProFormTextArea,
} from '@ant-design/pro-components';
import { App, Button, Col, Empty, Row, Space, Spin, Tooltip, Typography, Tag, Alert, Table } from 'antd';
import { ArrowLeftOutlined, PlusOutlined } from '@ant-design/icons';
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
import {
  navigateClosingTab,
  uniTabKey,
  useLeaveFormTab,
} from '../../../../../components/uni-tabs/navigateClosingTab';
import { useSubmitShortcut } from '../../../../../hooks/useSubmitShortcut';
import PermissionGuard from '../../../../../components/permission/PermissionGuard';
import { useResourcePermissions } from '../../../../../hooks/useResourcePermissions';
import { useNewShortcut } from '../../../../../hooks/useNewShortcut';
import { alignProColumns, SALES_DOC_LIST_FIELD_RANK } from '../../sales-management/shared/documentFieldAlignment';
import { formatDateTimeBySiteSetting } from '../../../../../utils/format';
import { pickListSearchKeyword, pickSearchString } from '../../../../../utils/tableQueryKey';
import DocumentAttachmentsField from '../../../components/DocumentAttachmentsField';
import { mapAttachmentsToUploadList, normalizeDocumentAttachments } from '../../../utils/documentAttachments';
import {
  qualityQmsApi,
  QmsManagementReview,
  type QmsEvidenceLink,
} from '../../../services/quality-qms';
import { buildDocumentListHelpViewConfig, DOCUMENT_LIST_HELP_KEYS } from '../../../../../components/page-help-wiki';
import { parseEvidenceLinksText, stringifyEvidenceLinks, QMS_REVIEW_STATUS_OPTIONS } from '../qms/qmsMeta';
import QmsReviewInputLinksField, {
  mergeReviewInputLinks,
  splitReviewInputLinks,
} from '../qms/QmsReviewInputLinksField';
import ManagementReviewResolutionsPanel from './ManagementReviewResolutionsPanel';
import { useCustomFields } from '../../../../../hooks/useCustomFields';
import { useCustomFieldsForList } from '../../../../../hooks/useCustomFieldsForList';
import { CustomFieldsFormSection } from '../../../../../components/custom-fields';
import {
  MANAGEMENT_REVIEW_LIST_PATH,
  managementReviewCreatePath,
  managementReviewEditPath,
} from './managementReviewPaths';

type BroughtDoc = {
  ref_type: string;
  ref_id: number;
  ref_code?: string | null;
  ref_name?: string | null;
  status?: string | null;
  note?: string | null;
};

const RESOURCE = 'kuaizhizao:quality-management-management-reviews';
const MANAGEMENT_REVIEW_CUSTOM_FIELD_TABLE = 'apps_kuaizhizao_qms_management_reviews';

const ManagementReviewsPage: React.FC = () => {
  const { t } = useTranslation();
  const { message: messageApi } = App.useApp();
  const navigate = useNavigate();
  const location = useLocation();
  const editRouteMatch = location.pathname.match(/\/management-reviews\/(\d+)\/edit$/);
  const editRouteId = editRouteMatch ? Number(editRouteMatch[1]) : null;
  const isEditPage =
    editRouteId != null && Number.isFinite(editRouteId) && editRouteId > 0;
  const isCreatePage = location.pathname.endsWith('/management-reviews/new');
  const isFormPage = isCreatePage || isEditPage;
  const leaveReviewFormPage = useLeaveFormTab(MANAGEMENT_REVIEW_LIST_PATH);
  const formPageInitRef = useRef<string | null>(null);
  const actionRef = useRef<ActionType>(null);
  const formRef = useRef<ProFormInstance>();
  const [formPageLoading, setFormPageLoading] = useState(false);
  const [formSubmitting, setFormSubmitting] = useState(false);
  const [editingForForm, setEditingForForm] = useState<QmsManagementReview | null>(null);
  const [inputSummaryText, setInputSummaryText] = useState('');
  const [inputSummaryLoading, setInputSummaryLoading] = useState(false);
  const [inputDocIds, setInputDocIds] = useState<number[]>([]);
  const [inputAuditIds, setInputAuditIds] = useState<number[]>([]);
  const [inputNcIds, setInputNcIds] = useState<number[]>([]);
  const [inputEightDIds, setInputEightDIds] = useState<number[]>([]);
  const [broughtDocs, setBroughtDocs] = useState<BroughtDoc[]>([]);
  const inputLinkCacheRef = useRef<Map<string, QmsEvidenceLink>>(new Map());
  const otherInputLinksRef = useRef<QmsEvidenceLink[]>([]);
  const { canCreate, canUpdate, canDelete } = useResourcePermissions(RESOURCE);
  const { canCreate: canCreateCa } = useResourcePermissions(
    'kuaizhizao:quality-management-corrective-actions',
  );

  const {
    customFields: reviewFormCustomFields,
    customFieldValues: reviewFormCustomFieldValues,
    loadFieldValues: loadReviewFormFieldValues,
    extractFormValues: extractReviewFormValues,
    saveCustomFieldValues: saveReviewCustomFieldValues,
    resetFieldValues: resetReviewFormFieldValues,
  } = useCustomFields({
    tableName: MANAGEMENT_REVIEW_CUSTOM_FIELD_TABLE,
    loadWhenOpen: true,
    open: isFormPage,
  });

  const {
    generateCustomFieldColumns: generateReviewCustomFieldColumns,
    enrichRecordsWithCustomFields: enrichReviewRecordsWithCustomFields,
  } = useCustomFieldsForList<QmsManagementReview>({
    tableName: MANAGEMENT_REVIEW_CUSTOM_FIELD_TABLE,
  });

  const { data: standardsEnvelope } = useQuery({
    queryKey: ['qms-standards'],
    queryFn: () => qualityQmsApi.standards.list({ limit: 200 }),
  });

  const statusEnum = useMemo(
    () =>
      Object.fromEntries(QMS_REVIEW_STATUS_OPTIONS.map((o) => [o.value, { text: t(o.labelKey) }])),
    [t],
  );

  const handleCreate = useCallback(() => {
    navigate(managementReviewCreatePath());
  }, [navigate]);

  const loadInputSummary = useCallback(async () => {
    setInputSummaryLoading(true);
    try {
      const reviewDate = formRef.current?.getFieldValue?.('review_date');
      const res = await qualityQmsApi.managementReviews.inputSummary({
        ...(reviewDate ? { period_end: reviewDate } : {}),
        ...(editingForForm?.id ? { current_review_id: editingForForm.id } : {}),
      });
      setInputSummaryText(res.summary_text || '');
      const current = formRef.current?.getFieldValue?.('inputs_summary');
      if (!String(current || '').trim()) {
        formRef.current?.setFieldsValue({ inputs_summary: res.summary_text });
      }

      const docs = [
        ...(res.documents || []),
        ...(res.open_resolutions_from_last || []),
        ...(res.quality_objectives_unmet || []),
      ];
      setBroughtDocs(docs);

      const nextOther = [...otherInputLinksRef.current];
      const otherKeys = new Set(nextOther.map((l) => `${l.ref_type}:${l.ref_id ?? ''}`));
      const auditIdsToAdd: number[] = [];

      for (const doc of docs) {
        const link: QmsEvidenceLink = {
          ref_type: doc.ref_type,
          ref_id: doc.ref_id,
          ref_code: doc.ref_code,
          ref_name: doc.ref_name,
          note: doc.note,
        };
        const key = `${doc.ref_type}:${doc.ref_id}`;
        inputLinkCacheRef.current.set(key, link);
        if (doc.ref_type === 'qms_internal_audit') {
          auditIdsToAdd.push(doc.ref_id);
        } else if (!otherKeys.has(key)) {
          nextOther.push(link);
          otherKeys.add(key);
        }
      }
      otherInputLinksRef.current = nextOther;
      if (auditIdsToAdd.length) {
        setInputAuditIds((prev) => Array.from(new Set([...prev, ...auditIdsToAdd])));
      }
    } catch (e: any) {
      messageApi.error(e?.message || t('common.loadFailed'));
    } finally {
      setInputSummaryLoading(false);
    }
  }, [editingForForm?.id, messageApi, t]);

  // 页签表单初始化：新建灌默认值，编辑取详情回填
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
      resetReviewFormFieldValues();
      formRef.current?.resetFields();
      formRef.current?.setFieldsValue({
        status: 'draft',
        standard_ids: [],
        training_refs_text: '[]',
        calibration_refs_text: '[]',
        attachments: [],
      });
      setInputDocIds([]);
      setInputAuditIds([]);
      setInputNcIds([]);
      setInputEightDIds([]);
      setBroughtDocs([]);
      setInputSummaryText('');
      otherInputLinksRef.current = [];
      return;
    }
    if (!isEditPage || editRouteId == null) return;
    const initKey = `edit-${editRouteId}`;
    if (formPageInitRef.current === initKey) return;
    formPageInitRef.current = initKey;
    setFormPageLoading(true);
    void qualityQmsApi.managementReviews
      .get(editRouteId)
      .then(async (row) => {
        const customFormValues = await loadReviewFormFieldValues(row.id);
        const split = splitReviewInputLinks(row.input_links);
        setEditingForForm(row);
        for (const link of row.input_links || []) {
          inputLinkCacheRef.current.set(`${link.ref_type}:${link.ref_id ?? ''}`, link);
        }
        otherInputLinksRef.current = split.other;
        setInputDocIds(split.docIds);
        setInputAuditIds(split.auditIds);
        setInputNcIds(split.ncIds);
        setInputEightDIds(split.eightDIds);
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
        leaveReviewFormPage();
      })
      .finally(() => setFormPageLoading(false));
  }, [
    editRouteId,
    isCreatePage,
    isEditPage,
    isFormPage,
    leaveReviewFormPage,
    loadReviewFormFieldValues,
    location.key,
    messageApi,
    resetReviewFormFieldValues,
    t,
  ]);

  useNewShortcut(isFormPage || !canCreate ? undefined : handleCreate);

  const handleSubmit = async (values: Record<string, any>) => {
    setFormSubmitting(true);
    try {
      const { customData, standardValues } = extractReviewFormValues(values);
      const payload = {
        ...standardValues,
        input_links: mergeReviewInputLinks(
          inputDocIds,
          inputAuditIds,
          inputNcIds,
          inputEightDIds,
          inputLinkCacheRef.current,
          otherInputLinksRef.current,
        ),
        training_refs: parseEvidenceLinksText(standardValues.training_refs_text),
        calibration_refs: parseEvidenceLinksText(standardValues.calibration_refs_text),
        attachments: normalizeDocumentAttachments(standardValues.attachments),
      };
      delete (payload as any).training_refs_text;
      delete (payload as any).calibration_refs_text;
      if (editingForForm?.id) {
        await qualityQmsApi.managementReviews.update(editingForForm.id, payload);
        await saveReviewCustomFieldValues(editingForForm.id, customData);
        messageApi.success(t('common.saveSuccess'));
        resetReviewFormFieldValues();
        leaveReviewFormPage();
      } else {
        const created = await qualityQmsApi.managementReviews.create(payload);
        if (created?.id != null) {
          await saveReviewCustomFieldValues(created.id, customData);
        }
        messageApi.success(t('common.saveSuccess'));
        resetReviewFormFieldValues();
        // 决议面板要保存后才有 reviewId：新建页签保存后关掉自己，转到该记录的编辑页签继续登记
        if (created?.id != null) {
          navigateClosingTab(
            navigate,
            managementReviewEditPath(created.id),
            uniTabKey(location.pathname, location.search),
          );
        } else {
          leaveReviewFormPage();
        }
      }
      actionRef.current?.reload();
    } catch (e: any) {
      messageApi.error(e?.message || t('common.saveFailed'));
    } finally {
      setFormSubmitting(false);
    }
  };

  useSubmitShortcut(() => void formRef.current?.submit?.(), isFormPage);

  const columns: ProColumns<QmsManagementReview>[] = useMemo(() => {
    const customFieldColumns = generateReviewCustomFieldColumns();
    return alignProColumns(
        [
          {
            title: t('app.kuaizhizao.quality.qms.reviewCode'),
            dataIndex: 'review_code',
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
            title: t('app.kuaizhizao.quality.qms.chairperson'),
            dataIndex: 'chairperson',
            width: 100,
            minWidth: 100,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
          },
          {
            title: t('app.kuaizhizao.quality.qms.reviewStandards'),
            dataIndex: 'standard_labels',
            width: 160,
            minWidth: 160,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
            ellipsis: true,
            render: (_, row) => (row.standard_labels?.length ? row.standard_labels.join('、') : '-'),
          },
          {
            title: t('app.kuaizhizao.quality.qms.reviewDate'),
            dataIndex: 'review_date',
            width: 140,
            minWidth: 140,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
            render: (_, row) => formatDateTimeBySiteSetting(row.review_date) || '-',
          },
          {
            title: t('common.status'),
            key: 'lifecycle',
            dataIndex: 'status',
            fixed: 'right',
            valueEnum: statusEnum,
            render: (_, row) => <Tag>{statusEnum[row.status]?.text || row.status}</Tag>,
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
                  onClick={() => navigate(managementReviewEditPath(row.id as number))}
                />
              ) : null,
            ],
          },
        ],
        SALES_DOC_LIST_FIELD_RANK,
      );
  }, [canUpdate, generateReviewCustomFieldColumns, navigate, statusEnum, t]);

  const reviewFormPageHeader = (
    <>
      <Space align="center" size={8}>
        <Button
          type="text"
          icon={<ArrowLeftOutlined />}
          aria-label={t('common.back')}
          onClick={leaveReviewFormPage}
        />
        <Typography.Title level={4} style={DOCUMENT_DETAIL_PAGE_TITLE_STYLE}>
          {isCreatePage
            ? t('app.kuaizhizao.menu.quality-management.management-reviews.new')
            : t('app.kuaizhizao.menu.quality-management.management-reviews.edit')}
        </Typography.Title>
      </Space>
      <DocumentFormPageHeaderActions
        onCancel={leaveReviewFormPage}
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
        permission="kuaizhizao:quality-management-management-reviews:read"
        fallback={<Empty description={t('app.kuaizhizao.quality.qms.noPermission')} style={{ marginTop: 120 }} />}
      >
        <DocumentFormPageLayout header={reviewFormPageHeader}>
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
                        name="review_code"
                        label={t('app.kuaizhizao.quality.qms.reviewCode')}
                        pageCode="kuaizhizao-quality-management-review"
                        documentId={editingForForm?.id}
                        autoGenerateOnCreate={isCreatePage}
                      />
                    </Col>
                    <Col span={8}>
                      <ProFormText
                        name="title"
                        label={t('app.kuaizhizao.quality.qms.title')}
                        rules={[{ required: true }]}
                      />
                    </Col>
                    <Col span={8}>
                      <ProFormSelect
                        name="status"
                        label={t('common.status')}
                        options={QMS_REVIEW_STATUS_OPTIONS.map((o) => ({ value: o.value, label: t(o.labelKey) }))}
                        rules={[{ required: true }]}
                      />
                    </Col>
                    <Col span={24}>
                      <ProFormSelect
                        name="standard_ids"
                        label={t('app.kuaizhizao.quality.qms.reviewStandards')}
                        mode="multiple"
                        rules={[
                          { required: true, message: t('app.kuaizhizao.quality.qms.reviewStandardsRequired') },
                        ]}
                        options={(standardsEnvelope?.items ?? []).map((s) => ({
                          value: s.id,
                          label: `${s.code} ${s.name}`,
                        }))}
                      />
                    </Col>
                    <Col span={8}>
                      <ProFormText
                        name="chairperson"
                        label={t('app.kuaizhizao.quality.qms.chairperson')}
                      />
                    </Col>
                    <Col span={8}>
                      <ProFormDateTimePicker
                        name="review_date"
                        label={t('app.kuaizhizao.quality.qms.reviewDate')}
                      />
                    </Col>
                    <Col span={24}>
                      <ProFormTextArea
                        name="attendees"
                        label={t('app.kuaizhizao.quality.qms.attendees')}
                        fieldProps={{ rows: 2 }}
                      />
                    </Col>
                    <Col span={24}>
                      <Alert
                        type="info"
                        showIcon
                        style={{ marginBottom: 8 }}
                        title={inputSummaryText || t('app.kuaizhizao.quality.qms.inputSummaryHint')}
                        action={
                          <Button
                            size="small"
                            loading={inputSummaryLoading}
                            onClick={() => void loadInputSummary()}
                          >
                            {t('app.kuaizhizao.quality.qms.loadInputSummary')}
                          </Button>
                        }
                      />
                    </Col>
                    <Col span={24}>
                      <ProFormTextArea
                        name="inputs_summary"
                        label={t('app.kuaizhizao.quality.qms.inputsSummary')}
                        fieldProps={{ rows: 3 }}
                      />
                    </Col>
                    {broughtDocs.length ? (
                      <Col span={24}>
                        <Table<BroughtDoc>
                          size="small"
                          pagination={false}
                          rowKey={(r) => `${r.ref_type}-${r.ref_id}`}
                          style={{ marginBottom: 12 }}
                          dataSource={broughtDocs}
                          columns={[
                            {
                              title: t('app.kuaizhizao.quality.qms.broughtDocType'),
                              dataIndex: 'ref_type',
                              width: 140,
                              render: (v) =>
                                t(`app.kuaizhizao.quality.qms.broughtType.${v}`, { defaultValue: v }),
                            },
                            {
                              title: t('app.kuaizhizao.quality.qms.broughtDocCode'),
                              dataIndex: 'ref_code',
                              width: 140,
                              render: (v) => v || '-',
                            },
                            {
                              title: t('app.kuaizhizao.quality.qms.broughtDocName'),
                              dataIndex: 'ref_name',
                              ellipsis: true,
                              render: (v) => v || '-',
                            },
                            {
                              title: t('common.status'),
                              dataIndex: 'status',
                              width: 100,
                              render: (v) => v || '-',
                            },
                          ]}
                        />
                      </Col>
                    ) : null}
                    <Col span={24}>
                      <QmsReviewInputLinksField
                        docIds={inputDocIds}
                        auditIds={inputAuditIds}
                        ncIds={inputNcIds}
                        eightDIds={inputEightDIds}
                        onChange={(links) => {
                          const split = splitReviewInputLinks(links);
                          setInputDocIds(split.docIds);
                          setInputAuditIds(split.auditIds);
                          setInputNcIds(split.ncIds);
                          setInputEightDIds(split.eightDIds);
                          for (const link of links) {
                            inputLinkCacheRef.current.set(`${link.ref_type}:${link.ref_id ?? ''}`, link);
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
                <DetailDrawerSection titleAccent title={t('app.uniDetail.sectionLines')}>
                  <div style={{ marginBottom: 16 }}>
                    {editingForForm?.id ? (
                      <ManagementReviewResolutionsPanel
                        reviewId={editingForForm.id}
                        canUpdate={canUpdate}
                        canCreateCa={canCreateCa}
                      />
                    ) : (
                      <Alert
                        type="info"
                        showIcon
                        title={t('app.kuaizhizao.quality.qms.resolutionSaveHint')}
                      />
                    )}
                  </div>
                  <Row gutter={16}>
                    <Col span={24}>
                      <ProFormTextArea
                        name="outputs_summary"
                        label={t('app.kuaizhizao.quality.qms.outputsSummaryOptional')}
                        fieldProps={{ rows: 2 }}
                      />
                    </Col>
                    <CustomFieldsFormSection
                      customFields={reviewFormCustomFields}
                      customFieldValues={reviewFormCustomFieldValues}
                      gridColumns={2}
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
                  <DocumentAttachmentsField category="qms_management_review_attachments" label={false} />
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
      permission="kuaizhizao:quality-management-management-reviews:read"
      fallback={<Empty description={t('app.kuaizhizao.quality.qms.noPermission')} style={{ marginTop: 120 }} />}
    >
      <ListPageTemplate>
        <UniTable<QmsManagementReview>
          viewTypes={['table', 'help']}
          helpViewConfig={buildDocumentListHelpViewConfig(DOCUMENT_LIST_HELP_KEYS.managementReview)}
          headerTitle={t('app.kuaizhizao.menu.quality-management.management-reviews')}
          actionRef={actionRef}
          rowKey="id"
          columns={columns}
          showAdvancedSearch
          columnPersistenceId="apps.kuaizhizao.pages.quality-management.management-reviews-cf-v1"
          skipFuzzyPinyinClientFilter
          toolBarRender={() =>
            canCreate
              ? [
                  <Tooltip key="add" title={t('common.shortcutNewHover')}>
                    <Button type="primary" icon={<PlusOutlined />} onClick={handleCreate}>
                      {t('app.kuaizhizao.quality.qms.createReview')}
                    </Button>
                  </Tooltip>,
                ]
              : []
          }
          enableRowSelection={canDelete}
          showDeleteButton={canDelete}
          deleteButtonText={t('common.delete')}
          onDelete={async (keys) => {
            await Promise.all(keys.map((key) => qualityQmsApi.managementReviews.delete(Number(key))));
            messageApi.success(t('common.batchDeleteSuccess', { count: keys.length }));
            actionRef.current?.reload();
          }}
          request={async (params, _sort, _filter, searchFormValues, meta) => {
            const pageSize = params.pageSize || 20;
            const skip = ((params.current || 1) - 1) * pageSize;
            const res = await qualityQmsApi.managementReviews.list({
              skip,
              limit: pageSize,
              keyword: pickListSearchKeyword(searchFormValues),
              status: pickSearchString(searchFormValues, 'status'),
            });
            const rows = res.items || [];
            const enriched =
              meta?.purpose === 'prefetch'
                ? rows
                : await enrichReviewRecordsWithCustomFields(rows);
            return { success: true, data: enriched, total: res.total || 0 };
          }}
        />
      </ListPageTemplate>
    </PermissionGuard>
  );
};

export default ManagementReviewsPage;


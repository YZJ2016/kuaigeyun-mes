import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ActionType,
  ProColumns,
  ProForm,
  ProFormDigit,
  ProFormInstance,
  ProFormSelect,
  ProFormTextArea,
} from '@ant-design/pro-components';
import { App, Button, Col, Empty, Form, Row, Select, Space, Spin, Tooltip, Typography } from 'antd';
import { ArrowLeftOutlined, PlusOutlined } from '@ant-design/icons';
import { useTranslation } from 'react-i18next';
import { useLocation, useNavigate } from 'react-router-dom';
import CodeField from '../../../../../components/code-field';
import { UniTable } from '../../../../../components/uni-table';
import { UniTableDetail } from '../../../../../components/uni-table-detail';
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
import { alignProColumns, GLOBAL_DOC_LIST_FIELD_RANK } from '../../sales-management/shared/documentFieldAlignment';
import { renderDocumentStatusTag } from '../../../../../utils/documentLifecycleStatusTag';
import { pickListSearchKeyword, pickSearchString } from '../../../../../utils/tableQueryKey';
import { normalizeFormListItems, resolveFormListFieldForSubmit } from '../../../../../utils/formListItems';
import {
  DocumentDetailLineTextInput,
  DOCUMENT_DETAIL_CONTROL_SIZE,
  DOCUMENT_DETAIL_TABLE_PROPS,
  DOCUMENT_DETAIL_TEXT_COL,
  DocumentDetailTableStyles,
} from '../../../components/document-detail-table/documentDetailTable';
import {
  qualityQmsApi,
  QmsQualityObjective,
  QmsQualityObjectiveLine,
} from '../../../services/quality-qms';
import {
  QMS_OBJECTIVE_PERIOD_OPTIONS,
  QMS_OBJECTIVE_STATUS_OPTIONS,
} from '../qms/qmsMeta';
import {
  QUALITY_OBJECTIVE_LIST_PATH,
  qualityObjectiveCreatePath,
  qualityObjectiveEditPath,
} from './qualityObjectivePaths';

const RESOURCE = 'kuaizhizao:quality-management-quality-objectives';

const EMPTY_OBJECTIVE_LINE: QmsQualityObjectiveLine = {
  name: '',
  target_value: '',
  period: 'month',
  sort_order: 0,
};

/** 明细行文本编辑格（Form.List 内按行下标绑定） */
const objectiveLineTextCol = (
  dataIndex: 'name' | 'metric_scope' | 'target_value' | 'actual_value' | 'responsible_dept',
  title: string,
  width: number,
  required = false,
): ProColumns<QmsQualityObjectiveLine> => ({
  title,
  dataIndex,
  width,
  ...DOCUMENT_DETAIL_TEXT_COL,
  render: (_: unknown, __: unknown, index: number) => (
    <Form.Item
      name={[index, dataIndex]}
      style={{ margin: 0 }}
      rules={required ? [{ required: true }] : undefined}
    >
      <DocumentDetailLineTextInput />
    </Form.Item>
  ),
});

/** 是否达到：后端按目标值与实际值计算，表单里只展示 */
const ObjectiveAchievedCell: React.FC<{ index: number }> = ({ index }) => {
  const { t } = useTranslation();
  const achieved = Form.useWatch(['lines', index, 'achieved']);
  if (achieved === true) return <>{t('app.kuaizhizao.quality.qms.objectiveAchievedYes')}</>;
  if (achieved === false) return <>{t('app.kuaizhizao.quality.qms.objectiveAchievedNo')}</>;
  return <>-</>;
};

const QualityObjectivesPage: React.FC = () => {
  const { t } = useTranslation();
  const { message: messageApi } = App.useApp();
  const navigate = useNavigate();
  const location = useLocation();
  const editRouteMatch = location.pathname.match(/\/quality-objectives\/(\d+)\/edit$/);
  const editRouteId = editRouteMatch ? Number(editRouteMatch[1]) : null;
  const isEditPage =
    editRouteId != null && Number.isFinite(editRouteId) && editRouteId > 0;
  const isCreatePage = location.pathname.endsWith('/quality-objectives/new');
  const isFormPage = isCreatePage || isEditPage;
  const leaveQualityObjectiveFormPage = useLeaveFormTab(QUALITY_OBJECTIVE_LIST_PATH);
  const formPageInitRef = useRef<string | null>(null);
  const actionRef = useRef<ActionType>(null);
  const formRef = useRef<ProFormInstance>();
  const tableRowsRef = useRef<QmsQualityObjective[]>([]);
  const [formPageLoading, setFormPageLoading] = useState(false);
  const [formSubmitting, setFormSubmitting] = useState(false);
  const [editingForForm, setEditingForForm] = useState<QmsQualityObjective | null>(null);
  const { canCreate, canUpdate, canDelete } = useResourcePermissions(RESOURCE);

  const statusEnum = useMemo(
    () => Object.fromEntries(QMS_OBJECTIVE_STATUS_OPTIONS.map((o) => [o.value, { text: t(o.labelKey) }])),
    [t],
  );

  const handleCreate = useCallback(() => {
    navigate(qualityObjectiveCreatePath());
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
      formRef.current?.resetFields();
      formRef.current?.setFieldsValue({
        status: 'draft',
        plan_year: new Date().getFullYear(),
        lines: [{ ...EMPTY_OBJECTIVE_LINE }],
      });
      return;
    }
    if (!isEditPage || editRouteId == null) return;
    const initKey = `edit-${editRouteId}`;
    if (formPageInitRef.current === initKey) return;
    formPageInitRef.current = initKey;
    setFormPageLoading(true);
    void qualityQmsApi.qualityObjectives
      .get(editRouteId)
      .then((detail) => {
        setEditingForForm(detail);
        formRef.current?.setFieldsValue({
          ...detail,
          lines: detail.lines?.length ? detail.lines : [{ ...EMPTY_OBJECTIVE_LINE }],
        });
      })
      .catch((e: { message?: string }) => {
        messageApi.error(e?.message || t('common.loadFailed'));
        leaveQualityObjectiveFormPage();
      })
      .finally(() => setFormPageLoading(false));
  }, [
    editRouteId,
    isCreatePage,
    isEditPage,
    isFormPage,
    leaveQualityObjectiveFormPage,
    location.key,
    messageApi,
    t,
  ]);

  const objectivePeriodOptions = useMemo(
    () => QMS_OBJECTIVE_PERIOD_OPTIONS.map((o) => ({ value: o.value, label: t(o.labelKey) })),
    [t],
  );

  const lineColumns: ProColumns<QmsQualityObjectiveLine>[] = useMemo(
    () => [
      objectiveLineTextCol(
        'name',
        t('app.kuaizhizao.quality.qms.objectiveLineName'),
        220,
        true,
      ),
      objectiveLineTextCol(
        'metric_scope',
        t('app.kuaizhizao.quality.qms.objectiveMetricScope'),
        180,
      ),
      objectiveLineTextCol(
        'target_value',
        t('app.kuaizhizao.quality.qms.objectiveTargetValue'),
        120,
        true,
      ),
      objectiveLineTextCol(
        'actual_value',
        t('app.kuaizhizao.quality.qms.objectiveActualValue'),
        120,
      ),
      objectiveLineTextCol(
        'responsible_dept',
        t('app.kuaizhizao.quality.qms.objectiveResponsibleDept'),
        140,
      ),
      {
        title: t('app.kuaizhizao.quality.qms.objectivePeriod.label'),
        dataIndex: 'period',
        width: 110,
        ...DOCUMENT_DETAIL_TEXT_COL,
        render: (_: unknown, __: unknown, index: number) => (
          <Form.Item name={[index, 'period']} style={{ margin: 0 }}>
            <Select
              size={DOCUMENT_DETAIL_CONTROL_SIZE}
              style={{ width: '100%' }}
              options={objectivePeriodOptions}
            />
          </Form.Item>
        ),
      },
      {
        title: t('app.kuaizhizao.quality.qms.objectiveAchieved'),
        dataIndex: 'achieved',
        width: 96,
        ...DOCUMENT_DETAIL_TEXT_COL,
        render: (_: unknown, __: unknown, index: number) => (
          <ObjectiveAchievedCell index={index} />
        ),
      },
    ],
    [objectivePeriodOptions, t],
  );

  const columns: ProColumns<QmsQualityObjective>[] = useMemo(
    () =>
      alignProColumns(
        [
          {
            title: t('app.kuaizhizao.quality.qms.objectiveCode'),
            dataIndex: 'objective_code',
            width: 140,
            minWidth: 140,
            uniTableKeepWidth: true,
            resizable: false,
            copyable: true,
            hideInSearch: true,
          },
          {
            title: t('app.kuaizhizao.quality.qms.objectivePlanYear'),
            dataIndex: 'plan_year',
            width: 90,
            minWidth: 90,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
          },
          {
            title: t('app.kuaizhizao.quality.qms.keyword'),
            dataIndex: 'keyword',
            hideInTable: true,
          },
          {
            title: t('app.kuaizhizao.quality.qms.objectiveStandard'),
            dataIndex: 'standard_label',
            minWidth: 160,
            uniTablePrimaryFlex: true,
            uniTableRemainderFlex: true,
            resizable: false,
            ellipsis: true,
            hideInSearch: true,
            render: (_, row) => row.standard_label || '-',
          },
          {
            title: t('app.kuaizhizao.quality.qms.objectiveLineCount'),
            key: 'line_count',
            width: 80,
            minWidth: 80,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
            render: (_, row) => row.lines?.length ?? 0,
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
                  onClick={() => navigate(qualityObjectiveEditPath(row.id as number))}
                />
              ) : null,
            ],
          },
        ],
        GLOBAL_DOC_LIST_FIELD_RANK,
      ),
    [canUpdate, navigate, statusEnum, t],
  );

  const handleSubmit = async (values: Record<string, unknown>) => {
    try {
      setFormSubmitting(true);
      // ProForm 的 onFinish 可能不带嵌套列表，明细行按规范从表单实例读取
      const lines = normalizeFormListItems<QmsQualityObjectiveLine>(
        resolveFormListFieldForSubmit(formRef, values, 'lines'),
      );
      const payload = {
        ...values,
        lines: lines.map((line, idx: number) => ({
          ...line,
          sort_order: line.sort_order ?? idx,
        })),
      };
      if (isEditPage && editingForForm?.id) {
        await qualityQmsApi.qualityObjectives.update(editingForForm.id, payload);
      } else {
        await qualityQmsApi.qualityObjectives.create(payload);
      }
      messageApi.success(t('common.saveSuccess'));
      leaveQualityObjectiveFormPage();
      actionRef.current?.reload();
    } catch (e: any) {
      messageApi.error(e?.message || t('common.saveFailed'));
    } finally {
      setFormSubmitting(false);
    }
  };

  useSubmitShortcut(() => void formRef.current?.submit?.(), isFormPage);

  const qualityObjectiveFormPageHeader = (
    <>
      <Space align="center" size={8}>
        <Button
          type="text"
          icon={<ArrowLeftOutlined />}
          aria-label={t('common.back')}
          onClick={leaveQualityObjectiveFormPage}
        />
        <Typography.Title level={4} style={DOCUMENT_DETAIL_PAGE_TITLE_STYLE}>
          {isCreatePage
            ? t('app.kuaizhizao.menu.quality-management.quality-objectives.new')
            : t('app.kuaizhizao.menu.quality-management.quality-objectives.edit')}
        </Typography.Title>
      </Space>
      <DocumentFormPageHeaderActions
        onCancel={leaveQualityObjectiveFormPage}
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
        permission="kuaizhizao:quality-management-quality-objectives:read"
        fallback={<Empty description={t('app.kuaizhizao.quality.qms.noPermission')} style={{ marginTop: 120 }} />}
      >
        <DocumentFormPageLayout header={qualityObjectiveFormPageHeader}>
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
                  <div className="document-form-untitled-groups">
                    <div className="document-form-untitled-group">
                      <Row gutter={16}>
                        <Col span={8}>
                          <CodeField
                            name="objective_code"
                            label={t('app.kuaizhizao.quality.qms.objectiveCode')}
                            pageCode="kuaizhizao-quality-objective"
                            documentId={editingForForm?.id}
                            autoGenerateOnCreate={isCreatePage}
                          />
                        </Col>
                        <Col span={8}>
                          <ProFormDigit
                            name="plan_year"
                            label={t('app.kuaizhizao.quality.qms.objectivePlanYear')}
                            rules={[{ required: true }]}
                            fieldProps={{ precision: 0, min: 2000, max: 2100 }}
                          />
                        </Col>
                        <Col span={8}>
                          <ProFormSelect
                            name="status"
                            label={t('common.status')}
                            options={QMS_OBJECTIVE_STATUS_OPTIONS.map((o) => ({
                              value: o.value,
                              label: t(o.labelKey),
                            }))}
                            rules={[{ required: true }]}
                          />
                        </Col>
                        <Col span={8}>
                          <ProFormDigit
                            name="standard_id"
                            label={t('app.kuaizhizao.quality.qms.objectiveStandardId')}
                            fieldProps={{ precision: 0, min: 1 }}
                          />
                        </Col>
                      </Row>
                    </div>
                  </div>
                </DetailDrawerSection>
                <DetailDrawerSection titleAccent title={t('app.uniDetail.sectionLines')} marginBottom={0}>
                  <DocumentDetailTableStyles />
                  <UniTableDetail
                    name="lines"
                    title={t('app.kuaizhizao.quality.qms.objectiveLines')}
                    required
                    requiredMessage={t('app.kuaizhizao.quality.qms.objectiveLinesRequired')}
                    columns={lineColumns}
                    tableProps={DOCUMENT_DETAIL_TABLE_PROPS}
                    initialValue={{ ...EMPTY_OBJECTIVE_LINE }}
                  />
                  <Row gutter={16} style={{ marginTop: 16 }}>
                    <Col span={24}>
                      <ProFormTextArea name="remarks" label={t('common.remark')} fieldProps={{ rows: 2 }} />
                    </Col>
                  </Row>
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
      permission="kuaizhizao:quality-management-quality-objectives:read"
      fallback={<Empty description={t('app.kuaizhizao.quality.qms.noPermission')} style={{ marginTop: 120 }} />}
    >
      <ListPageTemplate>
        <UniTable<QmsQualityObjective>
          headerTitle={t('app.kuaizhizao.menu.quality-management.quality-objectives')}
          actionRef={actionRef}
          rowKey="id"
          columns={columns}
          showAdvancedSearch
          columnPersistenceId="apps.kuaizhizao.pages.quality-management.quality-objectives-width-v1"
          skipFuzzyPinyinClientFilter
          toolBarRender={() =>
            canCreate
              ? [
                  <Tooltip key="add" title={t('common.shortcutNewHover')}>
                    <Button type="primary" icon={<PlusOutlined />} onClick={handleCreate}>
                      {t('app.kuaizhizao.quality.qms.createQualityObjective')}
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
            await Promise.all(keys.map((key) => qualityQmsApi.qualityObjectives.delete(Number(key))));
            messageApi.success(t('common.batchDeleteSuccess', { count: keys.length }));
            actionRef.current?.reload();
          }}
          request={async (params, _sort, _filter, searchFormValues) => {
            const pageSize = params.pageSize || 20;
            const skip = ((params.current || 1) - 1) * pageSize;
            const res = await qualityQmsApi.qualityObjectives.list({
              skip,
              limit: pageSize,
              keyword: pickListSearchKeyword(searchFormValues),
              status: pickSearchString(searchFormValues, 'status'),
            });
            return { success: true, data: res.items || [], total: res.total || 0 };
          }}
        />
      </ListPageTemplate>
    </PermissionGuard>
  );
};

export default QualityObjectivesPage;

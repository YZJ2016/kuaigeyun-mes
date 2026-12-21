import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ActionType,
  ProColumns,
  ProForm,
  ProFormDatePicker,
  ProFormDigit,
  ProFormInstance,
  ProFormSelect,
  ProFormSwitch,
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
import { pickListSearchKeyword, pickSearchString } from '../../../../../utils/tableQueryKey';
import { qualityQmsApi, QmsCorrectiveAction } from '../../../services/quality-qms';
import { QMS_CA_SOURCE_OPTIONS, QMS_CA_STATUS_OPTIONS } from '../qms/qmsMeta';
import {
  CORRECTIVE_ACTION_LIST_PATH,
  correctiveActionCreatePath,
  correctiveActionEditPath,
} from './correctiveActionPaths';

const RESOURCE = 'kuaizhizao:quality-management-corrective-actions';

const CorrectiveActionsPage: React.FC = () => {
  const { t } = useTranslation();
  const { message: messageApi } = App.useApp();
  const navigate = useNavigate();
  const location = useLocation();
  const editRouteMatch = location.pathname.match(/\/corrective-actions\/(\d+)\/edit$/);
  const editRouteId = editRouteMatch ? Number(editRouteMatch[1]) : null;
  const isEditPage =
    editRouteId != null && Number.isFinite(editRouteId) && editRouteId > 0;
  const isCreatePage = location.pathname.endsWith('/corrective-actions/new');
  const isFormPage = isCreatePage || isEditPage;
  const leaveCorrectiveActionFormPage = useLeaveFormTab(CORRECTIVE_ACTION_LIST_PATH);
  const formPageInitRef = useRef<string | null>(null);
  const actionRef = useRef<ActionType>(null);
  const formRef = useRef<ProFormInstance>();
  const tableRowsRef = useRef<QmsCorrectiveAction[]>([]);
  const [formPageLoading, setFormPageLoading] = useState(false);
  const [formSubmitting, setFormSubmitting] = useState(false);
  const [editingForForm, setEditingForForm] = useState<QmsCorrectiveAction | null>(null);
  const { canCreate, canUpdate, canDelete, canAction } = useResourcePermissions(RESOURCE);
  const canClose = !!canAction?.('close');

  const statusEnum = useMemo(
    () => Object.fromEntries(QMS_CA_STATUS_OPTIONS.map((o) => [o.value, { text: t(o.labelKey) }])),
    [t],
  );
  const sourceEnum = useMemo(
    () => Object.fromEntries(QMS_CA_SOURCE_OPTIONS.map((o) => [o.value, { text: t(o.labelKey) }])),
    [t],
  );

  const handleCreate = useCallback(() => {
    navigate(correctiveActionCreatePath());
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
        status: 'registered',
        source_type: 'nonconformity_report',
        need_eight_d: false,
      });
      return;
    }
    if (!isEditPage || editRouteId == null) return;
    const initKey = `edit-${editRouteId}`;
    if (formPageInitRef.current === initKey) return;
    formPageInitRef.current = initKey;
    setFormPageLoading(true);
    void qualityQmsApi.correctiveActions
      .get(editRouteId)
      .then((detail) => {
        setEditingForForm(detail);
        formRef.current?.setFieldsValue(detail);
      })
      .catch((e: { message?: string }) => {
        messageApi.error(e?.message || t('common.loadFailed'));
        leaveCorrectiveActionFormPage();
      })
      .finally(() => setFormPageLoading(false));
  }, [
    editRouteId,
    isCreatePage,
    isEditPage,
    isFormPage,
    leaveCorrectiveActionFormPage,
    location.key,
    messageApi,
    t,
  ]);

  const columns: ProColumns<QmsCorrectiveAction>[] = useMemo(
    () =>
      alignProColumns(
        [
          {
            title: t('app.kuaizhizao.quality.qms.caActionCode'),
            dataIndex: 'action_code',
            width: 140,
            minWidth: 140,
            uniTableKeepWidth: true,
            resizable: false,
            copyable: true,
            hideInSearch: true,
          },
          {
            title: t('app.kuaizhizao.quality.qms.caProblemSummary'),
            dataIndex: 'problem_summary',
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
            title: t('app.kuaizhizao.quality.qms.caSource.label'),
            dataIndex: 'source_type',
            width: 120,
            minWidth: 120,
            uniTableKeepWidth: true,
            resizable: false,
            valueEnum: sourceEnum,
          },
          {
            title: t('app.kuaizhizao.quality.qms.caSource.code'),
            dataIndex: 'source_code',
            width: 140,
            minWidth: 140,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
          },
          {
            title: t('app.kuaizhizao.quality.qms.caResponsiblePerson'),
            dataIndex: 'responsible_person',
            width: 100,
            minWidth: 100,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
            render: (_, row) => row.responsible_person || '-',
          },
          {
            title: t('app.kuaizhizao.quality.qms.caDueOn'),
            dataIndex: 'due_on',
            width: 120,
            minWidth: 120,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
            render: (_, row) => formatBusinessDateOnly(row.due_on) || '-',
          },
          {
            title: t('app.kuaizhizao.quality.qms.caEightDCode'),
            dataIndex: 'eight_d_code',
            width: 120,
            minWidth: 120,
            uniTableKeepWidth: true,
            resizable: false,
            hideInSearch: true,
            render: (_, row) => row.eight_d_code || '-',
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
                  onClick={() => navigate(correctiveActionEditPath(row.id))}
                />
              ) : null,
              canClose && row.status !== 'closed' ? (
                <Button
                  key="close"
                  {...rowActionKind('close')}
                  onClick={async () => {
                    if (!row.verification_conclusion) {
                      messageApi.warning(t('app.kuaizhizao.quality.qms.messages.caCloseNeedVerify'));
                      navigate(correctiveActionEditPath(row.id));
                      return;
                    }
                    await qualityQmsApi.correctiveActions.close(row.id, {
                      verification_conclusion: row.verification_conclusion,
                      verifier_name: row.verifier_name,
                      verified_on: row.verified_on,
                    });
                    messageApi.success(t('app.kuaizhizao.quality.qms.messages.caClosed'));
                    actionRef.current?.reload();
                  }}
                >
                  {t('app.kuaizhizao.quality.qms.actions.closeCa')}
                </Button>
              ) : null,
            ],
          },
        ],
        GLOBAL_DOC_LIST_FIELD_RANK,
      ),
    [canClose, canUpdate, messageApi, navigate, sourceEnum, statusEnum, t],
  );

  const handleSubmit = async (values: Record<string, unknown>) => {
    try {
      setFormSubmitting(true);
      const payload = { ...values };
      if (isEditPage && editingForForm?.id) {
        if (payload.status === 'closed') {
          await qualityQmsApi.correctiveActions.close(editingForForm.id, payload);
        } else {
          await qualityQmsApi.correctiveActions.update(editingForForm.id, payload);
        }
      } else {
        await qualityQmsApi.correctiveActions.create(payload);
      }
      messageApi.success(t('common.saveSuccess'));
      leaveCorrectiveActionFormPage();
      actionRef.current?.reload();
    } catch (e: any) {
      messageApi.error(e?.message || t('common.saveFailed'));
    } finally {
      setFormSubmitting(false);
    }
  };

  useSubmitShortcut(() => void formRef.current?.submit?.(), isFormPage);

  const correctiveActionFormPageHeader = (
    <>
      <Space align="center" size={8}>
        <Button
          type="text"
          icon={<ArrowLeftOutlined />}
          aria-label={t('common.back')}
          onClick={leaveCorrectiveActionFormPage}
        />
        <Typography.Title level={4} style={DOCUMENT_DETAIL_PAGE_TITLE_STYLE}>
          {isCreatePage
            ? t('app.kuaizhizao.menu.quality-management.corrective-actions.new')
            : t('app.kuaizhizao.menu.quality-management.corrective-actions.edit')}
        </Typography.Title>
      </Space>
      <DocumentFormPageHeaderActions
        onCancel={leaveCorrectiveActionFormPage}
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

  const correctiveActionFormFields = (
    <Row gutter={16}>
      <Col span={8}>
        <CodeField
          name="action_code"
          label={t('app.kuaizhizao.quality.qms.caActionCode')}
          pageCode="kuaizhizao-quality-corrective-action"
          documentId={editingForForm?.id}
          autoGenerateOnCreate={isCreatePage}
        />
      </Col>
      <Col span={8}>
        <ProFormSelect
          name="source_type"
          label={t('app.kuaizhizao.quality.qms.caSource.label')}
          options={QMS_CA_SOURCE_OPTIONS.map((o) => ({ value: o.value, label: t(o.labelKey) }))}
          rules={[{ required: true }]}
          disabled={!!editingForForm}
        />
      </Col>
      <Col span={8}>
        <ProFormDigit
          name="source_id"
          label={t('app.kuaizhizao.quality.qms.caSource.id')}
          rules={editingForForm ? undefined : [{ required: true }]}
          disabled={!!editingForForm}
          fieldProps={{ precision: 0, min: 1 }}
        />
      </Col>
      {editingForForm ? (
        <Col span={8}>
          <ProFormText
            name="source_code"
            label={t('app.kuaizhizao.quality.qms.caSource.code')}
            disabled
          />
        </Col>
      ) : null}
      <Col span={8}>
        <ProFormSelect
          name="status"
          label={t('common.status')}
          options={QMS_CA_STATUS_OPTIONS.map((o) => ({ value: o.value, label: t(o.labelKey) }))}
          rules={[{ required: true }]}
        />
      </Col>
      <Col span={8}>
        <ProFormText
          name="responsible_person"
          label={t('app.kuaizhizao.quality.qms.caResponsiblePerson')}
        />
      </Col>
      <Col span={8}>
        <ProFormDatePicker name="due_on" label={t('app.kuaizhizao.quality.qms.caDueOn')} />
      </Col>
      <Col span={24}>
        <ProFormTextArea
          name="problem_summary"
          label={t('app.kuaizhizao.quality.qms.caProblemSummary')}
          rules={[{ required: true }]}
          fieldProps={{ rows: 3 }}
        />
      </Col>
      <Col span={24}>
        <ProFormTextArea
          name="cause"
          label={t('app.kuaizhizao.quality.qms.caCause')}
          fieldProps={{ rows: 2 }}
        />
      </Col>
      <Col span={24}>
        <ProFormTextArea
          name="correction"
          label={t('app.kuaizhizao.quality.qms.caCorrection')}
          fieldProps={{ rows: 2 }}
        />
      </Col>
      <Col span={24}>
        <ProFormTextArea
          name="prevention"
          label={t('app.kuaizhizao.quality.qms.caPrevention')}
          fieldProps={{ rows: 2 }}
        />
      </Col>
      <Col span={8}>
        <ProFormSwitch name="need_eight_d" label={t('app.kuaizhizao.quality.qms.caNeedEightD')} />
      </Col>
      <Col span={8}>
        <ProFormText name="eight_d_code" label={t('app.kuaizhizao.quality.qms.caEightDCode')} />
      </Col>
      <Col span={8}>
        <ProFormText name="verifier_name" label={t('app.kuaizhizao.quality.qms.caVerifier')} />
      </Col>
      <Col span={8}>
        <ProFormDatePicker name="verified_on" label={t('app.kuaizhizao.quality.qms.caVerifiedOn')} />
      </Col>
      <Col span={24}>
        <ProFormTextArea
          name="verification_conclusion"
          label={t('app.kuaizhizao.quality.qms.caVerificationConclusion')}
          fieldProps={{ rows: 2 }}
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
        permission="kuaizhizao:quality-management-corrective-actions:read"
        fallback={<Empty description={t('app.kuaizhizao.quality.qms.noPermission')} style={{ marginTop: 120 }} />}
      >
        <DocumentFormPageLayout header={correctiveActionFormPageHeader}>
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
                {correctiveActionFormFields}
              </ProForm>
            </div>
          </Spin>
        </DocumentFormPageLayout>
      </PermissionGuard>
    );
  }

  return (
    <PermissionGuard
      permission="kuaizhizao:quality-management-corrective-actions:read"
      fallback={<Empty description={t('app.kuaizhizao.quality.qms.noPermission')} style={{ marginTop: 120 }} />}
    >
      <ListPageTemplate>
        <UniTable<QmsCorrectiveAction>
          headerTitle={t('app.kuaizhizao.menu.quality-management.corrective-actions')}
          actionRef={actionRef}
          rowKey="id"
          columns={columns}
          showAdvancedSearch
          columnPersistenceId="apps.kuaizhizao.pages.quality-management.corrective-actions-width-v1"
          skipFuzzyPinyinClientFilter
          toolBarRender={() =>
            canCreate
              ? [
                  <Tooltip key="add" title={t('common.shortcutNewHover')}>
                    <Button type="primary" icon={<PlusOutlined />} onClick={handleCreate}>
                      {t('app.kuaizhizao.quality.qms.createCorrectiveAction')}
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
              keys.map((key) => qualityQmsApi.correctiveActions.delete(Number(key))),
            );
            messageApi.success(t('common.batchDeleteSuccess', { count: keys.length }));
            actionRef.current?.reload();
          }}
          request={async (params, _sort, _filter, searchFormValues) => {
            const pageSize = params.pageSize || 20;
            const skip = ((params.current || 1) - 1) * pageSize;
            const res = await qualityQmsApi.correctiveActions.list({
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

export default CorrectiveActionsPage;

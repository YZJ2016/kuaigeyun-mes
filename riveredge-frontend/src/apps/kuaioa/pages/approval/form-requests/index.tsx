import React, { useEffect, useMemo, useState } from 'react';
import { Descriptions } from 'antd';
import { useTranslation } from 'react-i18next';
import { MODAL_CONFIG } from '../../../../../components/layout-templates';
import { getFileDownloadUrlWithToken } from '../../../../../services/file';
import { getDepartmentTree } from '../../../../../services/department';
import { resolveUserIdLabels } from '../../../../../utils/userDisplay';
import { useCurrentUser } from '../../../../../hooks/useCurrentUser';
import KuaioaCrudListPage from '../../../components/KuaioaCrudListPage';
import FormRequestModalBody from '../../../components/FormRequestModalBody';
import {
  renderDynamicFieldReadonly,
  serializeDynamicFormValues,
  dynamicFormValuesFromRecord,
} from '../../../components/OaDynamicFormFields';
import { GENERAL_SIGNOFF_BUSINESS_TYPES } from '../../../constants/generalSignoffBusinessTypes';
import { resolveFormRequestAuditNodeKey } from '../../../constants/formRequestAuditNode';
import { validateFormRequestBusinessBeforeSubmit } from '../../../utils/formRequestSubmitValidation';
import { flattenDepartmentOptions } from '../../../utils/oaLookupFields';
import type { OaFormFieldSchema } from '../../../utils/oaFormSchema';
import {
  createFormRequest,
  deleteFormRequest,
  getFormRequest,
  listFormRequests,
  listFormTemplates,
  updateFormRequest,
  type FormTemplate,
} from '../../../services/forms';
import { normalizeFieldsSchema } from '../../../utils/oaFormSchema';
import { buildOaApprovalStatusEnum } from '../../../utils/oaFormEnums';

function idList(value: unknown): number[] {
  if (!Array.isArray(value)) return [];
  return value
    .map((item) => (item && typeof item === 'object' ? Number((item as { id?: unknown }).id) : Number(item)))
    .filter((n) => Number.isFinite(n) && n > 0);
}

const FormRequestDetailBody: React.FC<{
  record: Record<string, unknown>;
  template?: FormTemplate;
}> = ({ record, template }) => {
  const { t } = useTranslation();
  const currentUser = useCurrentUser();
  const schema = useMemo(
    () => normalizeFieldsSchema(template?.fields_schema),
    [template],
  );
  const formData =
    record.form_data && typeof record.form_data === 'object'
      ? (record.form_data as Record<string, unknown>)
      : {};
  const [userNameMap, setUserNameMap] = useState<Map<number, string>>(new Map());
  const [deptNameMap, setDeptNameMap] = useState<Map<number, string>>(new Map());

  useEffect(() => {
    let cancelled = false;
    const userIds = new Set<number>();
    const deptIds = new Set<number>();
    for (const field of schema) {
      if (field.type === 'user_ids') {
        for (const id of idList(formData[field.name])) userIds.add(id);
      }
      if (field.type === 'department_ids') {
        for (const id of idList(formData[field.name])) deptIds.add(id);
      }
    }
    void (async () => {
      if (userIds.size) {
        const map = await resolveUserIdLabels(Array.from(userIds), currentUser ?? undefined);
        if (!cancelled) setUserNameMap(map);
      }
      if (deptIds.size) {
        try {
          const res = await getDepartmentTree({ host_resource: 'kuaioa:form-request' });
          const flat = flattenDepartmentOptions(res.items ?? [], '', 'id');
          if (!cancelled) {
            setDeptNameMap(new Map(flat.map((o) => [Number(o.value), o.label])));
          }
        } catch {
          const res = await getDepartmentTree().catch(() => null);
          if (!cancelled && res) {
            const flat = flattenDepartmentOptions(res.items ?? [], '', 'id');
            setDeptNameMap(new Map(flat.map((o) => [Number(o.value), o.label])));
          }
        }
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [schema, record.id]);

  if (!schema.length) return null;

  const renderValue = (field: OaFormFieldSchema, value: unknown): React.ReactNode => {
    if (field.type === 'user_ids') {
      const ids = idList(value);
      if (!ids.length) return '-';
      return ids.map((id) => userNameMap.get(id) || String(id)).join('、');
    }
    if (field.type === 'department_ids') {
      const ids = idList(value);
      if (!ids.length) return '-';
      return ids.map((id) => deptNameMap.get(id) || String(id)).join('、');
    }
    if (field.type === 'file') {
      const uuid = typeof value === 'string' ? value.trim() : '';
      if (!uuid) return '-';
      return (
        <a
          href="#"
          onClick={(event) => {
            event.preventDefault();
            void getFileDownloadUrlWithToken(uuid).then((url) => {
              window.open(url, '_blank', 'noopener,noreferrer');
            });
          }}
        >
          {t('app.kuaioa.common.viewAttachment')}
        </a>
      );
    }
    return renderDynamicFieldReadonly(field, value);
  };

  return (
    <Descriptions
      column={2}
      size="small"
      items={schema.map((field) => ({
        key: field.name,
        label: field.label,
        children: renderValue(field, formData[field.name]),
      }))}
    />
  );
};

const FormRequestsPage: React.FC = () => {
  const { t } = useTranslation();
  const statusEnum = useMemo(() => buildOaApprovalStatusEnum(t), [t]);
  const [templates, setTemplates] = useState<FormTemplate[]>([]);

  useEffect(() => {
    void listFormTemplates().then((res) => setTemplates(res.items));
  }, []);

  const templateById = useMemo(
    () => new Map(templates.map((item) => [item.id, item])),
    [templates],
  );

  const businessTypeOptions = GENERAL_SIGNOFF_BUSINESS_TYPES.map((item) => ({
    label: t(item.labelKey),
    value: item.code,
  }));

  return (
    <KuaioaCrudListPage
      createButtonKey="app.kuaioa.formRequest.createButton"
      resource="kuaioa:form-request"
      codeField="request_code"
      nameField="title"
      autoGenerateCode
      modalWidth={MODAL_CONFIG.STANDARD_WIDTH}
      statusEnum={statusEnum}
      statusPresentation="lifecycle"
      detailVariant="approval"
      getDetailFn={getFormRequest}
      auditWorkflow={{
        entityType: 'kuaioa_form_request',
        resourcePrefix: 'kuaioa:form-request',
        auditNodeKey: (record) =>
          resolveFormRequestAuditNodeKey(record.business_type as string | null),
        entityNameKey: 'app.kuaioa.formRequest.entityName',
        beforeAction: (action, record) => {
          if (action !== 'submit' && action !== 'submit_review') return null;
          const template = templateById.get(Number(record.template_id));
          return validateFormRequestBusinessBeforeSubmit(
            t,
            record.business_type as string | null,
            (record.form_data ?? null) as Record<string, unknown> | null,
            template ? normalizeFieldsSchema(template.fields_schema) : null,
          );
        },
      }}
      fields={[
        { name: 'request_code', labelKey: 'app.kuaioa.formRequest.code', width: 150 },
        { name: 'title', labelKey: 'app.kuaioa.formRequest.title', required: true, width: 200 },
        { name: 'template_code', labelKey: 'app.kuaioa.formTemplate.code', width: 120 },
        {
          name: 'business_type',
          labelKey: 'app.kuaioa.formTemplate.businessType',
          width: 140,
          type: 'select',
          options: businessTypeOptions,
        },
        { name: 'applicant_name', labelKey: 'app.kuaioa.common.applicant', width: 100 },
        { name: 'department_name', labelKey: 'app.kuaioa.common.department', hideInTable: true },
        { name: 'status', labelKey: 'common.status', width: 100 },
        { name: 'notes', labelKey: 'common.remark', hideInTable: true, type: 'textarea' },
      ]}
      listFn={listFormRequests}
      createFn={createFormRequest}
      updateFn={updateFormRequest}
      deleteFn={deleteFormRequest}
      columnPersistenceId="apps.kuaioa.form-request.list-v3"
      mapRecordToFormValues={(record) => {
        const template = templateById.get(Number(record.template_id));
        const schema = normalizeFieldsSchema(template?.fields_schema);
        return {
          template_id: record.template_id ?? undefined,
          title: record.title,
          department_name: record.department_name,
          notes: record.notes,
          ...dynamicFormValuesFromRecord(schema, record),
        };
      }}
      mapFormValuesToPayload={(values) => {
        const template = templateById.get(Number(values.template_id));
        const schema = normalizeFieldsSchema(template?.fields_schema);
        return {
          template_id: values.template_id,
          title: values.title,
          department_name: values.department_name,
          notes: values.notes,
          form_data: serializeDynamicFormValues(schema, values),
        };
      }}
      renderModalBody={(form, editing) => (
        <FormRequestModalBody form={form} editing={editing} templates={templates} />
      )}
      renderDetailBody={(record) => (
        <FormRequestDetailBody
          record={record}
          template={templateById.get(Number(record.template_id))}
        />
      )}
      detailBodyTitleKey="app.kuaioa.formRequest.formData"
    />
  );
};

export default FormRequestsPage;

/**
 * 轻办公通用 CRUD 列表页（unitable-list / kuaioa 样板壳）
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ActionType,
  ProColumns,
  ProFormDatePicker,
  ProFormDigit,
  ProFormField,
  ProFormSelect,
  ProFormSwitch,
  ProFormText,
  ProFormTextArea,
  ProFormTimePicker,
} from '@ant-design/pro-components';
import { App, Button, Checkbox, Col, DatePicker, Form, Row, Space, Tabs } from 'antd';
import type { FormInstance } from 'antd';
import dayjs, { type Dayjs } from 'dayjs';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router-dom';
import { ThemedSegmented } from '../../../components/themed-segmented';
import { UniTable } from '../../../components/uni-table';
import {
  FORM_LAYOUT,
  FormModalGridBlock,
  FormModalTemplate,
  ListPageTemplate,
  MODAL_CONFIG,
} from '../../../components/layout-templates';
import { useResourcePermissions } from '../../../hooks/useResourcePermissions';
import { rowActionKind, rowActionLabelKeep } from '../../../components/uni-action';
import { ActionConfirmPopconfirm } from '../../../components/action-confirm';
import { UniWorkflowActions } from '../../../components/uni-workflow-actions';
import {
  alignProColumns,
  GLOBAL_DOC_LIST_FIELD_RANK,
} from '../../kuaizhizao/pages/sales-management/shared/documentFieldAlignment';
import { buildDocumentAuditColumns } from '../../kuaizhizao/pages/shared/documentAuditColumns';
import {
  formatAmount,
  formatDateBySiteSetting,
  formatDateTimeBySiteSetting,
  formatPrice,
  formatQuantity,
} from '../../../utils/format';
import { UNI_TABLE_MARKER_BADGE_COLUMN_DEFAULTS } from '../../../utils/uniTableLayoutColumns';
import KuaioaDetailDrawer, { type KuaioaDetailDrawerVariant } from './KuaioaDetailDrawer';
import {
  renderOaActiveTag,
  renderOaApprovalStatusTag,
  renderOaStatusMarker,
  renderOaTypeMarker,
  renderOaYesNoTag,
} from '../utils/oaListPresentation';
import { mapOaFormValuesToPayload, mapOaRecordToFormValues } from '../utils/oaFormDateUtils';
import { pickListSearchKeyword, pickSearchString } from '../../../utils/tableQueryKey';
import {
  resolveOaLookupKind,
  shouldSkipOaFormField,
  stripOaLookupPayload,
} from '../utils/oaLookupFields';
import { useCurrentUser } from '../../../hooks/useCurrentUser';
import { materialApi } from '../../master-data/services/material';
import { searchReferenceDisplay } from '../../../utils/referenceDisplay';
import OaLookupField from './OaLookupField';
import OaSingleFileField from './OaSingleFileField';
import { searchUserDisplay } from '../../../services/user';
import { formatUserDisplayLabel } from '../../../utils/userDisplay';

export type KuaioaFieldConfig = {
  name: string;
  labelKey: string;
  type?:
    | 'text'
    | 'textarea'
    | 'select'
    | 'switch'
    | 'number'
    | 'date'
    | 'time'
    | 'datetime'
    | 'month'
    | 'year'
    | 'file'
    | 'user'
    | 'userIds'
    | 'customer'
    | 'material'
    | 'department'
    | 'supplier'
    | 'operation'
    | 'userId';
  options?: Array<{ label: string; value: string | number | boolean }>;
  /** select / userIds 多选 */
  mode?: 'multiple';
  /** 表单只读展示（如选人后回填原生活费） */
  readonly?: boolean;
  required?: boolean;
  hideInTable?: boolean;
  hideInForm?: boolean;
  /** 详情抽屉不渲染该字段（原始 id 等有展示字段替代时用） */
  hideInDetail?: boolean;
  /** type='userId'：选人控件下方附加节点（如「没有账号？一键创建」） */
  userIdExtra?: React.ReactNode;
  /** type='userId'：选中账号后若该表单项为空则回填姓名 */
  userIdFillNameField?: string;
  /** 配合 formTabs：字段归属的 Tab key；未设时归入第一个 Tab */
  formTab?: string;
  /** type='month' 高级搜索：允许截止月勾选「至今」（默认开） */
  monthSearchAllowPresentEnd?: boolean;
  width?: number;
  /** 表单栅格列宽；未设时 textarea/file 通栏 24，其余半宽 12 */
  formColSpan?: 12 | 24;
};

export type KuaioaActionConfig = {
  key: string;
  labelKey: string;
  icon?: React.ReactNode;
  onClick: (record: Record<string, unknown>) => Promise<void> | void;
  visible?: (record: Record<string, unknown>) => boolean;
  /** 为 true 时须具备 update 权限才展示 */
  requireUpdate?: boolean;
  /** 为 true 时不弹操作成功、不自动 reload（如打开二次 Modal） */
  deferSuccess?: boolean;
};

export type KuaioaAuditWorkflowConfig = {
  entityType: string;
  resourcePrefix: string;
  /** 静态 node key；函数形态按行解析（如自定义申请按 business_type 分流） */
  auditNodeKey?: string | ((record: Record<string, unknown>) => string | undefined);
  entityNameKey?: string;
  /** 工作流动作前置校验；返回错误文案则中断 */
  beforeAction?: (
    action: string,
    record: Record<string, unknown>,
  ) => string | null | undefined | Promise<string | null | undefined>;
};

/** lifecycle：审批流程态右固定 StatusTag；marker：台账/启用类 MarkerTag */
export type KuaioaStatusPresentation = 'lifecycle' | 'marker';

/** 月份范围搜索「至今」哨兵（与上游 pro 契约一致） */
const OA_MONTH_PRESENT = '__present__';

type OaMonthRangeSearchValue =
  | [Dayjs | undefined, Dayjs | typeof OA_MONTH_PRESENT | undefined]
  | undefined;

function currentMonthKey(): string {
  return dayjs().format('YYYY-MM');
}

/** 月份搜索值 → {from,to}（「至今」按站点当前自然月解析） */
function resolveOaMonthRangeParam(raw: unknown): { from?: string; to?: string } {
  const toYm = (v: unknown): string | undefined => {
    if (v == null || v === '') return undefined;
    if (v === OA_MONTH_PRESENT) return OA_MONTH_PRESENT;
    if (dayjs.isDayjs(v)) return v.isValid() ? v.format('YYYY-MM') : undefined;
    const text = String(v).trim();
    if (/^\d{4}-\d{2}$/.test(text)) return text;
    const parsed = dayjs(text);
    return parsed.isValid() ? parsed.format('YYYY-MM') : undefined;
  };
  if (Array.isArray(raw)) {
    const from = toYm(raw[0]);
    if (!from) return {};
    const endRaw = raw[1];
    if (endRaw === OA_MONTH_PRESENT) return { from, to: currentMonthKey() };
    const to = toYm(endRaw);
    if (!to) return { from, to: from };
    return from > to ? { from: to, to: from } : { from, to };
  }
  const single = toYm(raw);
  if (!single) return {};
  if (single === OA_MONTH_PRESENT) return { from: currentMonthKey(), to: currentMonthKey() };
  return { from: single, to: single };
}

/** 高级搜索：月份范围选择（截止可勾选「至今」） */
const OaMonthRangeSearch: React.FC<{
  value?: OaMonthRangeSearchValue;
  onChange?: (v: OaMonthRangeSearchValue) => void;
  allowPresentEnd?: boolean;
}> = ({ value, onChange, allowPresentEnd = true }) => {
  const { t } = useTranslation();
  const start = Array.isArray(value) ? value[0] : undefined;
  const endRaw = Array.isArray(value) ? value[1] : undefined;
  const present = endRaw === OA_MONTH_PRESENT;
  return (
    <Space size={4}>
      <DatePicker.RangePicker
        picker="month"
        allowClear
        size="small"
        disabled={[false, present]}
        value={
          [start ?? null, present ? null : ((endRaw as Dayjs | undefined) ?? null)] as [
            Dayjs | null,
            Dayjs | null,
          ]
        }
        onChange={(v) => {
          const s = v?.[0] ?? undefined;
          const e = v?.[1] ?? undefined;
          if (!s && !e) {
            onChange?.(undefined);
            return;
          }
          onChange?.([s, present ? OA_MONTH_PRESENT : e]);
        }}
      />
      {allowPresentEnd ? (
        <Checkbox
          checked={present}
          onChange={(e) => {
            if (e.target.checked) {
              onChange?.([start, OA_MONTH_PRESENT]);
            } else {
              onChange?.(start ? [start, undefined] : undefined);
            }
          }}
        >
          {t('app.kuaioa.payroll.yearMonthEndPresent')}
        </Checkbox>
      ) : null}
    </Space>
  );
};

const OA_WORKFLOW_DRAFT = ['draft'];
const OA_WORKFLOW_PENDING = ['pending'];
const OA_WORKFLOW_APPROVED = ['approved'];
const OA_WORKFLOW_REJECTED = ['rejected', 'cancelled'];

type Props = {
  createButtonKey: string;
  resource: string;
  columnPersistenceId?: string;
  rowKey?: string;
  codeField?: string;
  nameField?: string;
  fields: KuaioaFieldConfig[];
  listFn: (params?: Record<string, unknown>) => Promise<{ items: Record<string, unknown>[]; total: number }>;
  createFn?: (data: Record<string, unknown>) => Promise<unknown>;
  updateFn?: (id: number, data: Record<string, unknown>) => Promise<unknown>;
  deleteFn?: (id: number) => Promise<void>;
  extraActions?: KuaioaActionConfig[];
  statusEnum?: Record<string, { text: string; status?: string }>;
  statusPresentation?: KuaioaStatusPresentation;
  autoGenerateCode?: boolean;
  showAuditColumns?: boolean;
  auditWorkflow?: KuaioaAuditWorkflowConfig;
  detailVariant?: KuaioaDetailDrawerVariant;
  getDetailFn?: (id: number) => Promise<Record<string, unknown>>;
  renderDetailExtra?: (record: Record<string, unknown>, reload: () => void) => React.ReactNode;
  /** 详情抽屉正文板块（申请内容/明细表等），渲染进 lines 插槽而非右上角 extra */
  renderDetailBody?: (record: Record<string, unknown>) => React.ReactNode;
  /** renderDetailBody 板块标题 key；默认明细 */
  detailBodyTitleKey?: string;
  /** 自定义 Modal 表单区（替换默认 fields 渲染） */
  renderModalBody?: (form: FormInstance, editing: Record<string, unknown> | null) => React.ReactNode;
  /** 表单按 Tab 分组；字段用 formTab 指定归属，未指定归入首个 Tab */
  formTabs?: Array<{ key: string; labelKey: string }>;
  /** 打开编辑时映射表单初值 */
  mapRecordToFormValues?: (record: Record<string, unknown>) => Record<string, unknown>;
  /** 提交前映射 API payload */
  mapFormValuesToPayload?: (values: Record<string, unknown>) => Record<string, unknown>;
  /** 表单值变化（如请假自动算天数） */
  onFormValuesChange?: (
    changed: Record<string, unknown>,
    allValues: Record<string, unknown>,
    form: FormInstance,
  ) => void;
  /** 部门下拉额外选项（员工档案部门名等），与部门树合并 */
  departmentExtraOptions?: Array<{ label: string; value: string }>;
  /** 默认 STANDARD_WIDTH（双栏）。有明细 Table 时传 LARGE_WIDTH */
  modalWidth?: number;
  /**
   * 无明细表默认开 grid 双列。表单模板等含 Table 的 Modal 必须传 false，
   * 并在 renderModalBody 里手写 Row/Col，Table 放在 Row 外。
   */
  modalGrid?: boolean;
  /** 提供时展示「全部 / 即将到期」切换，并调用独立 list API */
  expiringListFn?: (params?: Record<string, unknown>) => Promise<{ items: Record<string, unknown>[]; total: number }>;
  /** 创建成功后回调（须 createFn 返回新建记录） */
  onCreateSuccess?: (record: Record<string, unknown>) => void;
  /** 新建弹窗打开时的默认字段值 */
  createFormDefaults?: Record<string, unknown>;
  /**
   * URL 查询参数名。参数存在时自动打开新建弹窗一次（如工资登记 ?register=1）。
   * 关闭弹窗时会清掉该查询参数。
   */
  autoOpenCreateQuery?: string;
  /** 列表表上方说明（流程提示等） */
  listBanner?: React.ReactNode;
  /** 业务列之后、审计列之前追加列（如 L54 capabilities） */
  listExtraColumns?: ProColumns<Record<string, unknown>>[];
  /** 变更时触发表格 reload（如下发成功后） */
  reloadSignal?: number;
  /** 工具栏新建按钮左侧追加节点（如行业包一键生成） */
  toolBarActionsBeforeCreate?: React.ReactNode[];
  /** 列表导出（须 manifest export 权限） */
  showExportButton?: boolean;
  onExport?: (
    type: 'currentPage' | 'selected' | 'all',
    selectedRowKeys?: React.Key[],
    pageData?: Record<string, unknown>[],
  ) => Promise<void>;
  /** 列表批量导入（须 manifest import 权限 + 完整模板） */
  showImportButton?: boolean;
  onImport?: (data: unknown[][]) => void | boolean | Promise<void | boolean>;
  importHeaders?: string[];
  importExampleRow?: string[];
  importColumnOptions?: Array<string[] | undefined>;
  importFieldMap?: Record<string, string>;
  importTemplateName?: string;
  /** 模板列变更时 bump，使 UniImport 在线表与下载模板一致 */
  importTemplateRevision?: string;
  /**
   * 删除按钮之后追加工具栏动作（如集团「分配」下拉）。
   * 由页面按当前勾选键与行缓存渲染，未传时行为不变。
   */
  renderToolBarActionsAfterDelete?: (
    selectedRowKeys: React.Key[],
    selectedRows: Record<string, unknown>[],
  ) => React.ReactNode[];
};

type KuaioaListScope = 'all' | 'expiring';

const TYPE_MARKER_FIELDS = new Set([
  'category',
  'plan_type',
  'license_type',
  'asset_category',
  'leave_type',
  'seal_type',
  'record_kind',
  'template_kind',
]);

const KuaioaCrudListPage: React.FC<Props> = ({
  createButtonKey,
  resource,
  columnPersistenceId,
  rowKey = 'id',
  codeField = 'code',
  nameField = 'name',
  fields,
  listFn,
  createFn,
  updateFn,
  deleteFn,
  extraActions = [],
  statusEnum,
  statusPresentation = 'marker',
  autoGenerateCode = false,
  showAuditColumns = true,
  auditWorkflow,
  detailVariant = 'master',
  getDetailFn,
  renderDetailExtra,
  renderDetailBody,
  detailBodyTitleKey,
  renderModalBody,
  formTabs,
  mapRecordToFormValues,
  mapFormValuesToPayload,
  onFormValuesChange,
  departmentExtraOptions,
  modalWidth,
  modalGrid = true,
  expiringListFn,
  onCreateSuccess,
  createFormDefaults,
  autoOpenCreateQuery,
  listBanner,
  listExtraColumns,
  reloadSignal,
  toolBarActionsBeforeCreate,
  showExportButton = false,
  onExport,
  showImportButton = false,
  onImport,
  importHeaders,
  importExampleRow,
  importColumnOptions,
  importFieldMap,
  importTemplateName,
  importTemplateRevision,
  renderToolBarActionsAfterDelete,
}) => {
  const { t } = useTranslation();
  const currentUser = useCurrentUser();
  const [searchParams, setSearchParams] = useSearchParams();
  const initialScope: KuaioaListScope =
    expiringListFn && searchParams.get('scope') === 'expiring' ? 'expiring' : 'all';
  const { message: messageApi } = App.useApp();
  const actionRef = useRef<ActionType>();
  const tableRowsRef = useRef<Record<string, unknown>[]>([]);
  const perms = useResourcePermissions(resource);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Record<string, unknown> | null>(null);
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([]);
  const [detailOpen, setDetailOpen] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailRecord, setDetailRecord] = useState<Record<string, unknown> | null>(null);
  const [listScope, setListScope] = useState<KuaioaListScope>(initialScope);
  const [form] = Form.useForm();
  const deepLinkHandledRef = useRef<string | null>(null);
  const createDeepLinkHandledRef = useRef<string | null>(null);

  useEffect(() => {
    if (expiringListFn && searchParams.get('scope') === 'expiring') {
      setListScope('expiring');
    }
  }, [expiringListFn, searchParams]);

  const persistenceId =
    columnPersistenceId ?? `apps.kuaioa.${resource.replace(':', '.')}.list-v5`;

  const reloadTable = useCallback(() => {
    actionRef.current?.reload();
  }, []);

  useEffect(() => {
    if (reloadSignal != null && reloadSignal > 0) {
      reloadTable();
    }
  }, [reloadSignal, reloadTable]);

  const resolveFormValues = useCallback(
    (record: Record<string, unknown>) => {
      const base = mapOaRecordToFormValues(fields, record);
      return mapRecordToFormValues ? mapRecordToFormValues(base) : base;
    },
    [fields, mapRecordToFormValues],
  );

  const hydrateLookupValues = useCallback(
    async (record: Record<string, unknown>, values: Record<string, unknown>) => {
      const next = { ...values };
      const materialCode = record.material_code != null ? String(record.material_code).trim() : '';
      if (materialCode) {
        const res = await materialApi.list({ keyword: materialCode, limit: 8, isActive: true });
        const match = res.items.find(
          (item) => item.mainCode === materialCode || item.code === materialCode,
        );
        if (match?.id != null) next._material_id = match.id;
      }
      const customerName = record.customer_name != null ? String(record.customer_name).trim() : '';
      if (customerName) {
        const res = await searchReferenceDisplay({
          resource: 'master-data:supply-chain:customer',
          hostResource: resource,
          keyword: customerName,
          pageSize: 8,
        });
        const match = res.items.find((item) => item.name === customerName);
        if (match?.id != null) next._customer_id = match.id;
      }
      for (const field of fields) {
        if (resolveOaLookupKind(field) !== 'user') continue;
        const idKey = field.name.endsWith('_name') ? `${field.name.slice(0, -5)}_id` : `${field.name}_id`;
        const id = Number(record[idKey]);
        if (Number.isFinite(id) && id > 0) {
          next[`_pick_${field.name}`] = id;
        }
      }
      return next;
    },
    [fields, resource],
  );

  const openEdit = (record: Record<string, unknown>) => {
    setEditing(record);
    const base = resolveFormValues(record);
    form.setFieldsValue(base);
    setModalOpen(true);
    void hydrateLookupValues(record, base)
      .then((hydrated) => {
        form.setFieldsValue(hydrated);
      })
      .catch((error: { message?: string }) => {
        messageApi.warning(error?.message || t('common.operationFailed'));
      });
  };

  const openCreate = useCallback(() => {
    setEditing(null);
    form.resetFields();
    const defaults: Record<string, unknown> = {};
    const hasApplicant = fields.some((field) => field.name === 'applicant_name');
    const hasDepartment = fields.some((field) => field.name === 'department_name');
    if (hasApplicant && currentUser?.id) {
      const displayName = currentUser.full_name || currentUser.username;
      defaults.applicant_id = currentUser.id;
      defaults.applicant_name = displayName;
      defaults._pick_applicant_name = currentUser.id;
    }
    if (hasDepartment && currentUser?.department?.name) {
      defaults.department_name = currentUser.department.name;
    }
    if (createFormDefaults) {
      Object.assign(defaults, createFormDefaults);
    }
    if (Object.keys(defaults).length) {
      form.setFieldsValue(defaults);
    }
    setModalOpen(true);
  }, [createFormDefaults, currentUser, fields, form]);

  const clearCreateDeepLink = useCallback(() => {
    if (!autoOpenCreateQuery || !searchParams.has(autoOpenCreateQuery)) return;
    const next = new URLSearchParams(searchParams);
    next.delete(autoOpenCreateQuery);
    setSearchParams(next, { replace: true });
    createDeepLinkHandledRef.current = null;
  }, [autoOpenCreateQuery, searchParams, setSearchParams]);

  useEffect(() => {
    if (!autoOpenCreateQuery || !createFn) return;
    const raw = searchParams.get(autoOpenCreateQuery);
    if (raw == null) {
      createDeepLinkHandledRef.current = null;
      return;
    }
    const key = `${autoOpenCreateQuery}=${raw}`;
    if (createDeepLinkHandledRef.current === key) return;
    if (!perms.canCreate) return;
    createDeepLinkHandledRef.current = key;
    openCreate();
  }, [autoOpenCreateQuery, createFn, openCreate, perms.canCreate, searchParams]);

  const closeModal = useCallback(() => {
    setModalOpen(false);
    clearCreateDeepLink();
  }, [clearCreateDeepLink]);

  const openDetail = useCallback(
    async (record: Record<string, unknown>) => {
      setDetailOpen(true);
      setDetailLoading(true);
      setDetailRecord(record);
      try {
        if (getDetailFn && record.id != null) {
          const fresh = await getDetailFn(Number(record.id));
          setDetailRecord(fresh);
        }
      } catch (error: any) {
        messageApi.error(error?.message || t('common.operationFailed'));
      } finally {
        setDetailLoading(false);
      }
    },
    [getDetailFn, messageApi, t],
  );

  const deepLinkId = searchParams.get('id');

  useEffect(() => {
    if (!deepLinkId || deepLinkHandledRef.current === deepLinkId) return;
    const id = Number(deepLinkId);
    if (!Number.isFinite(id) || id <= 0) return;
    deepLinkHandledRef.current = deepLinkId;
    const cached = tableRowsRef.current.find((row) => Number(row.id) === id);
    void openDetail(cached ?? { id });
  }, [deepLinkId, openDetail]);

  const handleSubmit = async (values: Record<string, unknown>) => {
    const serialized = stripOaLookupPayload(mapOaFormValuesToPayload(fields, values));
    const payload = mapFormValuesToPayload ? mapFormValuesToPayload(serialized) : serialized;
    try {
      if (editing?.id) {
        await updateFn?.(Number(editing.id), payload);
        messageApi.success(t('common.updateSuccess'));
      } else {
        const created = await createFn?.(payload);
        messageApi.success(t('common.createSuccess'));
        if (created && typeof created === 'object') {
          onCreateSuccess?.(created as Record<string, unknown>);
        }
      }
      setModalOpen(false);
      clearCreateDeepLink();
      reloadTable();
    } catch (error: any) {
      messageApi.error(error?.message || t('common.operationFailed'));
    }
  };

  const executeDelete = useCallback(async (record: Record<string, unknown>) => {
    try {
            await deleteFn?.(Number(record.id));
            messageApi.success(t('common.deleteSuccess'));
            reloadTable();
          } catch (error: any) {
            messageApi.error(error?.message || t('common.operationFailed'));
          }
  }, [deleteFn, messageApi, reloadTable, t]);

  const handleBatchDelete = useCallback(
    async (keys: React.Key[]) => {
      try {
        for (const key of keys) {
      await deleteFn?.(Number(key));
        }
    messageApi.success(t('common.batchDeleteSuccess', { count: keys.length }));
        setSelectedRowKeys([]);
        reloadTable();
      } catch (error: any) {
        messageApi.error(error?.message || t('common.operationFailed'));
      }
    },
    [deleteFn, messageApi, reloadTable, t],
  );

  const columns = useMemo<ProColumns<Record<string, unknown>>[]>(() => {
    const keepWidthProps = (width?: number) =>
      width
        ? {
            width,
            minWidth: width,
            uniTableKeepWidth: true as const,
            resizable: false as const,
          }
        : {};

    const statusField = fields.find((f) => !f.hideInTable && f.name === 'status');
    const businessFields = fields.filter((f) => !f.hideInTable && f.name !== 'status');

    const base: ProColumns<Record<string, unknown>>[] = businessFields.map((field) => {
      const isNameRemainder = field.name === nameField;
      const col: ProColumns<Record<string, unknown>> = {
        title: t(field.labelKey),
        dataIndex: field.name,
        ellipsis: true,
      };

      if (isNameRemainder) {
        // 与车辆管理同构：名称/标题唯一 RemainderFlex，禁止全 KeepWidth
        col.minWidth = field.width ?? 140;
        col.uniTableRemainderFlex = true;
        col.uniTablePrimaryFlex = true;
        col.resizable = false;
      } else if (field.type === 'switch') {
        Object.assign(col, UNI_TABLE_MARKER_BADGE_COLUMN_DEFAULTS);
      } else {
        Object.assign(col, keepWidthProps(field.width));
      }

      if (field.type === 'switch') {
        col.hideInSearch = true;
        col.render = (_, row) =>
          field.name === 'is_active'
            ? renderOaActiveTag(t, Boolean(row[field.name]))
            : renderOaYesNoTag(t, Boolean(row[field.name]));
        return col;
      }

      if (field.type === 'month') {
        col.render = (_, row) => {
          const raw = row[field.name];
          return raw == null || raw === '' ? '—' : String(raw);
        };
        col.search = {
          renderFormItem: (_dom, { value, onChange }) => (
            <OaMonthRangeSearch
              value={value as OaMonthRangeSearchValue}
              onChange={onChange}
              allowPresentEnd={field.monthSearchAllowPresentEnd !== false}
            />
          ),
        };
        return col;
      }

      if (field.type === 'date' || field.name.endsWith('_date')) {
        col.hideInSearch = true;
        col.render = (_, row) => {
          const raw = row[field.name];
          return raw ? formatDateBySiteSetting(String(raw)) : '-';
        };
        return col;
      }

      if (field.type === 'time') {
        col.hideInSearch = true;
        col.render = (_, row) => {
          const raw = row[field.name];
          if (raw == null || raw === '') return '-';
          const text = String(raw).trim();
          return text.length >= 5 ? text.slice(0, 5) : text;
        };
        return col;
      }

      if (field.type === 'datetime' || field.name.endsWith('_at')) {
        col.hideInSearch = true;
        col.render = (_, row) => {
          const raw = row[field.name];
          return raw ? formatDateTimeBySiteSetting(String(raw)) : '-';
        };
        return col;
      }

      if (field.type === 'number') {
        col.hideInSearch = true;
        col.render = (_, row) => {
          const raw = row[field.name];
          if (raw == null || raw === '') return '—';
          const name = field.name.toLowerCase();
          // 年份等整数标识不走千分位数量格式
          if (name === 'year' || name.endsWith('_year') || name === 'plan_year') {
            const n = Number(raw);
            return Number.isFinite(n) ? String(Math.trunc(n)) : String(raw);
          }
          if (name === 'unit_price' || name.endsWith('_unit_price')) {
            return formatPrice(raw);
          }
          if (
            /(?:^|_)(?:amount|wage|allowance|tax|deduct|payout|fee|insurance|balance|earning|compensation|salary)(?:$|_)/.test(
              name,
            ) ||
            name.endsWith('_amount') ||
            name.includes('amount')
          ) {
            return formatAmount(raw);
          }
          // 数量 / 工时 / 天数 / 倍率等：跟随站点数量小数位并去掉无意义尾零
          return formatQuantity(raw);
        };
        return col;
      }

      if (TYPE_MARKER_FIELDS.has(field.name) || field.type === 'select') {
        const hideSearch = TYPE_MARKER_FIELDS.has(field.name) && field.type !== 'select';
        if (hideSearch) {
          col.hideInSearch = true;
        }
        if (field.options?.length) {
          col.valueEnum = Object.fromEntries(
            field.options.map((o) => [String(o.value), { text: o.label }]),
          );
        }
        col.render = (_, row) => {
          const raw = row[field.name];
          const values = Array.isArray(raw)
            ? raw.map((v) => String(v ?? '').trim()).filter(Boolean)
            : raw == null || raw === ''
              ? []
              : [String(raw).trim()].filter(Boolean);
          if (values.length === 0) {
            if (field.name === 'employment_types') {
              return renderOaTypeMarker(t('app.kuaioa.attendance.employmentTypesAll'));
            }
            return '-';
          }
          const labels = values.map((text) => {
            const fromOptions =
              field.options?.find((o) => String(o.value) === text)?.label ||
              field.options?.find((o) => String(o.label) === text)?.label;
            return (
              fromOptions ||
              t(`${field.labelKey}.${text}`, { defaultValue: text })
            );
          });
          if (field.mode === 'multiple' && labels.length > 1) {
            return labels.map((label, idx) => (
              <span key={`${field.name}-${idx}`} style={{ marginRight: 4 }}>
                {renderOaTypeMarker(label)}
              </span>
            ));
          }
          return renderOaTypeMarker(labels[0]);
        };
        return col;
      }

      if (field.name === codeField) {
        col.hideInSearch = true;
      }

      return col;
    });

    if (listExtraColumns?.length) {
      base.push(...listExtraColumns);
    }

    if (showAuditColumns) {
      base.push(...buildDocumentAuditColumns<Record<string, unknown>>(t));
    }

    if (listScope === 'expiring' && expiringListFn) {
      base.push({
        title: t('app.kuaioa.common.daysUntilExpiry'),
        dataIndex: 'days_until_expiry',
        width: 100,
        minWidth: 100,
        uniTableKeepWidth: true,
        resizable: false,
        hideInSearch: true,
        render: (_, row) => {
          const days = row.days_until_expiry;
          if (days == null || days === '') return '-';
          const n = Number(days);
          if (Number.isNaN(n)) return String(days);
          return (
            <span style={{ color: n <= 7 ? '#cf1322' : n <= 30 ? '#d48806' : undefined }}>
              {t('app.kuaioa.common.daysLeft', { count: n })}
            </span>
          );
        },
      });
    }

    if (statusField) {
      const statusCol: ProColumns<Record<string, unknown>> = {
        title: t(statusField.labelKey),
        dataIndex: 'status',
        valueType: statusEnum ? 'select' : undefined,
        valueEnum: statusEnum,
        render: (_, row) => {
          const value = row.status == null ? null : String(row.status);
          if (statusPresentation === 'lifecycle') {
            return renderOaApprovalStatusTag(statusEnum, value);
          }
          return renderOaStatusMarker(statusEnum, value);
        },
      };
      if (statusPresentation === 'lifecycle') {
        // SystemFixed：禁止页面写 width
        statusCol.key = 'lifecycle';
        statusCol.fixed = 'right';
      } else {
        Object.assign(statusCol, UNI_TABLE_MARKER_BADGE_COLUMN_DEFAULTS);
      }
      base.push(statusCol);
    }

    base.push({
      title: t('common.actions'),
      key: 'action',
      fixed: 'right',
      hideInSearch: true,
      render: (_, record) => {
        const actions: React.ReactNode[] = [];
        actions.push(
          <Button
            {...rowActionKind('read')}
            key="detail"
            onClick={() => void openDetail(record)}
          />,
        );
        if (perms.canUpdate) {
          actions.push(
            <Button key="edit" {...rowActionKind('update')} onClick={() => openEdit(record)} />,
          );
        }
        extraActions.forEach((action) => {
          if (action.requireUpdate && !perms.canUpdate) return;
          if (action.visible && !action.visible(record)) return;
          actions.push(
            <Button
              key={action.key}
              {...rowActionKind('skip')}
              {...rowActionLabelKeep()}
              onClick={async () => {
                try {
                  await action.onClick(record);
                  if (!action.deferSuccess) {
                    messageApi.success(t('app.kuaioa.common.operationSuccess'));
                    reloadTable();
                  }
                } catch (error: any) {
                  messageApi.error(error?.message || t('common.operationFailed'));
                }
              }}
            >
              {t(action.labelKey)}
            </Button>,
          );
        });
        if (auditWorkflow) {
          actions.push(
            <UniWorkflowActions
              {...rowActionKind('skip')}
              key="wf"
              record={record}
              entityType={auditWorkflow.entityType}
              unifiedAudit
              resourcePrefix={auditWorkflow.resourcePrefix}
              auditNodeKey={
                typeof auditWorkflow.auditNodeKey === 'function'
                  ? auditWorkflow.auditNodeKey(record)
                  : auditWorkflow.auditNodeKey
              }
              entityName={
                auditWorkflow.entityNameKey
                  ? t(auditWorkflow.entityNameKey)
                  : t(createButtonKey)
              }
              statusField="status"
              draftStatuses={OA_WORKFLOW_DRAFT}
              pendingStatuses={OA_WORKFLOW_PENDING}
              approvedStatuses={OA_WORKFLOW_APPROVED}
              rejectedStatuses={OA_WORKFLOW_REJECTED}
              theme="link"
              size="small"
              beforeAction={auditWorkflow.beforeAction}
              onSuccess={() => {
                reloadTable();
                if (detailOpen && detailRecord?.id === record.id) {
                  void openDetail(record);
                }
              }}
            />,
          );
        }
        if (perms.canDelete && deleteFn) {
          actions.push(
            <ActionConfirmPopconfirm title={t('app.kuaioa.common.confirmDelete')} onConfirm={() => executeDelete(record)}>
              <Button key="delete" {...rowActionKind('delete')} onClick={(e) => e.stopPropagation()} />
            </ActionConfirmPopconfirm>,
          );
        }
        return actions;
      },
    });

    return alignProColumns(base, GLOBAL_DOC_LIST_FIELD_RANK);
  }, [
    auditWorkflow,
    codeField,
    createButtonKey,
    deleteFn,
    detailOpen,
    detailRecord?.id,
    extraActions,
    expiringListFn,
    fields,
    listExtraColumns,
    executeDelete,
    listScope,
    messageApi,
    nameField,
    openDetail,
    perms.canDelete,
    perms.canUpdate,
    reloadTable,
    showAuditColumns,
    statusEnum,
    statusPresentation,
    t,
  ]);

  if (!perms.canRead) {
    return <ListPageTemplate>{t('app.kuaioa.common.noPermission')}</ListPageTemplate>;
  }

  return (
    <ListPageTemplate>
      {listBanner}
      <UniTable<Record<string, unknown>>
        actionRef={actionRef}
        rowKey={rowKey}
        columnPersistenceId={persistenceId}
        columns={columns}
        enableRowSelection
        selectedRowKeys={selectedRowKeys}
        onRowSelectionChange={setSelectedRowKeys}
        onTableDataChange={(rows) => {
          tableRowsRef.current = rows;
        }}
        permissionResource={resource}
        toolBarActionsBeforeCreate={toolBarActionsBeforeCreate}
        toolBarActionsAfterDelete={
          renderToolBarActionsAfterDelete
            ? renderToolBarActionsAfterDelete(
                selectedRowKeys,
                tableRowsRef.current.filter((row) =>
                  selectedRowKeys.some((key) => String(row[rowKey]) === String(key)),
                ),
              )
            : undefined
        }
        beforeSearchButtons={
          expiringListFn ? (
            <ThemedSegmented
              key="oa-list-scope"
              surfaceBackground
              size="medium"
              value={listScope}
              onChange={(value) => {
                setListScope(value as KuaioaListScope);
                reloadTable();
              }}
              options={[
                { label: t('app.kuaioa.listScope.all'), value: 'all' },
                { label: t('app.kuaioa.listScope.expiring'), value: 'expiring' },
              ]}
            />
          ) : undefined
        }
        request={async (_params, _sort, _filter, searchFormValues) => {
          const fetchFn = listScope === 'expiring' && expiringListFn ? expiringListFn : listFn;
          const selectFilters: Record<string, unknown> = {};
          for (const field of fields) {
            if (field.type !== 'select' && field.type !== 'department') continue;
            const raw = pickSearchString(searchFormValues, field.name);
            if (raw == null) continue;
            selectFilters[field.name] = raw;
          }
          const monthRangeFilters: Record<string, unknown> = {};
          for (const field of fields) {
            if (field.type !== 'month') continue;
            const { from, to } = resolveOaMonthRangeParam(searchFormValues?.[field.name]);
            if (from) monthRangeFilters[`${field.name}_from`] = from;
            if (to) monthRangeFilters[`${field.name}_to`] = to;
          }
          const res = await fetchFn({
            keyword: pickListSearchKeyword(searchFormValues),
            status: pickSearchString(searchFormValues, 'status'),
            ...selectFilters,
            ...monthRangeFilters,
          });
          return { data: res.items, success: true, total: res.total };
        }}
        showAdvancedSearch
        showCreateButton={!!createFn}
        createButtonText={t(createButtonKey)}
        onCreate={openCreate}
        showDeleteButton={!!deleteFn}
        onDelete={handleBatchDelete}
        deleteButtonText={t('common.batchDelete')}
        deleteConfirmTitle={t('common.confirmBatchDelete')}
        deleteConfirmDescription={(count) => t('common.confirmBatchDeleteContent', { count })}
        showExportButton={showExportButton}
        onExport={onExport}
        showImportButton={showImportButton}
        onImport={
          onImport
            ? async (data) => {
                const result = await onImport(data);
                reloadTable();
                return result;
              }
            : undefined
        }
        importHeaders={importHeaders}
        importExampleRow={importExampleRow}
        importColumnOptions={importColumnOptions}
        importFieldMap={importFieldMap}
        importTemplateName={importTemplateName}
        importTemplateRevision={importTemplateRevision}
      />

      <FormModalTemplate
        open={modalOpen}
        title={editing ? t('common.edit') : t(createButtonKey)}
        onClose={closeModal}
        onFinish={handleSubmit}
        isEdit={Boolean(editing)}
        form={form}
        grid={modalGrid}
        width={modalWidth ?? MODAL_CONFIG.STANDARD_WIDTH}
        onValuesChange={(changed, allValues) => {
          onFormValuesChange?.(changed, allValues, form);
        }}
      >
        {renderModalBody
          ? renderModalBody(form, editing)
          : (() => {
              const renderOneField = (field: KuaioaFieldConfig) => {
                if (field.name === codeField && autoGenerateCode && !editing) {
                  return null;
                }
                if (field.hideInForm || shouldSkipOaFormField(field, fields)) {
                  return null;
                }
                const label = t(field.labelKey);
                const rules = field.required
                  ? [{ required: true, message: t('app.kuaioa.common.required') }]
                  : [];
                const colProps = modalGrid
                  ? {
                      // 通栏默认备注 / 附件；可用 formColSpan 覆盖（如事由与请假条并排）
                      span:
                        field.formColSpan ??
                        (field.type === 'textarea' || field.type === 'file' ? 24 : 12),
                    }
                  : undefined;
                const lookupKind = resolveOaLookupKind(field);
                if (lookupKind) {
                  const lookupField = (
                    <OaLookupField
                      key={field.name}
                      field={field}
                      kind={lookupKind}
                      label={label}
                      required={field.required}
                      colProps={
                        lookupKind === 'user' ||
                        lookupKind === 'userId' ||
                        lookupKind === 'department' ||
                        lookupKind === 'operation'
                          ? colProps
                          : undefined
                      }
                      form={form}
                      resource={resource}
                      editing={editing}
                      departmentExtraOptions={
                        lookupKind === 'department' ? departmentExtraOptions : undefined
                      }
                    />
                  );
                  /**
                   * UniMaterialSelect / CustomerSelect 不是 ProForm 字段，colProps 不会进 Col。
                   * Skill：非 ProForm 节点必须作为 grid 的直接 children 包 FormModalGridBlock。
                   */
                  if (
                    modalGrid &&
                    (lookupKind === 'material' ||
                      lookupKind === 'customer' ||
                      lookupKind === 'supplier')
                  ) {
                    return (
                      <FormModalGridBlock key={field.name} span={colProps?.span ?? 12}>
                        {lookupField}
                      </FormModalGridBlock>
                    );
                  }
                  return lookupField;
                }
                const fieldWidth = { style: { width: '100%' as const } };
                if (field.type === 'date') {
                  return (
                    <ProFormDatePicker
                      key={field.name}
                      name={field.name}
                      label={label}
                      rules={rules}
                      colProps={colProps}
                      fieldProps={fieldWidth}
                    />
                  );
                }
                if (field.type === 'time') {
                  return (
                    <ProFormTimePicker
                      key={field.name}
                      name={field.name}
                      label={label}
                      rules={rules}
                      colProps={colProps}
                      fieldProps={{ ...fieldWidth, format: 'HH:mm', needConfirm: false }}
                    />
                  );
                }
                if (field.type === 'month') {
                  return (
                    <ProFormDatePicker
                      key={field.name}
                      name={field.name}
                      label={label}
                      rules={rules}
                      colProps={colProps}
                      fieldProps={{ ...fieldWidth, picker: 'month', format: 'YYYY-MM' }}
                    />
                  );
                }
                if (field.type === 'year') {
                  return (
                    <ProFormDatePicker
                      key={field.name}
                      name={field.name}
                      label={label}
                      rules={rules}
                      colProps={colProps}
                      fieldProps={{ ...fieldWidth, picker: 'year', format: 'YYYY' }}
                    />
                  );
                }
                if (field.type === 'datetime') {
                  return (
                    <ProFormDatePicker
                      key={field.name}
                      name={field.name}
                      label={label}
                      rules={rules}
                      colProps={colProps}
                      fieldProps={{
                        ...fieldWidth,
                        showTime: true,
                        format: 'YYYY-MM-DD HH:mm:ss',
                      }}
                    />
                  );
                }
                if (field.type === 'file') {
                  // Tab 内手写 Row 时 colProps 不会进栅格，须显式 Col span=24（一行一个）
                  if (formTabs?.length && modalGrid) {
                    return (
                      <Col span={24} key={field.name}>
                        <ProFormField name={field.name} label={label} rules={rules}>
                          <OaSingleFileField />
                        </ProFormField>
                      </Col>
                    );
                  }
                  return (
                    <ProFormField
                      key={field.name}
                      name={field.name}
                      label={label}
                      rules={rules}
                      colProps={colProps}
                    >
                      <OaSingleFileField />
                    </ProFormField>
                  );
                }
                if (field.type === 'textarea') {
                  return (
                    <ProFormTextArea
                      key={field.name}
                      name={field.name}
                      label={label}
                      rules={rules}
                      colProps={colProps}
                      fieldProps={{ rows: 3 }}
                    />
                  );
                }
                if (field.type === 'select') {
                  return (
                    <ProFormSelect
                      key={field.name}
                      name={field.name}
                      label={label}
                      rules={rules}
                      colProps={colProps}
                      options={field.options}
                      mode={field.mode}
                      allowClear={!field.readonly}
                      showSearch
                      optionFilterProp="label"
                      disabled={field.readonly}
                    />
                  );
                }
                if (field.type === 'userIds') {
                  return (
                    <ProFormSelect
                      key={field.name}
                      name={field.name}
                      label={label}
                      rules={rules}
                      colProps={colProps}
                      mode="multiple"
                      showSearch
                      debounceTime={300}
                      fieldProps={{ filterOption: false }}
                      request={async ({ keyWords }) => {
                        const res = await searchUserDisplay({
                          keyword: keyWords,
                          host_resource: resource,
                          page_size: 50,
                        });
                        return (res.items || []).map((u) => ({
                          label: u.label || formatUserDisplayLabel(u),
                          value: u.id,
                        }));
                      }}
                    />
                  );
                }
                if (field.type === 'switch') {
                  return (
                    <ProFormSwitch
                      key={field.name}
                      name={field.name}
                      label={label}
                      colProps={colProps}
                    />
                  );
                }
                if (field.type === 'number') {
                  return (
                    <ProFormDigit
                      key={field.name}
                      name={field.name}
                      label={label}
                      rules={rules}
                      colProps={colProps}
                      disabled={field.readonly}
                      fieldProps={fieldWidth}
                    />
                  );
                }
                return (
                  <ProFormText
                    key={field.name}
                    name={field.name}
                    label={label}
                    rules={rules}
                    colProps={colProps}
                    disabled={field.readonly}
                  />
                );
              };

              if (!formTabs?.length) {
                return fields.map((field) => renderOneField(field));
              }

              const defaultTabKey = formTabs[0].key;
              return (
                <FormModalGridBlock>
                  <Tabs
                    destroyOnHidden={false}
                    style={{ width: '100%' }}
                    items={formTabs.map((tab) => ({
                      key: tab.key,
                      label: t(tab.labelKey),
                      children: (
                        <Row gutter={FORM_LAYOUT.GRID_GUTTER} wrap>
                          {fields
                            .filter(
                              (field) => (field.formTab || defaultTabKey) === tab.key,
                            )
                            .map((field) => renderOneField(field))}
                        </Row>
                      ),
                    }))}
                  />
                </FormModalGridBlock>
              );
            })()}
      </FormModalTemplate>

      <KuaioaDetailDrawer
        open={detailOpen}
        onClose={() => {
          setDetailOpen(false);
          setDetailRecord(null);
        }}
        loading={detailLoading}
        record={detailRecord}
        fields={fields}
        codeField={codeField}
        titleField={nameField}
        variant={detailVariant}
        statusEnum={statusEnum}
        statusPresentation={statusPresentation}
        detailBody={detailRecord && renderDetailBody ? renderDetailBody(detailRecord) : undefined}
        linesTitle={detailBodyTitleKey ? t(detailBodyTitleKey) : undefined}
        extra={
          detailRecord ? (
            <>
              {auditWorkflow ? (
                <UniWorkflowActions
                  record={detailRecord}
                  entityType={auditWorkflow.entityType}
                  unifiedAudit
                  resourcePrefix={auditWorkflow.resourcePrefix}
                  auditNodeKey={
                    typeof auditWorkflow.auditNodeKey === 'function'
                      ? auditWorkflow.auditNodeKey(detailRecord)
                      : auditWorkflow.auditNodeKey
                  }
                  entityName={
                    auditWorkflow.entityNameKey
                      ? t(auditWorkflow.entityNameKey)
                      : t(createButtonKey)
                  }
                  statusField="status"
                  draftStatuses={OA_WORKFLOW_DRAFT}
                  pendingStatuses={OA_WORKFLOW_PENDING}
                  approvedStatuses={OA_WORKFLOW_APPROVED}
                  rejectedStatuses={OA_WORKFLOW_REJECTED}
                  beforeAction={auditWorkflow.beforeAction}
                  onSuccess={() => {
                    reloadTable();
                    void openDetail(detailRecord);
                  }}
                />
              ) : null}
              {renderDetailExtra ? renderDetailExtra(detailRecord, reloadTable) : null}
            </>
          ) : undefined
        }
      />
    </ListPageTemplate>
  );
};

export default KuaioaCrudListPage;

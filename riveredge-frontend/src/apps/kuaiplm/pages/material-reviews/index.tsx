/**
 * 物料评审列表（R-15 #37）
 * 菜单待 DoD 后挂入；路由 /apps/kuaiplm/material-reviews
 */

import { DownloadOutlined, UploadOutlined } from '@ant-design/icons';
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router-dom';
import type { ProColumns, ProDescriptionsItemProps } from '@ant-design/pro-components';
import {
  ActionType,
  ProFormInstance,
  ProFormText,
  ProFormTextArea,
} from '@ant-design/pro-components';
import {
  Alert,
  App,
  Button,
  Col,
  Descriptions,
  Dropdown,
  Form as AntForm,
  Input,
  Result,
  Row,
  Select,
  Space,
  Table,
  Upload,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { UniTable } from '../../../../components/uni-table';
import { UniTableDetail } from '../../../../components/uni-table-detail';
import { rowActionKind } from '../../../../components/uni-action';
import {
  MODAL_CONFIG,
  DetailDrawerSection,
  DetailDrawerTemplate,
  FormModalTemplate,
  ListPageTemplate,
  detailDrawerBasicColumn,
} from '../../../../components/layout-templates';
import { detailDrawerDescriptionItems } from '../../../../components/layout-templates/detailDrawerDescriptionItems';
import { useAuditRequired } from '../../../../hooks/useAuditRequired';
import { useResourcePermissions } from '../../../../hooks/useResourcePermissions';
import { getApiErrorMessage } from '../../../../utils/errorHandler';
import { todaySiteDateString } from '../../../../utils/format';
import { downloadRecordsAsXlsx, type ExportXlsxColumn } from '../../../../utils/exportRecordsXlsx';
import { fetchAllListItems } from '../../../../utils/fetchAllListPages';
import { renderDocumentStatusTag } from '../../../../utils/documentLifecycleStatusTag';
import { MarkerTag } from '../../../../constants/statusBadges';
import { materialApi } from '../../../master-data/services/material';
import {
  alignDescriptionColumns,
  alignProColumns,
  GLOBAL_DOC_DETAIL_BASIC_FIELD_RANK,
  GLOBAL_DOC_LIST_FIELD_RANK,
} from '../../../kuaizhizao/pages/sales-management/shared/documentFieldAlignment';
import { buildDocumentAuditColumns } from '../../../kuaizhizao/pages/shared/documentAuditColumns';
import { UNI_TABLE_MARKER_BADGE_COLUMN_DEFAULTS } from '../../../../utils/uniTableLayoutColumns';
import { NEW_SHORTCUT_HINT } from '../../../../utils/globalNewShortcut';
import Phase2ProjectSelect, {
  formatProjectRefLabel,
  resolveProjectRefPick,
} from '../../components/Phase2ProjectSelect';
import { getRdProject } from '../../services/rd-project';
import {
  materialReviewApi,
  type MaterialReview,
  type MaterialReviewLine,
  type MaterialReviewRevision,
  type MaterialReviewStatus,
  type MaterialUsageStatus,
} from '../../services/material-review';
import { resolvePlmStandardDocListSearch } from '../../utils/plmListCore';

const RESOURCE = 'kuaiplm:material-review';
const STATUS_KEYS: MaterialReviewStatus[] = ['draft', 'pending', 'approved', 'rejected'];
const USAGE_KEYS: MaterialUsageStatus[] = ['preferred', 'limited', 'forbidden'];

const USAGE_STATUS_ALIASES: Record<string, MaterialUsageStatus> = {
  preferred: 'preferred',
  优先使用: 'preferred',
  limited: 'limited',
  限用: 'limited',
  forbidden: 'forbidden',
  禁止使用: 'forbidden',
};

function normalizeUsageStatus(raw: string): MaterialUsageStatus | '' {
  return USAGE_STATUS_ALIASES[raw.trim()] ?? '';
}

function usageMarkerColor(status: string): 'success' | 'warning' | 'error' | 'default' {
  if (status === 'preferred') return 'success';
  if (status === 'limited') return 'warning';
  if (status === 'forbidden') return 'error';
  return 'default';
}

const LINE_TEMPLATE_COLUMNS: ExportXlsxColumn[] = [
  { key: 'material_code', title: '物料编码' },
  { key: 'material_name', title: '物料名称' },
  { key: 'usage_status', title: '使用状态' },
  { key: 'remarks', title: '备注' },
];

const MATERIAL_REVIEW_EXPORT_COLUMNS: ExportXlsxColumn[] = [
  { key: 'review_code', title: '评审单号' },
  { key: 'project_code', title: '项目代号' },
  { key: 'project_name', title: '项目名称' },
  { key: 'title', title: '标题' },
  { key: 'line_count', title: '物料行数' },
  { key: 'status_label', title: '状态' },
  { key: 'remarks', title: '备注' },
  { key: 'created_by_name', title: '创建人' },
  { key: 'updated_by_name', title: '更新人' },
  { key: 'created_at', title: '创建时间' },
  { key: 'updated_at', title: '更新时间' },
];

const MaterialReviewsPage: React.FC = () => {
  const { t } = useTranslation();
  const { message: messageApi } = App.useApp();
  const perms = useResourcePermissions(RESOURCE);
  const auditEnabled = useAuditRequired('material_review');
  const [searchParams] = useSearchParams();
  const filterProjectId = searchParams.get('project_id')
    ? Number(searchParams.get('project_id'))
    : undefined;

  const projectRefIdMapRef = useRef(new Map<string, number>());
  const [filterProjectLabel, setFilterProjectLabel] = useState<string>();
  useEffect(() => {
    if (!filterProjectId) {
      setFilterProjectLabel(undefined);
      return;
    }
    let cancelled = false;
    void getRdProject(filterProjectId)
      .then((p) => {
        if (!cancelled) {
          const label = formatProjectRefLabel(p.project_code, p.project_name);
          projectRefIdMapRef.current.set(label, Number(p.id ?? filterProjectId));
          setFilterProjectLabel(label);
        }
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [filterProjectId]);

  const actionRef = useRef<ActionType>(null);
  const tableRowsRef = useRef<MaterialReview[]>([]);
  const formRef = useRef<ProFormInstance | undefined>(undefined);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<MaterialReview | null>(null);
  const [detail, setDetail] = useState<MaterialReview | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([]);
  const [materialOptions, setMaterialOptions] = useState<
    { value: number; label: string; code: string; name: string }[]
  >([]);
  const [revisionHistory, setRevisionHistory] = useState<MaterialReviewRevision[]>([]);

  const reload = useCallback(() => actionRef.current?.reload(), []);
  const openCreate = useCallback(() => {
    setEditing(null);
    setModalOpen(true);
  }, []);

  const statusLabel = useCallback(
    (s: string) => t(`app.kuaiplm.materialReview.status.${s}`),
    [t],
  );
  const usageLabel = useCallback(
    (s: string) => t(`app.kuaiplm.materialReview.usage.${s}`),
    [t],
  );

  const downloadLineTemplate = useCallback(async () => {
    await downloadRecordsAsXlsx(
      [
        {
          material_code: 'MAT-001',
          material_name: t('app.kuaiplm.materialReview.template.sampleName'),
          usage_status: t('app.kuaiplm.materialReview.usage.preferred'),
          remarks: t('app.kuaiplm.materialReview.template.sampleRemark'),
        },
      ],
      `material-review-lines-template-${todaySiteDateString()}.xlsx`,
      { columns: LINE_TEMPLATE_COLUMNS, sheetName: '评审物料' },
    );
    messageApi.success(t('app.kuaiplm.materialReview.messages.templateDownloaded'));
  }, [messageApi, t]);

  const importLinesFromFile = useCallback(
    async (file: File) => {
      try {
        const XLSX = await import('xlsx');
        const buffer = await file.arrayBuffer();
        const workbook = XLSX.read(buffer, { type: 'array' });
        const sheetName = workbook.SheetNames[0];
        if (!sheetName) {
          messageApi.error(t('app.kuaiplm.materialReview.messages.templateEmpty'));
          return false;
        }
        const rows = XLSX.utils.sheet_to_json<Record<string, unknown>>(
          workbook.Sheets[sheetName],
          { defval: '' },
        );
        const parsed: MaterialReviewLine[] = [];
        for (const row of rows) {
          const code = String(
            row['物料编码'] ?? row.material_code ?? row.MaterialCode ?? '',
          ).trim();
          const name = String(
            row['物料名称'] ?? row.material_name ?? row.MaterialName ?? '',
          ).trim();
          const usageRaw = String(
            row['使用状态'] ?? row.usage_status ?? row.UsageStatus ?? '',
          ).trim();
          const remarks = String(row['备注'] ?? row.remarks ?? row.Remarks ?? '').trim();
          if (!code && !name) continue;
          const usage = normalizeUsageStatus(usageRaw);
          if (!code || !name || !usage) {
            messageApi.error(
              t('app.kuaiplm.materialReview.messages.templateRowInvalid', {
                code: code || '-',
              }),
            );
            return false;
          }
          parsed.push({
            material_code: code,
            material_name: name,
            usage_status: usage,
            remarks: remarks || null,
          });
        }
        if (!parsed.length) {
          messageApi.error(t('app.kuaiplm.materialReview.messages.templateEmpty'));
          return false;
        }
        // 尝试用编码匹配物料库 id（匹配不到仍可保存编码+名称）
        const enriched = await Promise.all(
          parsed.map(async (line) => {
            try {
              const res = await materialApi.list({
                keyword: line.material_code,
                limit: 20,
                isActive: true,
              });
              const hit = (res.items ?? []).find(
                (item: { main_code?: string; code?: string; id?: number; name?: string }) =>
                  String(item.main_code ?? item.code ?? '').trim() === line.material_code,
              );
              if (!hit?.id) return line;
              return {
                ...line,
                material_id: Number(hit.id),
                material_name: String(hit.name || line.material_name),
                _material_pick: Number(hit.id),
              } as MaterialReviewLine & { _material_pick?: number };
            } catch {
              return line;
            }
          }),
        );
        formRef.current?.setFieldsValue?.({ lines: enriched });
        setMaterialOptions((prev) => {
          const next = [...prev];
          enriched.forEach((line) => {
            if (!line.material_id) return;
            if (next.some((o) => o.value === line.material_id)) return;
            next.push({
              value: Number(line.material_id),
              label: `${line.material_code} - ${line.material_name}`,
              code: line.material_code,
              name: line.material_name,
            });
          });
          return next;
        });
        messageApi.success(
          t('app.kuaiplm.materialReview.messages.templateImported', { count: enriched.length }),
        );
        return false;
      } catch (e) {
        messageApi.error(getApiErrorMessage(e));
        return false;
      }
    },
    [messageApi, t],
  );

  const searchMaterials = useCallback(async (keyword?: string) => {
    const res = await materialApi.list({
      keyword: keyword?.trim() || undefined,
      limit: 50,
      isActive: true,
    });
    const items = res.items ?? [];
    setMaterialOptions((prev) => {
      const mapped = items.map((item: any) => ({
        value: Number(item.id),
        label: `${item.main_code ?? item.code ?? item.id} - ${item.name ?? ''}`.trim(),
        code: String(item.main_code ?? item.code ?? ''),
        name: String(item.name ?? ''),
      }));
      const byId = new Map<number, (typeof mapped)[number]>();
      [...prev, ...mapped].forEach((opt) => byId.set(opt.value, opt));
      return Array.from(byId.values());
    });
  }, []);

  const exportReviewLines = useCallback(
    async (
      reviewCode: string,
      revisionLabel: string,
      lines: MaterialReviewLine[],
    ) => {
      const rows = lines.map((line) => ({
        material_code: line.material_code,
        material_name: line.material_name,
        usage_status: usageLabel(String(line.usage_status)),
        remarks: line.remarks || '',
      }));
      await downloadRecordsAsXlsx(
        rows as Array<Record<string, unknown>>,
        `material-review-${reviewCode}-${revisionLabel}-${todaySiteDateString()}.xlsx`,
        { columns: LINE_TEMPLATE_COLUMNS, sheetName: '评审物料' },
      );
      messageApi.success(t('common.exportSuccess', { count: rows.length }));
    },
    [messageApi, t, usageLabel],
  );

  const openDetail = useCallback(async (row: MaterialReview) => {
    if (!row.id) return;
    setDetailLoading(true);
    setDetailError(null);
    setDetail(row);
    setRevisionHistory([]);
    try {
      const [full, revisions] = await Promise.all([
        materialReviewApi.get(row.id),
        materialReviewApi.listRevisions(row.id),
      ]);
      setDetail(full);
      setRevisionHistory(revisions.items);
    } catch (e) {
      setDetailError(getApiErrorMessage(e));
    } finally {
      setDetailLoading(false);
    }
  }, []);

  const openEdit = useCallback(
    async (row: MaterialReview) => {
      try {
        const full = await materialReviewApi.get(row.id);
        setEditing(full);
        const seeded = (full.lines || [])
          .filter((line) => line.material_id)
          .map((line) => ({
            value: Number(line.material_id),
            label: `${line.material_code} - ${line.material_name}`,
            code: line.material_code,
            name: line.material_name,
          }));
        setMaterialOptions(seeded);
        setModalOpen(true);
        void searchMaterials();
      } catch (e) {
        messageApi.error(getApiErrorMessage(e));
      }
    },
    [messageApi, searchMaterials],
  );

  const lineColumns = useMemo<ColumnsType>(
    () => [
      {
        title: t('app.kuaiplm.materialReview.fields.material'),
        dataIndex: 'material_code',
        width: 260,
        render: (_: unknown, __: unknown, index: number) => (
          <>
            <AntForm.Item name={[index, 'material_id']} hidden>
              <Input />
            </AntForm.Item>
            <AntForm.Item name={[index, 'material_code']} hidden rules={[{ required: true }]}>
              <Input />
            </AntForm.Item>
            <AntForm.Item name={[index, 'material_name']} hidden rules={[{ required: true }]}>
              <Input />
            </AntForm.Item>
            <AntForm.Item
              name={[index, '_material_pick']}
              rules={[{ required: true, message: t('common.required') }]}
              style={{ marginBottom: 0 }}
            >
              <Select
                showSearch
                filterOption={false}
                placeholder={t('app.kuaiplm.materialReview.fields.materialPlaceholder')}
                options={materialOptions}
                onSearch={(kw) => void searchMaterials(kw)}
                onOpenChange={(open) => {
                  if (open && !materialOptions.length) void searchMaterials();
                }}
                onChange={(value, option) => {
                  const opt = option as {
                    code?: string;
                    name?: string;
                    label?: string;
                  };
                  const form = formRef.current;
                  if (!form) return;
                  const lines = [...((form.getFieldValue('lines') as MaterialReviewLine[]) || [])];
                  const current = { ...(lines[index] || {}) };
                  current.material_id = Number(value);
                  current.material_code = opt?.code || '';
                  current.material_name = opt?.name || '';
                  (current as Record<string, unknown>)._material_pick = value;
                  lines[index] = current;
                  form.setFieldsValue({ lines });
                }}
              />
            </AntForm.Item>
          </>
        ),
      },
      {
        title: t('app.kuaiplm.materialReview.fields.usageStatus'),
        dataIndex: 'usage_status',
        width: 140,
        render: (_: unknown, __: unknown, index: number) => (
          <AntForm.Item
            name={[index, 'usage_status']}
            rules={[{ required: true, message: t('common.required') }]}
            style={{ marginBottom: 0 }}
          >
            <Select
              size="small"
              options={USAGE_KEYS.map((k) => ({ value: k, label: usageLabel(k) }))}
            />
          </AntForm.Item>
        ),
      },
      {
        title: t('common.remark'),
        dataIndex: 'remarks',
        render: (_: unknown, __: unknown, index: number) => (
          <AntForm.Item name={[index, 'remarks']} style={{ marginBottom: 0 }}>
            <Input size="small" />
          </AntForm.Item>
        ),
      },
    ],
    [t, usageLabel, materialOptions, searchMaterials],
  );

  const columns = useMemo<ProColumns<MaterialReview>[]>(() => {
    const cols: ProColumns<MaterialReview>[] = [
      {
        title: t('app.kuaiplm.materialReview.fields.code'),
        dataIndex: 'review_code',
        key: 'document_code',
        width: 140,
        minWidth: 140,
        copyable: true,
        uniTableKeepWidth: true,
        resizable: false,
        ellipsis: true,
      },
      {
        title: t('app.kuaiplm.materialReview.fields.project'),
        dataIndex: 'project_name',
        key: 'project_name',
        width: 180,
        minWidth: 180,
        uniTableKeepWidth: true,
        resizable: false,
        ellipsis: true,
        render: (_, r) => `${r.project_name || ''} (${r.project_code || ''})`,
      },
      {
        title: t('app.kuaiplm.materialReview.fields.title'),
        dataIndex: 'title',
        key: 'title',
        minWidth: 160,
        uniTablePrimaryFlex: true,
        uniTableRemainderFlex: true,
        ellipsis: true,
      },
      {
        title: t('app.kuaiplm.materialReview.fields.lineCount'),
        dataIndex: 'line_count',
        key: 'line_count',
        width: 90,
        minWidth: 90,
        uniTableKeepWidth: true,
        resizable: false,
        hideInSearch: true,
      },
      {
        ...UNI_TABLE_MARKER_BADGE_COLUMN_DEFAULTS,
        title: t('common.status'),
        dataIndex: 'status',
        key: 'lifecycle',
        fixed: 'right',
        valueEnum: Object.fromEntries(STATUS_KEYS.map((k) => [k, { text: statusLabel(k) }])),
        render: (_, r) => renderDocumentStatusTag(statusLabel(r.status), r.status),
      },
      ...buildDocumentAuditColumns(t),
      {
        title: t('common.action'),
        valueType: 'option',
        key: 'option',
        fixed: 'right',
        render: (_, row) => {
          const actions: React.ReactNode[] = [
            <Button
              key="detail"
              type="link"
              size="small"
              {...rowActionKind('read')}
              onClick={() => void openDetail(row)}
            />,
          ];
          if ((row.status === 'draft' || row.status === 'rejected') && perms.canUpdate) {
            actions.push(
              <Button
                key="edit"
                type="link"
                size="small"
                {...rowActionKind('update')}
                onClick={() => void openEdit(row)}
              />,
            );
          }
          if (
            (row.status === 'draft' || row.status === 'rejected') &&
            perms.canAction?.('submit') &&
            row.id
          ) {
            actions.push(
              <Button
                key="submit"
                type="link"
                size="small"
                {...rowActionKind('submit')}
                onClick={async () => {
                  try {
                    await materialReviewApi.submit(row.id);
                    messageApi.success(t('app.kuaiplm.materialReview.messages.submitSuccess'));
                    reload();
                  } catch (e) {
                    messageApi.error(getApiErrorMessage(e));
                  }
                }}
              />,
            );
          }
          if (row.status === 'pending' && !auditEnabled && perms.canAction?.('approve') && row.id) {
            actions.push(
              <Button
                key="approve"
                type="link"
                size="small"
                {...rowActionKind('approve')}
                onClick={async () => {
                  try {
                    await materialReviewApi.approve(row.id);
                    messageApi.success(t('app.kuaiplm.materialReview.messages.approveSuccess'));
                    reload();
                  } catch (e) {
                    messageApi.error(getApiErrorMessage(e));
                  }
                }}
              />,
            );
          }
          if (row.status === 'pending' && !auditEnabled && perms.canAction?.('reject') && row.id) {
            actions.push(
              <Button
                key="reject"
                type="link"
                size="small"
                {...rowActionKind('reject')}
                onClick={async () => {
                  try {
                    await materialReviewApi.reject(row.id);
                    messageApi.success(t('app.kuaiplm.materialReview.messages.rejectSuccess'));
                    reload();
                  } catch (e) {
                    messageApi.error(getApiErrorMessage(e));
                  }
                }}
              />,
            );
          }
          if (row.status === 'approved' && perms.canUpdate && row.id) {
            actions.push(
              <Button
                key="revise"
                type="link"
                size="small"
                {...rowActionKind('update')}
                onClick={async () => {
                  try {
                    await materialReviewApi.revise(row.id);
                    messageApi.success(t('app.kuaiplm.materialReview.messages.reviseSuccess'));
                    reload();
                  } catch (e) {
                    messageApi.error(getApiErrorMessage(e));
                  }
                }}
              >
                {t('app.kuaiplm.materialReview.actions.revise')}
              </Button>,
            );
          }
          return actions;
        },
      },
    ];
    return cols;
  }, [t, statusLabel, openDetail, openEdit, perms, messageApi, reload, auditEnabled]);

  const basicColumns = useMemo(() => {
    const cols: ProDescriptionsItemProps<MaterialReview>[] = [
      {
        key: 'document_code',
        title: t('app.kuaiplm.materialReview.fields.code'),
        dataIndex: 'review_code',
      },
      {
        key: 'project_name',
        title: t('app.kuaiplm.materialReview.fields.project'),
        dataIndex: 'project_name',
        render: (_, r) => `${r.project_name || ''} (${r.project_code || ''})`,
      },
      {
        key: 'title',
        title: t('app.kuaiplm.materialReview.fields.title'),
        dataIndex: 'title',
      },
      {
        key: 'lifecycle',
        title: t('common.status'),
        dataIndex: 'status',
        render: (_, r) => renderDocumentStatusTag(statusLabel(r.status), r.status),
      },
      {
        key: 'updated_at',
        title: t('common.updatedAt'),
        dataIndex: 'updated_at',
      },
    ];
    return alignDescriptionColumns(
      cols as ProDescriptionsItemProps<Record<string, unknown>>[],
      GLOBAL_DOC_DETAIL_BASIC_FIELD_RANK,
    );
  }, [t, statusLabel]);

  return (
    <ListPageTemplate>
      <UniTable<MaterialReview>
        headerTitle={t('app.kuaiplm.materialReview.title')}
        actionRef={actionRef}
        rowKey="uuid"
        permissionResource={RESOURCE}
        enableRowSelection
        selectedRowKeys={selectedRowKeys}
        onRowSelectionChange={setSelectedRowKeys}
        onTableDataChange={(rows) => {
          tableRowsRef.current = rows;
        }}
        columns={alignProColumns(columns, GLOBAL_DOC_LIST_FIELD_RANK)}
        columnPersistenceId="apps.kuaiplm.pages.material-reviews.width-v3"
        showCreateButton={perms.canCreate}
        createButtonText={t('app.kuaiplm.materialReview.createButton') + NEW_SHORTCUT_HINT}
        onCreate={() => {
          void searchMaterials();
          openCreate();
        }}
        toolBarRender={() => [
          <Button
            key="line-template"
            icon={<DownloadOutlined />}
            onClick={() => void downloadLineTemplate()}
          >
            {t('app.kuaiplm.materialReview.actions.downloadTemplate')}
          </Button>,
        ]}
        showDeleteButton={perms.canDelete}
        onDelete={async (keys) => {
          const rows = tableRowsRef.current.filter((r) => keys.includes(r.uuid));
          const deletable = rows.filter(
            (r) => (r.status === 'draft' || r.status === 'rejected') && r.id,
          );
          if (!deletable.length) {
            messageApi.warning(t('app.kuaiplm.materialReview.messages.deleteOnlyDraft'));
            return;
          }
          await Promise.all(deletable.map((r) => materialReviewApi.remove(r.id)));
          messageApi.success(t('common.deleteSuccess'));
          setSelectedRowKeys([]);
          reload();
        }}
        showExportButton={perms.canExport}
        onExport={async (type, keys, pageData) => {
          try {
            let items =
              type === 'currentPage' && pageData?.length
                ? (pageData as MaterialReview[])
                : await fetchAllListItems((p) =>
                    materialReviewApi.list({
                      ...p,
                      project_id: filterProjectId,
                    }),
                  );
            if (type === 'selected' && keys?.length) {
              items = items.filter((d) => d.uuid != null && keys.includes(d.uuid));
            }
            if (items.length === 0) {
              messageApi.warning(t('app.kuaiplm.materialReview.messages.noExportData'));
              return;
            }
            const rows = items.map((r) => ({
              ...r,
              status_label: statusLabel(r.status),
            }));
            await downloadRecordsAsXlsx(
              rows as Array<Record<string, unknown>>,
              `material-reviews-${todaySiteDateString()}.xlsx`,
              { columns: MATERIAL_REVIEW_EXPORT_COLUMNS, sheetName: '物料评审' },
            );
            messageApi.success(t('common.exportSuccess', { count: items.length }));
          } catch (err) {
            messageApi.error(getApiErrorMessage(err, t('common.exportFailed')));
          }
        }}
        skipFuzzyPinyinClientFilter
        params={filterProjectId ? { project_id: filterProjectId } : undefined}
        request={async (params, _sort, _filter, searchFormValues) => {
          const { keyword, status } = resolvePlmStandardDocListSearch(searchFormValues);
          const res = await materialReviewApi.list({
            skip: ((params.current || 1) - 1) * (params.pageSize || 20),
            limit: params.pageSize || 20,
            status,
            keyword,
            project_id: filterProjectId,
          });
          return { data: res.items, total: res.total, success: true };
        }}
      />

      <FormModalTemplate
        key={editing?.uuid ?? 'create'}
        title={
          editing
            ? t('app.kuaiplm.materialReview.editTitle')
            : t('app.kuaiplm.materialReview.createTitle')
        }
        open={modalOpen}
        onClose={() => {
          setModalOpen(false);
          setEditing(null);
        }}
        formRef={formRef}
        grid={false}
        width={MODAL_CONFIG.L}
        initialValues={
          editing
            ? {
                project_ref: editing.project_id
                  ? formatProjectRefLabel(editing.project_code, editing.project_name)
                  : editing.project_code || '',
                title: editing.title,
                remarks: editing.remarks,
                lines: (editing.lines || []).map((line) => ({
                  ...line,
                  _material_pick: line.material_id,
                })),
              }
            : {
                project_ref: filterProjectLabel,
                lines: [{ usage_status: 'preferred' }],
              }
        }
        onFinish={async (values) => {
          try {
            const lines = ((values.lines || []) as MaterialReviewLine[])
              .filter((m) => m?.material_code && m?.material_name && m?.usage_status)
              .map((m) => ({
                material_id: m.material_id ?? null,
                material_code: String(m.material_code).trim(),
                material_name: String(m.material_name).trim(),
                usage_status: String(m.usage_status).trim(),
                remarks: m.remarks || null,
              }));
            if (!lines.length) {
              messageApi.error(t('app.kuaiplm.materialReview.messages.lineRequired'));
              throw new Error('line required');
            }
            const projectFields = editing
              ? null
              : resolveProjectRefPick(values.project_ref, projectRefIdMapRef.current);
            const payload = {
              ...(projectFields?.project_id
                ? { project_id: projectFields.project_id }
                : projectFields
                  ? { project_code: projectFields.project_code || undefined }
                  : {}),
              title: String(values.title || '').trim(),
              remarks: values.remarks || null,
              lines,
            };
            if (editing?.id) {
              await materialReviewApi.update(editing.id, payload);
            } else {
              await materialReviewApi.create(payload);
            }
            messageApi.success(t('common.saveSuccess'));
            setModalOpen(false);
            setEditing(null);
            reload();
          } catch (e) {
            if ((e as Error)?.message !== 'line required') {
              messageApi.error(getApiErrorMessage(e));
            }
            throw e;
          }
        }}
      >
        <Row gutter={16}>
          <Col span={12}>
            <Phase2ProjectSelect
              allowManualProjectCode
              idByLabelRef={projectRefIdMapRef}
              label={t('app.kuaiplm.materialReview.fields.project')}
              rules={editing ? [] : [{ required: true }]}
              disabled={!!editing}
            />
          </Col>
          <Col span={12}>
            <ProFormText
              name="title"
              label={t('app.kuaiplm.materialReview.fields.title')}
              rules={[{ required: true }]}
            />
          </Col>
        </Row>
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 12 }}
          title={t('app.kuaiplm.materialReview.usageHint')}
        />
        <Space style={{ marginBottom: 8 }}>
          <Button icon={<DownloadOutlined />} onClick={() => void downloadLineTemplate()}>
            {t('app.kuaiplm.materialReview.actions.downloadTemplate')}
          </Button>
          <Upload
            accept=".xlsx,.xls"
            showUploadList={false}
            beforeUpload={(file) => {
              void importLinesFromFile(file);
              return false;
            }}
          >
            <Button icon={<UploadOutlined />}>
              {t('app.kuaiplm.materialReview.actions.importTemplate')}
            </Button>
          </Upload>
        </Space>
        <UniTableDetail
          name="lines"
          title={t('app.kuaiplm.materialReview.fields.lines')}
          required
          requiredMessage={t('app.kuaiplm.materialReview.messages.lineRequired')}
          columns={lineColumns}
          initialValue={{ usage_status: 'preferred' }}
          minRows={1}
        />
        <Row gutter={16} style={{ marginTop: 8 }}>
          <Col span={24}>
            <ProFormTextArea name="remarks" label={t('common.remark')} />
          </Col>
        </Row>
      </FormModalTemplate>

      <DetailDrawerTemplate
        open={!!detail}
        onClose={() => {
          setDetail(null);
          setDetailError(null);
          setRevisionHistory([]);
        }}
        title={detail?.review_code || t('app.kuaiplm.materialReview.title')}
        loading={detailLoading}
        plainBody={
          detailError ? (
            <Result
              status="error"
              title={t('common.loadFailed')}
              subTitle={detailError}
              extra={
                detail?.id ? (
                  <Button type="primary" onClick={() => void openDetail(detail)}>
                    {t('common.retry')}
                  </Button>
                ) : null
              }
            />
          ) : undefined
        }
        basic={
          detail && !detailError ? (
            <Descriptions
              column={detailDrawerBasicColumn(false)}
              size="small"
              items={detailDrawerDescriptionItems(basicColumns, detail)}
            />
          ) : detailError ? null : (
            <div style={{ minHeight: 80 }} />
          )
        }
        lines={
          detail && !detailError ? (
            <DetailDrawerSection title={t('app.kuaiplm.materialReview.fields.lines')} titleAccent>
              <Table
                size="small"
                pagination={false}
                rowKey={(r) => String(r.id ?? `${r.material_code}-${r.usage_status}`)}
                dataSource={detail.lines || []}
                columns={[
                  {
                    title: t('app.kuaiplm.materialReview.fields.materialCode'),
                    dataIndex: 'material_code',
                    width: 140,
                  },
                  {
                    title: t('app.kuaiplm.materialReview.fields.materialName'),
                    dataIndex: 'material_name',
                  },
                  {
                    title: t('app.kuaiplm.materialReview.fields.usageStatus'),
                    dataIndex: 'usage_status',
                    width: 120,
                    render: (v: string) => (
                      <MarkerTag variant="filled" color={usageMarkerColor(v)}>
                        {usageLabel(v)}
                      </MarkerTag>
                    ),
                  },
                  {
                    title: t('common.remark'),
                    dataIndex: 'remarks',
                  },
                ]}
              />
            </DetailDrawerSection>
          ) : null
        }
        extra={
          detail && !detailError && (detail.lines?.length || 0) > 0 ? (
            <Space wrap>
              <Button
                icon={<DownloadOutlined />}
                onClick={async () => {
                  try {
                    const rev =
                      detail.status === 'approved'
                        ? `V${detail.revision_no ?? 1}`
                        : t('app.kuaiplm.materialReview.revisionDraft');
                    await exportReviewLines(
                      detail.review_code || String(detail.id),
                      rev,
                      detail.lines || [],
                    );
                  } catch (e) {
                    messageApi.error(getApiErrorMessage(e, t('common.exportFailed')));
                  }
                }}
              >
                {t('app.kuaiplm.materialReview.actions.downloadSheet')}
              </Button>
              {revisionHistory.length > 0 ? (
                <Dropdown
                  menu={{
                    items: revisionHistory.map((rev) => ({
                      key: String(rev.revision_no),
                      label: t('app.kuaiplm.materialReview.actions.downloadRevision', {
                        version: rev.revision_no,
                      }),
                      onClick: async () => {
                        try {
                          const snap =
                            rev.lines?.length > 0
                              ? rev
                              : await materialReviewApi.getRevision(detail.id, rev.revision_no);
                          await exportReviewLines(
                            detail.review_code || String(detail.id),
                            `V${rev.revision_no}`,
                            snap.lines || [],
                          );
                        } catch (e) {
                          messageApi.error(getApiErrorMessage(e, t('common.exportFailed')));
                        }
                      },
                    })),
                  }}
                >
                  <Button icon={<DownloadOutlined />}>
                    {t('app.kuaiplm.materialReview.actions.downloadHistory')}
                  </Button>
                </Dropdown>
              ) : null}
            </Space>
          ) : null
        }
      />
    </ListPageTemplate>
  );
};

export default MaterialReviewsPage;

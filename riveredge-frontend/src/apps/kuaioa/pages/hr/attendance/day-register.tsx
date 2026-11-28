/**
 * 休息 / 夜班登记：列表展示历史登记；新建 Modal 支持日期区间写入月度考勤草稿。
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  ProFormDateRangePicker,
  ProFormSelect,
  type ActionType,
  type ProColumns,
} from '@ant-design/pro-components';
import { App, Button, Descriptions, Drawer, Form, Popconfirm, Typography } from 'antd';
import dayjs, { type Dayjs } from 'dayjs';
import {
  DRAWER_CONFIG,
  FormModalTemplate,
  ListPageTemplate,
  MODAL_CONFIG,
} from '../../../../../components/layout-templates';
import { UniTable } from '../../../../../components/uni-table';
import { UniBatchMenuButton } from '../../../../../components/uni-batch';
import { getApiErrorMessage } from '../../../../../utils/errorHandler';
import { useResourcePermissions } from '../../../../../hooks/useResourcePermissions';
import { formatDateBySiteSetting } from '../../../../../utils/format';
import { withSingleNewShortcutHint } from '../../../../../utils/globalNewShortcut';
import { pickListSearchKeyword, pickSearchString } from '../../../../../utils/tableQueryKey';
import {
  alignProColumns,
  GLOBAL_DOC_LIST_FIELD_RANK,
} from '../../../../kuaizhizao/pages/sales-management/shared/documentFieldAlignment';
import { buildDocumentAuditColumns } from '../../../../kuaizhizao/pages/shared/documentAuditColumns';
import { listEmployees } from '../../../services/employees';
import {
  createAttendanceDayRegister,
  deleteAttendanceDayRegister,
  getAttendanceDayRegister,
  listAttendanceDayRegisters,
  updateAttendanceDayRegister,
} from '../../../services/attendance';
import {
  loadOaProductionLineNameOptions,
  loadOaWorkshopNameOptions,
} from '../../../utils/oaWorkshopOptions';
import {
  buildOaEmploymentTypeOptions,
  resolveOaEmploymentTypeLabel,
} from '../../../utils/oaFormEnums';

type Mode = 'rest' | 'night';

const AttendanceDayRegisterPage: React.FC = () => {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const [params] = useSearchParams();
  const mode: Mode = params.get('mode') === 'night' ? 'night' : 'rest';
  const perms = useResourcePermissions('kuaioa:attendance');
  const actionRef = useRef<ActionType>();
  const tableRowsRef = useRef<Record<string, unknown>[]>([]);
  const [form] = Form.useForm();
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<Record<string, unknown> | null>(null);
  const [detailRecord, setDetailRecord] = useState<Record<string, unknown> | null>(null);
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([]);
  const [employeeOptions, setEmployeeOptions] = useState<Array<{ label: string; value: number }>>(
    [],
  );
  const [workshopOptions, setWorkshopOptions] = useState<Array<{ label: string; value: string }>>(
    [],
  );
  const [lineOptions, setLineOptions] = useState<Array<{ label: string; value: string }>>([]);
  const employmentOptions = useMemo(() => buildOaEmploymentTypeOptions(t), [t]);

  useEffect(() => {
    void (async () => {
      const [emps, workshops, lines] = await Promise.all([
        listEmployees({ status: 'active' }),
        loadOaWorkshopNameOptions(),
        loadOaProductionLineNameOptions(),
      ]);
      setEmployeeOptions(
        emps.items.map((e) => ({
          label: `${e.employee_code || ''} ${e.full_name}`.trim(),
          value: Number(e.id),
        })),
      );
      setWorkshopOptions(workshops);
      setLineOptions(lines.map(({ label, value }) => ({ label, value })));
    })();
  }, []);

  const modeInitRef = useRef(false);
  useEffect(() => {
    setModalOpen(false);
    if (modeInitRef.current) {
      actionRef.current?.reload();
    }
    modeInitRef.current = true;
  }, [mode]);

  const createButtonText = useMemo(
    () =>
      mode === 'night'
        ? t('app.kuaioa.attendance.nightRegisterCreate')
        : t('app.kuaioa.attendance.restRegisterCreate'),
    [mode, t],
  );

  const listHint = useMemo(
    () =>
      mode === 'night'
        ? t('app.kuaioa.attendance.nightRegisterHint')
        : t('app.kuaioa.attendance.restRegisterHint'),
    [mode, t],
  );

  const openCreate = useCallback(() => {
    if (!perms.canUpdate) {
      message.error(t('common.noPermission'));
      return;
    }
    setEditing(null);
    form.resetFields();
    form.setFieldsValue({
      date_range: [dayjs(), dayjs()],
    });
    setModalOpen(true);
  }, [form, message, perms.canUpdate, t]);

  const openEdit = useCallback(
    (record: Record<string, unknown>) => {
      if (!perms.canUpdate) {
        message.error(t('common.noPermission'));
        return;
      }
      setEditing(record);
      form.resetFields();
      const from = record.date_from ? dayjs(String(record.date_from)) : null;
      const to = record.date_to ? dayjs(String(record.date_to)) : null;
      form.setFieldsValue({
        workshop_name: record.workshop_name ?? undefined,
        production_line_name: record.production_line_name ?? undefined,
        employment_types: Array.isArray(record.employment_types)
          ? record.employment_types
          : undefined,
        date_range: from && to ? [from, to] : undefined,
        employee_ids: Array.isArray(record.employee_ids)
          ? (record.employee_ids as number[])
          : undefined,
      });
      setModalOpen(true);
    },
    [form, message, perms.canUpdate, t],
  );

  const openDetail = useCallback(
    async (record: Record<string, unknown>) => {
      try {
        const data = await getAttendanceDayRegister(Number(record.id));
        setDetailRecord(data);
      } catch (error) {
        message.error(getApiErrorMessage(error));
      }
    },
    [message],
  );

  const deleteRegister = useCallback(
    async (id: number) => {
      try {
        await deleteAttendanceDayRegister(id);
        message.success(t('common.success'));
        actionRef.current?.reload();
      } catch (error) {
        message.error(getApiErrorMessage(error));
      }
    },
    [message, t],
  );

  const handleBatchDelete = useCallback(
    async (keys: React.Key[]) => {
      const rows = tableRowsRef.current.filter((row) => keys.includes(Number(row.id)));
      let count = 0;
      for (const row of rows) {
        try {
          await deleteAttendanceDayRegister(Number(row.id));
          count += 1;
        } catch (error) {
          message.error(getApiErrorMessage(error));
        }
      }
      message.success(t('common.batchDeleteSuccess', { count }));
      setSelectedRowKeys([]);
      actionRef.current?.reload();
    },
    [message, t],
  );

  const handleFinish = useCallback(
    async (values: Record<string, unknown>) => {
      if (!perms.canUpdate) {
        message.error(t('common.noPermission'));
        return;
      }
      const workshopName = String(values.workshop_name || '').trim();
      if (!workshopName) {
        message.error(t('app.kuaioa.attendance.workshopRequired'));
        return;
      }
      const range = values.date_range as [Dayjs, Dayjs] | undefined;
      if (!range?.[0] || !range?.[1]) {
        message.error(t('app.kuaioa.attendance.workDateRangeRequired'));
        return;
      }
      const dateFrom = range[0].format('YYYY-MM-DD');
      const dateTo = range[1].format('YYYY-MM-DD');
      const employeeIds = Array.isArray(values.employee_ids)
        ? (values.employee_ids as number[]).map(Number).filter((id) => id > 0)
        : [];
      const employmentTypes = (
        Array.isArray(values.employment_types)
          ? values.employment_types
          : values.employment_types != null && values.employment_types !== ''
            ? [values.employment_types]
            : []
      )
        .map((v) => String(v).trim())
        .filter(Boolean);

      try {
        const payload = {
          date_from: dateFrom,
          date_to: dateTo,
          workshop_name: workshopName,
          production_line_name: String(values.production_line_name || '').trim() || null,
          employment_types: employmentTypes.length > 0 ? employmentTypes : undefined,
          employee_ids: employeeIds.length > 0 ? employeeIds : undefined,
        };
        if (editing) {
          await updateAttendanceDayRegister(Number(editing.id), payload);
        } else {
          await createAttendanceDayRegister({ ...payload, register_type: mode });
        }
        message.success(t('common.success'));
        setModalOpen(false);
        setEditing(null);
        actionRef.current?.reload();
      } catch (error) {
        message.error(getApiErrorMessage(error));
        throw error;
      }
    },
    [editing, message, mode, perms.canUpdate, t],
  );

  const columns = useMemo<ProColumns<Record<string, unknown>>[]>(() => {
    const base: ProColumns<Record<string, unknown>>[] = [
      {
        title: t('app.kuaioa.attendance.registerCode'),
        dataIndex: 'register_code',
        key: 'register_code',
        width: 150,
        uniTableKeepWidth: true,
        search: false,
        render: (_, record) => (
          <a onClick={() => void openDetail(record)}>{String(record.register_code ?? '')}</a>
        ),
      },
      {
        title: t('app.kuaioa.attendance.workDateRange'),
        key: 'date_range',
        dataIndex: 'date_from',
        width: 200,
        search: false,
        render: (_, record) => {
          const from = formatDateBySiteSetting(record.date_from as string, '');
          const to = formatDateBySiteSetting(record.date_to as string, '');
          if (!from && !to) return '-';
          // 区间列始终起止并排，起止同日也显示「日 ~ 日」，避免看起来像单日
          return `${from || '-'} ~ ${to || '-'}`;
        },
      },
      {
        title: t('app.kuaioa.attendance.workshop'),
        dataIndex: 'workshop_name',
        key: 'workshop_name',
        width: 140,
        uniTableKeepWidth: true,
      },
      {
        title: t('app.kuaioa.attendance.productionLine'),
        dataIndex: 'production_line_name',
        key: 'production_line_name',
        width: 120,
        search: false,
        uniTableKeepWidth: true,
        render: (v) => (v ? String(v) : '-'),
      },
      {
        title: t('app.kuaioa.employee.employmentTypeLabel'),
        dataIndex: 'employment_types',
        key: 'employment_types',
        width: 160,
        search: false,
        uniTableKeepWidth: true,
        render: (_, record) => {
          const raw = record.employment_types;
          const values = Array.isArray(raw)
            ? raw.map((v) => String(v ?? '').trim()).filter(Boolean)
            : [];
          if (values.length === 0) return t('app.kuaioa.attendance.employmentTypesAll');
          return values.map((code) => resolveOaEmploymentTypeLabel(code, t)).join('、');
        },
      },
      {
        title: t('app.kuaioa.attendance.employeeSummary'),
        dataIndex: 'employee_summary',
        key: 'employee_summary',
        width: 180,
        search: false,
        ellipsis: true,
        uniTableRemainderFlex: true,
      },
      {
        title: t('app.kuaioa.attendance.markedCellCount'),
        dataIndex: 'marked_cell_count',
        key: 'marked_cell_count',
        width: 100,
        search: false,
        uniTableKeepWidth: true,
      },
      ...buildDocumentAuditColumns(t),
      {
        title: t('common.actions'),
        valueType: 'option',
        width: 110,
        render: (_, record) => (
          <>
            {perms.canUpdate ? (
              <a key="edit" onClick={() => openEdit(record)}>
                {t('common.edit')}
              </a>
            ) : null}
            {perms.canDelete ? (
              <Popconfirm
                key="delete"
                title={t('common.confirmDelete')}
                description={t('app.kuaioa.attendance.registerDeleteHint')}
                onConfirm={() => void deleteRegister(Number(record.id))}
              >
                <a style={{ marginLeft: perms.canUpdate ? 8 : 0 }}>
                  {t('common.delete')}
                </a>
              </Popconfirm>
            ) : null}
          </>
        ),
      },
    ];
    return alignProColumns(base, GLOBAL_DOC_LIST_FIELD_RANK);
  }, [t, perms.canUpdate, perms.canDelete, openDetail, openEdit, deleteRegister]);

  return (
    <ListPageTemplate>
      <Typography.Paragraph type="secondary" style={{ marginBottom: 12 }}>
        {listHint}
      </Typography.Paragraph>
      <UniTable<Record<string, unknown>>
        actionRef={actionRef}
        rowKey="id"
        columnPersistenceId={
          mode === 'night'
            ? 'apps.kuaioa.attendance.night-register.list-v2'
            : 'apps.kuaioa.attendance.rest-register.list-v2'
        }
        columns={columns}
        permissionResource="kuaioa:attendance"
        showCreateButton={false}
        onCreate={perms.canUpdate ? openCreate : undefined}
        toolBarActionsBeforeCreate={
          perms.canUpdate
            ? [
                <Button key="create-register" type="primary" onClick={openCreate}>
                  {withSingleNewShortcutHint(createButtonText)}
                </Button>,
              ]
            : []
        }
        enableRowSelection={perms.canDelete}
        selectedRowKeys={selectedRowKeys}
        onRowSelectionChange={setSelectedRowKeys}
        onTableDataChange={(rows) => {
          tableRowsRef.current = rows;
        }}
        showDeleteButton={false}
        toolBarActionsAfterDelete={
          perms.canDelete
            ? [
                <UniBatchMenuButton
                  key="day-register-batch"
                  selectedRowKeys={selectedRowKeys}
                  buttonText={t('components.uniBatch.batchActions')}
                  menuItems={[
                    {
                      key: 'batch-delete',
                      label: t('common.batchDelete'),
                      requireConfirm: true,
                      confirmTitle: t('common.confirmBatchDelete'),
                      confirmDescription: (count) =>
                        t('common.confirmBatchDeleteContent', { count }),
                      onClick: (keys) => void handleBatchDelete(keys),
                    },
                  ]}
                />,
              ]
            : []
        }
        request={async (_params, _sort, _filter, searchFormValues) => {
          const res = await listAttendanceDayRegisters({
            register_type: mode,
            keyword: pickListSearchKeyword(searchFormValues),
            workshop_name: pickSearchString(searchFormValues, 'workshop_name'),
          });
          return { data: res.items, success: true, total: res.total };
        }}
        showAdvancedSearch
      />

      <FormModalTemplate
        open={modalOpen}
        title={
          editing
            ? mode === 'night'
              ? t('app.kuaioa.attendance.nightRegisterEdit')
              : t('app.kuaioa.attendance.restRegisterEdit')
            : createButtonText
        }
        width={MODAL_CONFIG.STANDARD_WIDTH}
        form={form}
        grid
        onClose={() => {
          setModalOpen(false);
          setEditing(null);
        }}
        onFinish={handleFinish}
        submitText={t('common.confirm')}
      >
        <ProFormSelect
          name="workshop_name"
          label={t('app.kuaioa.attendance.workshop')}
          options={workshopOptions}
          rules={[{ required: true, message: t('app.kuaioa.attendance.workshopRequired') }]}
          fieldProps={{ showSearch: true, optionFilterProp: 'label', allowClear: true }}
          colProps={{ span: 12 }}
        />
        <ProFormSelect
          name="production_line_name"
          label={t('app.kuaioa.attendance.productionLineOptional')}
          options={lineOptions}
          fieldProps={{ showSearch: true, optionFilterProp: 'label', allowClear: true }}
          colProps={{ span: 12 }}
        />
        <ProFormSelect
          name="employment_types"
          label={t('app.kuaioa.employee.employmentTypeLabel')}
          options={employmentOptions}
          placeholder={t('app.kuaioa.attendance.employmentTypesOptional')}
          fieldProps={{
            mode: 'multiple',
            allowClear: true,
            showSearch: true,
            optionFilterProp: 'label',
          }}
          colProps={{ span: 12 }}
        />
        <ProFormDateRangePicker
          name="date_range"
          label={t('app.kuaioa.attendance.workDateRange')}
          rules={[{ required: true, message: t('app.kuaioa.attendance.workDateRangeRequired') }]}
          fieldProps={{ style: { width: '100%' } }}
          colProps={{ span: 12 }}
        />
        <ProFormSelect
          name="employee_ids"
          label={t('app.kuaioa.attendance.employeeOptional')}
          options={employeeOptions}
          fieldProps={{
            mode: 'multiple',
            allowClear: true,
            showSearch: true,
            optionFilterProp: 'label',
          }}
          colProps={{ span: 12 }}
        />
      </FormModalTemplate>

      <Drawer
        open={detailRecord != null}
        title={String(detailRecord?.register_code || '')}
        size={DRAWER_CONFIG.STANDARD_WIDTH}
        onClose={() => setDetailRecord(null)}
      >
        {detailRecord ? (
          <Descriptions column={1} size="small" bordered>
            <Descriptions.Item label={t('app.kuaioa.attendance.registerCode')}>
              {String(detailRecord.register_code || '-')}
            </Descriptions.Item>
            <Descriptions.Item label={t('app.kuaioa.attendance.workDateRange')}>
              {`${formatDateBySiteSetting(detailRecord.date_from as string, '') || '-'} ~ ${
                formatDateBySiteSetting(detailRecord.date_to as string, '') || '-'
              }`}
            </Descriptions.Item>
            <Descriptions.Item label={t('app.kuaioa.attendance.workshop')}>
              {String(detailRecord.workshop_name || '-')}
            </Descriptions.Item>
            <Descriptions.Item label={t('app.kuaioa.attendance.productionLine')}>
              {String(detailRecord.production_line_name || '-')}
            </Descriptions.Item>
            <Descriptions.Item label={t('app.kuaioa.employee.employmentTypeLabel')}>
              {(() => {
                const raw = detailRecord.employment_types;
                const values = Array.isArray(raw)
                  ? raw.map((v) => String(v ?? '').trim()).filter(Boolean)
                  : [];
                if (values.length === 0) {
                  return t('app.kuaioa.attendance.employmentTypesAll');
                }
                return values.map((code) => resolveOaEmploymentTypeLabel(code, t)).join('、');
              })()}
            </Descriptions.Item>
            <Descriptions.Item label={t('app.kuaioa.attendance.employeeSummary')}>
              {String(detailRecord.employee_summary || '-')}
            </Descriptions.Item>
            <Descriptions.Item label={t('app.kuaioa.attendance.markedCellCount')}>
              {String(detailRecord.marked_cell_count ?? '-')}
            </Descriptions.Item>
          </Descriptions>
        ) : null}
      </Drawer>
    </ListPageTemplate>
  );
};

export default AttendanceDayRegisterPage;

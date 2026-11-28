import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Alert, App, Button, DatePicker, Input, Select, Space, Table } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import type { Dayjs } from 'dayjs';
import dayjs from 'dayjs';
import { ListPageTemplate } from '../../../../../components/layout-templates';
import { UniImport } from '../../../../../components/uni-import';
import { downloadRecordsAsXlsx } from '../../../../../utils/exportRecordsXlsx';
import { getApiErrorMessage } from '../../../../../utils/errorHandler';
import { useResourcePermissions } from '../../../../../hooks/useResourcePermissions';
import { loadOaWorkshopNameOptions } from '../../../utils/oaWorkshopOptions';
import { listEmployees } from '../../../services/employees';
import {
  deleteAnnualPayrollStats,
  importAnnualPayrollStats,
  listAnnualPayrollStats,
} from '../../../services/payroll';

type Row = Record<string, unknown>;

const IMPORT_CHUNK = 40;

const AnnualPayrollStatsPage: React.FC = () => {
  const { t } = useTranslation();
  const { message, modal } = App.useApp();
  const perms = useResourcePermissions('kuaioa:payroll');
  const [year, setYear] = useState<Dayjs>(() => dayjs());
  const [workshop, setWorkshop] = useState<string | undefined>();
  const [workshopOptions, setWorkshopOptions] = useState<Array<{ label: string; value: string }>>(
    [],
  );
  const [employeeId, setEmployeeId] = useState<number | undefined>();
  const [employeeOptions, setEmployeeOptions] = useState<Array<{ label: string; value: number }>>(
    [],
  );
  const [keywordInput, setKeywordInput] = useState('');
  const [appliedKeyword, setAppliedKeyword] = useState('');
  const [loading, setLoading] = useState(false);
  const [rows, setRows] = useState<Row[]>([]);
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([]);
  const [importOpen, setImportOpen] = useState(false);

  useEffect(() => {
    void (async () => {
      setWorkshopOptions(await loadOaWorkshopNameOptions());
    })();
  }, []);

  // 人员下拉随车间联动
  useEffect(() => {
    void (async () => {
      try {
        const res = await listEmployees({
          status: 'active',
          workshop_name: workshop || undefined,
        });
        setEmployeeOptions(
          res.items.map((e) => ({
            label: `${e.employee_code || ''} ${e.full_name}`.trim(),
            value: Number(e.id),
          })),
        );
      } catch {
        setEmployeeOptions([]);
      }
    })();
    setEmployeeId(undefined);
  }, [workshop]);

  const load = useCallback(async () => {
    if (!year?.isValid()) {
      message.error(t('app.kuaioa.annualStats.yearInvalid'));
      return;
    }
    const y = year.year();
    if (y < 2000 || y > 2100) {
      message.error(t('app.kuaioa.annualStats.yearInvalid'));
      return;
    }
    setLoading(true);
    try {
      const res = await listAnnualPayrollStats({
        year: y,
        workshop_name: workshop || undefined,
        employee_id: employeeId,
        keyword: appliedKeyword.trim() || undefined,
      });
      setRows(res.items);
      setSelectedRowKeys([]);
    } catch (error) {
      message.error(getApiErrorMessage(error));
    } finally {
      setLoading(false);
    }
  }, [appliedKeyword, employeeId, message, t, workshop, year]);

  const runSearch = () => {
    const next = keywordInput.trim();
    if (next === appliedKeyword) {
      void load();
      return;
    }
    setAppliedKeyword(next);
  };

  useEffect(() => {
    void load();
  }, [load]);

  const money = (v: unknown) => Number(v || 0).toFixed(2);

  const columns: ColumnsType<Row> = useMemo(() => {
    const buildMonthCols = (prefix: 'wage' | 'living' | 'insurance'): ColumnsType<Row> => {
      const titleKey =
        prefix === 'wage'
          ? 'app.kuaioa.annualStats.monthWage'
          : prefix === 'living'
            ? 'app.kuaioa.annualStats.monthLiving'
            : 'app.kuaioa.annualStats.monthInsurance';
      const cols: ColumnsType<Row> = [];
      for (let m = 1; m <= 12; m += 1) {
        const key = `${prefix}_m${String(m).padStart(2, '0')}`;
        cols.push({
          title: t(titleKey, { month: m }),
          dataIndex: key,
          width: 96,
          render: money,
        });
      }
      return cols;
    };
    return [
      {
        title: t('app.kuaioa.annualStats.seq'),
        key: 'seq',
        width: 64,
        fixed: 'left',
        render: (_v, _r, index) => index + 1,
      },
      {
        title: t('app.kuaioa.employee.fullName'),
        dataIndex: 'employee_name',
        width: 110,
        fixed: 'left',
      },
      {
        title: t('app.kuaioa.annualStats.unit'),
        dataIndex: 'workshop_name',
        width: 120,
        fixed: 'left',
      },
      ...buildMonthCols('wage'),
      {
        title: t('app.kuaioa.annualStats.annualWage'),
        dataIndex: 'annual_wage',
        width: 110,
        render: money,
      },
      {
        title: t('app.kuaioa.payroll.taxDeduct'),
        dataIndex: 'tax_total',
        width: 90,
        render: money,
      },
      ...buildMonthCols('living'),
      {
        title: t('app.kuaioa.annualStats.rentUtility'),
        dataIndex: 'rent_utility',
        width: 110,
        render: money,
      },
      {
        title: t('app.kuaioa.annualStats.livingTotal'),
        dataIndex: 'living_total',
        width: 120,
        render: money,
      },
      ...buildMonthCols('insurance'),
      {
        title: t('app.kuaioa.annualStats.insuranceTotal'),
        dataIndex: 'insurance_total',
        width: 110,
        render: money,
      },
      {
        title: t('app.kuaioa.annualStats.balanceTotal'),
        dataIndex: 'balance_total',
        width: 110,
        render: money,
      },
    ];
  }, [t]);

  const importHeaders = useMemo(() => {
    const headers = [
      t('app.kuaioa.annualStats.employeeName'),
      t('app.kuaioa.employee.code'),
      t('app.kuaioa.annualStats.unit'),
    ];
    for (let m = 1; m <= 12; m += 1) {
      headers.push(t('app.kuaioa.annualStats.monthWage', { month: m }));
    }
    for (let m = 1; m <= 12; m += 1) {
      headers.push(t('app.kuaioa.annualStats.monthLiving', { month: m }));
    }
    for (let m = 1; m <= 12; m += 1) {
      headers.push(t('app.kuaioa.annualStats.monthInsurance', { month: m }));
    }
    headers.push(t('app.kuaioa.annualStats.importTaxDeduct'));
    headers.push(t('app.kuaioa.annualStats.importRentMisc'));
    return headers;
  }, [t]);

  const handleImportConfirm = useCallback(
    async (data: unknown[][]): Promise<boolean> => {
      const y = year.year();
      const parsed: Record<string, unknown>[] = [];
      // UniImport onConfirm 传完整矩阵：第 0 行表头、第 1 行示例
      for (const raw of (data || []).slice(2)) {
        const cells = (raw || []).map((c) => String(c ?? '').trim());
        if (cells.every((c) => !c)) continue;
        const row: Record<string, unknown> = {
          employee_name: cells[0] || undefined,
          employee_code: cells[1] || undefined,
          workshop_name: cells[2] || undefined,
        };
        const prefixes = ['wage', 'living', 'insurance'] as const;
        prefixes.forEach((prefix, pi) => {
          for (let m = 1; m <= 12; m += 1) {
            const v = cells[3 + pi * 12 + (m - 1)];
            if (v) row[`${prefix}_m${String(m).padStart(2, '0')}`] = v;
          }
        });
        if (cells[39]) row.tax_deduct = cells[39];
        if (cells[40]) row.rent_utility_deduct = cells[40];
        parsed.push(row);
      }
      if (parsed.length === 0) {
        message.error(t('app.kuaioa.annualStats.importNoMonth'));
        return false;
      }
      try {
        // 分块导入，避免宽表一次请求超时
        let totalLines = 0;
        let totalSettlements = 0;
        for (let i = 0; i < parsed.length; i += IMPORT_CHUNK) {
          const chunk = parsed.slice(i, i + IMPORT_CHUNK);
          const res = (await importAnnualPayrollStats({
            year: y,
            workshop_name: workshop || undefined,
            rows: chunk,
          })) as Record<string, unknown>;
          totalLines += Number(res?.lines_created ?? res?.linesCreated ?? 0) || 0;
          totalSettlements += Number(res?.settlements_created ?? res?.settlementsCreated ?? 0) || 0;
        }
        message.success(
          t('app.kuaioa.annualStats.importSuccess', {
            lines: totalLines,
            settlements: totalSettlements,
          }),
        );
        await load();
        return true;
      } catch (error) {
        message.error(getApiErrorMessage(error));
        return false;
      }
    },
    [load, message, t, workshop, year],
  );

  const handleDeleteSelected = useCallback(() => {
    if (selectedRowKeys.length === 0) return;
    const y = year.year();
    modal.confirm({
      title: t('app.kuaioa.annualStats.deleteConfirm'),
      content: t('app.kuaioa.annualStats.deleteConfirmContent', {
        year: y,
        count: selectedRowKeys.length,
      }),
      onOk: async () => {
        try {
          const res = (await deleteAnnualPayrollStats({
            year: y,
            employee_ids: selectedRowKeys.map(Number),
          })) as Record<string, unknown>;
          message.success(
            t('app.kuaioa.annualStats.deleteSuccess', {
              employees: Number(res?.employees_affected ?? res?.employeesAffected ?? selectedRowKeys.length),
              lines: Number(res?.lines_deleted ?? res?.linesDeleted ?? 0),
            }),
          );
          setSelectedRowKeys([]);
          await load();
        } catch (error) {
          message.error(getApiErrorMessage(error));
        }
      },
    });
  }, [load, message, modal, selectedRowKeys, t, year]);

  return (
    <ListPageTemplate
      toolbarExtra={
        <Space wrap>
          <DatePicker
            picker="year"
            allowClear={false}
            value={year}
            onChange={(v) => {
              if (v) setYear(v);
            }}
            style={{ width: 120 }}
            placeholder={t('app.kuaioa.welfare.year')}
          />
          <Select
            allowClear
            showSearch
            optionFilterProp="label"
            placeholder={t('app.kuaioa.attendance.workshop')}
            options={workshopOptions}
            value={workshop}
            onChange={setWorkshop}
            style={{ width: 160 }}
          />
          <Select
            allowClear
            showSearch
            optionFilterProp="label"
            placeholder={t('app.kuaioa.annualStats.employeePlaceholder')}
            options={employeeOptions}
            value={employeeId}
            onChange={(v) => setEmployeeId(v == null ? undefined : Number(v))}
            style={{ width: 200 }}
          />
          <Input
            allowClear
            placeholder={t('app.kuaioa.annualStats.namePlaceholder')}
            value={keywordInput}
            onChange={(e) => setKeywordInput(e.target.value)}
            onPressEnter={() => runSearch()}
            onClear={() => {
              setKeywordInput('');
              setAppliedKeyword('');
            }}
            style={{ width: 160 }}
          />
          <Button type="primary" loading={loading} onClick={() => runSearch()}>
            {t('common.search')}
          </Button>
          {perms.canUpdate ? (
            <Button onClick={() => setImportOpen(true)}>{t('common.import')}</Button>
          ) : null}
          {perms.canDelete && selectedRowKeys.length > 0 ? (
            <Button danger onClick={handleDeleteSelected}>
              {t('common.batchDelete')}({selectedRowKeys.length})
            </Button>
          ) : null}
          {perms.canExport && rows.length > 0 ? (
            <Button
              onClick={() => {
                const monthCol = (prefix: string, key: string) =>
                  Array.from({ length: 12 }, (_, i) => {
                    const m = i + 1;
                    return {
                      key: `${prefix}_m${String(m).padStart(2, '0')}`,
                      title: t(`app.kuaioa.annualStats.${key}`, { month: m }),
                    };
                  });
                const exportCols = [
                  { key: 'employee_name', title: t('app.kuaioa.employee.fullName') },
                  { key: 'workshop_name', title: t('app.kuaioa.annualStats.unit') },
                  ...monthCol('wage', 'monthWage'),
                  { key: 'annual_wage', title: t('app.kuaioa.annualStats.annualWage') },
                  { key: 'tax_total', title: t('app.kuaioa.payroll.taxDeduct') },
                  ...monthCol('living', 'monthLiving'),
                  { key: 'rent_utility', title: t('app.kuaioa.annualStats.rentUtility') },
                  { key: 'living_total', title: t('app.kuaioa.annualStats.livingTotal') },
                  ...monthCol('insurance', 'monthInsurance'),
                  { key: 'insurance_total', title: t('app.kuaioa.annualStats.insuranceTotal') },
                  { key: 'balance_total', title: t('app.kuaioa.annualStats.balanceTotal') },
                ];
                void downloadRecordsAsXlsx(rows, exportCols, t('app.kuaioa.annualStats.exportFileName'));
              }}
            >
              {t('common.export')}
            </Button>
          ) : null}
        </Space>
      }
    >
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 12 }}
        title={t('app.kuaioa.annualStats.hint')}
      />
      <Table<Row>
        size="small"
        loading={loading}
        rowKey={(r) => String(r.employee_id)}
        columns={columns}
        dataSource={rows}
        pagination={false}
        bordered
        rowSelection={
          perms.canDelete
            ? { selectedRowKeys, onChange: setSelectedRowKeys }
            : undefined
        }
        scroll={{ x: 2800, y: 'calc(100vh - 320px)' }}
        locale={{
          emptyText: appliedKeyword
            ? t('app.kuaioa.annualStats.emptyName')
            : t('app.kuaioa.annualStats.emptyYear'),
        }}
      />
      <UniImport
        open={importOpen}
        onCancel={() => setImportOpen(false)}
        onConfirm={handleImportConfirm}
        headers={importHeaders}
        templateFileName={t('app.kuaioa.annualStats.importTemplateName')}
      />
    </ListPageTemplate>
  );
};

export default AnnualPayrollStatsPage;

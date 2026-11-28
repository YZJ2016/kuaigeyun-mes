import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  Alert,
  App,
  Button,
  DatePicker,
  Input,
  InputNumber,
  Modal,
  Select,
  Space,
  Switch,
  Table,
  Typography,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { ListPageTemplate } from '../../../../../components/layout-templates';
import { getApiErrorMessage } from '../../../../../utils/errorHandler';
import { formatQuantity } from '../../../../../utils/format';
import { useResourcePermissions } from '../../../../../hooks/useResourcePermissions';
import {
  batchMarkAttendance,
  exportAttendanceSheet,
  getAttendanceSheet,
  refreshAttendanceRoster,
  reopenAttendanceSheet,
  submitAttendanceSheet,
  updateAttendanceDay,
} from '../../../services/attendance';

type DayKind = 'weekday' | 'weekend' | 'legal';

type DayCell = {
  id: number;
  employee_id: number;
  employee_name: string;
  employee_code?: string;
  work_date: string;
  regular_hours: number;
  ot_hours: number;
  mark: string;
  is_night: boolean;
  day_kind?: DayKind;
  leave_request_id?: number | null;
  updated_by_name?: string | null;
};

type EmpRow = {
  key: string;
  employee_id: number;
  employee_name: string;
  employee_code?: string;
  leave_date?: string | null;
  regular_total: number;
  daily_ot_total: number;
  weekend_ot_total: number;
  legal_ot_total: number;
  night_count: number;
  leave_days: number;
  rest_days: number;
  days: Record<string, DayCell>;
};

const ROSTER_CHUNK = 10;

function asDayKind(raw: unknown): DayKind {
  if (raw === 'weekend' || raw === 'legal' || raw === 'weekday') return raw;
  return 'weekday';
}

function asDayCell(raw: Record<string, unknown>, fallback?: DayCell): DayCell {
  return {
    id: Number(raw.id ?? fallback?.id ?? 0),
    employee_id: Number(raw.employee_id ?? fallback?.employee_id ?? 0),
    employee_name: String(raw.employee_name ?? fallback?.employee_name ?? ''),
    employee_code:
      raw.employee_code != null
        ? String(raw.employee_code)
        : fallback?.employee_code,
    work_date: String(raw.work_date ?? fallback?.work_date ?? ''),
    regular_hours: Number(raw.regular_hours ?? fallback?.regular_hours ?? 0),
    ot_hours: Number(raw.ot_hours ?? fallback?.ot_hours ?? 0),
    mark: String(raw.mark ?? fallback?.mark ?? 'normal'),
    is_night: Boolean(raw.is_night ?? fallback?.is_night ?? false),
    day_kind: asDayKind(raw.day_kind ?? fallback?.day_kind),
    leave_request_id:
      (raw.leave_request_id as number | null | undefined) ??
      fallback?.leave_request_id ??
      null,
    updated_by_name:
      raw.updated_by_name != null
        ? String(raw.updated_by_name)
        : fallback?.updated_by_name ?? null,
  };
}

function utcWeekday(workDate: string): number {
  const [y, m, d] = String(workDate)
    .slice(0, 10)
    .split('-')
    .map((x) => Number(x));
  if (!y || !m || !d) return 1;
  return new Date(Date.UTC(y, m - 1, d)).getUTCDay();
}

function defaultHoursForKind(
  kind: DayKind,
  workDate: string,
  standardHours: number,
): { regular_hours: number; ot_hours: number } {
  if (kind === 'legal') return { regular_hours: 0, ot_hours: 0 };
  if (kind === 'weekend') {
    // 周日手工；周六标准工时计入周末加班
    if (utcWeekday(workDate) === 0) return { regular_hours: 0, ot_hours: 0 };
    return { regular_hours: 0, ot_hours: standardHours };
  }
  return { regular_hours: standardHours, ot_hours: 0 };
}

function workedHours(cell: DayCell): number {
  return Number(cell.regular_hours || 0) + Number(cell.ot_hours || 0);
}

const AttendanceFillPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const sheetId = Number(id);
  const { t } = useTranslation();
  const { message, modal } = App.useApp();
  const navigate = useNavigate();
  const perms = useResourcePermissions('kuaioa:attendance');
  const [loading, setLoading] = useState(false);
  const [sheet, setSheet] = useState<Record<string, unknown> | null>(null);
  const [batchDate, setBatchDate] = useState<string | null>(null);
  const [rosterKeyword, setRosterKeyword] = useState('');
  const [visibleCount, setVisibleCount] = useState(ROSTER_CHUNK);
  const tableWrapRef = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    if (!Number.isFinite(sheetId) || sheetId <= 0) return;
    setLoading(true);
    try {
      const data = await getAttendanceSheet(sheetId);
      setSheet(data);
    } catch (error) {
      message.error(getApiErrorMessage(error));
    } finally {
      setLoading(false);
    }
  }, [message, sheetId]);

  useEffect(() => {
    void load();
  }, [load]);

  const locked = sheet?.status === 'submitted';
  const hasNight = Boolean(sheet?.has_night);
  const standardHours = Number(sheet?.standard_hours ?? 8);

  /** 单格保存后只合并本地 days，避免整表重载导致输入卡顿 */
  const mergeDayLocally = useCallback((updated: DayCell) => {
    setSheet((prev) => {
      if (!prev) return prev;
      const days = Array.isArray(prev.days) ? [...(prev.days as DayCell[])] : [];
      const idx = days.findIndex((d) => Number(d.id) === updated.id);
      if (idx >= 0) {
        days[idx] = { ...days[idx], ...updated };
      } else {
        days.push(updated);
      }
      return { ...prev, days };
    });
  }, []);

  const { dayKeys, rows } = useMemo(() => {
    const days = (sheet?.days as DayCell[] | undefined) || [];
    const summaries = (sheet?.employee_summaries as
      | Array<Record<string, unknown>>
      | undefined) || [];
    const leaveMap = new Map<number, string | null>();
    for (const s of summaries) {
      leaveMap.set(
        Number(s.employee_id),
        s.leave_date != null ? String(s.leave_date).slice(0, 10) : null,
      );
    }
    const keySet = new Set<string>();
    const byEmp = new Map<number, EmpRow>();
    for (const cell of days) {
      const dateKey = String(cell.work_date).slice(0, 10);
      keySet.add(dateKey);
      let row = byEmp.get(cell.employee_id);
      if (!row) {
        row = {
          key: String(cell.employee_id),
          employee_id: cell.employee_id,
          employee_name: cell.employee_name,
          employee_code: cell.employee_code,
          leave_date: leaveMap.get(cell.employee_id) ?? null,
          regular_total: 0,
          daily_ot_total: 0,
          weekend_ot_total: 0,
          legal_ot_total: 0,
          night_count: 0,
          leave_days: 0,
          rest_days: 0,
          days: {},
        };
        byEmp.set(cell.employee_id, row);
      }
      row.days[dateKey] = cell;
      if (cell.mark === 'leave') {
        row.leave_days += 1;
      } else if (cell.mark === 'rest') {
        row.rest_days += 1;
      } else {
        const kind = asDayKind(cell.day_kind);
        if (kind === 'weekday') {
          row.regular_total += Number(cell.regular_hours || 0);
          row.daily_ot_total += Number(cell.ot_hours || 0);
        } else if (kind === 'weekend') {
          row.weekend_ot_total += workedHours(cell);
        } else {
          row.legal_ot_total += workedHours(cell);
        }
      }
      if (cell.is_night) row.night_count += 1;
    }
    const sortedKeys = Array.from(keySet).sort();
    return { dayKeys: sortedKeys, rows: Array.from(byEmp.values()) };
  }, [sheet]);

  const filteredRows = useMemo(() => {
    const kw = rosterKeyword.trim().toLowerCase();
    if (!kw) return rows;
    return rows.filter(
      (r) =>
        String(r.employee_name || '').toLowerCase().includes(kw) ||
        String(r.employee_code || '').toLowerCase().includes(kw),
    );
  }, [rows, rosterKeyword]);

  const shownRows = useMemo(
    () => filteredRows.slice(0, visibleCount),
    [filteredRows, visibleCount],
  );

  useEffect(() => {
    setVisibleCount(ROSTER_CHUNK);
  }, [rosterKeyword, sheet?.id]);

  const handleTableScroll = useCallback(
    (e: React.UIEvent<HTMLDivElement>) => {
      const el = e.currentTarget;
      if (el.scrollTop + el.clientHeight < el.scrollHeight - 40) return;
      setVisibleCount((prev) =>
        prev >= filteredRows.length ? prev : prev + ROSTER_CHUNK,
      );
    },
    [filteredRows.length],
  );

  const patchCell = async (cell: DayCell, patch: Record<string, unknown>) => {
    if (locked || !perms.canUpdate) return;

    const kind = asDayKind(cell.day_kind);
    const optimisticPatch: Record<string, unknown> = { ...patch };
    if (patch.mark === 'leave' || patch.mark === 'rest') {
      optimisticPatch.regular_hours = 0;
      optimisticPatch.ot_hours = 0;
    } else if (patch.mark === 'normal' && cell.mark !== 'normal') {
      const defaults = defaultHoursForKind(kind, cell.work_date, standardHours);
      optimisticPatch.regular_hours = defaults.regular_hours;
      if (optimisticPatch.ot_hours === undefined) {
        optimisticPatch.ot_hours = defaults.ot_hours;
      }
    } else if (kind === 'weekend' || kind === 'legal') {
      optimisticPatch.regular_hours = 0;
    }

    const optimistic = asDayCell({ ...cell, ...optimisticPatch }, cell);
    mergeDayLocally(optimistic);

    const apiPatch: Record<string, unknown> = { ...patch };
    if (patch.mark === 'normal' && cell.mark !== 'normal') {
      const defaults = defaultHoursForKind(kind, cell.work_date, standardHours);
      apiPatch.regular_hours = defaults.regular_hours;
      if (apiPatch.ot_hours === undefined) {
        apiPatch.ot_hours = defaults.ot_hours;
      }
    }

    try {
      const saved = await updateAttendanceDay(sheetId, cell.id, apiPatch);
      mergeDayLocally(asDayCell(saved, optimistic));
    } catch (error) {
      message.error(getApiErrorMessage(error));
      // 失败时回源，避免本地状态与库不一致
      await load();
    }
  };

  const renderCell = (cell: DayCell | undefined) => {
    if (!cell) return '—';
    const isLeaveOrRest = cell.mark === 'leave' || cell.mark === 'rest';
    const kind = asDayKind(cell.day_kind);
    const leaveLinked = Boolean(cell.leave_request_id);
    const partialLeave =
      leaveLinked && cell.mark === 'normal' && Number(cell.regular_hours) < standardHours;
    const partialHours = partialLeave
      ? Math.max(standardHours - Number(cell.regular_hours || 0), 0)
      : 0;
    const night = hasNight && cell.is_night ? ' ☆' : '';
    let statusHint: string;
    if (cell.mark === 'leave') {
      statusHint = leaveLinked
        ? t('app.kuaioa.attendance.mark.leaveLinked')
        : t('app.kuaioa.attendance.mark.leave');
    } else if (cell.mark === 'rest') {
      statusHint = t('app.kuaioa.attendance.mark.rest');
    } else if (partialLeave) {
      statusHint = t('app.kuaioa.attendance.partialLeaveHint', {
        hours: formatQuantity(partialHours),
      });
    } else if (kind === 'legal') {
      statusHint = t('app.kuaioa.attendance.dayKind.legal');
    } else if (kind === 'weekend') {
      statusHint = t('app.kuaioa.attendance.dayKind.weekend');
    } else {
      statusHint = t('app.kuaioa.attendance.mark.normal');
    }
    const regularReadonly =
      locked || !perms.canUpdate || isLeaveOrRest || leaveLinked || kind !== 'weekday';
    return (
      <Space orientation="vertical" size={2} style={{ width: '100%' }}>
        <Typography.Text type="secondary" style={{ fontSize: 11 }}>
          {statusHint}
          {night}
        </Typography.Text>
        <InputNumber
          size="small"
          min={0}
          max={standardHours}
          step={0.5}
          changeOnBlur
          value={Number(cell.regular_hours)}
          disabled={regularReadonly}
          title={t('app.kuaioa.attendance.regularHoursEditTitle')}
          addonBefore={t('app.kuaioa.attendance.regularHoursShort')}
          onChange={(value) => {
            if (value === null || value === undefined) return;
            if (Number(value) === Number(cell.regular_hours)) return;
            void patchCell(cell, { regular_hours: value, mark: 'normal' });
          }}
          style={{ width: 96 }}
        />
        <InputNumber
          size="small"
          min={0}
          step={0.5}
          changeOnBlur
          value={Number(cell.ot_hours)}
          disabled={locked || !perms.canUpdate || isLeaveOrRest}
          title={t('app.kuaioa.attendance.otHoursEditTitle')}
          addonBefore={t('app.kuaioa.attendance.otHoursShort')}
          onChange={(value) => {
            if (value === null || value === undefined) return;
            if (Number(value) === Number(cell.ot_hours)) return;
            void patchCell(cell, { ot_hours: value, mark: 'normal' });
          }}
          style={{ width: 96 }}
        />
        <Select
          size="small"
          value={cell.mark}
          disabled={locked || !perms.canUpdate}
          style={{ width: 96 }}
          options={[
            { value: 'normal', label: t('app.kuaioa.attendance.mark.normal') },
            { value: 'leave', label: t('app.kuaioa.attendance.mark.leave') },
            { value: 'rest', label: t('app.kuaioa.attendance.mark.rest') },
          ]}
          onChange={(value) => {
            if (value === cell.mark) return;
            void patchCell(cell, { mark: value });
          }}
        />
        {hasNight ? (
          <Switch
            size="small"
            checked={Boolean(cell.is_night)}
            disabled={locked || !perms.canUpdate}
            checkedChildren="☆"
            unCheckedChildren={t('app.kuaioa.attendance.nightShort')}
            onChange={(checked) => {
              void patchCell(cell, { is_night: checked });
            }}
          />
        ) : null}
        <Typography.Text type="secondary" style={{ fontSize: 10 }}>
          {t('app.kuaioa.attendance.registrar')}：
          {cell.updated_by_name || t('app.kuaioa.attendance.registrarUnknown')}
        </Typography.Text>
      </Space>
    );
  };

  const columns: ColumnsType<EmpRow> = [
    {
      title: t('app.kuaioa.employee.fullName'),
      dataIndex: 'employee_name',
      fixed: 'left',
      width: 110,
      render: (v: string, row: EmpRow) => (
        <Space orientation="vertical" size={0}>
          <span>{v}</span>
          {row.leave_date ? (
            <Typography.Text type="warning" style={{ fontSize: 11 }}>
              {t('app.kuaioa.attendance.rosterLeftHint', {
                date: row.leave_date,
              })}
            </Typography.Text>
          ) : null}
        </Space>
      ),
    },
    {
      title: t('app.kuaioa.attendance.regularTotal'),
      dataIndex: 'regular_total',
      fixed: 'left',
      width: 84,
      render: (v: number) => formatQuantity(v),
    },
    {
      title: t('app.kuaioa.attendance.dailyOtTotal'),
      dataIndex: 'daily_ot_total',
      fixed: 'left',
      width: 96,
      render: (v: number) => formatQuantity(v),
    },
    {
      title: t('app.kuaioa.attendance.weekendOtTotal'),
      dataIndex: 'weekend_ot_total',
      fixed: 'left',
      width: 96,
      render: (v: number) => formatQuantity(v),
    },
    {
      title: t('app.kuaioa.attendance.legalOtTotal'),
      dataIndex: 'legal_ot_total',
      fixed: 'left',
      width: 96,
      render: (v: number) => formatQuantity(v),
    },
    {
      title: t('app.kuaioa.attendance.leaveDaysTotal'),
      dataIndex: 'leave_days',
      fixed: 'left',
      width: 72,
    },
    {
      title: t('app.kuaioa.attendance.restDaysTotal'),
      dataIndex: 'rest_days',
      fixed: 'left',
      width: 72,
    },
    ...(hasNight
      ? [
          {
            title: t('app.kuaioa.attendance.nightCount'),
            dataIndex: 'night_count',
            fixed: 'left' as const,
            width: 72,
          },
        ]
      : []),
    ...dayKeys.map((dk) => {
      const sample = rows[0]?.days[dk];
      const kind = asDayKind(sample?.day_kind);
      const dayLabel = dk.slice(8);
      const suffix =
        kind === 'legal'
          ? t('app.kuaioa.attendance.dayKind.legalShort')
          : kind === 'weekend'
            ? t('app.kuaioa.attendance.dayKind.weekendShort')
            : '';
      return {
        title: suffix ? `${dayLabel}${suffix}` : dayLabel,
        key: dk,
        width: 108,
        render: (_: unknown, row: EmpRow) => renderCell(row.days[dk]),
      };
    }),
  ];

  const syncError = sheet?.sync_error ? String(sheet.sync_error) : null;
  const rosterEmpty = rows.length === 0;
  const linePrefix = sheet?.production_line_name
    ? t('app.kuaioa.attendance.hintRosterEmptyLinePrefix', {
        line: String(sheet.production_line_name),
      })
    : '';

  return (
    <ListPageTemplate
      toolbarExtra={
        <Space wrap>
          <Button onClick={() => navigate('/apps/kuaioa/hr/attendance')}>
            {t('common.back')}
          </Button>
          <Input.Search
            allowClear
            size="medium"
            placeholder={t('app.kuaioa.attendance.rosterKeywordPlaceholder')}
            style={{ width: 200 }}
            onSearch={(v) => setRosterKeyword(v)}
            onChange={(e) => {
              if (!e.target.value) setRosterKeyword('');
            }}
          />
          {perms.canExport ? (
            <Button
              onClick={async () => {
                try {
                  const ym = String(sheet?.year_month || 'month');
                  const ws = String(sheet?.workshop_name || 'workshop');
                  await exportAttendanceSheet(sheetId, `attendance_${ym}_${ws}.xlsx`);
                } catch (error) {
                  message.error(getApiErrorMessage(error));
                }
              }}
            >
              {t('common.export')}
            </Button>
          ) : null}
          <Button
            disabled={locked || !perms.canUpdate}
            loading={loading}
            onClick={() => {
              modal.confirm({
                title: t('app.kuaioa.attendance.refreshRosterConfirmTitle'),
                content: t('app.kuaioa.attendance.refreshRosterHint'),
                onOk: async () => {
                  try {
                    await refreshAttendanceRoster(sheetId);
                    message.success(t('app.kuaioa.attendance.rosterRefreshed'));
                    await load();
                  } catch (error) {
                    message.error(getApiErrorMessage(error));
                  }
                },
              });
            }}
          >
            {t('app.kuaioa.attendance.refreshRoster')}
          </Button>
          <DatePicker
            size="medium"
            disabled={locked || !perms.canUpdate}
            onChange={(v) => setBatchDate(v ? v.format('YYYY-MM-DD') : null)}
          />
          <Button
            disabled={!batchDate || locked || !perms.canUpdate}
            onClick={async () => {
              if (!batchDate) return;
              try {
                await batchMarkAttendance(sheetId, { work_date: batchDate, mark: 'rest' });
                message.success(t('common.success'));
                await load();
              } catch (error) {
                message.error(getApiErrorMessage(error));
              }
            }}
          >
            {t('app.kuaioa.attendance.batchRest')}
          </Button>
          {hasNight ? (
            <Button
              disabled={!batchDate || locked || !perms.canUpdate}
              onClick={async () => {
                if (!batchDate) return;
                try {
                  await batchMarkAttendance(sheetId, {
                    work_date: batchDate,
                    is_night: true,
                  });
                  message.success(t('common.success'));
                  await load();
                } catch (error) {
                  message.error(getApiErrorMessage(error));
                }
              }}
            >
              {t('app.kuaioa.attendance.batchNight')}
            </Button>
          ) : null}
          {sheet?.status === 'draft' && perms.canAction?.('submit') ? (
            <Button
              type="primary"
              onClick={async () => {
                try {
                  await submitAttendanceSheet(sheetId);
                  message.success(t('common.success'));
                  await load();
                } catch (error) {
                  message.error(getApiErrorMessage(error));
                }
              }}
            >
              {t('app.kuaioa.attendance.submit')}
            </Button>
          ) : null}
          {sheet?.status === 'submitted' && perms.canUpdate ? (
            <Button
              onClick={async () => {
                try {
                  await reopenAttendanceSheet(sheetId);
                  message.success(t('common.success'));
                  await load();
                } catch (error) {
                  message.error(getApiErrorMessage(error));
                }
              }}
            >
              {t('app.kuaioa.attendance.reopen')}
            </Button>
          ) : null}
        </Space>
      }
    >
      <Typography.Paragraph type="secondary">
        {t('app.kuaioa.attendance.fillHint')}
      </Typography.Paragraph>
      <Space orientation="vertical" style={{ width: '100%', marginBottom: 12 }}>
        {syncError ? (
          <Alert
            type="error"
            showIcon
            title={t('app.kuaioa.attendance.rosterSyncFailed', {
              detail: syncError,
            })}
          />
        ) : null}
        {rosterEmpty && !loading ? (
          <Alert
            type="warning"
            showIcon
            title={t('app.kuaioa.attendance.hintRosterEmpty', {
              workshop: String(sheet?.workshop_name || ''),
              productionLine: linePrefix,
            })}
          />
        ) : null}
        {(() => {
          const hints = sheet?.attendance_hints as Record<string, unknown[]> | undefined;
          const newHires = hints?.new_hires || [];
          const leftBlocked = hints?.left_blocked || [];
          const leaveOtherMonth = hints?.leave_other_month || [];
          const nightSkipped = (hints?.night_register_skipped || []) as Array<
            Record<string, unknown>
          >;
          return (
            <>
              {newHires.length > 0 ? (
                <Alert
                  type="info"
                  showIcon
                  title={t('app.kuaioa.attendance.hintNewHires', {
                    names: newHires
                      .map((h) => String((h as Record<string, unknown>).employee_name))
                      .join('、'),
                  })}
                />
              ) : null}
              {leftBlocked.length > 0 ? (
                <Alert
                  type="warning"
                  showIcon
                  title={t('app.kuaioa.attendance.hintLeftBlocked', {
                    names: leftBlocked
                      .map((h) => String((h as Record<string, unknown>).employee_name))
                      .join('、'),
                  })}
                />
              ) : null}
              {leaveOtherMonth.length > 0 ? (
                <Alert
                  type="info"
                  showIcon
                  title={t('app.kuaioa.attendance.hintLeaveOtherMonth', {
                    month: String(sheet?.year_month || ''),
                    detail: leaveOtherMonth
                      .map(
                        (h) =>
                          `${String(
                            (h as Record<string, unknown>).employee_name || '',
                          )} ${String((h as Record<string, unknown>).detail || '')}`,
                      )
                      .join('、'),
                  })}
                />
              ) : null}
              {!hasNight && nightSkipped.length > 0 ? (
                <Alert
                  type="warning"
                  showIcon
                  title={t('app.kuaioa.attendance.hintNightTemplateOff', {
                    detail: nightSkipped
                      .map((h) => String(h.register_code || h.detail || ''))
                      .join('、'),
                  })}
                />
              ) : null}
            </>
          );
        })()}
        {rosterKeyword && !rosterEmpty ? (
          <Typography.Text type="secondary">
            {t('app.kuaioa.attendance.rosterFilteredHint', {
              count: filteredRows.length,
            })}
          </Typography.Text>
        ) : null}
      </Space>
      <div
        ref={tableWrapRef}
        onScroll={handleTableScroll}
        style={{ overflowY: 'auto', maxHeight: 'calc(100vh - 320px)' }}
      >
        <Table<EmpRow>
          size="small"
          loading={loading}
          rowKey="key"
          columns={columns}
          dataSource={shownRows}
          scroll={{ x: 700 + dayKeys.length * 108 }}
          pagination={false}
          bordered
          sticky
        />
      </div>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        {t('app.kuaioa.attendance.rosterScrollLoadHint', {
          total: filteredRows.length,
          shown: shownRows.length,
          chunk: ROSTER_CHUNK,
        })}
      </Typography.Text>
    </ListPageTemplate>
  );
};

export default AttendanceFillPage;

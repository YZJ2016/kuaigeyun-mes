"""月度考勤服务。"""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from typing import Any, Literal, Optional, Set

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font

from loguru import logger

from apps.kuaioa.models.attendance import (
    KuaioaAttendanceDay,
    KuaioaAttendanceDayRegister,
    KuaioaAttendanceSheet,
)
from apps.kuaioa.models.employee import KuaioaEmployeeProfile
from apps.kuaioa.models.leave import KuaioaLeaveRequest
from apps.kuaioa.schemas.attendance import (
    AttendanceBatchMark,
    AttendanceDayRegisterCreate,
    AttendanceDayRegisterUpdate,
    AttendanceDayUpdate,
    AttendanceSheetCreate,
    AttendanceSheetUpdate,
)
from apps.kuaioa.services.employment_types import (
    employment_types_summary,
    normalize_employment_types,
)
from apps.kuaioa.services.kuaioa_list_core import (
    apply_create_audit_by_user_id,
    build_keyword_q,
    generate_daily_code,
    model_to_dict,
    parse_optional_date,
    touch_updated,
)
from apps.master_data.models.performance import Holiday
from apps.master_data.services.performance_service import HOLIDAY_TYPE_LEGAL
from core.utils.timezone_utils import resolve_business_datetime, to_site_date
from infra.exceptions.exceptions import BusinessLogicError, NotFoundError
from infra.models.user import User
from tortoise.transactions import in_transaction

_ALLOWED_MARK = frozenset({"normal", "leave", "rest"})
_DEFAULT_HOURS = Decimal("8")
DayKind = Literal["weekday", "weekend", "legal"]


def _parse_year_month(value: str) -> tuple[int, int]:
    text = (value or "").strip()
    if len(text) != 7 or text[4] != "-":
        raise BusinessLogicError("年月格式须为 YYYY-MM")
    year = int(text[:4])
    month = int(text[5:7])
    if month < 1 or month > 12:
        raise BusinessLogicError("月份无效")
    return year, month


def _month_bounds(year: int, month: int) -> tuple[date, date, int]:
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last_day), last_day


def _employee_eligible_on(emp: KuaioaEmployeeProfile, work_date: date) -> bool:
    """入职次日起可填；离职次日起不可填。"""
    if emp.hire_date and work_date <= emp.hire_date:
        return False
    if emp.leave_date and work_date > emp.leave_date:
        return False
    return True


def _coerce_work_date(value: Any) -> Optional[date]:
    if isinstance(value, date):
        return value
    if value is None or value == "":
        return None
    text = str(value).strip()[:10]
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


async def _load_legal_holiday_dates(
    tenant_id: int, first: date, last: date
) -> Set[date]:
    """主数据「法定节假日」（含国庆等调休放假日，不含周休导入）。"""
    rows = await Holiday.filter(
        tenant_id=tenant_id,
        holiday_date__gte=first,
        holiday_date__lte=last,
        is_active=True,
        deleted_at__isnull=True,
        holiday_type=HOLIDAY_TYPE_LEGAL,
    ).only("holiday_date")
    return {r.holiday_date for r in rows if r.holiday_date}


def _classify_day(work_date: date, legal_dates: Set[date]) -> DayKind:
    if work_date in legal_dates:
        return "legal"
    if work_date.weekday() >= 5:
        return "weekend"
    return "weekday"


def _default_cell_hours(
    standard: Decimal,
    mark: str,
    *,
    kind: DayKind,
    work_date: date,
) -> tuple[Decimal, Decimal]:
    """按日类型给默认正班/加班。周日与法定日不预填，须手工填加班。"""
    if mark in ("leave", "rest"):
        return Decimal("0"), Decimal("0")
    if kind == "legal":
        return Decimal("0"), Decimal("0")
    if kind == "weekend":
        # 周六：标准工时计入周末加班；周日：空着手工填
        if work_date.weekday() == 6:
            return Decimal("0"), Decimal("0")
        return Decimal("0"), standard
    return standard, Decimal("0")


def _worked_hours(regular: Decimal, ot: Decimal) -> Decimal:
    return (regular or Decimal("0")) + (ot or Decimal("0"))


def _production_line_identity_values(line_name: Optional[str]) -> list[str]:
    """产线身份键：原值 / 「编码 名称」拆出的名称段与编码段，供交集匹配档案写法。"""
    text = (line_name or "").strip()
    if not text:
        return []
    values = {text}
    parts = text.split()
    if len(parts) >= 2:
        values.add(parts[0])
        values.add(" ".join(parts[1:]))
        values.add(parts[-1])
    return [v for v in values if v]


class AttendanceService:
    async def _resolve_line_scope(
        self, tenant_id: int, user_id: Optional[int]
    ) -> Optional[str]:
        """当前用户档案已绑定产线时返回产线名；考勤列表按此收窄为本产线。"""
        if not user_id:
            return None
        profile = await KuaioaEmployeeProfile.get_or_none(
            tenant_id=tenant_id,
            user_id=int(user_id),
            deleted_at__isnull=True,
        )
        if not profile:
            return None
        return (profile.production_line_name or "").strip() or None

    async def list_sheets(
        self,
        tenant_id: int,
        *,
        keyword: Optional[str] = None,
        year_month: Optional[str] = None,
        year_month_from: Optional[str] = None,
        year_month_to: Optional[str] = None,
        workshop_name: Optional[str] = None,
        status: Optional[str] = None,
        user_id: Optional[int] = None,
    ) -> list[dict[str, Any]]:
        q = KuaioaAttendanceSheet.filter(tenant_id=tenant_id, deleted_at__isnull=True)
        if year_month:
            q = q.filter(year_month=year_month.strip())
        if year_month_from:
            q = q.filter(year_month__gte=year_month_from.strip())
        if year_month_to:
            q = q.filter(year_month__lte=year_month_to.strip())
        if workshop_name:
            q = q.filter(workshop_name=workshop_name.strip())
        if status:
            q = q.filter(status=status)
        line_scope = await self._resolve_line_scope(tenant_id, user_id)
        if line_scope:
            # 产线负责人只见本产线考勤单；车间级整单不再出现
            q = q.filter(
                production_line_name__in=_production_line_identity_values(line_scope)
            )
        if keyword:
            q = q.filter(
                build_keyword_q(keyword, "sheet_code", "workshop_name", "production_line_name")
            )
        rows = await q.order_by("-year_month", "-updated_at")
        return [model_to_dict(row) for row in rows]

    async def get_sheet(
        self, tenant_id: int, sheet_id: int, user_id: Optional[int] = None
    ) -> dict[str, Any]:
        sheet = await self._get_sheet_row(tenant_id, sheet_id)
        year, month = _parse_year_month(sheet.year_month)
        first, last, _ = _month_bounds(year, month)
        legal_dates = await _load_legal_holiday_dates(tenant_id, first, last)
        sync_error: Optional[str] = None
        if sheet.status == "draft":
            try:
                await self._normalize_seeded_calendar_hours(sheet, legal_dates)
                await self._prune_days_after_leave(sheet)
                await self.sync_linked_marks(sheet, user_id=user_id)
                await self._replay_leave_marks(sheet, user_id)
            except Exception as exc:
                # 名单/联动同步失败不再静默：透出原因供填报页提示
                logger.warning(
                    "考勤草稿打开同步失败 tenant={} sheet={}: {}",
                    tenant_id,
                    sheet_id,
                    exc,
                )
                sync_error = str(exc)
        item = model_to_dict(sheet)
        days = await KuaioaAttendanceDay.filter(
            tenant_id=tenant_id, sheet_id=sheet_id, deleted_at__isnull=True
        ).order_by("employee_name", "employee_id", "work_date")
        day_dicts = [model_to_dict(d) for d in days]
        for d in day_dicts:
            wd = _coerce_work_date(d.get("work_date"))
            d["day_kind"] = _classify_day(wd, legal_dates) if wd else "weekday"
        item["days"] = day_dicts
        summaries = self._summarize_employees(
            day_dicts, bool(sheet.has_night), legal_dates
        )
        leave_map = await self._employee_leave_date_map(
            tenant_id, [int(s["employee_id"]) for s in summaries]
        )
        for s in summaries:
            ld = leave_map.get(int(s["employee_id"]))
            s["leave_date"] = ld.isoformat() if ld else None
        item["employee_summaries"] = summaries
        item["attendance_hints"] = await self._build_attendance_hints(
            tenant_id, sheet, day_dicts
        )
        if sync_error:
            item["sync_error"] = sync_error
        return item

    async def _employee_leave_date_map(
        self, tenant_id: int, employee_ids: list[int]
    ) -> dict[int, date]:
        ids = [int(x) for x in set(employee_ids) if int(x) > 0]
        if not ids:
            return {}
        profiles = await KuaioaEmployeeProfile.filter(
            tenant_id=tenant_id,
            id__in=ids,
            deleted_at__isnull=True,
            leave_date__isnull=False,
        ).only("id", "leave_date")
        return {int(p.id): p.leave_date for p in profiles if p.leave_date}

    async def _build_attendance_hints(
        self,
        tenant_id: int,
        sheet: KuaioaAttendanceSheet,
        days: list[dict[str, Any]],
    ) -> dict[str, Any]:
        year, month = _parse_year_month(sheet.year_month)
        first, last, _ = _month_bounds(year, month)
        employees = await self._list_workshop_employees(
            tenant_id,
            sheet.workshop_name,
            sheet.production_line_name,
            employment_types=list(sheet.employment_types or []),
        )
        present_ids = {int(d["employee_id"]) for d in days}
        new_hires: list[dict[str, Any]] = []
        for emp in employees:
            if emp.hire_date and first <= emp.hire_date <= last:
                new_hires.append(
                    {
                        "employee_id": int(emp.id),
                        "employee_name": emp.full_name,
                        "hire_date": emp.hire_date.isoformat(),
                    }
                )
        left_blocked: list[dict[str, Any]] = []
        for emp in employees:
            if emp.leave_date and emp.leave_date < last:
                left_blocked.append(
                    {
                        "employee_id": int(emp.id),
                        "employee_name": emp.full_name,
                        "leave_date": emp.leave_date.isoformat(),
                    }
                )
        missing_roster = [
            {
                "employee_id": int(emp.id),
                "employee_name": emp.full_name,
            }
            for emp in employees
            if int(emp.id) not in present_ids
            and _employee_eligible_on(emp, last)
        ]
        leave_other_month = await self._approved_leaves_outside_month(
            tenant_id, employees, first, last
        )
        night_register_skipped = 0
        if not sheet.has_night:
            night_register_skipped = await KuaioaAttendanceDayRegister.filter(
                tenant_id=tenant_id,
                deleted_at__isnull=True,
                register_type="night",
                workshop_name=sheet.workshop_name,
                date_from__lte=last,
                date_to__gte=first,
            ).count()
        return {
            "new_hires": new_hires,
            "left_blocked": left_blocked,
            "missing_roster": missing_roster,
            "leave_other_month": leave_other_month,
            "night_register_skipped": night_register_skipped,
        }

    async def _approved_leaves_outside_month(
        self,
        tenant_id: int,
        employees: list[KuaioaEmployeeProfile],
        first: date,
        last: date,
        *,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        """名单内员工已批准、日期完全落在本月之外的请假（最多 limit 条）。"""
        emp_ids = [int(e.id) for e in employees]
        if not emp_ids:
            return []
        leaves = await KuaioaLeaveRequest.filter(
            tenant_id=tenant_id,
            employee_id__in=emp_ids,
            status="approved",
            deleted_at__isnull=True,
        ).order_by("-id")
        rows: list[dict[str, Any]] = []
        for leave in leaves:
            start = to_site_date(leave.start_at) if leave.start_at else None
            end = to_site_date(leave.end_at) if leave.end_at else start
            if not start or not end:
                continue
            if start <= last and end >= first:
                continue
            rows.append(
                {
                    "employee_id": int(leave.employee_id),
                    "employee_name": leave.employee_name or leave.applicant_name,
                    "detail": f"{start.isoformat()} ~ {end.isoformat()}",
                }
            )
            if len(rows) >= limit:
                break
        return rows

    async def export_sheet_excel(self, tenant_id: int, sheet_id: int) -> BytesIO:
        sheet = await self._get_sheet_row(tenant_id, sheet_id)
        data = await self.get_sheet(tenant_id, sheet_id)
        days = data.get("days") or []
        year, month = _parse_year_month(sheet.year_month)
        _, _, last_day = _month_bounds(year, month)
        has_night = bool(sheet.has_night)

        by_emp: dict[int, dict[str, Any]] = {}
        day_keys: list[int] = list(range(1, last_day + 1))
        for d in days:
            eid = int(d["employee_id"])
            bucket = by_emp.setdefault(
                eid,
                {
                    "name": d.get("employee_name"),
                    "days": {},
                },
            )
            wd = d.get("work_date")
            if isinstance(wd, str):
                day_num = int(wd[8:10])
            else:
                day_num = wd.day
            bucket["days"][day_num] = d

        wb = Workbook()
        ws = wb.active
        ws.title = "考勤"
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=9 + last_day)
        ws.cell(row=1, column=1, value=f"{sheet.year_month} {sheet.workshop_name} 考勤表")
        ws.cell(row=1, column=1).font = Font(bold=True)

        headers = (
            ["序号", "姓名", "行"]
            + [str(d) for d in day_keys]
            + ["正班", "日常加班", "周末加班", "法定加班", "考勤合计", "员工签字"]
        )
        for col, h in enumerate(headers, start=1):
            cell = ws.cell(row=2, column=col, value=h)
            cell.font = Font(bold=True)
            cell.alignment = Alignment(horizontal="center")

        year_m, month_m = _parse_year_month(sheet.year_month)
        first_m, last_m, _ = _month_bounds(year_m, month_m)
        legal_dates = await _load_legal_holiday_dates(tenant_id, first_m, last_m)

        row_idx = 3
        summary_col = 3 + last_day
        for seq, (eid, bucket) in enumerate(sorted(by_emp.items(), key=lambda x: str(x[1]["name"])), 1):
            time_row = row_idx
            ws.cell(row=row_idx, column=1, value=seq)
            ws.cell(row=row_idx, column=2, value=bucket["name"])
            ws.cell(row=row_idx, column=3, value="时间")
            daily_ot = Decimal("0")
            weekend_ot = Decimal("0")
            legal_ot = Decimal("0")
            regular_sum = Decimal("0")
            for day_num in day_keys:
                cell = bucket["days"].get(day_num)
                if not cell:
                    ws.cell(row=row_idx, column=3 + day_num, value="")
                    continue
                mark = str(cell.get("mark") or "normal")
                wd = date(year_m, month_m, day_num)
                kind = _classify_day(wd, legal_dates)
                reg = Decimal(str(cell.get("regular_hours") or 0))
                ot = Decimal(str(cell.get("ot_hours") or 0))
                if mark == "leave":
                    val = "X"
                elif mark == "rest":
                    val = "√"
                else:
                    if kind == "weekday":
                        regular_sum += reg
                        daily_ot += ot
                        val = str(reg) if reg > 0 else ""
                    elif kind == "weekend":
                        worked = _worked_hours(reg, ot)
                        weekend_ot += worked
                        val = str(worked) if worked > 0 else ""
                    else:
                        worked = _worked_hours(reg, ot)
                        legal_ot += worked
                        val = str(worked) if worked > 0 else ""
                ws.cell(row=row_idx, column=3 + day_num, value=val)
            row_idx += 1
            ws.cell(row=row_idx, column=3, value="加班")
            for day_num in day_keys:
                cell = bucket["days"].get(day_num)
                if not cell:
                    ws.cell(row=row_idx, column=3 + day_num, value="")
                    continue
                mark = str(cell.get("mark") or "normal")
                if mark in ("leave", "rest"):
                    ws.cell(row=row_idx, column=3 + day_num, value="")
                    continue
                wd = date(year_m, month_m, day_num)
                kind = _classify_day(wd, legal_dates)
                reg = Decimal(str(cell.get("regular_hours") or 0))
                ot = Decimal(str(cell.get("ot_hours") or 0))
                shown = ot if kind == "weekday" else _worked_hours(reg, ot)
                ws.cell(row=row_idx, column=3 + day_num, value=str(shown) if shown > 0 else "")
            row_idx += 1
            if has_night:
                ws.cell(row=row_idx, column=3, value="夜班")
                for day_num in day_keys:
                    cell = bucket["days"].get(day_num)
                    night = cell and cell.get("is_night")
                    ws.cell(row=row_idx, column=3 + day_num, value="☆" if night else "")
                row_idx += 1
            ws.cell(row=time_row, column=summary_col + 1, value=float(regular_sum))
            ws.cell(row=time_row, column=summary_col + 2, value=float(daily_ot))
            ws.cell(row=time_row, column=summary_col + 3, value=float(weekend_ot))
            ws.cell(row=time_row, column=summary_col + 4, value=float(legal_ot))
            ws.cell(
                row=time_row,
                column=summary_col + 5,
                value=float(regular_sum + daily_ot + weekend_ot + legal_ot),
            )
            ws.cell(row=time_row, column=summary_col + 6, value="")

        stream = BytesIO()
        wb.save(stream)
        stream.seek(0)
        return stream

    def _summarize_employees(
        self,
        days: list[dict[str, Any]],
        has_night: bool,
        legal_dates: Set[date],
    ) -> list[dict[str, Any]]:
        by_emp: dict[int, dict[str, Any]] = {}
        for d in days:
            eid = int(d["employee_id"])
            bucket = by_emp.get(eid)
            if not bucket:
                bucket = {
                    "employee_id": eid,
                    "employee_code": d.get("employee_code"),
                    "employee_name": d.get("employee_name"),
                    "regular_total": Decimal("0"),
                    "daily_ot_total": Decimal("0"),
                    "weekend_ot_total": Decimal("0"),
                    "legal_ot_total": Decimal("0"),
                    "ot_total": Decimal("0"),
                    "night_count": 0,
                    "leave_days": 0,
                    "rest_days": 0,
                }
                by_emp[eid] = bucket
            mark = str(d.get("mark") or "normal")
            if mark == "leave":
                bucket["leave_days"] += 1
            elif mark == "rest":
                bucket["rest_days"] += 1
            else:
                reg = Decimal(str(d.get("regular_hours") or 0))
                ot = Decimal(str(d.get("ot_hours") or 0))
                wd = _coerce_work_date(d.get("work_date"))
                kind = _classify_day(wd, legal_dates) if wd else "weekday"
                if kind == "weekday":
                    bucket["regular_total"] += reg
                    bucket["daily_ot_total"] += ot
                elif kind == "weekend":
                    bucket["weekend_ot_total"] += _worked_hours(reg, ot)
                else:
                    bucket["legal_ot_total"] += _worked_hours(reg, ot)
            if has_night and d.get("is_night"):
                bucket["night_count"] += 1
        for bucket in by_emp.values():
            bucket["ot_total"] = (
                bucket["daily_ot_total"]
                + bucket["weekend_ot_total"]
                + bucket["legal_ot_total"]
            )
        return list(by_emp.values())

    async def create_sheet(
        self, tenant_id: int, data: AttendanceSheetCreate, user_id: int
    ) -> dict[str, Any]:
        year, month = _parse_year_month(data.year_month)
        workshop = (data.workshop_name or "").strip()
        if not workshop:
            raise BusinessLogicError("车间不能为空")
        line = (data.production_line_name or "").strip() or None
        employment_types = normalize_employment_types(data.employment_types)
        standard = data.standard_hours if data.standard_hours is not None else _DEFAULT_HOURS
        if standard <= 0:
            raise BusinessLogicError("标准日工时须大于 0")

        exists = await KuaioaAttendanceSheet.filter(
            tenant_id=tenant_id,
            deleted_at__isnull=True,
            year_month=f"{year:04d}-{month:02d}",
            workshop_name=workshop,
            production_line_name=line,
        ).exists()
        if exists:
            raise BusinessLogicError("该车间本月考勤单已存在")

        sheet_code = await generate_daily_code(
            KuaioaAttendanceSheet, tenant_id, "ATT", code_field="sheet_code"
        )
        payload: dict[str, Any] = {
            "tenant_id": tenant_id,
            "sheet_code": sheet_code,
            "year_month": f"{year:04d}-{month:02d}",
            "workshop_name": workshop,
            "production_line_name": line,
            "employment_types": employment_types,
            "has_night": bool(data.has_night),
            "standard_hours": standard,
            "status": "draft",
            "notes": data.notes,
        }
        await apply_create_audit_by_user_id(payload, user_id)
        sheet = await KuaioaAttendanceSheet.create(**payload)
        await self._generate_days_for_sheet(sheet)
        return await self.get_sheet(tenant_id, int(sheet.id))

    async def update_sheet(
        self, tenant_id: int, sheet_id: int, data: AttendanceSheetUpdate, user_id: int
    ) -> dict[str, Any]:
        sheet = await self._get_sheet_row(tenant_id, sheet_id)
        if sheet.status == "submitted":
            raise BusinessLogicError("已提交的考勤单不可修改表头")
        payload = data.model_dump(exclude_unset=True)
        if "employment_types" in payload:
            payload["employment_types"] = normalize_employment_types(
                payload.get("employment_types")
            )
        for key, value in payload.items():
            setattr(sheet, key, value)
        await touch_updated(sheet, user_id)
        await sheet.save()
        return await self.get_sheet(tenant_id, sheet_id)

    async def delete_sheet(self, tenant_id: int, sheet_id: int, user_id: int) -> None:
        sheet = await self._get_sheet_row(tenant_id, sheet_id)
        if sheet.status == "submitted":
            raise BusinessLogicError("已提交的考勤单不可删除")
        sheet.deleted_at = resolve_business_datetime()
        await touch_updated(sheet, user_id)
        await sheet.save()
        await KuaioaAttendanceDay.filter(
            tenant_id=tenant_id, sheet_id=sheet_id, deleted_at__isnull=True
        ).update(deleted_at=resolve_business_datetime())

    async def refresh_roster(self, tenant_id: int, sheet_id: int, user_id: int) -> dict[str, Any]:
        sheet = await self._get_sheet_row(tenant_id, sheet_id)
        if sheet.status == "submitted":
            raise BusinessLogicError("已提交的考勤单不可刷新名单")
        added = await self._generate_days_for_sheet(sheet, only_missing=True)
        await self._prune_days_after_leave(sheet)
        await self._replay_leave_marks(sheet, user_id)
        await touch_updated(sheet, user_id)
        await sheet.save()
        result = await self.get_sheet(tenant_id, sheet_id, user_id=user_id)
        result["roster_added_cells"] = added
        return result

    async def _replay_leave_marks(
        self, sheet: KuaioaAttendanceSheet, user_id: Optional[int] = None
    ) -> int:
        """名单刷新补格后回放：重放与本单月份重叠的已审批请假/出差回写。"""
        year, month = _parse_year_month(sheet.year_month)
        first, last, _ = _month_bounds(year, month)
        rows = await KuaioaLeaveRequest.filter(
            tenant_id=sheet.tenant_id,
            status="approved",
            deleted_at__isnull=True,
        )
        replayed = 0
        for leave in rows:
            if not leave.start_at or not leave.end_at:
                continue
            start = to_site_date(leave.start_at)
            end = to_site_date(leave.end_at)
            if end < first or start > last:
                continue
            replayed += await self.apply_leave_to_attendance(
                sheet.tenant_id, leave, user_id
            )
        return replayed

    async def update_day(
        self,
        tenant_id: int,
        sheet_id: int,
        day_id: int,
        data: AttendanceDayUpdate,
        user_id: int,
    ) -> dict[str, Any]:
        sheet = await self._get_sheet_row(tenant_id, sheet_id)
        if sheet.status == "submitted":
            raise BusinessLogicError("已提交的考勤单不可改日格")
        day = await KuaioaAttendanceDay.get_or_none(
            id=day_id, tenant_id=tenant_id, sheet_id=sheet_id, deleted_at__isnull=True
        )
        if not day:
            raise NotFoundError("考勤日格不存在")
        payload = data.model_dump(exclude_unset=True)
        if day.leave_request_id and (
            "regular_hours" in payload
            or "ot_hours" in payload
            or "mark" in payload
            or "leave_deduct_amount" in payload
        ):
            raise BusinessLogicError("关联请假的日格工时、标记与扣款不可修改")
        year, month = _parse_year_month(sheet.year_month)
        first, last, _ = _month_bounds(year, month)
        legal_dates = await _load_legal_holiday_dates(tenant_id, first, last)
        kind = _classify_day(day.work_date, legal_dates)
        standard = Decimal(str(sheet.standard_hours or _DEFAULT_HOURS))
        if "mark" in payload and payload["mark"] is not None:
            mark = str(payload["mark"]).strip()
            if mark not in _ALLOWED_MARK:
                raise BusinessLogicError("日格标记无效")
            payload["mark"] = mark
            mark_changed = mark != str(day.mark or "normal")
            if mark in ("leave", "rest"):
                payload["regular_hours"] = Decimal("0")
                payload["ot_hours"] = Decimal("0")
            elif mark == "normal":
                reg, ot = _default_cell_hours(
                    standard, mark, kind=kind, work_date=day.work_date
                )
                # 周末/法定：正班恒为 0；仅在切换为正常时套用默认加班
                if kind in ("weekend", "legal"):
                    payload["regular_hours"] = Decimal("0")
                    if mark_changed and "ot_hours" not in payload:
                        payload["ot_hours"] = ot
                elif mark_changed:
                    if "regular_hours" not in payload:
                        payload["regular_hours"] = reg
                    if "ot_hours" not in payload:
                        payload["ot_hours"] = ot
        elif kind in ("weekend", "legal") and "regular_hours" not in payload:
            # 仅改加班小时：周末/法定正班保持 0
            payload["regular_hours"] = Decimal("0")
        if "is_night" in payload and payload["is_night"] and not sheet.has_night:
            raise BusinessLogicError("当前考勤单未启用夜班模板")
        for key, value in payload.items():
            setattr(day, key, value)
        await touch_updated(day, user_id)
        await day.save()
        await touch_updated(sheet, user_id)
        await sheet.save()
        result = model_to_dict(day)
        result["day_kind"] = kind
        return result

    async def batch_mark(
        self, tenant_id: int, sheet_id: int, data: AttendanceBatchMark, user_id: int
    ) -> dict[str, Any]:
        sheet = await self._get_sheet_row(tenant_id, sheet_id)
        if sheet.status == "submitted":
            raise BusinessLogicError("已提交的考勤单不可改日格")
        work_date = parse_optional_date(data.work_date)
        if not work_date:
            raise BusinessLogicError("日期无效")
        end_date = parse_optional_date(data.work_date_end) if data.work_date_end else work_date
        if data.work_date_end and not end_date:
            raise BusinessLogicError("结束日期无效")
        if end_date < work_date:
            raise BusinessLogicError("结束日期不能早于开始日期")
        if (end_date - work_date).days > 62:
            raise BusinessLogicError("一次批量标记最多 62 天")
        if data.mark and data.mark not in _ALLOWED_MARK:
            raise BusinessLogicError("日格标记无效")
        if data.is_night and not sheet.has_night:
            raise BusinessLogicError("当前考勤单未启用夜班模板")

        year, month = _parse_year_month(str(sheet.year_month))
        month_start, month_end, _ = _month_bounds(year, month)
        dates: list[date] = []
        cur = work_date
        while cur <= end_date:
            if month_start <= cur <= month_end:
                dates.append(cur)
            cur += timedelta(days=1)
        if not dates:
            raise BusinessLogicError("登记日期须属于当前考勤单年月")

        await self._apply_marks_for_dates(
            sheet,
            dates,
            mark=data.mark,
            is_night=data.is_night,
            employee_ids=data.employee_ids,
            user_id=user_id,
        )
        return await self.get_sheet(tenant_id, sheet_id)

    async def _apply_marks_for_dates(
        self,
        sheet: KuaioaAttendanceSheet,
        dates: list[date],
        *,
        mark: Optional[str],
        is_night: Optional[bool],
        employee_ids: Optional[list[int]],
        user_id: int,
    ) -> int:
        if not dates:
            return 0
        q = KuaioaAttendanceDay.filter(
            tenant_id=sheet.tenant_id,
            sheet_id=sheet.id,
            work_date__in=dates,
            deleted_at__isnull=True,
        )
        if employee_ids:
            q = q.filter(employee_id__in=employee_ids)
        rows = await q
        standard = Decimal(str(sheet.standard_hours or _DEFAULT_HOURS))
        year, month = _parse_year_month(sheet.year_month)
        first, last, _ = _month_bounds(year, month)
        legal_dates = await _load_legal_holiday_dates(int(sheet.tenant_id), first, last)
        for day in rows:
            if day.leave_request_id:
                # 已通过请假优先：登记联动不覆盖（与 sync_linked_marks 口径一致）
                continue
            if mark is not None:
                day.mark = mark
                kind = _classify_day(day.work_date, legal_dates)
                reg, ot = _default_cell_hours(
                    standard, mark, kind=kind, work_date=day.work_date
                )
                day.regular_hours = reg
                day.ot_hours = ot
            if is_night is not None:
                day.is_night = bool(is_night)
            await touch_updated(day, user_id)
            await day.save()
        await touch_updated(sheet, user_id)
        await sheet.save()
        return len(rows)

    async def list_day_registers(
        self,
        tenant_id: int,
        *,
        register_type: Optional[str] = None,
        keyword: Optional[str] = None,
        workshop_name: Optional[str] = None,
        user_id: Optional[int] = None,
    ) -> list[dict[str, Any]]:
        q = KuaioaAttendanceDayRegister.filter(tenant_id=tenant_id, deleted_at__isnull=True)
        if register_type:
            q = q.filter(register_type=register_type.strip())
        if workshop_name:
            q = q.filter(workshop_name=workshop_name.strip())
        line_scope = await self._resolve_line_scope(tenant_id, user_id)
        if line_scope:
            q = q.filter(
                production_line_name__in=_production_line_identity_values(line_scope)
            )
        if keyword:
            q = q.filter(
                build_keyword_q(
                    keyword,
                    "register_code",
                    "workshop_name",
                    "production_line_name",
                    "employee_summary",
                )
            )
        rows = await q.order_by("-date_from", "-id")
        return [model_to_dict(row) for row in rows]

    async def get_day_register(self, tenant_id: int, register_id: int) -> dict[str, Any]:
        row = await KuaioaAttendanceDayRegister.get_or_none(
            id=register_id, tenant_id=tenant_id, deleted_at__isnull=True
        )
        if not row:
            raise NotFoundError("登记记录不存在")
        return model_to_dict(row)

    async def _resolve_draft_sheet_for_register(
        self,
        tenant_id: int,
        *,
        year_month: str,
        workshop_name: str,
        production_line_name: Optional[str],
        register_type: str,
        user_id: int,
        employment_types: Optional[list[str]] = None,
    ) -> KuaioaAttendanceSheet:
        line = (production_line_name or "").strip() or None
        drafts = await KuaioaAttendanceSheet.filter(
            tenant_id=tenant_id,
            deleted_at__isnull=True,
            year_month=year_month,
            workshop_name=workshop_name,
            status="draft",
        )
        line_matched = [s for s in drafts if (s.production_line_name or None) == line]
        if register_type == "night":
            matched = [s for s in line_matched if bool(s.has_night)]
            if not matched:
                matched = [s for s in drafts if bool(s.has_night)]
            if matched:
                return matched[0]
            if line_matched and not any(bool(s.has_night) for s in line_matched):
                raise BusinessLogicError("请先使用夜班模板考勤单，或新建时勾选夜班模板")
        else:
            matched = line_matched or list(drafts)
            if matched:
                return matched[0]

        # 同月已提交考勤单需重新打开后才能再写入
        submitted = await KuaioaAttendanceSheet.filter(
            tenant_id=tenant_id,
            deleted_at__isnull=True,
            year_month=year_month,
            workshop_name=workshop_name,
            status="submitted",
        )
        sub_line = [s for s in submitted if (s.production_line_name or None) == line]
        if sub_line or (not line and submitted):
            raise BusinessLogicError("当月考勤单已提交，请重新打开后再登记")

        created = await self.create_sheet(
            tenant_id,
            AttendanceSheetCreate(
                year_month=year_month,
                workshop_name=workshop_name,
                production_line_name=line,
                employment_types=employment_types or None,
                has_night=register_type == "night",
                standard_hours=_DEFAULT_HOURS,
            ),
            user_id,
        )
        return await self._get_sheet_row(tenant_id, int(created["id"]))

    async def create_day_register(
        self, tenant_id: int, data: AttendanceDayRegisterCreate, user_id: int
    ) -> dict[str, Any]:
        register_type = (data.register_type or "").strip()
        if register_type not in ("rest", "night"):
            raise BusinessLogicError("登记类型无效")
        date_from = parse_optional_date(data.date_from)
        date_to = parse_optional_date(data.date_to)
        if not date_from or not date_to:
            raise BusinessLogicError("日期无效")
        if date_to < date_from:
            raise BusinessLogicError("结束日期不能早于开始日期")
        if (date_to - date_from).days > 62:
            raise BusinessLogicError("一次登记最多 62 天")
        workshop = (data.workshop_name or "").strip()
        if not workshop:
            raise BusinessLogicError("车间不能为空")
        line = (data.production_line_name or "").strip() or None
        employment_types = normalize_employment_types(data.employment_types)
        employee_ids = [int(x) for x in (data.employee_ids or []) if int(x) > 0]
        mark_employee_ids = employee_ids
        if not mark_employee_ids:
            scoped = await self._list_workshop_employees(
                tenant_id, workshop, line, employment_types=employment_types
            )
            # 车间没有可登记员工时直接提示，不再生成空考勤单
            if not scoped:
                raise BusinessLogicError(
                    "车间没有可登记员工，请先在员工档案维护车间/产线"
                )
            mark_employee_ids = [int(e.id) for e in scoped]

        by_month: dict[str, list[date]] = {}
        cur = date_from
        while cur <= date_to:
            key = f"{cur.year:04d}-{cur.month:02d}"
            by_month.setdefault(key, []).append(cur)
            cur += timedelta(days=1)

        async with in_transaction():
            marked = 0
            for year_month, dates in by_month.items():
                sheet = await self._resolve_draft_sheet_for_register(
                    tenant_id,
                    year_month=year_month,
                    workshop_name=workshop,
                    production_line_name=line,
                    register_type=register_type,
                    user_id=user_id,
                    employment_types=employment_types or None,
                )
                await self.refresh_roster(tenant_id, int(sheet.id), user_id)
                sheet = await self._get_sheet_row(tenant_id, int(sheet.id))
                marked += await self._apply_marks_for_dates(
                    sheet,
                    dates,
                    mark="rest" if register_type == "rest" else None,
                    is_night=True if register_type == "night" else None,
                    employee_ids=mark_employee_ids or None,
                    user_id=user_id,
                )

            summary = await self._register_employee_summary(
                tenant_id, employee_ids, employment_types
            )

            code = await generate_daily_code(
                KuaioaAttendanceDayRegister,
                tenant_id,
                "ADR",
                code_field="register_code",
            )
            payload: dict[str, Any] = {
                "tenant_id": tenant_id,
                "register_code": code,
                "register_type": register_type,
                "date_from": date_from,
                "date_to": date_to,
                "workshop_name": workshop,
                "production_line_name": line,
                "employment_types": employment_types,
                "employee_ids": employee_ids,
                "employee_summary": summary,
                "marked_cell_count": marked,
            }
            await apply_create_audit_by_user_id(payload, user_id)
            row = await KuaioaAttendanceDayRegister.create(**payload)
        return model_to_dict(row)

    async def _get_day_register_row(
        self, tenant_id: int, register_id: int
    ) -> KuaioaAttendanceDayRegister:
        row = await KuaioaAttendanceDayRegister.get_or_none(
            id=register_id, tenant_id=tenant_id, deleted_at__isnull=True
        )
        if not row:
            raise NotFoundError("登记记录不存在")
        return row

    @staticmethod
    def _register_covers_sheet(
        register: Any, sheet: KuaioaAttendanceSheet
    ) -> bool:
        """登记作用域是否覆盖该考勤单（车间相等 + 产线身份键交集；车间级登记只写车间级单）。"""
        if (register.workshop_name or "").strip() != (sheet.workshop_name or "").strip():
            return False
        reg_line = (register.production_line_name or "").strip()
        sheet_line = (sheet.production_line_name or "").strip()
        if not reg_line:
            return not sheet_line
        if not sheet_line:
            return False
        return bool(
            set(_production_line_identity_values(reg_line))
            & set(_production_line_identity_values(sheet_line))
        )

    async def _register_employee_ids(
        self, register: Any
    ) -> Optional[list[int]]:
        """登记作用员工；None 表示全员（按考勤单名单），空列表表示无人可写。"""
        ids = [int(x) for x in (register.employee_ids or []) if x and int(x) > 0]
        if ids:
            return ids
        types = normalize_employment_types(register.employment_types)
        if not types:
            return None
        emps = await self._list_workshop_employees(
            int(register.tenant_id),
            register.workshop_name,
            register.production_line_name,
            employment_types=types,
        )
        return [int(e.id) for e in emps]

    @staticmethod
    def _register_month_keys(date_from: date, date_to: date) -> set[str]:
        keys: set[str] = set()
        cur = date_from
        while cur <= date_to:
            keys.add(f"{cur.year:04d}-{cur.month:02d}")
            cur += timedelta(days=1)
        return keys

    async def _register_reset_scope(
        self, register: Any, sheet: KuaioaAttendanceSheet
    ) -> Optional[dict[str, Any]]:
        """登记在该考勤单内的旧作用范围：删除/改约后用于还原不再被覆盖的日格。"""
        if not self._register_covers_sheet(register, sheet):
            return None
        year, month = _parse_year_month(sheet.year_month)
        first, last, _ = _month_bounds(year, month)
        d0 = max(register.date_from, first)
        d1 = min(register.date_to, last)
        if d0 > d1:
            return None
        dates = {d0 + timedelta(days=i) for i in range((d1 - d0).days + 1)}
        emp_ids = await self._register_employee_ids(register)
        return {
            "dates": dates,
            "employee_ids": set(emp_ids) if emp_ids is not None else None,
        }

    async def _affected_draft_sheets(
        self,
        tenant_id: int,
        workshops: set[str],
        months: set[str],
    ) -> list[KuaioaAttendanceSheet]:
        return await KuaioaAttendanceSheet.filter(
            tenant_id=tenant_id,
            deleted_at__isnull=True,
            status="draft",
            workshop_name__in=list(workshops),
            year_month__in=list(months),
        )

    async def _prune_days_after_leave(
        self, sheet: KuaioaAttendanceSheet
    ) -> int:
        """按档案离职日裁删草稿日格：离职次日及以后的日格软删除（不可再填）。"""
        days = await KuaioaAttendanceDay.filter(
            tenant_id=sheet.tenant_id, sheet_id=sheet.id, deleted_at__isnull=True
        )
        if not days:
            return 0
        leave_map = await self._employee_leave_date_map(
            int(sheet.tenant_id), [int(d.employee_id) for d in days]
        )
        if not leave_map:
            return 0
        now = resolve_business_datetime()
        pruned = 0
        for day in days:
            leave_date = leave_map.get(int(day.employee_id))
            if leave_date and day.work_date > leave_date:
                day.deleted_at = now
                await day.save()
                pruned += 1
        return pruned

    async def sync_linked_marks(
        self,
        sheet: KuaioaAttendanceSheet,
        *,
        user_id: Optional[int] = None,
        reset_scope: Optional[dict[str, Any]] = None,
    ) -> int:
        """按 休息→夜班→请假 顺序重放登记联动标记；已通过请假（leave_request_id）不被覆盖。

        reset_scope：被删除/编辑登记的原作用范围（{"dates","employee_ids"}），
        范围内不再被任何登记覆盖的日格还原为默认工时。
        """
        year, month = _parse_year_month(sheet.year_month)
        first, last, _ = _month_bounds(year, month)
        legal_dates = await _load_legal_holiday_dates(
            int(sheet.tenant_id), first, last
        )
        standard = Decimal(str(sheet.standard_hours or _DEFAULT_HOURS))

        registers = await KuaioaAttendanceDayRegister.filter(
            tenant_id=sheet.tenant_id,
            deleted_at__isnull=True,
            workshop_name=sheet.workshop_name,
            date_from__lte=last,
            date_to__gte=first,
        )
        registers = [r for r in registers if self._register_covers_sheet(r, sheet)]

        cover_all: dict[date, dict[str, bool]] = {}
        cover_scoped: dict[tuple[int, date], dict[str, bool]] = {}
        for reg in registers:
            is_rest = reg.register_type == "rest"
            is_night = reg.register_type == "night"
            emp_ids = await self._register_employee_ids(reg)
            cur = max(reg.date_from, first)
            end_day = min(reg.date_to, last)
            while cur <= end_day:
                if emp_ids is None:
                    bucket = cover_all.setdefault(
                        cur, {"rest": False, "night": False}
                    )
                    bucket["rest"] = bucket["rest"] or is_rest
                    bucket["night"] = bucket["night"] or is_night
                else:
                    for eid in emp_ids:
                        bucket = cover_scoped.setdefault(
                            (eid, cur), {"rest": False, "night": False}
                        )
                        bucket["rest"] = bucket["rest"] or is_rest
                        bucket["night"] = bucket["night"] or is_night
                cur += timedelta(days=1)

        reset_dates = set(reset_scope["dates"]) if reset_scope else set()
        reset_emps = reset_scope.get("employee_ids") if reset_scope else None

        days = await KuaioaAttendanceDay.filter(
            tenant_id=sheet.tenant_id, sheet_id=sheet.id, deleted_at__isnull=True
        )
        changed = 0
        for day in days:
            if day.leave_request_id:
                # 已通过请假优先，登记联动不覆盖
                continue
            eid = int(day.employee_id)
            cov_all = cover_all.get(day.work_date) or {}
            cov_scoped = cover_scoped.get((eid, day.work_date)) or {}
            cov = (
                {
                    "rest": bool(cov_all.get("rest") or cov_scoped.get("rest")),
                    "night": bool(cov_all.get("night") or cov_scoped.get("night")),
                }
                if (cov_all or cov_scoped)
                else None
            )
            if cov and cov["night"] and not sheet.has_night:
                # 非夜班考勤单不写夜班标记（登记仍覆盖其它夜班单）
                cov["night"] = False
            in_reset = bool(
                reset_dates
                and day.work_date in reset_dates
                and (reset_emps is None or eid in reset_emps)
            )
            if not cov and not in_reset:
                continue
            dirty = False
            if cov and cov["rest"]:
                if (
                    day.mark != "rest"
                    or Decimal(str(day.regular_hours or 0)) != 0
                    or Decimal(str(day.ot_hours or 0)) != 0
                ):
                    day.mark = "rest"
                    day.regular_hours = Decimal("0")
                    day.ot_hours = Decimal("0")
                    dirty = True
            elif in_reset and day.mark == "rest":
                reg, ot = _default_cell_hours(
                    standard,
                    "normal",
                    kind=_classify_day(day.work_date, legal_dates),
                    work_date=day.work_date,
                )
                day.mark = "normal"
                day.regular_hours = reg
                day.ot_hours = ot
                dirty = True
            if cov and cov["night"]:
                if not day.is_night:
                    day.is_night = True
                    dirty = True
            elif in_reset and day.is_night:
                day.is_night = False
                dirty = True
            if dirty:
                await touch_updated(day, user_id)
                await day.save()
                changed += 1
        return changed

    async def update_day_register(
        self,
        tenant_id: int,
        register_id: int,
        data: AttendanceDayRegisterUpdate,
        user_id: int,
    ) -> dict[str, Any]:
        row = await self._get_day_register_row(tenant_id, register_id)
        old_snapshot = SimpleNamespace(
            date_from=row.date_from,
            date_to=row.date_to,
            workshop_name=row.workshop_name,
            production_line_name=row.production_line_name,
            employment_types=list(row.employment_types or []),
            employee_ids=list(row.employee_ids or []),
            tenant_id=row.tenant_id,
        )
        payload = data.model_dump(exclude_unset=True)

        try:
            date_from = (
                parse_optional_date(payload["date_from"])
                if "date_from" in payload
                else row.date_from
            )
            date_to = (
                parse_optional_date(payload["date_to"])
                if "date_to" in payload
                else row.date_to
            )
        except ValueError as exc:
            raise BusinessLogicError(str(exc)) from exc
        if not date_from or not date_to:
            raise BusinessLogicError("日期无效")
        if date_to < date_from:
            raise BusinessLogicError("结束日期不能早于开始日期")
        if (date_to - date_from).days > 62:
            raise BusinessLogicError("一次登记最多 62 天")

        workshop = (
            str(payload["workshop_name"]).strip()
            if "workshop_name" in payload
            else row.workshop_name
        )
        if not workshop:
            raise BusinessLogicError("车间不能为空")
        line = (
            (str(payload["production_line_name"]).strip() or None)
            if "production_line_name" in payload
            else row.production_line_name
        )
        employment_types = normalize_employment_types(
            payload["employment_types"]
            if "employment_types" in payload
            else list(row.employment_types or [])
        )
        employee_ids = [
            int(x)
            for x in (
                payload["employee_ids"]
                if "employee_ids" in payload
                else list(row.employee_ids or [])
            )
            if x and int(x) > 0
        ]

        mark_employee_ids = employee_ids
        if not mark_employee_ids:
            scoped = await self._list_workshop_employees(
                tenant_id, workshop, line, employment_types=employment_types
            )
            if not scoped:
                raise BusinessLogicError("车间没有可登记员工，请先在员工档案维护车间/产线")
            mark_employee_ids = [int(e.id) for e in scoped]

        row.date_from = date_from
        row.date_to = date_to
        row.workshop_name = workshop
        row.production_line_name = line
        row.employment_types = employment_types
        row.employee_ids = employee_ids
        row.employee_summary = await self._register_employee_summary(
            tenant_id, employee_ids, employment_types
        )
        async with in_transaction():
            await touch_updated(row, user_id)
            await row.save()

            months = self._register_month_keys(
                old_snapshot.date_from, old_snapshot.date_to
            )
            months |= self._register_month_keys(date_from, date_to)
            workshops = {old_snapshot.workshop_name, workshop}
            sheets = await self._affected_draft_sheets(tenant_id, workshops, months)
            marked = 0
            for sheet in sheets:
                reset_scope = await self._register_reset_scope(old_snapshot, sheet)
                await self.sync_linked_marks(
                    sheet, user_id=user_id, reset_scope=reset_scope
                )
                scope = await self._register_reset_scope(row, sheet)
                if not scope:
                    continue
                q = KuaioaAttendanceDay.filter(
                    tenant_id=tenant_id,
                    sheet_id=sheet.id,
                    deleted_at__isnull=True,
                    work_date__in=list(scope["dates"]),
                )
                if scope["employee_ids"] is not None:
                    q = q.filter(employee_id__in=list(scope["employee_ids"]))
                if row.register_type == "rest":
                    q = q.filter(mark="rest")
                else:
                    q = q.filter(is_night=True)
                marked += await q.count()
            row.marked_cell_count = marked
            await row.save()
        return model_to_dict(row)

    async def delete_day_register(
        self, tenant_id: int, register_id: int, user_id: int
    ) -> None:
        row = await self._get_day_register_row(tenant_id, register_id)
        months = self._register_month_keys(row.date_from, row.date_to)
        sheets = await self._affected_draft_sheets(
            tenant_id, {row.workshop_name}, months
        )
        async with in_transaction():
            row.deleted_at = resolve_business_datetime()
            await touch_updated(row, user_id)
            await row.save()
            for sheet in sheets:
                reset_scope = await self._register_reset_scope(row, sheet)
                await self.sync_linked_marks(
                    sheet, user_id=user_id, reset_scope=reset_scope
                )

    async def _register_employee_summary(
        self,
        tenant_id: int,
        employee_ids: list[int],
        employment_types: list[str],
    ) -> str:
        if employee_ids:
            emps = await KuaioaEmployeeProfile.filter(
                tenant_id=tenant_id, id__in=employee_ids, deleted_at__isnull=True
            ).only("id", "full_name", "employee_code")
            names = [
                f"{(e.employee_code or '').strip()} {(e.full_name or '').strip()}".strip()
                for e in emps
            ]
            summary = "、".join([n for n in names if n][:8])
            if len(names) > 8:
                summary = f"{summary} 等{len(names)}人"
            if not summary:
                summary = f"{len(employee_ids)}人"
            return summary
        if employment_types:
            return employment_types_summary(employment_types)
        return "全员"

    async def submit_sheet(self, tenant_id: int, sheet_id: int, user: User) -> dict[str, Any]:
        sheet = await self._get_sheet_row(tenant_id, sheet_id)
        if sheet.status == "submitted":
            raise BusinessLogicError("考勤单已提交")
        day_count = await KuaioaAttendanceDay.filter(
            tenant_id=tenant_id, sheet_id=sheet_id, deleted_at__isnull=True
        ).count()
        if day_count <= 0:
            raise BusinessLogicError("考勤单没有可提交的日格")
        sheet.status = "submitted"
        sheet.submitted_at = resolve_business_datetime()
        sheet.submitted_by = user.id
        sheet.submitted_by_name = user.full_name or user.username
        await touch_updated(sheet, user.id)
        await sheet.save()
        return await self.get_sheet(tenant_id, sheet_id)

    async def reopen_sheet(self, tenant_id: int, sheet_id: int, user_id: int) -> dict[str, Any]:
        sheet = await self._get_sheet_row(tenant_id, sheet_id)
        if sheet.status != "submitted":
            raise BusinessLogicError("仅已提交考勤单可重新打开")
        sheet.status = "draft"
        sheet.submitted_at = None
        sheet.submitted_by = None
        sheet.submitted_by_name = None
        await touch_updated(sheet, user_id)
        await sheet.save()
        return await self.get_sheet(tenant_id, sheet_id)

    async def _match_leave_employee(
        self, tenant_id: int, leave: KuaioaLeaveRequest
    ) -> Optional[KuaioaEmployeeProfile]:
        """四级员工匹配：档案员工 → 档案姓名 → 申请人账号 → 申请人姓名。"""
        if leave.employee_id:
            emp = await KuaioaEmployeeProfile.get_or_none(
                id=int(leave.employee_id),
                tenant_id=tenant_id,
                deleted_at__isnull=True,
            )
            if emp:
                return emp
        if leave.employee_name:
            # 同名档案可能多条：取最小 id 保证确定性
            emp = await KuaioaEmployeeProfile.filter(
                tenant_id=tenant_id,
                full_name=leave.employee_name.strip(),
                deleted_at__isnull=True,
            ).order_by("id").first()
            if emp:
                return emp
        if leave.applicant_id:
            emp = await KuaioaEmployeeProfile.get_or_none(
                tenant_id=tenant_id,
                user_id=leave.applicant_id,
                deleted_at__isnull=True,
            )
            if emp:
                return emp
        if leave.applicant_name:
            emp = await KuaioaEmployeeProfile.filter(
                tenant_id=tenant_id,
                full_name=leave.applicant_name.strip(),
                deleted_at__isnull=True,
            ).order_by("id").first()
            if emp:
                return emp
        return None

    async def apply_leave_to_attendance(
        self, tenant_id: int, leave: KuaioaLeaveRequest, user_id: Optional[int]
    ) -> int:
        """请假/出差审批通过后回写未提交考勤日格。返回更新格数。

        请假：满勤日（≥标准工时）标记 leave（X）并清零工时；不足一天则保留 normal，
        正常工时 = 标准 − 请假小时。扣款写入首个受影响日格。
        出差：按出勤计，回写满标准工时。
        """
        from apps.kuaioa.services.leave_service import leave_hours_for_date

        if not leave.start_at or not leave.end_at:
            return 0
        start = to_site_date(leave.start_at)
        end = to_site_date(leave.end_at)
        if end < start:
            start, end = end, start

        emp = await self._match_leave_employee(tenant_id, leave)
        if not emp:
            logger.warning(
                "leave 考勤回写员工未匹配 tenant={} leave_id={} employee_id={} employee_name={} applicant_id={} applicant_name={}",
                tenant_id,
                getattr(leave, "id", None),
                getattr(leave, "employee_id", None),
                getattr(leave, "employee_name", None),
                leave.applicant_id,
                leave.applicant_name,
            )
            return 0

        is_business_trip = (leave.leave_type or "").strip() == "business_trip"
        deduct_amount = None
        if getattr(leave, "deduct_enabled", False) and leave.deduct_amount is not None:
            deduct_amount = Decimal(str(leave.deduct_amount))
            if deduct_amount < 0:
                deduct_amount = None

        all_days = await KuaioaAttendanceDay.filter(
            tenant_id=tenant_id,
            employee_id=int(emp.id),
            work_date__gte=start,
            work_date__lte=end,
            deleted_at__isnull=True,
        )
        days_by_date: dict[date, list[KuaioaAttendanceDay]] = {}
        for d in all_days:
            days_by_date.setdefault(d.work_date, []).append(d)
        sheet_ids = {int(d.sheet_id) for d in all_days}
        sheets = (
            await KuaioaAttendanceSheet.filter(
                id__in=list(sheet_ids),
                tenant_id=tenant_id,
                deleted_at__isnull=True,
            )
            if sheet_ids
            else []
        )
        sheets_by_id = {int(s.id): s for s in sheets}

        updated = 0
        deduct_applied = False
        cur = start
        while cur <= end:
            for day in days_by_date.get(cur, []):
                if day.leave_request_id and int(day.leave_request_id) != int(leave.id):
                    # 已被另一张请假单挂链，避免覆盖后反审写乱对方考勤
                    continue
                sheet = sheets_by_id.get(int(day.sheet_id))
                if not sheet or sheet.status == "submitted":
                    continue
                standard = Decimal(str(sheet.standard_hours or _DEFAULT_HOURS))
                if is_business_trip:
                    day.mark = "normal"
                    day.regular_hours = standard
                    day.ot_hours = Decimal("0")
                else:
                    hours = leave_hours_for_date(leave, cur, standard)
                    if hours <= 0:
                        continue
                    if hours >= standard:
                        day.mark = "leave"
                        day.regular_hours = Decimal("0")
                        day.ot_hours = Decimal("0")
                    else:
                        day.mark = "normal"
                        day.regular_hours = max(standard - hours, Decimal("0"))
                        day.ot_hours = Decimal("0")
                day.leave_request_id = int(leave.id)
                if deduct_amount is not None and not deduct_applied:
                    day.leave_deduct_amount = deduct_amount
                    deduct_applied = True
                await touch_updated(day, user_id)
                await day.save()
                updated += 1
            cur += timedelta(days=1)
        return updated

    async def clear_leave_from_attendance(
        self, tenant_id: int, leave: KuaioaLeaveRequest, user_id: Optional[int]
    ) -> int:
        """审批撤销/反审时清除该请假单回写的日格，按日类型恢复默认工时。"""
        days = await KuaioaAttendanceDay.filter(
            tenant_id=tenant_id,
            leave_request_id=int(leave.id),
            deleted_at__isnull=True,
        )
        sheet_ids = {int(d.sheet_id) for d in days}
        sheets = (
            await KuaioaAttendanceSheet.filter(
                id__in=list(sheet_ids),
                tenant_id=tenant_id,
                deleted_at__isnull=True,
            )
            if sheet_ids
            else []
        )
        sheets_by_id = {int(s.id): s for s in sheets}
        legal_cache: dict[int, Set[date]] = {}
        updated = 0
        for day in days:
            sheet = sheets_by_id.get(int(day.sheet_id))
            if not sheet or sheet.status == "submitted":
                continue
            if int(sheet.id) not in legal_cache:
                year, month = _parse_year_month(sheet.year_month)
                first, last, _ = _month_bounds(year, month)
                legal_cache[int(sheet.id)] = await _load_legal_holiday_dates(
                    tenant_id, first, last
                )
            kind = _classify_day(day.work_date, legal_cache[int(sheet.id)])
            standard = Decimal(str(sheet.standard_hours or _DEFAULT_HOURS))
            reg, ot = _default_cell_hours(
                standard, "normal", kind=kind, work_date=day.work_date
            )
            day.mark = "normal"
            day.regular_hours = reg
            day.ot_hours = ot
            day.leave_request_id = None
            day.leave_deduct_amount = None
            await touch_updated(day, user_id)
            await day.save()
            updated += 1
        return updated

    async def _normalize_seeded_calendar_hours(
        self,
        sheet: KuaioaAttendanceSheet,
        legal_dates: Set[date],
    ) -> int:
        """草稿单：把仍是「标准正班、零加班」的周末/法定日格纠正为新规则默认值。"""
        standard = Decimal(str(sheet.standard_hours or _DEFAULT_HOURS))
        rows = await KuaioaAttendanceDay.filter(
            tenant_id=sheet.tenant_id,
            sheet_id=sheet.id,
            deleted_at__isnull=True,
            mark="normal",
        )
        changed = 0
        for day in rows:
            kind = _classify_day(day.work_date, legal_dates)
            if kind == "weekday":
                continue
            reg = Decimal(str(day.regular_hours or 0))
            ot = Decimal(str(day.ot_hours or 0))
            if reg != standard or ot != 0:
                continue
            new_reg, new_ot = _default_cell_hours(
                standard, "normal", kind=kind, work_date=day.work_date
            )
            if reg == new_reg and ot == new_ot:
                continue
            day.regular_hours = new_reg
            day.ot_hours = new_ot
            await day.save()
            changed += 1
        return changed

    async def _generate_days_for_sheet(
        self, sheet: KuaioaAttendanceSheet, *, only_missing: bool = False
    ) -> int:
        year, month = _parse_year_month(sheet.year_month)
        first, last, _ = _month_bounds(year, month)
        legal_dates = await _load_legal_holiday_dates(int(sheet.tenant_id), first, last)
        employees = await self._list_workshop_employees(
            int(sheet.tenant_id),
            sheet.workshop_name,
            sheet.production_line_name,
            employment_types=list(sheet.employment_types or []),
        )
        standard = Decimal(str(sheet.standard_hours or _DEFAULT_HOURS))
        existing: set[tuple[int, date]] = set()
        soft_deleted: dict[tuple[int, date], KuaioaAttendanceDay] = {}
        if only_missing:
            rows = await KuaioaAttendanceDay.filter(
                tenant_id=sheet.tenant_id, sheet_id=sheet.id
            )
            for r in rows:
                key = (int(r.employee_id), r.work_date)
                if r.deleted_at is None:
                    existing.add(key)
                else:
                    soft_deleted[key] = r

        created = 0
        for emp in employees:
            cur = first
            while cur <= last:
                if not _employee_eligible_on(emp, cur):
                    cur += timedelta(days=1)
                    continue
                key = (int(emp.id), cur)
                if key in existing:
                    cur += timedelta(days=1)
                    continue
                stale = soft_deleted.pop(key, None)
                if stale is not None:
                    # 离职日期后移/清空后刷新名单：复活软删日格，避免唯一约束冲突
                    stale.deleted_at = None
                    await stale.save()
                    created += 1
                    cur += timedelta(days=1)
                    continue
                kind = _classify_day(cur, legal_dates)
                reg, ot = _default_cell_hours(
                    standard, "normal", kind=kind, work_date=cur
                )
                await KuaioaAttendanceDay.create(
                    tenant_id=sheet.tenant_id,
                    sheet_id=int(sheet.id),
                    employee_id=int(emp.id),
                    employee_code=emp.employee_code,
                    employee_name=emp.full_name,
                    work_date=cur,
                    regular_hours=reg,
                    ot_hours=ot,
                    mark="normal",
                    is_night=False,
                )
                created += 1
                cur += timedelta(days=1)
        return created

    async def _list_workshop_employees(
        self,
        tenant_id: int,
        workshop_name: str,
        production_line_name: Optional[str],
        *,
        employment_types: Optional[list[str]] = None,
    ) -> list[KuaioaEmployeeProfile]:
        types = normalize_employment_types(employment_types)
        line = (production_line_name or "").strip()
        if line:
            # 产线身份键交集匹配（名称 / 「编码 名称」/ 编码）；同车间优先，否则仍返回产线命中
            keys = _production_line_identity_values(line)
            base = KuaioaEmployeeProfile.filter(
                tenant_id=tenant_id,
                deleted_at__isnull=True,
                production_line_name__in=keys,
            )
            if types:
                base = base.filter(employment_type__in=types)
            same_workshop = await base.filter(
                workshop_name=workshop_name
            ).order_by("full_name", "id")
            if same_workshop:
                return same_workshop
            return await base.order_by("full_name", "id")
        q = KuaioaEmployeeProfile.filter(
            tenant_id=tenant_id,
            deleted_at__isnull=True,
            workshop_name=workshop_name,
        )
        if types:
            q = q.filter(employment_type__in=types)
        return await q.order_by("full_name", "id")

    async def _get_sheet_row(self, tenant_id: int, sheet_id: int) -> KuaioaAttendanceSheet:
        row = await KuaioaAttendanceSheet.get_or_none(
            id=sheet_id, tenant_id=tenant_id, deleted_at__isnull=True
        )
        if not row:
            raise NotFoundError("考勤单不存在")
        return row

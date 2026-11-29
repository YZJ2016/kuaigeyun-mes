"""请假/出差考勤回写与反审清理 DB 级测试（Spec 228 T3）。

覆盖 apply_leave_to_attendance / clear_leave_from_attendance：
- 出差回写满标准工时（2026-10-31 规则）
- 满勤日请假标 leave 清零 + 扣款落首个日格
- 不足一天保留 normal 扣正班
- 已提交考勤单跳过；他人请假单挂链日格不覆盖
- clear_leave 恢复默认工时并解除挂链/扣款
- update_day 拦截挂链日格的工时/标记修改
"""

from datetime import date, datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
import pytest_asyncio
from tortoise import Tortoise

from apps.kuaioa.models.attendance import (
    KuaioaAttendanceDay,
    KuaioaAttendanceSheet,
)
from apps.kuaioa.models.employee import KuaioaEmployeeProfile
from apps.kuaioa.models.leave import KuaioaLeaveRequest
from apps.kuaioa.services.attendance_service import AttendanceService
from infra.domain.tenant_context import set_current_tenant_id, clear_tenant_context
from infra.exceptions.exceptions import BusinessLogicError

_TZ = ZoneInfo("Asia/Shanghai")

import itertools

_sheet_seq = itertools.count(1)


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def tortoise_db():
    await Tortoise.init(
        db_url="sqlite://:memory:",
        modules={
            "models": [
                "apps.kuaioa.models.attendance",
                "apps.kuaioa.models.employee",
                "apps.kuaioa.models.leave",
                "apps.master_data.models.performance",
            ]
        },
    )
    await Tortoise.generate_schemas()
    yield
    await Tortoise.close_connections()


@pytest_asyncio.fixture(autouse=True, loop_scope="module")
async def tenant_ctx(tortoise_db):
    set_current_tenant_id(1)
    yield
    clear_tenant_context()


@pytest.fixture(autouse=True)
def _patch_touch_updated(monkeypatch):
    """测试未注册 User 表：audit 写入降级为只刷 updated_at。"""
    import apps.kuaioa.services.attendance_service as svc_mod
    from core.utils.timezone_utils import resolve_business_datetime

    async def _touch(row, user=None):
        row.updated_at = resolve_business_datetime()

    monkeypatch.setattr(svc_mod, "touch_updated", _touch)


def _dt(y, m, d, hh, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=_TZ)


async def _mk_emp(emp_id: int) -> KuaioaEmployeeProfile:
    return await KuaioaEmployeeProfile.create(
        tenant_id=1, employee_code=f"E{emp_id}", full_name=f"员工{emp_id}"
    )


async def _mk_sheet(
    year_month: str = "2026-11", standard: str = "8", status: str = "draft"
) -> KuaioaAttendanceSheet:
    return await KuaioaAttendanceSheet.create(
        tenant_id=1,
        sheet_code=f"AT-{year_month}-{next(_sheet_seq)}",
        year_month=year_month,
        workshop_name="一车间",
        standard_hours=Decimal(standard),
        status=status,
    )


async def _mk_day(
    sheet: KuaioaAttendanceSheet, emp: KuaioaEmployeeProfile, work_date: date
) -> KuaioaAttendanceDay:
    return await KuaioaAttendanceDay.create(
        tenant_id=1,
        sheet_id=int(sheet.id),
        employee_id=int(emp.id),
        employee_name=emp.full_name,
        work_date=work_date,
        regular_hours=Decimal("8"),
        ot_hours=Decimal("0"),
        mark="normal",
    )


async def _mk_leave(**kw) -> KuaioaLeaveRequest:
    defaults = dict(
        tenant_id=1,
        request_code=f"LV-{next(_sheet_seq)}",
        leave_type="personal",
        title="测试请假",
        start_at=_dt(2026, 11, 5, 0),
        end_at=_dt(2026, 11, 5, 23, 59),
        status="approved",
    )
    defaults.update(kw)
    return await KuaioaLeaveRequest.create(**defaults)


class TestApplyLeave:
    @pytest.mark.asyncio
    async def test_business_trip_writes_full_standard(self, tortoise_db):
        """出差：满标准工时、mark normal、挂链。"""
        emp = await _mk_emp(101)
        sheet = await _mk_sheet()
        d1 = await _mk_day(sheet, emp, date(2026, 11, 5))
        d2 = await _mk_day(sheet, emp, date(2026, 11, 6))
        leave = await _mk_leave(
            leave_type="business_trip",
            employee_id=int(emp.id),
            start_at=_dt(2026, 11, 5, 0),
            end_at=_dt(2026, 11, 6, 23, 59),
        )

        updated = await AttendanceService().apply_leave_to_attendance(1, leave, None)

        assert updated == 2
        for day_id in (int(d1.id), int(d2.id)):
            day = await KuaioaAttendanceDay.get(id=day_id)
            assert day.mark == "normal"
            assert day.regular_hours == Decimal("8")
            assert day.ot_hours == Decimal("0")
            assert int(day.leave_request_id) == int(leave.id)

    @pytest.mark.asyncio
    async def test_full_day_leave_marks_and_deduct(self, tortoise_db):
        """满勤日请假：mark leave 清零工时，扣款落首个日格。"""
        emp = await _mk_emp(102)
        sheet = await _mk_sheet()
        d1 = await _mk_day(sheet, emp, date(2026, 11, 5))
        d2 = await _mk_day(sheet, emp, date(2026, 11, 6))
        leave = await _mk_leave(
            employee_id=int(emp.id),
            start_at=_dt(2026, 11, 5, 0),
            end_at=_dt(2026, 11, 6, 23, 59),
            deduct_enabled=True,
            deduct_amount=Decimal("50"),
        )

        updated = await AttendanceService().apply_leave_to_attendance(1, leave, None)

        assert updated == 2
        day1 = await KuaioaAttendanceDay.get(id=int(d1.id))
        day2 = await KuaioaAttendanceDay.get(id=int(d2.id))
        assert day1.mark == "leave"
        assert day1.regular_hours == Decimal("0")
        assert day1.leave_deduct_amount == Decimal("50")
        assert day2.mark == "leave"
        assert day2.leave_deduct_amount is None

    @pytest.mark.asyncio
    async def test_partial_day_leave_keeps_normal(self, tortoise_db):
        """不足一天：保留 normal，正班 = 标准 − 请假小时。"""
        emp = await _mk_emp(103)
        sheet = await _mk_sheet()
        d1 = await _mk_day(sheet, emp, date(2026, 11, 5))
        leave = await _mk_leave(
            employee_id=int(emp.id),
            leave_hours=Decimal("4"),
        )

        updated = await AttendanceService().apply_leave_to_attendance(1, leave, None)

        assert updated == 1
        day = await KuaioaAttendanceDay.get(id=int(d1.id))
        assert day.mark == "normal"
        assert day.regular_hours == Decimal("4")
        assert int(day.leave_request_id) == int(leave.id)

    @pytest.mark.asyncio
    async def test_submitted_sheet_skipped_and_foreign_link_kept(self, tortoise_db):
        """已提交考勤单不写；他人请假单挂链日格不覆盖。"""
        emp = await _mk_emp(104)
        sheet_ok = await _mk_sheet()
        sheet_sub = await _mk_sheet(status="submitted")
        d_ok = await _mk_day(sheet_ok, emp, date(2026, 11, 5))
        d_sub = await _mk_day(sheet_sub, emp, date(2026, 11, 5))
        other = await _mk_leave(request_code="LV-OTHER", employee_id=int(emp.id))
        d_foreign = await KuaioaAttendanceDay.create(
            tenant_id=1,
            sheet_id=int(sheet_ok.id),
            employee_id=int(emp.id),
            employee_name=emp.full_name,
            work_date=date(2026, 11, 6),
            leave_request_id=int(other.id),
        )
        leave = await _mk_leave(
            employee_id=int(emp.id),
            start_at=_dt(2026, 11, 5, 0),
            end_at=_dt(2026, 11, 6, 23, 59),
        )

        updated = await AttendanceService().apply_leave_to_attendance(1, leave, None)

        assert updated == 1
        assert (await KuaioaAttendanceDay.get(id=int(d_ok.id))).mark == "leave"
        sub_day = await KuaioaAttendanceDay.get(id=int(d_sub.id))
        assert sub_day.mark == "normal" and sub_day.leave_request_id is None
        foreign = await KuaioaAttendanceDay.get(id=int(d_foreign.id))
        assert int(foreign.leave_request_id) == int(other.id)
        assert foreign.mark == "normal"


class TestClearLeave:
    @pytest.mark.asyncio
    async def test_clear_restores_default_and_unlinks(self, tortoise_db):
        """反审清理：恢复默认工时、解挂链、清扣款。"""
        emp = await _mk_emp(105)
        sheet = await _mk_sheet()
        d1 = await _mk_day(sheet, emp, date(2026, 11, 5))
        leave = await _mk_leave(employee_id=int(emp.id))
        svc = AttendanceService()
        await svc.apply_leave_to_attendance(1, leave, None)
        assert (await KuaioaAttendanceDay.get(id=int(d1.id))).mark == "leave"

        cleared = await svc.clear_leave_from_attendance(1, leave, None)

        assert cleared == 1
        day = await KuaioaAttendanceDay.get(id=int(d1.id))
        # 2026-11-05 是周四 weekday → 恢复 standard 正班
        assert day.mark == "normal"
        assert day.regular_hours == Decimal("8")
        assert day.ot_hours == Decimal("0")
        assert day.leave_request_id is None
        assert day.leave_deduct_amount is None

    @pytest.mark.asyncio
    async def test_clear_skips_submitted_sheet(self, tortoise_db):
        emp = await _mk_emp(106)
        sheet = await _mk_sheet(status="submitted")
        d1 = await KuaioaAttendanceDay.create(
            tenant_id=1,
            sheet_id=int(sheet.id),
            employee_id=int(emp.id),
            employee_name=emp.full_name,
            work_date=date(2026, 11, 5),
            mark="leave",
            regular_hours=Decimal("0"),
            leave_request_id=999,
        )
        fake_leave = await _mk_leave(request_code="LV-X", employee_id=int(emp.id))
        # 把挂链改为真实 leave id
        d1.leave_request_id = int(fake_leave.id)
        await d1.save()

        cleared = await AttendanceService().clear_leave_from_attendance(1, fake_leave, None)

        assert cleared == 0
        day = await KuaioaAttendanceDay.get(id=int(d1.id))
        assert day.mark == "leave"
        assert int(day.leave_request_id) == int(fake_leave.id)


class TestLinkedDayEditGuard:
    @pytest.mark.asyncio
    async def test_update_day_rejects_mark_on_linked(self, tortoise_db):
        """挂链日格：mark/regular_hours/ot_hours/扣款修改一律拦截。"""
        emp = await _mk_emp(107)
        sheet = await _mk_sheet()
        d1 = await _mk_day(sheet, emp, date(2026, 11, 5))
        leave = await _mk_leave(employee_id=int(emp.id))
        svc = AttendanceService()
        await svc.apply_leave_to_attendance(1, leave, None)

        from apps.kuaioa.schemas.attendance import AttendanceDayUpdate

        with pytest.raises(BusinessLogicError):
            await svc.update_day(
                1, int(sheet.id), int(d1.id), AttendanceDayUpdate(mark="normal"), 0
            )
        with pytest.raises(BusinessLogicError):
            await svc.update_day(
                1,
                int(sheet.id),
                int(d1.id),
                AttendanceDayUpdate(regular_hours=Decimal("4")),
                0,
            )
        # 非工时字段（夜班标记）仍可编辑
        sheet.has_night = True
        await sheet.save()
        result = await svc.update_day(
            1, int(sheet.id), int(d1.id), AttendanceDayUpdate(is_night=True), 0
        )
        assert result["is_night"] is True

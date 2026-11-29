"""费用报销合计重算 + 请假考勤工时分支（Spec 228 T1/T3）。"""

from datetime import date, datetime
from decimal import Decimal
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from apps.kuaioa.services.expense_service import _normalize_lines
from apps.kuaioa.services.leave_service import (
    _LEAVE_TYPE_LABELS,
    _build_leave_title,
    leave_hours_for_date,
)
from infra.exceptions.exceptions import BusinessLogicError

_TZ = ZoneInfo("Asia/Shanghai")
_STANDARD = Decimal("8")


def _dt(y, m, d, hh, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=_TZ)


def test_normalize_lines_recalculates_total():
    lines, total = _normalize_lines(
        [
            {"content": "打车费", "amount": "35.50"},
            {"content": "住宿费", "amount": 200},
            {"content": "餐费", "amount": "88.5", "department_name": "生产部"},
        ]
    )
    assert total == Decimal("324.00")
    assert lines[2]["department_name"] == "生产部"
    assert lines[0]["amount"] == "35.5"
    assert lines[1]["amount"] == "200"  # 禁止科学计数法 "2E+2"


def test_normalize_lines_validation():
    assert _normalize_lines(None) == ([], Decimal("0"))
    with pytest.raises(BusinessLogicError):
        _normalize_lines([{"content": "", "amount": 1}])
    with pytest.raises(BusinessLogicError):
        _normalize_lines([{"content": "x", "amount": "-5"}])
    with pytest.raises(BusinessLogicError):
        _normalize_lines([{"content": "x", "amount": "abc"}])
    with pytest.raises(BusinessLogicError):
        _normalize_lines("not-a-list")


def test_leave_hours_full_day_marks_leave():
    leave = SimpleNamespace(start_at=_dt(2026, 1, 5, 0, 0), end_at=_dt(2026, 1, 5, 23, 59), leave_hours=None)
    assert leave_hours_for_date(leave, date(2026, 1, 5), _STANDARD) == _STANDARD


def test_leave_hours_explicit_partial_day():
    leave = SimpleNamespace(start_at=_dt(2026, 1, 5, 9, 0), end_at=_dt(2026, 1, 5, 17, 0), leave_hours=Decimal("4"))
    # 同一天显式小时优先，且封顶标准工时
    assert leave_hours_for_date(leave, date(2026, 1, 5), _STANDARD) == Decimal("4")
    leave.leave_hours = Decimal("20")
    assert leave_hours_for_date(leave, date(2026, 1, 5), _STANDARD) == _STANDARD


def test_leave_hours_multi_day_first_middle_last():
    leave = SimpleNamespace(
        start_at=_dt(2026, 1, 5, 12, 0), end_at=_dt(2026, 1, 7, 12, 0), leave_hours=None
    )
    first = leave_hours_for_date(leave, date(2026, 1, 5), _STANDARD)
    middle = leave_hours_for_date(leave, date(2026, 1, 6), _STANDARD)
    last = leave_hours_for_date(leave, date(2026, 1, 7), _STANDARD)
    assert first == Decimal("8")  # 12:00→23:59:59 封顶标准工时
    assert middle == _STANDARD
    assert last == Decimal("8")  # 0:00→12:00 封顶标准工时
    assert leave_hours_for_date(leave, date(2026, 1, 8), _STANDARD) == Decimal("0")


def test_leave_hours_single_day_time_window():
    # 半天请假 9:00-13:00 = 4 小时 → 考勤保留 normal，正常工时 8-4=4
    leave = SimpleNamespace(start_at=_dt(2026, 1, 5, 9, 0), end_at=_dt(2026, 1, 5, 13, 0), leave_hours=None)
    hours = leave_hours_for_date(leave, date(2026, 1, 5), _STANDARD)
    assert hours == Decimal("4")
    assert hours < _STANDARD  # 部分天：标 normal 而非 leave


def test_leave_hours_without_range_is_zero():
    leave = SimpleNamespace(start_at=None, end_at=None, leave_hours=None)
    assert leave_hours_for_date(leave, date(2026, 1, 5), _STANDARD) == Decimal("0")


def test_work_injury_label_and_title():
    assert _LEAVE_TYPE_LABELS["work_injury"] == "工伤"
    title = _build_leave_title(
        {
            "leave_type": "work_injury",
            "employee_name": "张三",
            "start_at": _dt(2026, 1, 5, 9, 0),
            "end_at": _dt(2026, 1, 6, 18, 0),
        }
    )
    assert title.startswith("工伤 张三 2026-01-05~2026-01-06")

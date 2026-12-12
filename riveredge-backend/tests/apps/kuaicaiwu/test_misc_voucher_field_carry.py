"""其他收支与支出申请的摘要/领款人字段归一化。"""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from apps.kuaicaiwu.schemas.other_voucher import OtherVoucherLineInput
from apps.kuaicaiwu.services.other_expense_application_service import (
    OtherExpenseApplicationService,
)
from apps.kuaicaiwu.services.other_expense_service import OtherExpenseService
from apps.kuaicaiwu.services.other_income_service import OtherIncomeService
from apps.kuaicaiwu.schemas.other_expense_application import PushOtherExpenseApplicationRequest
from apps.kuaicaiwu.services.other_expense_application_push_service import (
    OtherExpenseApplicationPushService,
)


def _category() -> SimpleNamespace:
    return SimpleNamespace(code="TRAVEL", name="差旅费", default_gl_account_code="6601")


def _line() -> OtherVoucherLineInput:
    return OtherVoucherLineInput(
        category_code="TRAVEL",
        amount=Decimal("100"),
        description="客户现场差旅",
        payee_id=11,
        payee_name="张三",
    )


@pytest.mark.asyncio
async def test_other_income_line_keeps_summary_but_does_not_accept_payee():
    service = OtherIncomeService()
    with patch.object(
        service._categories,
        "get_active_by_code",
        new=AsyncMock(return_value=_category()),
    ):
        total, rows = await service._sum_and_validate_lines(1, [_line()])

    assert total == Decimal("100")
    assert rows[0]["description"] == "客户现场差旅"
    assert "payee_id" not in rows[0]
    assert "payee_name" not in rows[0]


@pytest.mark.asyncio
async def test_other_expense_line_keeps_summary_and_employee_advance_payee():
    service = OtherExpenseService()
    with patch.object(
        service._categories,
        "get_active_by_code",
        new=AsyncMock(return_value=_category()),
    ):
        total, rows = await service._sum_and_validate_lines(
            1,
            [_line()],
            payment_method="员工垫付",
        )

    assert total == Decimal("100")
    assert rows[0]["description"] == "客户现场差旅"
    assert rows[0]["payee_id"] == 11
    assert rows[0]["payee_name"] == "张三"


@pytest.mark.asyncio
async def test_other_expense_application_line_keeps_summary_and_employee_advance_payee():
    service = OtherExpenseApplicationService()
    with patch.object(
        service._categories,
        "get_active_by_code",
        new=AsyncMock(return_value=_category()),
    ):
        total, rows = await service._sum_and_validate_lines(
            1,
            [_line()],
            payment_method="员工垫付",
        )

    assert total == Decimal("100")
    assert rows[0]["description"] == "客户现场差旅"
    assert rows[0]["payee_id"] == 11
    assert rows[0]["payee_name"] == "张三"


@pytest.mark.asyncio
async def test_non_advance_expense_clears_payee_instead_of_persisting_stale_person():
    service = OtherExpenseService()
    with patch.object(
        service._categories,
        "get_active_by_code",
        new=AsyncMock(return_value=_category()),
    ):
        _, rows = await service._sum_and_validate_lines(
            1,
            [_line()],
            payment_method="银行转账",
        )

    assert rows[0]["payee_id"] is None
    assert rows[0]["payee_name"] is None


class _RowsAwaitable:
    def __init__(self, rows):
        self._rows = list(rows)

    def __await__(self):
        async def _run():
            return list(self._rows)

        return _run().__await__()


class _LineQuery:
    def __init__(self, rows):
        self._rows = list(rows)

    def order_by(self, *_args, **_kwargs):
        return self

    def all(self):
        return _RowsAwaitable(self._rows)


@pytest.mark.asyncio
async def test_application_push_payload_carries_counterparty_summary_and_line_payee(monkeypatch):
    app = SimpleNamespace(
        id=71,
        application_code="ZCSQ-71",
        status="Approved",
        remaining_amount=Decimal("100"),
        counterparty_kind="employee",
        counterparty_id=11,
        counterparty_name="张三",
        counterparty_account_name=None,
        counterparty_bank_name=None,
        counterparty_bank_account=None,
        payment_method="员工垫付",
        bank_account_id=None,
        bank_account=None,
        department_id=None,
        department_name=None,
        project_id=None,
        project_name=None,
        notes="申请备注",
        attachments=[],
        payable_recognition="manual",
        related_purchase_receipts=[],
    )
    line = SimpleNamespace(
        id=701,
        line_no=1,
        category_code="TRAVEL",
        category_name="差旅费",
        amount=Decimal("100"),
        pushed_amount=Decimal("0"),
        description="客户现场差旅",
        gl_account_code="6601",
        payee_id=11,
        payee_name="张三",
    )
    captured = {}

    async def _create_expense(tenant_id, payload, created_by, *, line_pushes):
        captured["payload"] = payload
        captured["line_pushes"] = line_pushes
        return SimpleNamespace(id=88, expense_code="ZC-88")

    monkeypatch.setattr(
        "apps.kuaicaiwu.services.other_expense_application_push_service.OtherExpenseApplication.get_or_none",
        AsyncMock(return_value=app),
    )
    monkeypatch.setattr(
        "apps.kuaicaiwu.services.other_expense_application_push_service.OtherExpenseApplicationLine.filter",
        lambda *a, **k: _LineQuery([line]),
    )
    monkeypatch.setattr(
        "apps.kuaicaiwu.services.other_expense_application_push_service.assert_other_expense_application_capability",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        OtherExpenseApplicationService,
        "allocate_push_amount_to_lines",
        AsyncMock(return_value=[(line, Decimal("100"))]),
    )
    service = OtherExpenseApplicationPushService()
    monkeypatch.setattr(
        service._expense_svc,
        "create_expense_from_application",
        _create_expense,
    )

    result = await service.push_to_other_expense(
        1,
        71,
        PushOtherExpenseApplicationRequest(),
        SimpleNamespace(id=9),
    )

    payload = captured["payload"]
    assert result["expense_id"] == 88
    assert payload.counterparty_kind == "employee"
    assert payload.counterparty_name == "张三"
    assert payload.lines[0].description == "客户现场差旅"
    assert payload.lines[0].payee_id == 11
    assert payload.lines[0].payee_name == "张三"
    assert captured["line_pushes"] == [(701, Decimal("100"))]

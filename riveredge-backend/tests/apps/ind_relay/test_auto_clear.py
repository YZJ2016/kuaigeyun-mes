"""自动清零门禁：绑定开关 + 工单完工才下发；未完工 skip，失败 error 不阻断。"""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from apps.ind_relay.services import auto_report_service as svc


def _binding(**over):
    base = dict(
        id=1,
        auto_clear_enabled=True,
        auto_clear_command_code=None,
        auto_clear_topic=None,
        auto_clear_connection_id=None,
        iot_device_id=10,
    )
    base.update(over)
    return SimpleNamespace(**base)


def _wo(status="completed"):
    wo = SimpleNamespace(id=5, code="WO-1", status=status)

    async def refresh():
        return None

    wo.refresh_from_db = refresh
    return wo


@pytest.fixture
def captured(monkeypatch):
    logs = []

    async def append(tenant_id, **kwargs):
        logs.append(kwargs)

    monkeypatch.setattr(svc.AutoReportService, "_append_log", staticmethod(append))
    dispatch = AsyncMock(return_value=SimpleNamespace(id=99))
    monkeypatch.setattr(
        "apps.kuaiiot.services.line_clear_service.LineClearService.dispatch", dispatch
    )
    device = SimpleNamespace(id=10, external_device_id="EXT")
    get_or_none = AsyncMock(return_value=device)

    class _Device:
        @staticmethod
        async def get_or_none(**kwargs):
            return await get_or_none(**kwargs)

    monkeypatch.setattr(svc, "IotDevice", _Device)
    return logs, dispatch


@pytest.mark.asyncio
async def test_disabled_returns_silently(captured):
    logs, dispatch = captured
    await svc.AutoReportService._maybe_dispatch_auto_clear(
        1, _binding(auto_clear_enabled=False), _wo()
    )
    assert logs == []
    dispatch.assert_not_awaited()


@pytest.mark.asyncio
async def test_incomplete_wo_logs_skip(captured):
    logs, dispatch = captured
    await svc.AutoReportService._maybe_dispatch_auto_clear(
        1, _binding(), _wo(status="in_progress")
    )
    assert [l["event"] for l in logs] == ["auto_clear_skip"]
    dispatch.assert_not_awaited()


@pytest.mark.asyncio
async def test_completed_wo_dispatches_with_last_code(captured, monkeypatch):
    logs, dispatch = captured
    last = SimpleNamespace(params={"command_code": "c0"})

    class _Cmd:
        @staticmethod
        def filter(**kwargs):
            class _Q:
                def order_by(self, *a):
                    return self

                async def first(self):
                    return last

            return _Q()

    monkeypatch.setattr("apps.kuaiiot.models.iot.IotDeviceCommand", _Cmd)
    await svc.AutoReportService._maybe_dispatch_auto_clear(1, _binding(), _wo())
    dispatch.assert_awaited_once()
    args = dispatch.call_args
    assert args.args[2] == "c0"
    assert args.kwargs["source"] == "auto"
    assert [l["event"] for l in logs] == ["auto_clear"]


@pytest.mark.asyncio
async def test_completed_wo_defaults_z0(captured, monkeypatch):
    logs, dispatch = captured

    class _Cmd:
        @staticmethod
        def filter(**kwargs):
            class _Q:
                def order_by(self, *a):
                    return self

                async def first(self):
                    return None

            return _Q()

    monkeypatch.setattr("apps.kuaiiot.models.iot.IotDeviceCommand", _Cmd)
    await svc.AutoReportService._maybe_dispatch_auto_clear(1, _binding(), _wo())
    assert dispatch.call_args.args[2] == "z0"


@pytest.mark.asyncio
async def test_dispatch_failure_logs_error_not_raise(captured):
    logs, dispatch = captured
    dispatch.side_effect = RuntimeError("broker down")
    await svc.AutoReportService._maybe_dispatch_auto_clear(
        1, _binding(auto_clear_command_code="z0"), _wo()
    )
    assert [l["event"] for l in logs] == ["auto_clear_error"]
    assert logs[0]["level"] == "error"
    assert "broker down" in logs[0]["message"]


@pytest.mark.asyncio
async def test_binding_command_code_wins(captured):
    logs, dispatch = captured
    await svc.AutoReportService._maybe_dispatch_auto_clear(
        1, _binding(auto_clear_command_code="T0"), _wo()
    )
    assert dispatch.call_args.args[2] == "t0"


@pytest.mark.asyncio
async def test_binding_topic_and_connection_passed_through(captured):
    logs, dispatch = captured
    await svc.AutoReportService._maybe_dispatch_auto_clear(
        1,
        _binding(
            auto_clear_command_code="c0",
            auto_clear_topic="factory/line1/command",
            auto_clear_connection_id=7,
        ),
        _wo(),
    )
    assert dispatch.call_args.kwargs["topic"] == "factory/line1/command"
    assert dispatch.call_args.kwargs["connection_id"] == 7

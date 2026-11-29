"""产线 MQTT 清零：下发报文契约、回调匹配、三方向 direction。"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from apps.kuaiiot.constants import (
    CONNECTION_DIRECTIONS,
    DISPATCH_CHANNELS_IMPLEMENTED,
    EDGE_AGENT_IMPLEMENTED_PROTOCOLS,
    FILL_TARGET_PREFIXES,
    LINE_CLEAR_COMMAND_CODES,
)
from apps.kuaiiot.models.command import KuaiiotDeviceCommand
from apps.kuaiiot.models.connection import KuaiiotConnection
from apps.kuaiiot.models.device import KuaiiotDevice
from apps.kuaiiot.services import line_clear_service as service
from apps.kuaiiot.services.device_service import DeviceService
from apps.kuaiiot.services.mqtt_subscriber_service import MqttSubscriberService
from infra.domain.tenant_context import set_current_tenant_id
from infra.exceptions.exceptions import ValidationError


def test_constants_contract():
    assert "spot_check." in FILL_TARGET_PREFIXES
    assert CONNECTION_DIRECTIONS == frozenset({"ingest", "publish", "callback"})
    assert LINE_CLEAR_COMMAND_CODES == frozenset({"t0", "c0", "z0"})
    assert "modbus_tcp" in EDGE_AGENT_IMPLEMENTED_PROTOCOLS
    assert "mqtt" in DISPATCH_CHANNELS_IMPLEMENTED


def test_resolve_command_device_id_fallback():
    device = SimpleNamespace(command_device_id=None, external_device_id="EXT-1")
    assert DeviceService.resolve_command_device_id(device) == "EXT-1"
    device.command_device_id = "  "
    assert DeviceService.resolve_command_device_id(device) == "EXT-1"
    device.command_device_id = "CMD-9"
    assert DeviceService.resolve_command_device_id(device) == "CMD-9"


def test_subscriber_direction_filter():
    assert MqttSubscriberService._connection_direction(
        SimpleNamespace(config={})
    ) == "ingest"
    assert MqttSubscriberService._connection_direction(
        SimpleNamespace(config={"direction": "publish"})
    ) == "publish"
    assert MqttSubscriberService._connection_direction(
        SimpleNamespace(config={"direction": "bogus"})
    ) == "ingest"


@pytest.mark.asyncio
async def test_dispatch_builds_payload_and_marks_sent(db, monkeypatch):
    set_current_tenant_id(1)
    core = await __import__("core.models.integration_config", fromlist=["IntegrationConfig"]).IntegrationConfig.create(
        tenant_id=1, code="broker", name="Broker", type="mqtt",
        config={"host": "broker.invalid", "port": 1883}, is_active=True,
    )
    conn = await KuaiiotConnection.create(
        tenant_id=1, code="pub", name="发送连接", connection_type="mqtt",
        integration_id=core.id, config={"direction": "publish", "publish_topic": "mes/clear"},
    )
    device = await KuaiiotDevice.create(
        tenant_id=1, code="D1", name="设备1", external_device_id="EXT-1",
        command_device_id="PLC-01", connection_id=conn.id,
    )
    published = AsyncMock()
    monkeypatch.setattr(service, "publish_once", published)
    command = await service.LineClearService.dispatch(
        1, device, "z0", source="manual", requested_by=7,
    )
    published.assert_awaited_once()
    kwargs = published.call_args
    assert kwargs.kwargs["topic"] == "mes/clear"
    import json

    payload = json.loads(kwargs.kwargs["payload"])
    assert payload["device_id"] == "PLC-01"
    assert payload["command_code"] == "z0"
    assert payload["value"] is True
    assert payload["timestamp"]
    assert command.status == "sent"
    assert command.dispatch_channel == "mqtt"
    assert command.params["dispatch_type"] == "manual"
    assert command.requested_by == 7


@pytest.mark.asyncio
async def test_list_connections_direction_filter_paginates_after_filter(db):
    set_current_tenant_id(1)
    from apps.kuaiiot.services.connection_service import ConnectionService

    for i in range(3):
        await KuaiiotConnection.create(
            tenant_id=1, code=f"ing{i}", name=f"接入{i}", connection_type="mqtt",
            config={"direction": "ingest", "topic": "t/+"},
        )
    await KuaiiotConnection.create(
        tenant_id=1, code="pub", name="发送", connection_type="mqtt",
        config={"direction": "publish", "publish_topic": "mes/clear"},
    )
    items, total = await ConnectionService.list_connections(
        1, page=1, page_size=2, direction="publish"
    )
    assert total == 1
    assert len(items) == 1
    assert items[0].code == "pub"


@pytest.mark.asyncio
async def test_dispatch_rejects_bad_code_and_missing_publish_conn(db):
    set_current_tenant_id(1)
    device = await KuaiiotDevice.create(
        tenant_id=1, code="D2", name="设备2", external_device_id="EXT-2",
    )
    with pytest.raises(ValidationError, match="清零指令码"):
        await service.LineClearService.dispatch(1, device, "bad")
    with pytest.raises(ValidationError, match="发送连接"):
        await service.LineClearService.dispatch(1, device, "z0")


@pytest.mark.asyncio
async def test_callback_matches_command_and_writes_result(db):
    set_current_tenant_id(1)
    device = await KuaiiotDevice.create(
        tenant_id=1, code="D3", name="设备3", external_device_id="EXT-3",
    )
    command = await KuaiiotDeviceCommand.create(
        tenant_id=1, device_id=device.id, function_key="line_clear",
        params={"command_code": "z0", "dispatch_type": "manual"},
        dispatch_channel="mqtt", status="sent",
    )
    conn = SimpleNamespace(id=99, tenant_id=1, config={"direction": "callback"})
    matched = await service.LineClearService.handle_callback_inbound(
        conn, {"device_id": "EXT-3", "command_code": "z0", "success": True, "at": "t"},
    )
    assert matched is True
    await command.refresh_from_db()
    assert command.status == "success"
    assert command.result["callback"]["success"] is True


@pytest.mark.asyncio
async def test_callback_unmatched_payload_returns_false(db):
    conn = SimpleNamespace(id=98, tenant_id=1, config={"direction": "callback"})
    assert await service.LineClearService.handle_callback_inbound(conn, "not-a-dict") is False
    assert await service.LineClearService.handle_callback_inbound(conn, {"x": 1}) is False


@pytest.mark.asyncio
async def test_callback_failure_marks_failed(db):
    set_current_tenant_id(1)
    device = await KuaiiotDevice.create(
        tenant_id=1, code="D4", name="设备4", external_device_id="EXT-4",
    )
    command = await KuaiiotDeviceCommand.create(
        tenant_id=1, device_id=device.id, function_key="line_clear",
        params={"command_code": "c0"}, dispatch_channel="mqtt", status="sent",
    )
    conn = SimpleNamespace(id=97, tenant_id=1, config={"direction": "callback"})
    await service.LineClearService.handle_callback_inbound(
        conn, {"deviceId": "EXT-4", "commandCode": "c0", "success": False, "error": "plc busy"},
    )
    await command.refresh_from_db()
    assert command.status == "failed"
    assert command.error_message == "plc busy"


@pytest.mark.asyncio
async def test_subscriber_consume_routes_callback(monkeypatch):
    async def messages():
        yield SimpleNamespace(topic="cb/1", payload=b'{"device_id":"EXT-3"}')

    client = SimpleNamespace(subscribe=AsyncMock(), messages=messages())
    manager = MagicMock()
    manager.__aenter__ = AsyncMock(return_value=client)
    manager.__aexit__ = AsyncMock(return_value=None)
    import aiomqtt

    monkeypatch.setattr(aiomqtt, "Client", MagicMock(return_value=manager))
    from apps.kuaiiot.services import mqtt_subscriber_service as sub

    handler = AsyncMock(return_value=True)
    monkeypatch.setattr(sub, "LineClearService", SimpleNamespace(handle_callback_inbound=handler))
    persist = AsyncMock()
    monkeypatch.setattr(sub.MqttMessageBuffer, "persist", persist)
    conn = SimpleNamespace(
        id=1, tenant_id=1,
        config={"topic": "cb/+", "direction": "callback"},
    )
    await sub.MqttSubscriberService.consume(conn, {"host": "broker.invalid"})
    handler.assert_awaited_once()

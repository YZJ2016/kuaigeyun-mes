"""星数采 MQTT 下行发送器：publish 方向连接的短连接发布。

凭据只经 ``resolve_core_connection`` 从 Core ``IntegrationConfig`` 读取，
与订阅器共用同一条凭据链路，不另起第二套配置读取。

发送使用 paho 短连接且 ``client_id`` 每次唯一，避免与正在订阅的
ingest 会话互踢（MQTT Broker 按 client_id 去重）。
"""

from __future__ import annotations

import asyncio
import threading
import uuid
from typing import Any

from loguru import logger

from apps.kuaiiot.models.iot import IotConnection
from apps.kuaiiot.services.connection_runtime import resolve_core_connection
from apps.kuaiiot.services.mqtt_paho_bridge import _reason_failed, build_paho_client
from infra.exceptions.exceptions import ValidationError


def _publish_sync(settings: dict[str, Any], *, topic: str, payload: str, timeout: float = 10.0) -> None:
    """同步短连接发布（可在线程池调用）。失败抛异常。"""
    done = threading.Event()
    result: dict[str, Any] = {"ok": False, "error": None}
    client_id = f"kuaiiot-pub-{uuid.uuid4().hex[:12]}"
    client = build_paho_client(settings, client_id=client_id)

    def on_connect(_client, _userdata, _flags, reason_code, _properties=None):
        if _reason_failed(reason_code):
            result["error"] = f"connect refused: {reason_code}"
            done.set()
            return
        info = _client.publish(topic, payload=payload, qos=int(settings.get("qos") or 1))
        info.wait_for_publish(timeout=timeout)
        if info.is_published():
            result["ok"] = True
        else:
            result["error"] = f"publish not confirmed rc={info.rc}"
        done.set()

    client.on_connect = on_connect
    client.loop_start()
    try:
        client.connect_async(str(settings["host"]), int(settings["port"]), keepalive=30)
        if not done.wait(timeout):
            raise TimeoutError("MQTT publish timeout")
        if not result["ok"]:
            raise ConnectionError(str(result["error"]))
    finally:
        try:
            client.on_connect = None
            client.disconnect()
        finally:
            client.loop_stop()


async def publish_once(
    connection: IotConnection,
    *,
    topic: str,
    payload: str,
    timeout: float = 10.0,
) -> None:
    """经 publish 方向连接发送一条 MQTT 报文。

    ``connection`` 须为启用中的 MQTT 连接且 ``config.direction == "publish"``；
    Broker 地址与凭据来自绑定的 Core ``IntegrationConfig``。
    """
    from apps.kuaiiot.services.connection_service import ConnectionService

    direction = ConnectionService.connection_direction(connection)
    if direction != "publish":
        raise ValidationError(f"连接 {connection.name or connection.code} 非发送方向（direction={direction}）")
    topic = (topic or "").strip()
    if not topic:
        raise ValidationError("发布 Topic 不能为空")
    core = await resolve_core_connection(connection)
    if core is None:
        raise ValidationError("发送连接未关联公共连接")
    settings = core.get_config()
    settings.pop("_tenant_id", None)
    settings.pop("_connector_uuid", None)
    if not settings.get("host") or not settings.get("port"):
        raise ValidationError("发送连接缺少 MQTT Broker 地址（host/port）")
    await asyncio.to_thread(_publish_sync, settings, topic=topic, payload=payload, timeout=timeout)
    logger.info(
        "kuaiiot mqtt published conn={} topic={} bytes={}",
        connection.id,
        topic,
        len(payload.encode()),
    )

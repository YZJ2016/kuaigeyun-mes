"""产线 MQTT 清零服务：手动下发 + 回执匹配。

报文契约（上位机 → PLC）::

    {"timestamp": "2026-10-09 16:47:00", "device_id": "<指令设备ID>",
     "command_code": "t0|c0|z0", "value": true}

- ``dispatch``：挑 publish 方向 MQTT 连接经 ``mqtt_publisher.publish_once`` 发送，
  记录 ``IotDeviceCommand``（``params.source``/``dispatch_type`` = manual|auto）。
- ``handle_callback_inbound``：callback 方向连接的入站回执，按 ``device_id`` +
  ``command_code`` 匹配最近清零指令，写入 ``command.result.callback``。
"""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any, Optional

from loguru import logger

from apps.kuaiiot.constants import COMMAND_DEFAULT_TIMEOUT_SECONDS, LINE_CLEAR_COMMAND_CODES
from apps.kuaiiot.models.iot import IotConnection, IotDevice, IotDeviceCommand
from apps.kuaiiot.services.device_service import DeviceService
from apps.kuaiiot.services.message_log_service import MessageLogService
from apps.kuaiiot.services.mqtt_publisher import publish_once
from core.utils.timezone_utils import resolve_business_datetime, to_site_timezone
from infra.domain.tenant_context import with_tenant
from infra.exceptions.exceptions import ValidationError

LINE_CLEAR_FUNCTION_KEY = "line_clear"


def _build_line_clear_payload(device: IotDevice, command_code: str) -> dict[str, Any]:
    return {
        "timestamp": to_site_timezone(resolve_business_datetime()).strftime("%Y-%m-%d %H:%M:%S"),
        "device_id": DeviceService.resolve_command_device_id(device),
        "command_code": command_code,
        "value": True,
    }


def _extract_callback_fields(payload: Any) -> tuple[Optional[str], Optional[str], dict[str, Any]]:
    """从回执报文提取 device_id / command_code；兼容若干常见字段名。"""
    if not isinstance(payload, dict):
        return None, None, {}
    device_id = payload.get("device_id") or payload.get("deviceId")
    command_code = payload.get("command_code") or payload.get("commandCode")
    device_id = str(device_id).strip() if device_id is not None else None
    command_code = str(command_code).strip().lower() if command_code is not None else None
    return device_id or None, command_code or None, payload


def _normalize_callback_success(raw: dict[str, Any]) -> Optional[bool]:
    """回执 success 归一：仅在字段存在且可判定时返回 bool，否则 None。"""
    if "success" not in raw:
        return None
    value = raw["success"]
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"true", "1", "ok", "success", "yes"}:
        return True
    if text in {"false", "0", "fail", "failed", "error", "no"}:
        return False
    return None


class LineClearService:
    @staticmethod
    async def _resolve_publish_connection(
        tenant_id: int,
        *,
        device: IotDevice,
        connection_id: Optional[int] = None,
    ) -> IotConnection:
        """指定 connection_id 时取该连接，否则在租户内挑 publish 方向 MQTT 连接。"""
        from apps.kuaiiot.services.connection_service import ConnectionService

        query = IotConnection.filter(
            tenant_id=tenant_id,
            connection_type__iexact="mqtt",
            is_enabled=True,
            deleted_at__isnull=True,
        )
        if connection_id is not None:
            query = query.filter(id=int(connection_id))
        rows = await query.order_by("id")
        candidates = [
            row for row in rows if ConnectionService.connection_direction(row) == "publish"
        ]
        if connection_id is not None:
            if not candidates:
                raise ValidationError("指定的连接不是可用的 MQTT 发送连接")
            return candidates[0]
        if not candidates:
            raise ValidationError("租户内无可用 MQTT 发送连接，请先在连接配置中新增 direction=publish 的连接")
        # 优先选设备自身绑定的连接，其次第一条发送连接
        for row in candidates:
            if device.connection_id and int(row.id) == int(device.connection_id):
                return row
        return candidates[0]

    @staticmethod
    async def dispatch(
        tenant_id: int,
        device: IotDevice,
        command_code: str,
        *,
        source: str = "manual",
        requested_by: Optional[int] = None,
        topic: Optional[str] = None,
        connection_id: Optional[int] = None,
    ) -> IotDeviceCommand:
        """发送产线清零指令并记录 IotDeviceCommand。

        ``source``：manual=设备页手动（不看工单），auto=报工完工自动触发。
        发送失败：指令记 failed 并抛错，调用方自行决定是否阻断。
        """
        code = (command_code or "").strip().lower()
        if code not in LINE_CLEAR_COMMAND_CODES:
            raise ValidationError(f"无效清零指令码: {command_code}（允许 t0|c0|z0）")
        if source not in {"manual", "auto"}:
            raise ValidationError(f"无效清零来源: {source}")

        connection = await LineClearService._resolve_publish_connection(
            tenant_id, device=device, connection_id=connection_id
        )
        publish_topic = (topic or "").strip() or str(
            (connection.config or {}).get("publish_topic") or ""
        ).strip()
        if not publish_topic:
            raise ValidationError("发送连接未配置 publish_topic")

        payload = _build_line_clear_payload(device, code)
        now = resolve_business_datetime()
        command = await IotDeviceCommand.create(
            tenant_id=tenant_id,
            device_id=device.id,
            function_key=LINE_CLEAR_FUNCTION_KEY,
            params={
                "command_code": code,
                "device_id": payload["device_id"],
                "topic": publish_topic,
                "connection_id": int(connection.id),
                "source": source,
                "dispatch_type": source,
                "payload": payload,
            },
            dispatch_channel="mqtt",
            status="pending",
            requested_by=requested_by,
            expires_at=now + timedelta(seconds=COMMAND_DEFAULT_TIMEOUT_SECONDS),
            created_by=requested_by or 0,
            created_by_name=None if requested_by else "系统",
            updated_by=requested_by or 0,
            updated_by_name=None if requested_by else "系统",
        )
        await MessageLogService.append(
            tenant_id=tenant_id,
            device_id=device.id,
            direction="out",
            msg_type="command",
            result="accepted",
            payload={
                "command_uuid": command.uuid,
                "function_key": LINE_CLEAR_FUNCTION_KEY,
                "command_code": code,
                "dispatch_channel": "mqtt",
                "topic": publish_topic,
            },
        )
        try:
            await publish_once(connection, topic=publish_topic, payload=json.dumps(payload))
        except Exception as exc:
            command.status = "failed"
            command.error_message = str(exc)
            command.completed_at = resolve_business_datetime()
            await command.save(
                update_fields=["status", "error_message", "completed_at", "updated_at"]
            )
            logger.warning(
                "kuaiiot line_clear dispatch failed device={} code={}: {}",
                device.id,
                code,
                exc,
            )
            if isinstance(exc, ValidationError):
                raise
            raise ValidationError(f"清零指令发送失败：{exc}") from exc
        command.status = "sent"
        command.sent_at = resolve_business_datetime()
        await command.save(update_fields=["status", "sent_at", "updated_at"])
        logger.info(
            "kuaiiot line_clear dispatched device={} ext={} code={} topic={} source={}",
            device.id,
            payload["device_id"],
            code,
            publish_topic,
            source,
        )
        return command

    @staticmethod
    async def handle_callback_inbound(connection: IotConnection, payload: Any) -> bool:
        """callback 方向连接的回执：匹配最近清零指令写 result.callback。

        返回是否匹配到指令；不认识的报文只记 debug 日志。
        """
        device_id, command_code, raw = _extract_callback_fields(payload)
        if not device_id and not command_code:
            return False
        async with with_tenant(int(connection.tenant_id), reason="MQTT 回执匹配清零指令"):
            devices = await IotDevice.filter(
                tenant_id=int(connection.tenant_id),
                deleted_at__isnull=True,
            ).order_by("id")
            candidates = [
                item
                for item in devices
                if device_id in {
                    (item.command_device_id or "").strip(),
                    (item.external_device_id or "").strip(),
                }
            ] if device_id else list(devices)
            for matched in candidates:
                commands = await IotDeviceCommand.filter(
                    tenant_id=int(connection.tenant_id),
                    device_id=int(matched.id),
                    function_key=LINE_CLEAR_FUNCTION_KEY,
                    deleted_at__isnull=True,
                ).order_by("-created_at", "-id")
                for command in commands:
                    params = command.params if isinstance(command.params, dict) else {}
                    if command_code and params.get("command_code") != command_code:
                        continue
                    result = dict(command.result or {})
                    result["callback"] = raw
                    command.result = result
                    success = _normalize_callback_success(raw)
                    if command.status in {"pending", "sent"} and success is not None:
                        command.status = "success" if success else "failed"
                        if not success and raw.get("error"):
                            command.error_message = str(raw.get("error"))
                        command.completed_at = resolve_business_datetime()
                    await command.save(
                        update_fields=[
                            "result",
                            "status",
                            "error_message",
                            "completed_at",
                            "updated_at",
                        ]
                    )
                    logger.info(
                        "kuaiiot callback matched command={} device={} code={}",
                        command.id,
                        device_id,
                        command_code,
                    )
                    return True
            logger.debug(
                "kuaiiot callback unmatched device_id={} code={} conn={}",
                device_id,
                command_code,
                connection.id,
            )
            return False

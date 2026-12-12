"""
消息发送服务模块

提供消息发送功能（基于 Taskiq 异步任务，PostgreSQL 队列）。
"""

from datetime import timedelta
from typing import Any
import uuid

from loguru import logger
from tortoise import connections
from tortoise.backends.base.client import BaseTransactionWrapper
from tortoise.exceptions import IntegrityError

from core.models.message_config import MessageConfig
from core.models.message_log import MessageLog
from core.models.message_template import MessageTemplate
from core.schemas.message_template import SendMessageRequest, SendMessageResponse
from core.services.messaging.message_config_service import MessageConfigService
from core.services.messaging.message_template_service import MessageTemplateService
from core.utils.timezone_utils import make_aware, resolve_business_datetime
from infra.exceptions.exceptions import ValidationError


def _attachment_columns(request: SendMessageRequest) -> dict:
    """不传附件时不写这两列，落库与原来一致。内容不进日志。"""
    attachment = request.attachment
    if attachment is None:
        return {}
    return {
        "attachment_name": attachment.filename,
        "attachment_content": attachment.content,
    }


class MessageService:
    """
    消息发送服务类

    提供消息发送功能，通过 Taskiq 投递 message/send 任务。
    """

    @staticmethod
    def _dedupe_key_from_variables(variables: dict[str, Any] | None) -> str | None:
        if not isinstance(variables, dict):
            return None
        raw = variables.get("_dedupe_key") or variables.get("_completion_dedupe_key")
        key = str(raw or "").strip()
        return key or None

    @staticmethod
    async def complete_internal_message_log(tenant_id: int, message_log_uuid: str) -> bool:
        """把已持久化的站内信 outbox 记录标记送达，并补发实时/推送副作用。

        站内信的业务本体就是 ``core_message_logs`` 行；副作用失败不把它改回失败，
        避免用户看不到站内信。pending 行用状态+重试数条件更新认领，崩溃遗留的
        sending 行超过 5 分钟允许 worker 重新认领。
        """
        row = await MessageLog.filter(
            tenant_id=tenant_id,
            uuid=str(message_log_uuid),
            type="internal",
            deleted_at__isnull=True,
        ).first()
        if not row or row.status == "success":
            return bool(row)
        if row.status not in {"pending", "sending"}:
            return False
        if row.status == "sending" and row.updated_at:
            now = resolve_business_datetime()
            updated_at = make_aware(row.updated_at, "UTC")
            if now - updated_at < timedelta(minutes=5):
                return False

        claimed = await MessageLog.filter(
            id=row.id,
            tenant_id=tenant_id,
            status=row.status,
            retry_count=row.retry_count,
        ).update(status="sending", retry_count=int(row.retry_count or 0) + 1)
        if not claimed:
            return False
        await row.refresh_from_db()

        row.status = "success"
        row.sent_at = resolve_business_datetime()
        row.error_message = None
        await row.save(update_fields=["status", "sent_at", "error_message", "updated_at"])

        try:
            user_id = int(str(row.recipient).strip())
        except (TypeError, ValueError):
            return True
        if user_id <= 0:
            return True

        variables_dict = dict(row.variables) if isinstance(row.variables, dict) else None
        subject = row.subject or "新消息"
        content = row.content or ""
        try:
            from core.services.messaging.push_dispatch_service import schedule_internal_message_push

            schedule_internal_message_push(
                tenant_id=tenant_id,
                user_id=user_id,
                subject=subject,
                content=content,
                message_log_uuid=str(row.uuid),
                variables=variables_dict,
            )
            from core.services.realtime.dispatch import schedule_user_realtime_event
            from core.services.realtime.events import resolve_message_event

            schedule_user_realtime_event(
                tenant_id=tenant_id,
                user_id=user_id,
                event=resolve_message_event(variables_dict),
                payload={
                    "message_log_uuid": str(row.uuid),
                    "subject": subject,
                    "variables": variables_dict,
                },
            )
            try:
                from core.services.im.im_service import ImService

                template_code = None
                if row.template_uuid:
                    template = await MessageTemplate.filter(
                        tenant_id=tenant_id,
                        uuid=str(row.template_uuid),
                        deleted_at__isnull=True,
                    ).first()
                    template_code = str(template.code).strip() if template and template.code else None
                await ImService.mirror_module_notification(
                    tenant_id=tenant_id,
                    subject=subject,
                    content=content,
                    message_log_uuid=str(row.uuid),
                    template_code=template_code,
                    variables=variables_dict,
                    business_document=row.business_document,
                    entity_uuid=str(row.entity_uuid) if row.entity_uuid else None,
                    business_action=row.business_action,
                )
            except Exception:
                logger.exception("IM 模块群同步失败 message_log={}", row.uuid)
            if isinstance(variables_dict, dict) and str(variables_dict.get("message_category") or "") == "approval":
                try:
                    from core.services.messaging.approval_wecom_push_service import (
                        send_approval_wecom_push,
                    )

                    await send_approval_wecom_push(
                        tenant_id=tenant_id,
                        user_id=user_id,
                        subject=subject,
                        content=content,
                        variables=variables_dict,
                        trigger_action=str(
                            variables_dict.get("trigger_action")
                            or getattr(row, "business_action", None)
                            or ""
                        ),
                    )
                except Exception as wecom_exc:
                    logger.warning(
                        "审批企微推送异常 tenant={} user={} message_log={}: {}",
                        tenant_id,
                        user_id,
                        row.uuid,
                        wecom_exc,
                    )
        except Exception:
            logger.exception("站内信提交后副作用失败 message_log={}", row.uuid)
        return True

    @staticmethod
    async def retry_pending_internal_messages(limit: int = 100) -> dict[str, int]:
        """补投崩溃或异常留下的站内信 outbox 行。调用方负责跨租户扫描上下文。"""
        rows = await MessageLog.filter(
            type="internal",
            status__in=["pending", "sending"],
            deleted_at__isnull=True,
        ).order_by("created_at").limit(max(1, int(limit))).all()
        completed = 0
        skipped = 0
        for row in rows:
            try:
                if await MessageService.complete_internal_message_log(row.tenant_id, str(row.uuid)):
                    completed += 1
                else:
                    skipped += 1
            except Exception:
                skipped += 1
                logger.exception("补投站内信 outbox 失败 message_log={}", row.uuid)
        return {"scanned": len(rows), "completed": completed, "skipped": skipped}

    @staticmethod
    async def send_message(
        tenant_id: int,
        request: SendMessageRequest
    ) -> SendMessageResponse:
        """
        发送消息

        通过 Taskiq 任务触发消息发送。

        Args:
            tenant_id: 组织ID
            request: 发送消息请求

        Returns:
            SendMessageResponse: 发送消息响应

        Raises:
            NotFoundError: 当模板或配置不存在时抛出
        """
        from core.utils.db_transaction import schedule_after_commit

        # 模板不存在要当场抛出，审批通知才能回落明文。写入、群同步和外部通道放到事务提交之后。
        template: MessageTemplate | None = None
        if request.template_uuid:
            template = await MessageTemplateService.get_message_template_by_uuid(
                tenant_id, str(request.template_uuid)
            )
        elif request.template_code:
            template = await MessageTemplateService.get_message_template_by_code(
                tenant_id, str(request.template_code)
            )
        if request.type != "internal" and schedule_after_commit(
            lambda: MessageService.send_message(tenant_id, request)
        ):
            return SendMessageResponse(success=True, message_log_uuid=None, inngest_run_id=None)

        if template:
            # 渲染模板
            variables = request.variables or {}
            subject, content = MessageTemplateService.render_template(template, variables)
        else:
            subject = request.subject
            content = request.content
            if not content:
                raise ValidationError("消息内容不能为空（未提供模板时）")

        # 获取消息配置（如果提供了 config_uuid，否则使用默认配置）
        config: MessageConfig | None = None
        if request.config_uuid:
            config = await MessageConfigService.get_message_config_by_uuid(
                tenant_id, str(request.config_uuid)
            )
        elif request.type == "internal":
            config = await MessageConfigService.ensure_default_internal_config(tenant_id)
        else:
            config = await MessageConfigService.get_default_config(tenant_id, request.type)

        if not config:
            raise ValidationError(f"未找到 {request.type} 类型的消息配置")

        # 创建消息发送记录。站内信即使在业务事务中也先持久化 pending outbox；
        # 仅把送达标记和实时/群副作用推迟到提交后，避免提交前崩溃丢通知意图。
        # 在 PostgreSQL 活动事务中使用 SAVEPOINT 隔离唯一键冲突，防止 IntegrityError
        # 置外层业务事务为 aborted 而回滚审批。
        dedupe_key = MessageService._dedupe_key_from_variables(request.variables)
        create_kwargs = dict(
            tenant_id=tenant_id,
            template_uuid=str(template.uuid) if template else None,
            config_uuid=str(config.uuid),
            type=request.type,
            recipient=request.recipient,
            subject=subject,
            content=content,
            variables=request.variables,
            status="pending",
            retry_count=0,
            business_document=request.business_document,
            business_action=request.business_action,
            entity_type=request.entity_type,
            entity_id=request.entity_id,
            entity_uuid=request.entity_uuid,
            dedupe_key=dedupe_key,
            **_attachment_columns(request),
        )
        tx_conn = None
        if dedupe_key:
            try:
                candidate_conn = connections.get("default")
                if isinstance(candidate_conn, BaseTransactionWrapper):
                    tx_conn = candidate_conn
            except Exception:
                tx_conn = None
        sp_name = f"sp_msg_dedupe_{uuid.uuid4().hex[:12]}" if tx_conn is not None else None
        try:
            if tx_conn is not None and sp_name is not None:
                await tx_conn.execute_query(f"SAVEPOINT {sp_name}")
            message_log = await MessageLog.create(**create_kwargs)
            if tx_conn is not None and sp_name is not None:
                await tx_conn.execute_query(f"RELEASE SAVEPOINT {sp_name}")
        except IntegrityError:
            if tx_conn is not None and sp_name is not None:
                await tx_conn.execute_query(f"ROLLBACK TO SAVEPOINT {sp_name}")
                await tx_conn.execute_query(f"RELEASE SAVEPOINT {sp_name}")
            existing = None
            if dedupe_key:
                existing = await MessageLog.filter(
                    tenant_id=tenant_id,
                    dedupe_key=dedupe_key,
                    deleted_at__isnull=True,
                ).first()
            if not existing:
                raise
            logger.info(
                "消息发送幂等跳过 tenant={} type={} key={} message_log={}",
                tenant_id,
                request.type,
                dedupe_key,
                existing.uuid,
            )
            if existing.type == "internal" and existing.status in {"pending", "sending"}:
                async def _complete_existing() -> None:
                    await MessageService.complete_internal_message_log(tenant_id, str(existing.uuid))

                if not schedule_after_commit(_complete_existing):
                    await _complete_existing()
            return SendMessageResponse(
                success=True,
                message_log_uuid=existing.uuid,
                inngest_run_id=None,
            )
        except BaseException:
            if tx_conn is not None and sp_name is not None:
                await tx_conn.execute_query(f"ROLLBACK TO SAVEPOINT {sp_name}")
                await tx_conn.execute_query(f"RELEASE SAVEPOINT {sp_name}")
            raise

        # 站内信无需外部通道。outbox 行已随当前业务事务持久化；提交后再标记送达并补副作用。
        if request.type == "internal":
            async def _complete_new() -> None:
                await MessageService.complete_internal_message_log(tenant_id, str(message_log.uuid))

            if not schedule_after_commit(_complete_new):
                await _complete_new()
            return SendMessageResponse(
                success=True,
                message_log_uuid=message_log.uuid,
                inngest_run_id=None,
            )

        # 企微/Webhook 推送：同步发送（不依赖 Taskiq worker）。
        # 现场常见 message/send 未入队或 worker 未消费，导致审核通知长期 pending。
        if request.type == "push":
            from core.workflows.functions.message_sender import _send_push_notification

            variables_dict = (
                dict(message_log.variables)
                if isinstance(message_log.variables, dict)
                else None
            )
            try:
                push_result = await _send_push_notification(
                    tenant_id,
                    str(config.uuid),
                    request.recipient,
                    subject or "新消息",
                    content or "",
                    variables_dict,
                )
            except Exception as exc:
                logger.exception(
                    "同步推送失败 message_log={} err={}",
                    message_log.uuid,
                    exc,
                )
                message_log.status = "failed"
                message_log.error_message = str(exc)
                await message_log.save()
                return SendMessageResponse(
                    success=False,
                    message_log_uuid=message_log.uuid,
                    inngest_run_id=None,
                    error=str(exc),
                )

            if push_result.get("success"):
                message_log.status = "success"
                message_log.sent_at = timezone.now()
                message_log.error_message = None
                await message_log.save()
                return SendMessageResponse(
                    success=True,
                    message_log_uuid=message_log.uuid,
                    inngest_run_id=None,
                )

            err = str(push_result.get("error") or "推送失败")
            message_log.status = "failed"
            message_log.error_message = err
            await message_log.save()
            return SendMessageResponse(
                success=False,
                message_log_uuid=message_log.uuid,
                inngest_run_id=None,
                error=err,
            )

        from core.tasks.dispatcher import TaskEvent, dispatch_event

        try:
            event_response = await dispatch_event(
                TaskEvent(
                    name="message/send",
                    data={
                        "tenant_id": tenant_id,
                        "message_log_uuid": str(message_log.uuid),
                        "message_type": request.type,
                        "recipient": request.recipient,
                        "subject": subject,
                        "content": content,
                        "config_uuid": str(config.uuid),
                    },
                )
            )

            inngest_run_id = event_response[0] if isinstance(event_response, list) and event_response else None

            # 更新消息日志的异步任务 id（历史字段 inngest_run_id）
            if inngest_run_id:
                message_log.inngest_run_id = inngest_run_id
                await message_log.save()

            return SendMessageResponse(
                success=True,
                message_log_uuid=message_log.uuid,
                inngest_run_id=inngest_run_id,
            )
        except Exception as e:
            message_log.status = "pending"
            message_log.error_message = f"异步消息任务投递失败: {str(e)}"
            await message_log.save()

            # 记录错误日志
            logger.error(f"投递 message/send 任务失败: {e}")

            return SendMessageResponse(
                success=False,
                message_log_uuid=message_log.uuid,
                inngest_run_id=None,
            )

    @staticmethod
    async def list_message_logs(
        tenant_id: int,
        skip: int = 0,
        limit: int = 100,
        type: str | None = None,
        status: str | None = None
    ) -> list[MessageLog]:
        """
        获取消息发送记录列表

        Args:
            tenant_id: 组织ID
            skip: 跳过数量
            limit: 限制数量
            type: 消息类型筛选
            status: 发送状态筛选

        Returns:
            list[MessageLog]: 消息发送记录列表
        """
        query = MessageLog.filter(
            tenant_id=tenant_id,
            deleted_at__isnull=True
        )

        if type:
            query = query.filter(type=type)

        if status:
            query = query.filter(status=status)

        return await query.order_by("-created_at").offset(skip).limit(limit).all()


"""KU-AI 对话编排服务（S2：纯对话路径 A + 档案装配路径 B）。

委托入口：``core/ai/chat_handler.py`` 以 ``importlib.find_spec`` 单名探测本模块，
命中后调用模块级 ``create_chat_completion``（入口形态已固定为模块级函数）。

路径 A 纯对话（无档案）：``model_factory.build_chat_model`` 目录行优先
（无目录行才 IntegrationConfig 兜底）；请求级模型仅接受 ``context.model_id``
（int 目录行）、``#id:<目录行id>``，或请求 ``model`` / 会话 ``model`` 名匹配
本租户启用 chat 行，不直通任意模型名。

路径 B 带工具（显式 ``context.agent_id`` 或 agent 路径默认档案）：
``agent_assembler.assemble`` 授权+装配（无授权 403，不静默降级）→
``set_ai_context`` → ``astream_events`` 真流式（端点不支持 tool_calls 流式时
走 sse_adapter 非流式兼容分支）；选中档案**忽略**请求级模型覆盖（KR-F3）；
tool 行（role=tool）与 assistant.tool_calls（OpenAI 线格式）落库（KR-D6/D7）。

写路径：先落 user 行 → 运行 → 结束后落 tool/assistant 行 + token 回填；
失败不回滚已提交 user 行；历史唯一来源 ``apps_kuaiai_chat_messages`` 回放
（回放/线格式转换 canonical 实现在 ``core/ai/runtime/memory``）。
日志 / SSE 不落 apiKey、cipher、JWT、内部路径（KR-I5）；空租户上下文失败
关闭（KR-I1–I3）。
"""

from __future__ import annotations

import inspect
import json
import time
from datetime import timedelta
from typing import Any, AsyncIterator, Dict, List, Optional, Union

from fastapi.responses import StreamingResponse
from langchain_core.callbacks import AsyncCallbackHandler
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_openai import ChatOpenAI
from langgraph.types import Command
from loguru import logger
from tortoise.transactions import in_transaction

from apps.kuaiai.constants import (
    KNOWLEDGE_RESULT_MAX_CHARS,
    KUAI_GUIDE_APPEND,
    MODEL_TYPE_CHAT,
    STATUS_ENABLED,
)
from apps.kuaiai.models.catalog import KuaiaiLlmModel
from apps.kuaiai.models.chat import KuaiaiChatMessage, KuaiaiChatSession
from apps.kuaiai.models.checkpoint import KuaiaiAgentCheckpoint
from apps.kuaiai.models.knowledge import KuaiaiKnowledgeBase
from apps.kuaiai.services import hitl_service
from apps.kuaiai.services.agent_assembler import AssembledAgent, assemble
from apps.kuaiai.services.checkpoint_saver import TortoiseCheckpointSaver
from apps.kuaiai.services.retrieval import retrieve
from apps.kuaiai.services.session_service import get_owned_session
from core.ai.runtime.agent_factory import DEFAULT_RECURSION_LIMIT
from core.ai.runtime.context import (
    AiRuntimeContext,
    reset_ai_context,
    set_ai_context,
)
from core.ai.runtime.memory import (
    dicts_to_lc_messages,
    lc_tool_calls_to_openai,
    message_text,
    normalize_tool_calls,
    to_lc_messages,
)
from core.ai.runtime.model_factory import (
    # 私有函数：目录行命中判定 seam（U-2 解耦需要知道模型来源分支；
    # model_factory 未暴露公开判定入口，与 catalog_service 引用
    # _mask_config_password 同款私有借用）
    _resolve_catalog_source,
    build_chat_model,
)
from core.ai.runtime.sse_adapter import agent_to_openai_sse
from core.ai.runtime_config import AiRuntimeConfig
from core.utils.timezone_utils import now_utc
from infra.exceptions.exceptions import (
    BusinessLogicError,
    ExternalServiceError,
    NotFoundError,
    ValidationError,
)
from infra.models.user import User

# 回放窗口：消息表尾部最近 N 条进入上下文（trim 收口见 runtime/memory limit）
_HISTORY_LIMIT = 50

_SSE_DONE = b"data: [DONE]\n\n"

# spec 193：非流式不支持确认交互 → 失败关闭自动拒绝的固定文案/轮次上限
_HITL_NONSTREAM_REJECT = "当前请求不支持人工确认，已取消"
_HITL_NONSTREAM_MAX_ROUNDS = 10

# 兼容别名：spec 134 移交项/既有测试钉住的模块内名称；canonical 实现在
# core/ai/runtime/memory（S2 已收口，本地不再保留实现副本）。
_normalize_tool_calls = normalize_tool_calls
_rows_to_lc_messages = to_lc_messages
_dicts_to_lc_messages = dicts_to_lc_messages


def _context_value(context: Optional[Dict[str, Any]], key: str) -> Any:
    """context 取值：AiBusinessContext.extra 键经 to_broker_dict 已摊平为
    顶层，兼容顶层直传与嵌套 extra 两种形态。"""
    if not isinstance(context, dict):
        return None
    value = context.get(key)
    if value is None:
        extra = context.get("extra")
        if isinstance(extra, dict):
            value = extra.get(key)
    return value


def _context_session_id(context: Optional[Dict[str, Any]]) -> Optional[str]:
    """从 context 提取 session_id（AiBusinessContext.extra 已摊平为顶层键）。"""
    raw = _context_value(context, "session_id")
    if raw is None:
        return None
    ref = str(raw).strip()
    return ref or None


def _context_int(context: Optional[Dict[str, Any]], key: str) -> Optional[int]:
    """context 中正整数 id 取值（agent_id / model_id；str/int 均可，非法置 None）。"""
    raw = _context_value(context, key)
    if raw is None:
        return None
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _is_agent_path(context: Optional[Dict[str, Any]]) -> bool:
    """「走 agent 路径」判定：未传 agent_id 时是否解析本租户默认档案。

    约定 ``capability_mode == "agent"`` 为走 agent 路径（``AiBusinessContext.extra``
    既有闭集为 ``ask|query|guide``，本标记由产品侧在需默认档案时产出）。纯对话
    （未选档案、非 agent 路径）不解析、不挂默认档案。显式 ``context.agent_id``
    直达路径 B，与本判定无关。默认档案按名称「默认助手」解析（KR-D8，对齐
    A31）；无该档案则不编造（种子非强制）。
    """
    return (
        str(_context_value(context, "capability_mode") or "").strip() == "agent"
    )


def _last_user_content(messages: List[Dict[str, Any]]) -> Optional[str]:
    for item in reversed(messages):
        if isinstance(item, dict) and item.get("role") == "user":
            text = str(item.get("content") or "").strip()
            if text:
                return text
    return None


def _capture_usage(chunk: BaseMessage, usage: Dict[str, Optional[int]]) -> None:
    meta = getattr(chunk, "usage_metadata", None)
    if not isinstance(meta, dict):
        return
    if meta.get("input_tokens") is not None:
        usage["prompt_tokens"] = meta.get("input_tokens")
    if meta.get("output_tokens") is not None:
        usage["completion_tokens"] = meta.get("output_tokens")


def _sum_usage(messages: List[BaseMessage]) -> Dict[str, Optional[int]]:
    """汇总一轮 agent 运行内全部 AIMessage 的 usage_metadata（多次模型调用）。"""
    prompt = completion = total = 0
    seen = False
    for msg in messages:
        meta = getattr(msg, "usage_metadata", None)
        if not isinstance(meta, dict):
            continue
        seen = True
        prompt += meta.get("input_tokens") or 0
        completion += meta.get("output_tokens") or 0
        total += meta.get("total_tokens") or 0
    if not seen:
        return {
            "prompt_tokens": None,
            "completion_tokens": None,
            "total_tokens": None,
        }
    return {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": total,
    }


async def _page_context_summary(
    context: Optional[Dict[str, Any]],
    tenant_id: int,
    user: Optional[User],
) -> Optional[str]:
    """抽屉页上下文摘要（KR-F4/F6）。

    仅当 context 携带 ``screen``/``resource_key``/``record_id`` 时调用服务端
    摘要服务；``page_context`` 模块由并行单元交付，lazy import 缺失即跳过
    不炸；摘要内部失败一律省略不 500。客户端 ``screenLabel``/``recordLabel``
    永不进 prompt（本函数只读白名单字段，label 键从不读取）。
    """
    if not isinstance(context, dict):
        return None
    # 与 _context_value 同口径：白名单键兼容顶层直传与 extra 嵌套
    if not any(
        _context_value(context, key) is not None
        for key in ("screen", "resource_key", "record_id")
    ):
        return None
    try:
        from apps.kuaiai.services.page_context import (
            build_page_context_summary,
        )
    except ImportError:
        return None
    # page_context 只读顶层键：extra 嵌套的白名单键摊平一层再传入
    flat = dict(context)
    extra = context.get("extra")
    if isinstance(extra, dict):
        for key in ("screen", "resource_key", "record_id"):
            if flat.get(key) is None and extra.get(key) is not None:
                flat[key] = extra[key]
    try:
        summary = build_page_context_summary(
            flat, tenant_id=tenant_id, user=user
        )
        if inspect.isawaitable(summary):
            summary = await summary
    except Exception as exc:
        logger.warning(
            "KU-AI 页上下文摘要失败，省略 tenant_id={} error_type={}",
            tenant_id,
            type(exc).__name__,
        )
        return None
    if isinstance(summary, str) and summary.strip():
        return summary.strip()
    return None


async def _knowledge_context_summary(
    tenant_id: int,
    knowledge_id: Optional[int],
    messages: List[Dict[str, Any]],
) -> Optional[str]:
    """路径 A 请求级知识库注入（S3）：``retrieve`` 命中 → 片段拼 SystemMessage。

    与 ``_page_context_summary`` 同款容错：无命中/检索失败（facade 内部已
    失败关闭返回 []）一律返回 None 走纯对话；片段 metadata 仅 file_name，
    不落内部 id/路径/key（KR-I5）。
    """
    if knowledge_id is None:
        return None
    query = _last_user_content(messages)
    if not query:
        return None
    hits = await retrieve(tenant_id, query, [knowledge_id])
    if not hits:
        return None
    # 拼接片段总长截断到与 search_knowledge Tool 一致的 2000 字符（m8）
    parts: List[str] = []
    used = 0
    for hit in hits:
        name = str(hit.get("file_name") or "知识文档").strip()
        content = str(hit.get("content") or "").strip()
        if not content:
            continue
        segment = f"《{name}》：{content}"
        remain = KNOWLEDGE_RESULT_MAX_CHARS - used
        if remain <= 0:
            break
        if len(segment) > remain:
            segment = segment[:remain]
        parts.append(segment)
        used += len(segment)
    if not parts:
        return None
    return "以下是与问题相关的知识库内容（仅供参考）：\n" + "\n\n".join(parts)


# 会话 model 列复用：新数据写目录行主键；无此前缀的仍是历史模型名。
_CATALOG_MODEL_ID_PREFIX = "#id:"
# Tortoise IntField / PostgreSQL integer
_CATALOG_MODEL_ID_MAX = 2_147_483_647


async def _match_catalog_model_id(
    tenant_id: int, model_name: str
) -> Optional[int]:
    """会话/请求模型引用 → 本租户未删除且启用的 chat 目录行 id。

    ``#id:<id>`` 按主键解析；否则按 model_name 取 id 最小的一行。
    未命中 None（回默认解析）。
    """
    name = (model_name or "").strip()
    if not name:
        return None
    if name.startswith(_CATALOG_MODEL_ID_PREFIX):
        raw = name[len(_CATALOG_MODEL_ID_PREFIX) :]
        if not raw.isdigit():
            return None
        row_id = int(raw)
        if row_id <= 0 or row_id > _CATALOG_MODEL_ID_MAX:
            return None
        row = await KuaiaiLlmModel.get_or_none(
            id=row_id,
            tenant_id=tenant_id,
            model_type=MODEL_TYPE_CHAT,
            status=STATUS_ENABLED,
            deleted_at__isnull=True,
        )
        return row.id if row is not None else None
    row = await (
        KuaiaiLlmModel.filter(
            tenant_id=tenant_id,
            model_name=name,
            model_type=MODEL_TYPE_CHAT,
            status=STATUS_ENABLED,
            deleted_at__isnull=True,
        )
        .order_by("id")
        .first()
    )
    return row.id if row is not None else None


async def _history_rows(
    tenant_id: int, session_id: int
) -> List[KuaiaiChatMessage]:
    """取会话尾部最近 _HISTORY_LIMIT 条（按 seq 升序返回）。"""
    rows = await (
        KuaiaiChatMessage.filter(
            tenant_id=tenant_id, session_id=session_id, deleted_at__isnull=True
        )
        .order_by("-seq")
        .limit(_HISTORY_LIMIT)
    )
    rows.reverse()
    return _drop_orphaned_head_rows(rows)


def _row_tool_call_ids(row: Any) -> set:
    """assistant 行 tool_calls（OpenAI 线格式）里的调用 id 集合。"""
    calls = getattr(row, "tool_calls", None)
    ids = set()
    if isinstance(calls, list):
        for call in calls:
            if isinstance(call, dict) and call.get("id"):
                ids.add(str(call["id"]))
    return ids


def _drop_orphaned_head_rows(
    rows: List[KuaiaiChatMessage],
) -> List[KuaiaiChatMessage]:
    """丢弃截断窗口头部连续的孤儿行，防回放产生悬空 tool_calls。

    尾部取 N 条可能切断 tool 调用对：
    - 开头是 ``role=tool`` 行：其配对的 assistant(tool_calls) 行已被截掉；
    - 开头是带 ``tool_calls`` 的 assistant 行，其 tool_call_id 在窗口内
      无对应 ``role=tool`` 应答行（部分应答被截掉同样算孤儿）。
    遇到普通 user/assistant 行即停——窗口中段的孤儿不动（那不是截断
    造成的，属于数据本身的完整性问题，不在此修补范围）。
    """
    out = list(rows)
    while out:
        head = out[0]
        role = getattr(head, "role", None)
        if role == "tool":
            out.pop(0)
            continue
        if role == "assistant":
            call_ids = _row_tool_call_ids(head)
            if call_ids:
                answered = {
                    str(getattr(r, "tool_call_id", "") or "")
                    for r in out[1:]
                    if getattr(r, "role", None) == "tool"
                }
                if call_ids - answered:
                    out.pop(0)
                    continue
        break
    return out


async def _next_seq(tenant_id: int, session_id: int) -> int:
    last = await (
        KuaiaiChatMessage.filter(
            tenant_id=tenant_id, session_id=session_id, deleted_at__isnull=True
        )
        .order_by("-seq")
        .first()
    )
    return (last.seq + 1) if last else 1


async def _lock_session_row(
    tenant_id: int, session_id: int
) -> KuaiaiChatSession:
    """事务内 select_for_update 锁会话行：串行化同会话并发 send 的 seq 分配。

    调用前提：归属（tenant+user）已验过（见 get_owned_session），这里只按
    tenant_id + id 上锁，不再做归属判定；锁不到（已删/跨租户）→ 404。
    单把锁、无嵌套，不引入死锁面。
    """
    locked = await (
        KuaiaiChatSession.filter(
            tenant_id=tenant_id, id=session_id, deleted_at__isnull=True
        )
        .select_for_update()
        .first()
    )
    if locked is None:
        raise NotFoundError("会话", str(session_id))
    return locked


def _audit_update(actor: Optional[User]) -> Dict[str, Any]:
    """与 session_service.update_session 对齐的更新审计字段。"""
    if actor is None or getattr(actor, "id", None) is None:
        return {}
    return {
        "updated_by": actor.id,
        "updated_by_name": getattr(actor, "full_name", None)
        or getattr(actor, "username", None),
    }


def _audit_create(actor: Optional[User]) -> Dict[str, Any]:
    """消息行落库审计字段：created_by/updated_by 及 *_name（BaseModel 列名）。"""
    if actor is None or getattr(actor, "id", None) is None:
        return {}
    name = getattr(actor, "full_name", None) or getattr(actor, "username", None)
    return {
        "created_by": actor.id,
        "created_by_name": name,
        "updated_by": actor.id,
        "updated_by_name": name,
    }


async def _persist_user_message(
    tenant_id: int,
    session: KuaiaiChatSession,
    content: str,
    *,
    user: Optional[User] = None,
    agent_id: Optional[int] = None,
) -> None:
    async with in_transaction():
        await _lock_session_row(tenant_id, session.id)
        seq = await _next_seq(tenant_id, session.id)
        await KuaiaiChatMessage.create(
            tenant_id=tenant_id,
            session_id=session.id,
            seq=seq,
            role="user",
            content=content,
            **_audit_create(user),
        )
        update: Dict[str, Any] = {"last_message_at": now_utc()}
        update.update(_audit_update(user))
        if agent_id is not None:
            # 会话回写：send 携带 agent_id（含默认档案解析结果）时同步会话行
            update["agent_id"] = agent_id
        if not (session.title or "").strip():
            update["title"] = content[:50]
        await session.update_from_dict(update).save()


async def _persist_assistant_message(
    tenant_id: int,
    session: KuaiaiChatSession,
    content: str,
    *,
    user: Optional[User] = None,
    prompt_tokens: Optional[int] = None,
    completion_tokens: Optional[int] = None,
) -> None:
    async with in_transaction():
        await _lock_session_row(tenant_id, session.id)
        seq = await _next_seq(tenant_id, session.id)
        await KuaiaiChatMessage.create(
            tenant_id=tenant_id,
            session_id=session.id,
            seq=seq,
            role="assistant",
            content=content,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            **_audit_create(user),
        )
        update: Dict[str, Any] = {"last_message_at": now_utc()}
        update.update(_audit_update(user))
        await session.update_from_dict(update).save()


async def _persist_agent_messages(
    tenant_id: int,
    session: KuaiaiChatSession,
    messages: List[BaseMessage],
    *,
    user: Optional[User] = None,
    agent_id: Optional[int] = None,
    prompt_tokens: Optional[int] = None,
    completion_tokens: Optional[int] = None,
) -> None:
    """路径 B 运行产物落库（§8 写路径 / AC#4）。

    按发生序：``AIMessage`` → ``role=assistant``（LC 形态 tool_calls 经
    ``lc_tool_calls_to_openai`` 转 OpenAI 线格式存列）、``ToolMessage`` →
    ``role=tool``（tool_call_id/tool_name/content）；token 回填到最后一条
    assistant 行；同事务回写 ``session.agent_id``。其余角色（system/回放
    输入）不落库。
    """
    specs: List[Dict[str, Any]] = []
    for msg in messages:
        if isinstance(msg, ToolMessage):
            specs.append(
                {
                    "role": "tool",
                    "content": message_text(msg),
                    "tool_call_id": str(msg.tool_call_id or ""),
                    "tool_name": msg.name or None,
                }
            )
        elif isinstance(msg, AIMessage):
            specs.append(
                {
                    "role": "assistant",
                    "content": message_text(msg),
                    "tool_calls": lc_tool_calls_to_openai(
                        getattr(msg, "tool_calls", None)
                    )
                    or None,
                }
            )
    if not specs:
        return
    for spec in reversed(specs):
        if spec["role"] == "assistant":
            spec["prompt_tokens"] = prompt_tokens
            spec["completion_tokens"] = completion_tokens
            break
    async with in_transaction():
        await _lock_session_row(tenant_id, session.id)
        seq = await _next_seq(tenant_id, session.id)
        for spec in specs:
            await KuaiaiChatMessage.create(
                tenant_id=tenant_id,
                session_id=session.id,
                seq=seq,
                **_audit_create(user),
                **spec,
            )
            seq += 1
        update: Dict[str, Any] = {"last_message_at": now_utc()}
        update.update(_audit_update(user))
        if agent_id is not None:
            update["agent_id"] = agent_id
        await session.update_from_dict(update).save()


async def _persist_pending_ai_row(
    tenant_id: int,
    session: KuaiaiChatSession,
    user: Optional[User],
    state_messages: List[BaseMessage],
    calls: List[Dict[str, Any]],
    *,
    agent_id: Optional[int] = None,
) -> None:
    """中断流被客户端断开时 assistant(tool_calls) 行可能未落库。

    按最后一条 assistant 行覆盖的 call id 判定缺口：缺失则先补
    assistant(tool_calls) 行，否则后续 tool 行成孤儿、回放断裂
    （消息表是回放/审计真源）。
    """
    ids = {str(c.get("id")) for c in calls if c.get("id")}
    if not ids:
        return
    last_ai = await (
        KuaiaiChatMessage.filter(
            tenant_id=tenant_id,
            session_id=session.id,
            role="assistant",
            deleted_at__isnull=True,
        )
        .order_by("-seq")
        .first()
    )
    if ids <= _row_tool_call_ids(last_ai):
        return
    ai_msg = next(
        (
            m
            for m in reversed(state_messages)
            if isinstance(m, AIMessage)
            and ids
            & {str(tc.get("id")) for tc in (m.tool_calls or []) if tc.get("id")}
        ),
        None,
    )
    if ai_msg is None:
        return
    await _persist_agent_messages(
        tenant_id, session, [ai_msg], user=user, agent_id=agent_id
    )


async def _persist_hitl_close_rows(
    tenant_id: int,
    session: KuaiaiChatSession,
    user: Optional[User],
    tpl: Any,
    *,
    content: str,
    agent_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """挂起收口写行（发送收口 / purge 过期清理共用）。

    先补 assistant(tool_calls) 行缺口，再为全部未应答 tool_calls 写
    ``role=tool`` 收口行（``content`` 如「用户未确认，已取消」/「操作确认
    已过期，已取消」）——消息表回放不得残留悬空 tool_calls。返回被收口的
    tool_calls（供调用方按 call 记审计）。
    """
    state_messages = hitl_service.checkpoint_messages(tpl)
    calls = hitl_service.unanswered_tool_calls(state_messages)
    if not calls:
        return []
    await _persist_pending_ai_row(
        tenant_id, session, user, state_messages, calls, agent_id=agent_id
    )
    tool_rows = [
        ToolMessage(
            content=content,
            tool_call_id=str(c.get("id") or ""),
            name=str(c.get("name") or ""),
        )
        for c in calls
    ]
    await _persist_agent_messages(
        tenant_id, session, tool_rows, user=user, agent_id=agent_id
    )
    return calls


async def _close_pending_thread(
    tenant_id: int,
    session: KuaiaiChatSession,
    user: User,
) -> None:
    """spec 193 H2/H3：同会话新消息先收口挂起确认闸，再处理新消息。

    pending 唯一来源是 checkpoint 的 ``__interrupt__`` pending write：
    - 无 pending → 返回（残留执行现场仅静默删除）；
    - 有 pending → 补全 assistant/tool 收口行（H2=reject，过期=expire）→
      按 call 记审计 → 整线程 ``adelete_thread``，先前写调用绝不执行。

    整段在会话行锁事务内执行，与 ``resume_chat_completion`` 的认领互斥：
    - checkpoint 读取失败 → ``BusinessLogicError`` 失败关闭，拒绝本次发送
      （不静默放行残留 pending，不落 user 行）；
    - 挂起已被 resume 认领且仍在 ``HITL_CLAIM_STALE_SECONDS`` 窗口内 →
      拒发（不写「已取消」谎报，决策审计已在认领时记录）；
    - 认领超窗口（续跑崩溃残留）→ 正常收口但不再重复决策审计。
    """
    saver = TortoiseCheckpointSaver()
    prefix = hitl_service.session_thread_prefix(
        tenant_id, int(user.id), int(session.id)
    )
    async with in_transaction():
        await _lock_session_row(tenant_id, session.id)
        try:
            thread_ids = await (
                KuaiaiAgentCheckpoint.filter(
                    tenant_id=tenant_id, thread_id__startswith=prefix
                )
                .distinct()
                .values_list("thread_id", flat=True)
            )
        except Exception as exc:
            raise BusinessLogicError(
                "挂起确认状态读取失败，请稍后重试"
            ) from exc
        for thread_id in list(thread_ids or []):
            try:
                tpl = await saver.aget_tuple(
                    {
                        "configurable": {
                            "tenant_id": tenant_id,
                            "thread_id": thread_id,
                        }
                    }
                )
            except Exception as exc:
                raise BusinessLogicError(
                    "挂起确认状态读取失败，请稍后重试"
                ) from exc
            if tpl is None:
                continue
            interrupts = hitl_service.pending_interrupt_values(tpl)
            if not interrupts:
                # 非挂起残留（崩溃/中断流现场），无确认语义，静默清理
                try:
                    await saver.adelete_thread(thread_id, tenant_id=tenant_id)
                except Exception as exc:
                    logger.warning(
                        "KU-AI 残留 checkpoint 清理失败 thread_id={} error_type={}",
                        thread_id,
                        type(exc).__name__,
                    )
                continue

            meta = tpl.metadata or {}
            claimed_at = hitl_service.parse_expires_at(
                meta.get(hitl_service.HITL_META_CLAIMED_AT)
            )
            if claimed_at is not None and now_utc() < claimed_at + timedelta(
                seconds=hitl_service.HITL_CLAIM_STALE_SECONDS
            ):
                # in-flight resume 已认领该挂起：拒绝发送而非写「已取消」
                # 谎报（审计与事实背离），客户端稍后重试即可
                raise BusinessLogicError(
                    "上一条待确认操作正在执行，请稍后重试"
                )
            expires_at = hitl_service.parse_expires_at(
                meta.get(hitl_service.HITL_META_EXPIRES_AT)
            )
            expired = expires_at is not None and now_utc() >= expires_at
            agent_id = meta.get(hitl_service.HITL_META_AGENT_ID)
            # 认领超窗口的崩溃残留：决策审计已在认领事务记录，只收口不重复审计
            action = (
                None
                if claimed_at is not None
                else ("expire" if expired else "reject")
            )
            content = (
                "操作确认已过期，已取消"
                if (expired or claimed_at is not None)
                else "用户未确认，已取消"
            )
            state_messages = hitl_service.checkpoint_messages(tpl)
            calls = hitl_service.unanswered_tool_calls(state_messages)
            try:
                await _persist_hitl_close_rows(
                    tenant_id,
                    session,
                    user,
                    tpl,
                    content=content,
                    agent_id=agent_id,
                )
            except Exception:
                logger.error(
                    "KU-AI 挂起收口消息落库失败 tenant_id={} session_id={}",
                    tenant_id,
                    session.id,
                )
            if action is not None:
                for call in calls:
                    await hitl_service.audit_tool_confirm(
                        tenant_id,
                        int(user.id),
                        str(call.get("name") or ""),
                        action,
                    )
            try:
                await saver.adelete_thread(thread_id, tenant_id=tenant_id)
            except Exception as exc:
                logger.warning(
                    "KU-AI 挂起线程删除失败 thread_id={} error_type={}",
                    thread_id,
                    type(exc).__name__,
                )


async def _hitl_run_ctx(
    tenant_id: int,
    session: KuaiaiChatSession,
    user: User,
    assembled: AssembledAgent,
) -> Dict[str, Any]:
    """写类档案一轮运行的 HITL 上下文：TTL → thread_id/token/过期点。

    TTL 配置读取失败在此抛出（spec 193 H3 失败关闭：不落 user 行、
    不触达上游、不动业务数据）。
    """
    ttl = await hitl_service.pending_ttl_minutes(tenant_id)
    thread_id = hitl_service.build_thread_id(
        tenant_id, int(user.id), int(session.id)
    )
    thread_token = hitl_service.issue_thread_token(thread_id)
    expires_at = now_utc() + timedelta(minutes=ttl)
    labels = {
        name: hitl_service.tool_label(name)
        for name in sorted(assembled.write_tools)
    }
    parts = hitl_service.hitl_checkpoint_config(
        tenant_id=tenant_id,
        thread_id=thread_id,
        thread_token=thread_token,
        expires_at=expires_at,
        agent_id=int(assembled.profile.id),
        session_id=int(session.id),
        user_id=int(user.id),
    )
    return {
        "saver": TortoiseCheckpointSaver(),
        "thread_id": thread_id,
        "configurable": parts["configurable"],
        "metadata": parts["metadata"],
        "interrupt_ctx": {
            "thread_token": thread_token,
            "expires_at": expires_at.isoformat(),
            "labels": labels,
        },
    }


class _AgentRunTracer(AsyncCallbackHandler):
    """路径 B 运行收集器（经 ``config["callbacks"]`` 注入）。

    ``agent_to_openai_sse`` 的 ``astream_events`` 与其 KR-D14 ``ainvoke``
    兼容分支共用同一份 config → 两条执行路径都收得到：

    - ``on_tool_end``：按发生序收集 ``ToolMessage``（终态缺失时兜底）；
    - 根 run ``on_chain_end``（``parent_run_id=None``）：``outputs`` 为图
      终态 ``{"messages": [...]}``，与 ``ainvoke`` 返回同形态，落库首选。
    """

    def __init__(self) -> None:
        self.final_messages: Optional[List[BaseMessage]] = None
        self.tool_messages: List[ToolMessage] = []

    async def on_tool_end(self, output: Any, **kwargs: Any) -> None:
        if isinstance(output, ToolMessage):
            self.tool_messages.append(output)

    async def on_chain_end(
        self, outputs: Any, *, parent_run_id: Any = None, **kwargs: Any
    ) -> None:
        if parent_run_id is not None:
            return
        if isinstance(outputs, dict) and isinstance(
            outputs.get("messages"), list
        ):
            self.final_messages = list(outputs["messages"])

    def new_messages(self, prefix_len: int) -> List[BaseMessage]:
        """终态切片出本轮新增消息。

        终态缺失（如运行中断、实现差异）但有工具轨迹时退化：tool 行照落，
        补一条空 content 的 assistant 行承接 tool_calls（args 不可得置 {}）。
        """
        if self.final_messages is not None:
            return list(self.final_messages[prefix_len:])
        if self.tool_messages:
            out: List[BaseMessage] = [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": m.name or "",
                            "args": {},
                            "id": m.tool_call_id,
                            "type": "tool_call",
                        }
                        for m in self.tool_messages
                    ],
                )
            ]
            out.extend(self.tool_messages)
            return out
        return []


def _openai_chunk_payload(model_name: str, delta: Dict[str, Any]) -> bytes:
    chunk = {
        "id": "chatcmpl-kuaiai",
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": model_name,
        "choices": [{"index": 0, "delta": delta}],
    }
    return f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode("utf-8")


async def _openai_sse_stream(
    chat: ChatOpenAI,
    lc_messages: List[BaseMessage],
    *,
    model_name: str,
    tenant_id: int,
    session: Optional[KuaiaiChatSession],
    user: Optional[User] = None,
) -> AsyncIterator[bytes]:
    """ChatOpenAI.astream → OpenAI chunk 线格式（逐字节兼容 deepseekChat.ts）。

    SSE 边流边累积，结束后一次落 assistant 行 + token 回填；
    上游失败不回滚已提交 user 行，向流内写通用错误帧（不落敏感信息）。
    """
    parts: List[str] = []
    usage: Dict[str, Optional[int]] = {"prompt_tokens": None, "completion_tokens": None}
    failed = False
    first = True
    try:
        async for chunk in chat.astream(lc_messages):
            _capture_usage(chunk, usage)
            text = message_text(chunk)
            if not text:
                continue
            parts.append(text)
            delta: Dict[str, Any] = {"content": text}
            if first:
                delta["role"] = "assistant"
                first = False
            yield _openai_chunk_payload(model_name, delta)
    except Exception as exc:
        failed = True
        # KR-I5：仅记录异常类型，不落 base_url/key/堆栈细节
        logger.error(
            "KU-AI 流式对话失败 tenant_id={} session_id={} error_type={}",
            tenant_id,
            session.id if session else None,
            type(exc).__name__,
        )
        err = {"error": {"message": "AI 对话调用失败，请稍后重试"}}
        yield f"data: {json.dumps(err, ensure_ascii=False)}\n\n".encode("utf-8")
    yield _SSE_DONE

    if session is not None and parts and not failed:
        try:
            await _persist_assistant_message(
                tenant_id,
                session,
                "".join(parts),
                user=user,
                prompt_tokens=usage["prompt_tokens"],
                completion_tokens=usage["completion_tokens"],
            )
        except Exception:
            # 取舍：SSE 内容帧与 [DONE] 已发出，此处失败仅影响 assistant 行落库
            # （历史回放缺一条答复），无法也不应向客户端重发；只记日志不放行异常，
            # 避免把 DB 错误细节带进已收尾的流。user 行不回滚（对齐 KR-D6）。
            logger.error(
                "KU-AI assistant 消息落库失败 tenant_id={} session_id={}",
                tenant_id,
                session.id,
            )


async def _agent_sse_stream(
    assembled: AssembledAgent,
    agent_input: Any,
    *,
    tenant_id: int,
    session: Optional[KuaiaiChatSession],
    user: Optional[User],
    rt_ctx: AiRuntimeContext,
    hitl: Optional[Dict[str, Any]] = None,
    persisted_upto: int = 0,
) -> AsyncIterator[bytes]:
    """路径 B 流式：``astream_events`` 真流式 → OpenAI chunk 线格式。

    ``agent_input`` 为 ``{"messages": [...]}``（发送）或
    ``Command(resume=...)``（spec 193 续跑）；``hitl`` 非空时注入
    ``configurable/metadata`` 并经 ``interrupt_ctx`` 在流末下发
    ``kuaiai_interrupt`` 帧。落库真源：HITL 路径从 checkpoint 终态切片
    （含中断前的 tool_call assistant 行），否则沿用 ``_AgentRunTracer``。
    """
    tracer = _AgentRunTracer()
    config: Dict[str, Any] = {
        "recursion_limit": DEFAULT_RECURSION_LIMIT,
        "callbacks": [tracer],
    }
    if hitl is not None:
        config["configurable"] = hitl["configurable"]
        config["metadata"] = hitl["metadata"]
    interrupt_ctx = hitl["interrupt_ctx"] if hitl is not None else None
    # contextvar 在流消费上下文内置/复位（KR-I6：不假设与请求同一 task）
    token = set_ai_context(rt_ctx)
    try:
        async for chunk in agent_to_openai_sse(
            assembled.agent,
            agent_input,
            model_name=assembled.model_name,
            config=config,
            interrupt_ctx=interrupt_ctx,
        ):
            yield chunk
    finally:
        reset_ai_context(token)

    new_messages: List[BaseMessage] = []
    still_pending = False
    if hitl is not None:
        saver: TortoiseCheckpointSaver = hitl["saver"]
        try:
            tpl = await saver.aget_tuple(config)
        except Exception as exc:
            tpl = None
            logger.error(
                "KU-AI checkpoint 读取失败 thread_id={} error_type={}",
                hitl["thread_id"],
                type(exc).__name__,
            )
        if tpl is not None:
            state_messages = hitl_service.checkpoint_messages(tpl)
            new_messages = list(state_messages[persisted_upto:])
            still_pending = hitl_service.has_pending_interrupt(tpl)
        else:
            # 读失败按挂起保守处理：宁可残留待过期清理，不误删待确认现场
            still_pending = True
    else:
        new_messages = tracer.new_messages(persisted_upto)

    if session is not None and new_messages:
        try:
            usage = _sum_usage(new_messages)
            await _persist_agent_messages(
                tenant_id,
                session,
                new_messages,
                user=user,
                agent_id=assembled.profile.id,
                prompt_tokens=usage["prompt_tokens"],
                completion_tokens=usage["completion_tokens"],
            )
        except Exception:
            # 同 _openai_sse_stream 取舍：流已收尾，落库失败只记日志
            logger.error(
                "KU-AI agent 消息落库失败 tenant_id={} session_id={}",
                tenant_id,
                session.id,
            )

    if hitl is not None and not still_pending:
        # 完成运行：清线程（挂起运行留给 resume/收口/过期路径）
        try:
            await hitl["saver"].adelete_thread(
                hitl["thread_id"], tenant_id=tenant_id
            )
        except Exception as exc:
            logger.warning(
                "KU-AI checkpoint 线程清理失败 thread_id={} error_type={}",
                hitl["thread_id"],
                type(exc).__name__,
            )


async def create_chat_completion(
    tenant_id: int,
    messages: List[Dict[str, Any]],
    *,
    model: Optional[str] = None,
    temperature: Optional[float] = 0.7,
    stream: bool = False,
    user: Optional[User] = None,
    is_infra_admin: bool = False,
    is_tenant_admin: bool = False,
    context: Optional[Dict[str, Any]] = None,
) -> Union[Dict[str, Any], StreamingResponse]:
    """网关委托入口（签名固定，见 spec 134/135 契约）。

    有 session_id：验归属（tenant+user，不符 404/403，不触达上游）→ 落 user 行
    → 消息表回放重建历史 → 运行 → 落 tool/assistant 行。
    无 session_id：纯转发不落库。
    """
    if not tenant_id:
        raise ValidationError("组织上下文缺失，无法进行 AI 对话")
    if not messages:
        raise ValidationError("messages 不能为空")

    session_ref = _context_session_id(context)
    session: Optional[KuaiaiChatSession] = None
    if session_ref is not None:
        if user is None or getattr(user, "id", None) is None:
            raise ValidationError("会话对话需要登录用户上下文")
        # 归属校验未通过时直接抛错，不会走到上游调用
        session = await get_owned_session(tenant_id, session_ref, user.id)

    # 路径 B 装配：显式 context.agent_id 或 agent 路径默认档案；
    # 授权/归属失败在此抛出（404/403），先于一切上游调用与落库（KR-D9）
    agent_id = _context_int(context, "agent_id")

    # spec 181 T9：agent_key 场景守卫——同租户实例解析、模板总开关、
    # 实例 enabled、请求 agent_id 与实例绑定一致、档案启用/使用权、chat 就绪；
    # 失败先于 assemble 与落库。不携带 agent_key 的普通 /chat 不受场景开关影响。
    # HTTP 路径上 AiBusinessContext.to_broker_dict 已把 extra.* 摊平为顶层键，
    # 嵌套 extra 形态经 _context_value 一并兼容（review 修复：原只读
    # context["extra"] 在真实请求上恒为 None，守卫不触发）。
    agent_key = str(_context_value(context, "agent_key") or "").strip()
    # capability_mode 场景首问标识闭集 ask|query|guide：携带即校验（不再以
    # agent_key 为前提），缺省放行；「agent」为 spec 135 agent 路径内部标记
    # （见 _is_agent_path），非场景能力值但属合法标记不误拒。
    capability_mode = str(
        _context_value(context, "capability_mode") or ""
    ).strip()
    if capability_mode and capability_mode not in {
        "ask",
        "query",
        "guide",
        "agent",
    }:
        raise ValidationError("capability_mode 仅支持 ask|query|guide|agent")
    if agent_key:
        from apps.kuaiai.services.agent_scene_service import (
            guard_scene_agent_key,
        )

        await guard_scene_agent_key(tenant_id, agent_key, agent_id, user)

    agent_path = agent_id is None and _is_agent_path(context)
    assembled: Optional[AssembledAgent] = None
    if agent_id is not None or agent_path:
        # spec 193 H1：写类档案必须持会话发送（无会话装配直接拒绝）
        assembled = await assemble(
            tenant_id,
            user,
            is_infra_admin,
            is_tenant_admin,
            agent_id,
            agent_path=agent_path,
            has_session=session is not None,
        )

    # S3 请求级 knowledge_id（路径 A 可选单库注入）：
    # AC4——选中档案（路径 B）不接受请求级 kid，只用档案 knowledge_ids 经
    # search_knowledge Tool；路径 A 复核本租户启用库（不存在/跨租户 404，
    # 停用 400）。拒绝必须先于落库，故在此抛出。
    knowledge_id = _context_int(context, "knowledge_id")
    if knowledge_id is not None:
        if assembled is not None:
            raise BusinessLogicError(
                "已选中 Agent 档案，请求级 knowledge_id 不生效"
            )
        kb = await KuaiaiKnowledgeBase.get_or_none(
            tenant_id=tenant_id, id=knowledge_id, deleted_at__isnull=True
        )
        if kb is None:
            raise NotFoundError("知识库", str(knowledge_id))
        if kb.status != STATUS_ENABLED:
            raise BusinessLogicError("知识库已停用")

    # U-2 解耦：目录行可独立支撑对话。先判定本次模型解析是否命中目录行——
    # 命中即跳过 AiRuntimeConfig.load（连接器未启用不再误伤 422）；
    # 站点开关 stream_enabled / custom_system_prompt 挂在连接器配置上，
    # 该路径无从读取，按默认放行（stream_enabled=True、无自定义 prompt）。
    # 仅当实际落到 IntegrationConfig 兜底来源时才 load()：连接器未启用
    # 仍 422（没有目录行兜底本来也发不出请求，语义不变）。
    if assembled is not None:
        # 路径 B 模型已在 assemble 内按 default_model_id 解析，此处只重放
        # 同一解析判定走哪个来源（目录行查询是只读的，无副作用）
        model_row_id = getattr(assembled.profile, "default_model_id", None)
    else:
        # 路径 A 使用应用连接器的对话选用连接，不读请求级模型。
        model_row_id = None
    catalog_hit = (
        await _resolve_catalog_source(tenant_id, model_row_id, "chat")
        is not None
    )
    stream_enabled = True
    custom_system_prompt: Optional[str] = None
    if not catalog_hit:
        config = await AiRuntimeConfig.load(tenant_id)
        stream_enabled = config.stream_enabled
        custom_system_prompt = config.custom_system_prompt

    # 拒绝路径必须在落库之前：被拒请求不得污染消息历史
    if stream and not stream_enabled:
        raise ValidationError("站点未启用流式对话")

    if assembled is not None:
        # KR-F3：选中档案忽略请求级模型覆盖，只用档案 default_model_id
        model_name = (assembled.model_name or "").strip()
        if not model_name:
            raise ValidationError("未解析到可用对话模型，请在应用连接器中选用一条对话连接")
    else:
        chat = await build_chat_model(tenant_id, model_row_id)
        model_name = str(getattr(chat, "model_name", None) or "").strip()
        if not model_name:
            raise ValidationError(
                "未解析到可用对话模型，请检查 AI 连接器或会话模型设置"
            )
        # 请求级 temperature 经 bind 透传，不新建缓存键
        chat = chat.bind(
            temperature=temperature if temperature is not None else 0.7
        )

    # spec 193 H2/H3：同会话新消息先收口挂起确认闸（H2=reject，
    # 过期=expire），先前挂起的写调用绝不在新消息下执行；
    # 拒绝路径在落库之前
    if session is not None and user is not None:
        await _close_pending_thread(tenant_id, session, user)

    # spec 193 H3：写类档案先读挂起 TTL（配置读失败→失败关闭，不猜默认值），
    # 再生成服务端 thread_id/token；纯读档案不进此分支
    hitl: Optional[Dict[str, Any]] = None
    if assembled is not None and assembled.write_tools:
        if session is None or user is None or getattr(user, "id", None) is None:
            raise BusinessLogicError("写操作需要会话")
        hitl = await _hitl_run_ctx(tenant_id, session, user, assembled)

    if session is not None:
        new_user_content = _last_user_content(messages)
        if new_user_content:
            await _persist_user_message(
                tenant_id,
                session,
                new_user_content,
                user=user,
                agent_id=assembled.profile.id if assembled else None,
            )
        lc_messages = to_lc_messages(
            await _history_rows(tenant_id, session.id)
        )
    else:
        lc_messages = dicts_to_lc_messages(messages)

    # 抽屉页上下文摘要（KR-F4/F6）：注入最前、在 custom_system_prompt 之后；
    # 全宽 chat 不传这些字段故自然不触发；客户端 label 永不进 prompt
    page_summary = await _page_context_summary(context, tenant_id, user)
    if page_summary:
        lc_messages.insert(0, SystemMessage(content=page_summary))
    # 路径 A 知识库注入（S3）：与页摘要同款 SystemMessage 注入；
    # 命中为空/检索失败自然走纯对话
    knowledge_summary = await _knowledge_context_summary(
        tenant_id, knowledge_id, messages
    )
    if knowledge_summary:
        lc_messages.insert(0, SystemMessage(content=knowledge_summary))
    # spec 231 G5-AI-GUIDE：智能实施引导追加实施顾问口径提示词，
    # 在 custom_system_prompt 之后、页摘要/知识摘要之前（insert(0) 逆序构造）
    if capability_mode == "guide":
        lc_messages.insert(0, SystemMessage(content=KUAI_GUIDE_APPEND))
    custom_prompt = (custom_system_prompt or "").strip()
    if custom_prompt:
        lc_messages.insert(0, SystemMessage(content=custom_prompt))

    rt_ctx = AiRuntimeContext(
        tenant_id=tenant_id,
        user=user,
        is_infra_admin=is_infra_admin,
        is_tenant_admin=is_tenant_admin,
        session_id=str(session.id) if session else None,
        agent_id=assembled.profile.id if assembled else None,
    )

    if assembled is not None:
        if stream:
            from core.services.realtime.ai_stream_bridge import (
                wrap_ai_sse_stream,
            )

            stream_iter = _agent_sse_stream(
                assembled,
                {"messages": lc_messages},
                tenant_id=tenant_id,
                session=session,
                user=user,
                rt_ctx=rt_ctx,
                hitl=hitl,
                persisted_upto=len(lc_messages),
            )
            wrapped = wrap_ai_sse_stream(
                stream_iter,
                tenant_id=tenant_id,
                user_id=user.id if user and getattr(user, "id", None) else 0,
                session_id=str(session.id) if session else None,
            )
            return StreamingResponse(wrapped, media_type="text/event-stream")

        config: Dict[str, Any] = {"recursion_limit": DEFAULT_RECURSION_LIMIT}
        if hitl is not None:
            config["configurable"] = hitl["configurable"]
            config["metadata"] = hitl["metadata"]
        token = set_ai_context(rt_ctx)
        try:
            result = await assembled.agent.ainvoke(
                {"messages": lc_messages},
                config=config,
            )
        except Exception as exc:
            # KR-I5：仅记录异常类型，不落 base_url/key/堆栈细节
            logger.error(
                "KU-AI agent 对话失败 tenant_id={} session_id={} error_type={}",
                tenant_id,
                session.id if session else None,
                type(exc).__name__,
            )
            # 上游失败是服务端语义：ExternalServiceError → HTTP 502
            # （原 ValidationError→422/400 属客户端语义误标，n2 修正）
            raise ExternalServiceError(
                "LLM", "AI 对话调用失败，请稍后重试"
            ) from exc
        finally:
            reset_ai_context(token)

        if hitl is not None:
            # spec 193：非流式不支持确认交互 → 失败关闭自动拒绝
            # （H4 闭集内 reject），图拿到拒绝结果续跑完仍产出答复；
            # 多轮连续写调用同口径逐轮拒绝
            for _round in range(_HITL_NONSTREAM_MAX_ROUNDS):
                interrupts_now = (
                    result.get("__interrupt__")
                    if isinstance(result, dict)
                    else None
                )
                if not interrupts_now:
                    break
                pending_actions = hitl_service.pending_action_requests(
                    interrupts_now
                )
                for req in pending_actions:
                    await hitl_service.audit_tool_confirm(
                        tenant_id,
                        getattr(user, "id", None),
                        str(req.get("name") or ""),
                        "reject",
                    )
                decisions = [
                    {"type": "reject", "message": _HITL_NONSTREAM_REJECT}
                    for _ in pending_actions
                ] or [{"type": "reject", "message": _HITL_NONSTREAM_REJECT}]
                try:
                    result = await assembled.agent.ainvoke(
                        Command(resume={"decisions": decisions}),
                        config=config,
                    )
                except Exception as exc:
                    logger.error(
                        "KU-AI 非流式确认闸续跑失败 error_type={}",
                        type(exc).__name__,
                    )
                    raise ExternalServiceError(
                        "LLM", "AI 对话调用失败，请稍后重试"
                    ) from exc
            if isinstance(result, dict) and result.get("__interrupt__"):
                # 超过轮次上限仍挂起：不猜用户意图，清线程报错
                try:
                    await hitl["saver"].adelete_thread(
                        hitl["thread_id"], tenant_id=tenant_id
                    )
                except Exception:
                    pass
                raise ExternalServiceError(
                    "LLM", "AI 对话调用失败，请稍后重试"
                )
            try:
                await hitl["saver"].adelete_thread(
                    hitl["thread_id"], tenant_id=tenant_id
                )
            except Exception as exc:
                logger.warning(
                    "KU-AI checkpoint 线程清理失败 thread_id={} error_type={}",
                    hitl["thread_id"],
                    type(exc).__name__,
                )

        all_messages = result.get("messages") if isinstance(result, dict) else []
        new_messages = (
            list(all_messages[len(lc_messages):])
            if isinstance(all_messages, list)
            else []
        )
        content = ""
        for msg in reversed(new_messages):
            if isinstance(msg, AIMessage):
                content = message_text(msg)
                if content:
                    break
        if not content and new_messages:
            content = message_text(new_messages[-1])
        usage = _sum_usage(new_messages)

        if session is not None:
            await _persist_agent_messages(
                tenant_id,
                session,
                new_messages,
                user=user,
                agent_id=assembled.profile.id,
                prompt_tokens=usage["prompt_tokens"],
                completion_tokens=usage["completion_tokens"],
            )

        return {
            "id": "chatcmpl-kuaiai",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": model_name,
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": content},
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": usage["prompt_tokens"],
                "completion_tokens": usage["completion_tokens"],
                "total_tokens": usage["total_tokens"],
            },
        }

    if stream:
        from core.services.realtime.ai_stream_bridge import wrap_ai_sse_stream

        stream_iter = _openai_sse_stream(
            chat,
            lc_messages,
            model_name=model_name,
            tenant_id=tenant_id,
            session=session,
            user=user,
        )
        wrapped = wrap_ai_sse_stream(
            stream_iter,
            tenant_id=tenant_id,
            user_id=user.id if user and getattr(user, "id", None) else 0,
            session_id=str(session.id) if session else None,
        )
        return StreamingResponse(wrapped, media_type="text/event-stream")

    try:
        response = await chat.ainvoke(lc_messages)
    except Exception as exc:
        # KR-I5：仅记录异常类型，不落 base_url/key/堆栈细节（与流式路径一致）
        logger.error(
            "KU-AI 非流式对话失败 tenant_id={} session_id={} error_type={}",
            tenant_id,
            session.id if session else None,
            type(exc).__name__,
        )
        # 同路径 B：上游失败属服务端语义，ExternalServiceError → HTTP 502
        raise ExternalServiceError(
            "LLM", "AI 对话调用失败，请稍后重试"
        ) from exc
    content = message_text(response)
    usage_meta = getattr(response, "usage_metadata", None) or {}
    prompt_tokens = usage_meta.get("input_tokens")
    completion_tokens = usage_meta.get("output_tokens")
    total_tokens = usage_meta.get("total_tokens")
    finish_reason = (
        (getattr(response, "response_metadata", None) or {}).get("finish_reason")
        or "stop"
    )

    if session is not None:
        await _persist_assistant_message(
            tenant_id,
            session,
            content,
            user=user,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )

    return {
        "id": getattr(response, "id", None) or "chatcmpl-kuaiai",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model_name,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": finish_reason,
            }
        ],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
        },
    }


async def resume_chat_completion(
    tenant_id: int,
    *,
    thread_token: str,
    decisions: List[Dict[str, Any]],
    stream: bool = True,
    user: Optional[User] = None,
    is_infra_admin: bool = False,
    is_tenant_admin: bool = False,
) -> Union[Dict[str, Any], StreamingResponse]:
    """HITL 续跑（spec 193）：``Command(resume={"decisions": [...]})`` 续同一 run。

    校验序：thread_token HMAC+归属（不符 404 不泄露存在性）→ 会话行锁
    事务内：checkpoint 挂起与 token 绑定 → 未认领判定 → 懒过期
    （expire 审计+清线程+404）→ H4 决策闭集与数量 → claimed CAS 认领
    + approve/reject 决策审计（同事务提交）→ 锁外重装配同档案续跑。
    并发 resume 只有一个能认领成功（另一个 404）；审计为「决策记录」，
    claim 失败不落任何审计与执行。完成后清线程并落库 tool/assistant
    行；非流式不挂起（新中断自动拒绝，与发送同口径）。
    """
    if not tenant_id:
        raise ValidationError("组织上下文缺失，无法续跑待确认任务")
    if user is None or getattr(user, "id", None) is None:
        raise ValidationError("续跑需要登录用户上下文")
    parsed = hitl_service.parse_thread_token(thread_token)
    if parsed is None:
        raise NotFoundError("待确认任务", "")
    token_tenant, token_user, session_id, thread_id = parsed
    if token_tenant != int(tenant_id) or token_user != int(user.id):
        raise NotFoundError("待确认任务", "")
    session = await get_owned_session(tenant_id, session_id, user.id)

    saver = TortoiseCheckpointSaver()
    cfg = {"configurable": {"tenant_id": tenant_id, "thread_id": thread_id}}

    # 原子认领：会话行锁内校验→claimed 标记 CAS→决策审计，同事务提交。
    # 与 _close_pending_thread 同一把锁互斥；需要提交后抛错的路径
    # （挂起已消失/懒过期）经 commit_error 延迟到事务提交后抛出。
    tpl: Any = None
    meta: Dict[str, Any] = {}
    pending_actions: List[Dict[str, Any]] = []
    normalized: List[Dict[str, Any]] = []
    commit_error: Optional[Exception] = None
    async with in_transaction():
        await _lock_session_row(tenant_id, session.id)
        try:
            tpl = await saver.aget_tuple(cfg)
        except Exception as exc:
            # 读失败失败关闭（不落审计、不执行、不猜状态）
            raise BusinessLogicError(
                "待确认状态读取失败，请稍后重试"
            ) from exc
        if tpl is None:
            raise NotFoundError("待确认任务", "")
        meta = dict(tpl.metadata or {})
        if str(meta.get(hitl_service.HITL_META_TOKEN) or "") != str(
            thread_token
        ):
            # token 必须与挂起 run 绑定；不一致不落任何动作
            raise NotFoundError("待确认任务", "")
        interrupts = hitl_service.pending_interrupt_values(tpl)
        if not interrupts:
            try:
                await saver.adelete_thread(thread_id, tenant_id=tenant_id)
            except Exception:
                pass
            commit_error = NotFoundError("待确认任务", "")
        elif meta.get(hitl_service.HITL_META_CLAIMED_AT):
            # 已被另一次 resume 认领（在途或崩溃残留）：拒绝重放，
            # 写 Tool 与决策审计绝不重复执行
            raise NotFoundError("待确认任务", "")
        else:
            pending_actions = hitl_service.pending_action_requests(interrupts)
            expires_at = hitl_service.parse_expires_at(
                meta.get(hitl_service.HITL_META_EXPIRES_AT)
            )
            if expires_at is not None and now_utc() >= expires_at:
                # 懒过期：expire 审计 + 清线程 + 404（不猜已过期意图）
                for req in pending_actions:
                    await hitl_service.audit_tool_confirm(
                        tenant_id,
                        int(user.id),
                        str(req.get("name") or ""),
                        "expire",
                    )
                try:
                    await saver.adelete_thread(thread_id, tenant_id=tenant_id)
                except Exception:
                    pass
                commit_error = NotFoundError("待确认任务", "")
            else:
                # H4：仅 approve/reject；数量须与挂起 action_requests 一致
                # （先于认领：校验不过不消费 token、不落审计）
                if not isinstance(decisions, list) or not decisions:
                    raise ValidationError("decisions 不能为空")
                for raw in decisions or []:
                    if not isinstance(raw, dict):
                        raise ValidationError("仅支持 approve/reject 决策")
                    dtype = str(raw.get("type") or "").strip()
                    if dtype not in hitl_service.HITL_DECISION_TYPES:
                        raise ValidationError("仅支持 approve/reject 决策")
                    item: Dict[str, Any] = {"type": dtype}
                    if raw.get("message"):
                        item["message"] = str(raw["message"])
                    normalized.append(item)
                if len(normalized) != len(pending_actions):
                    raise ValidationError("决策数量与待确认操作不一致")
                # 认领：claimed 标记 CAS 写回（并发/已删即失败 → 404，
                # 同事务回滚不落审计）
                if not await hitl_service.claim_pending_token(saver, tpl):
                    raise NotFoundError("待确认任务", "")
                # 确认/拒绝审计=决策记录（不落参数值）；与认领同事务提交
                for req, decision in zip(pending_actions, normalized):
                    await hitl_service.audit_tool_confirm(
                        tenant_id,
                        int(user.id),
                        str(req.get("name") or ""),
                        str(decision["type"]),
                    )
    if commit_error is not None:
        raise commit_error

    # 重装配同档案续跑（重启安全：状态在 checkpoint，不在进程内）；
    # 使用权/启用判定与发送路径同一套，拒绝在此抛出
    meta_agent_id = meta.get(hitl_service.HITL_META_AGENT_ID)
    assembled = await assemble(
        tenant_id,
        user,
        is_infra_admin,
        is_tenant_admin,
        int(meta_agent_id) if meta_agent_id is not None else None,
        agent_path=False,
        has_session=True,
    )
    if assembled is None:
        raise NotFoundError("待确认任务", "")

    # 续跑可能再次中断（新一轮写调用）：刷新挂起过期点；
    # TTL 读取失败同 H3 失败关闭
    ttl = await hitl_service.pending_ttl_minutes(tenant_id)
    new_expires = now_utc() + timedelta(minutes=ttl)
    labels = {
        name: hitl_service.tool_label(name)
        for name in sorted(assembled.write_tools)
    }
    hitl: Dict[str, Any] = {
        "saver": saver,
        "thread_id": thread_id,
        "configurable": cfg["configurable"],
        "metadata": {
            hitl_service.HITL_META_TOKEN: thread_token,
            hitl_service.HITL_META_EXPIRES_AT: new_expires.isoformat(),
            hitl_service.HITL_META_AGENT_ID: meta_agent_id,
            hitl_service.HITL_META_SESSION_ID: int(session.id),
            hitl_service.HITL_META_USER_ID: int(user.id),
        },
        "interrupt_ctx": {
            "thread_token": thread_token,
            "expires_at": new_expires.isoformat(),
            "labels": labels,
        },
    }
    state_messages = hitl_service.checkpoint_messages(tpl)
    persisted_upto = len(state_messages)

    # 中断流被断开时 assistant(tool_calls) 行可能未落库：先补缺口再续跑
    pending_calls = hitl_service.unanswered_tool_calls(state_messages)
    try:
        await _persist_pending_ai_row(
            tenant_id,
            session,
            user,
            state_messages,
            pending_calls,
            agent_id=assembled.profile.id,
        )
    except Exception:
        logger.error(
            "KU-AI 挂起 assistant 行补写失败 tenant_id={} session_id={}",
            tenant_id,
            session.id,
        )

    rt_ctx = AiRuntimeContext(
        tenant_id=tenant_id,
        user=user,
        is_infra_admin=is_infra_admin,
        is_tenant_admin=is_tenant_admin,
        session_id=str(session.id),
        agent_id=assembled.profile.id,
    )

    if stream:
        from core.services.realtime.ai_stream_bridge import (
            wrap_ai_sse_stream,
        )

        stream_iter = _agent_sse_stream(
            assembled,
            Command(resume={"decisions": normalized}),
            tenant_id=tenant_id,
            session=session,
            user=user,
            rt_ctx=rt_ctx,
            hitl=hitl,
            persisted_upto=persisted_upto,
        )
        wrapped = wrap_ai_sse_stream(
            stream_iter,
            tenant_id=tenant_id,
            user_id=int(user.id),
            session_id=str(session.id),
        )
        return StreamingResponse(wrapped, media_type="text/event-stream")

    config: Dict[str, Any] = {
        "recursion_limit": DEFAULT_RECURSION_LIMIT,
        "configurable": hitl["configurable"],
        "metadata": hitl["metadata"],
    }
    token = set_ai_context(rt_ctx)
    try:
        result = await assembled.agent.ainvoke(
            Command(resume={"decisions": normalized}), config=config
        )
    except Exception as exc:
        logger.error(
            "KU-AI 确认闸续跑失败 thread_id={} error_type={}",
            thread_id,
            type(exc).__name__,
        )
        raise ExternalServiceError(
            "LLM", "AI 对话调用失败，请稍后重试"
        ) from exc
    finally:
        reset_ai_context(token)

    # 续跑再遇中断（新写调用）：非流式不支持确认 → 同发送口径自动拒绝
    for _round in range(_HITL_NONSTREAM_MAX_ROUNDS):
        interrupts_now = (
            result.get("__interrupt__") if isinstance(result, dict) else None
        )
        if not interrupts_now:
            break
        new_actions = hitl_service.pending_action_requests(interrupts_now)
        for req in new_actions:
            await hitl_service.audit_tool_confirm(
                tenant_id,
                int(user.id),
                str(req.get("name") or ""),
                "reject",
            )
        decisions_next = [
            {"type": "reject", "message": _HITL_NONSTREAM_REJECT}
            for _ in new_actions
        ] or [{"type": "reject", "message": _HITL_NONSTREAM_REJECT}]
        try:
            result = await assembled.agent.ainvoke(
                Command(resume={"decisions": decisions_next}), config=config
            )
        except Exception as exc:
            logger.error(
                "KU-AI 确认闸续跑失败 thread_id={} error_type={}",
                thread_id,
                type(exc).__name__,
            )
            raise ExternalServiceError(
                "LLM", "AI 对话调用失败，请稍后重试"
            ) from exc
    if isinstance(result, dict) and result.get("__interrupt__"):
        try:
            await saver.adelete_thread(thread_id, tenant_id=tenant_id)
        except Exception:
            pass
        raise ExternalServiceError("LLM", "AI 对话调用失败，请稍后重试")

    try:
        tpl2 = await saver.aget_tuple(cfg)
    except Exception:
        tpl2 = None
    new_messages = (
        list(hitl_service.checkpoint_messages(tpl2)[persisted_upto:])
        if tpl2 is not None
        else []
    )
    content = ""
    for msg in reversed(new_messages):
        if isinstance(msg, AIMessage):
            content = message_text(msg)
            if content:
                break
    if not content and new_messages:
        content = message_text(new_messages[-1])
    usage = _sum_usage(new_messages)

    if new_messages:
        try:
            await _persist_agent_messages(
                tenant_id,
                session,
                new_messages,
                user=user,
                agent_id=assembled.profile.id,
                prompt_tokens=usage["prompt_tokens"],
                completion_tokens=usage["completion_tokens"],
            )
        except Exception:
            logger.error(
                "KU-AI 续跑消息落库失败 tenant_id={} session_id={}",
                tenant_id,
                session.id,
            )
    try:
        await saver.adelete_thread(thread_id, tenant_id=tenant_id)
    except Exception as exc:
        logger.warning(
            "KU-AI checkpoint 线程清理失败 thread_id={} error_type={}",
            thread_id,
            type(exc).__name__,
        )

    return {
        "id": "chatcmpl-kuaiai",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": assembled.model_name,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": usage["prompt_tokens"],
            "completion_tokens": usage["completion_tokens"],
            "total_tokens": usage["total_tokens"],
        },
    }

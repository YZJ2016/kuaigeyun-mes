"""KU-AI 场景只读 Tool：报表中心问数（spec 231 开放项收口，依赖 spec 221）。

Tool 名：``list_accessible_reports`` / ``execute_report``。

- ``list_accessible_reports``：列出当前用户可见的报表（逐张过
  ``enforce_grant_view``，无授权记录的报表按原语义全员可见；有记录仅被
  授权角色可见）。内部上限 200 张，超出截断注明。
- ``execute_report``：按报表 id/编码执行，底层走 kuaireport
  ``execute_report`` 同一执行链（含 spec 221 数据域范围注入——把
  ``ctx.user`` 传入执行器，数据集声明 ``data_domain`` 时按当前用户
  DataScope 收敛，与报表中心口径一致）；行前做 ``enforce_grant_view``
  授权复核。返回列头 + 前 ``_ROW_CAP`` 行 JSON，超出截断注明。
- handler 约定见 ``core/ai/runtime/tool_bridge.py``：空上下文与底层异常
  一律回错误文案（失败关闭），不抛穿。
"""

from __future__ import annotations

import json
from typing import Any, Optional

from loguru import logger

from core.ai.runtime.context import AiRuntimeContext

_ERR_NO_CONTEXT = "AI 工具缺少租户/用户上下文，无法执行"

_LIST_CAP = 200
_ROW_CAP = 20
_MAX_CHARS = 8000


def _ct():
    """chat_tools 私有助手延迟借用（与同目录其它 Tool 同模式，避免循环导入）。"""
    from apps.kuaiai.services import chat_tools

    return chat_tools


def _err_text(exc: Exception) -> str:
    from infra.exceptions.exceptions import (
        AuthorizationError,
        BusinessLogicError,
        NotFoundError,
        ValidationError,
    )

    if isinstance(exc, AuthorizationError):
        return "无权访问该报表"
    if isinstance(exc, NotFoundError):
        return "报表不存在"
    if isinstance(exc, (BusinessLogicError, ValidationError)):
        logger.warning("kuaiai_report_tool_failed exc={}", exc)
        return f"报表执行失败：{exc}"
    logger.warning("kuaiai_report_tool_failed exc={!r}", exc)
    return "报表执行失败"


async def list_accessible_reports(
    ctx: Optional[AiRuntimeContext] = None,
) -> str:
    ctx = _ct()._resolve_ctx(ctx)
    if not _ct()._ctx_ok(ctx):
        return _ERR_NO_CONTEXT
    try:
        from apps.kuaireport.models.report import KuaireportReport
        from apps.kuaireport.slices.s149_distribution import (
            RESOURCE_REPORT,
            enforce_grant_view,
        )
        from infra.exceptions.exceptions import AuthorizationError

        rows = (
            await KuaireportReport.filter(
                tenant_id=ctx.tenant_id,
            )
            .order_by("id")
            .limit(_LIST_CAP + 1)
        )
        truncated = len(rows) > _LIST_CAP
        lines: list[str] = []
        for row in rows[:_LIST_CAP]:
            try:
                await enforce_grant_view(
                    ctx.tenant_id,
                    ctx.user.id,
                    RESOURCE_REPORT,
                    int(row.id),
                )
            except AuthorizationError:
                continue
            desc = str(getattr(row, "description", "") or "").strip()
            suffix = f"：{desc[:40]}" if desc else ""
            lines.append(f"- id={row.id} code={row.code} 「{row.name}」{suffix}")
        if not lines:
            return "当前用户没有可见报表"
        head = f"可见报表 {len(lines)} 张" + ("（已达上限截断）" if truncated else "")
        return head + "：\n" + "\n".join(lines)
    except Exception as exc:  # noqa: BLE001 - Tool 失败关闭回文案
        return _err_text(exc)


async def execute_report(
    report_id: Any,
    filters: Optional[dict] = None,
    ctx: Optional[AiRuntimeContext] = None,
) -> str:
    ctx = _ct()._resolve_ctx(ctx)
    if not _ct()._ctx_ok(ctx):
        return _ERR_NO_CONTEXT
    try:
        from apps.kuaireport.services.execute_service import (
            execute_report as _execute,
        )
        from apps.kuaireport.slices.s149_distribution import (
            RESOURCE_REPORT,
            enforce_grant_view,
        )

        rid = report_id
        if isinstance(rid, bool) or rid is None:
            return "报表参数非法"
        if isinstance(rid, (int, float)):
            rid = int(rid)
        elif isinstance(rid, str):
            rid = rid.strip()
            if not rid:
                return "报表参数非法"
            if not rid.isdigit():
                from apps.kuaireport.models.report import KuaireportReport

                row = await KuaireportReport.get_or_none(
                    tenant_id=ctx.tenant_id,
                    code=rid,
                )
                if row is None:
                    return "报表不存在"
                rid = int(row.id)
            else:
                rid = int(rid)
        else:
            return "报表参数非法"
        await enforce_grant_view(
            ctx.tenant_id,
            ctx.user.id,
            RESOURCE_REPORT,
            int(rid),
        )
        params = dict(filters) if isinstance(filters, dict) else {}
        params.pop("limit", None)
        params.pop("offset", None)
        params["limit"] = _ROW_CAP
        params["offset"] = 0
        result = await _execute(
            ctx.tenant_id,
            int(rid),
            params,
            user=ctx.user,
        )
        data = result.data or []
        rows = data[:_ROW_CAP]
        while True:
            payload = {
                "total": result.total,
                "returned": len(rows),
                "truncated": len(data) > len(rows)
                or bool(result.total and result.total > len(rows)),
                "rows": rows,
            }
            if result.summary:
                payload["summary"] = result.summary
            text = json.dumps(payload, ensure_ascii=False, default=str)
            if len(text) <= _MAX_CHARS or len(rows) <= 1:
                break
            rows = rows[: max(1, len(rows) // 2)]
        if len(text) > _MAX_CHARS:
            # 单行仍超限：丢弃行数据保留元信息，保证返回合法 JSON
            payload["rows"] = []
            payload["returned"] = 0
            payload["truncated"] = True
            text = json.dumps(payload, ensure_ascii=False, default=str)
        return text
    except Exception as exc:  # noqa: BLE001 - Tool 失败关闭回文案
        return _err_text(exc)

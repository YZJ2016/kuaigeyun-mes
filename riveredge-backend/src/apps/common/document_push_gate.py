"""宿主外推 DocumentPush 薄代理：仅快连接 ORM 就绪时加载 kuaiconnect.document_push。"""

from __future__ import annotations

import importlib
from typing import Any

from apps.common.app_orm import require_app_orm
from infra.exceptions.exceptions import BusinessLogicError


def load_document_push_attr(module_leaf: str, attr: str) -> Any:
    """例：load_document_push_attr('document_push_service', 'DocumentPushService')"""
    require_app_orm("kuaiconnect", "快连接")
    path = f"apps.kuaiconnect.services.document_push.{module_leaf}"
    try:
        mod = importlib.import_module(path)
    except ImportError as exc:
        raise BusinessLogicError(f"快连接模块加载失败：{path}。") from exc
    try:
        return getattr(mod, attr)
    except AttributeError as exc:
        raise BusinessLogicError(f"快连接模块 {path} 缺少符号 {attr}") from exc


def document_push_service() -> Any:
    cls = load_document_push_attr("document_push_service", "DocumentPushService")
    return cls()

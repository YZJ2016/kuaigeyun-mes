"""宿主入站同步薄代理：仅快连接 ORM 就绪时加载 kuaiconnect.inbound_sync。"""

from __future__ import annotations

import importlib
from typing import Any

from apps.common.app_orm import require_app_orm
from infra.exceptions.exceptions import BusinessLogicError


def load_inbound_sync_attr(module_leaf: str, attr: str) -> Any:
    """例：load_inbound_sync_attr('sales_order_sync_service', 'SalesOrderSyncService')"""
    require_app_orm("kuaiconnect", "快连接")
    path = f"apps.kuaiconnect.services.inbound_sync.{module_leaf}"
    try:
        mod = importlib.import_module(path)
    except ImportError as exc:
        raise BusinessLogicError(f"快连接模块加载失败：{path}。") from exc
    try:
        return getattr(mod, attr)
    except AttributeError as exc:
        raise BusinessLogicError(f"快连接模块 {path} 缺少符号 {attr}") from exc


def inbound_sync_service(module_leaf: str, class_name: str) -> Any:
    cls = load_inbound_sync_attr(module_leaf, class_name)
    return cls()

"""业财宿主：读账套本位币（真源在轻财务总账设置）。"""

from __future__ import annotations

import importlib
from typing import Any

from apps.common.app_orm import app_available


def _model_bound(model: Any) -> bool:
    meta = getattr(model, "_meta", None)
    return bool(meta is not None and getattr(meta, "default_connection", None) is not None)


async def read_tenant_base_currency(tenant_id: int, *, default: str = "CNY") -> str:
    """无总账设置或 ORM 未绑定时返回 default。"""
    if not app_available("kuaicaiwu"):
        return default
    try:
        settings_mod = importlib.import_module("apps.kuaicaiwu.services.gl.settings_service")
        model_mod = importlib.import_module("apps.kuaicaiwu.models.gl_book_settings")
    except ImportError:
        return default
    ProGl = getattr(model_mod, "GlBookSettings", None)
    GlSettingsService = getattr(settings_mod, "GlSettingsService", None)
    if ProGl is None or GlSettingsService is None or not _model_bound(ProGl):
        return default
    row = await GlSettingsService().get_or_create(tenant_id)
    code = (getattr(row, "base_currency", None) or "").strip()
    return code or default


async def try_gl_settings_service():
    """汇率等只读：总账设置模块不可用时返回 None。"""
    if not app_available("kuaicaiwu"):
        return None
    try:
        mod = importlib.import_module("apps.kuaicaiwu.services.gl.settings_service")
    except ImportError:
        return None
    return getattr(mod, "GlSettingsService", None)

"""轻办公应用启动注册。"""

from __future__ import annotations

from apps.kuaioa.reference_display.setup import (
    register_kuaioa_reference_display_providers,
)


def register() -> None:
    register_kuaioa_reference_display_providers()

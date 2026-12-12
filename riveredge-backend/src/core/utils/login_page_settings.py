"""登录页左栏视觉层与外观配置校验。"""

from typing import Any, Mapping, Optional

LOGIN_LEFT_TEXT_COLOR_MODES = frozenset({"light", "auto", "dark"})
LOGIN_LOGO_ASPECT_MODES = frozenset({"original", "square"})

DEFAULT_LOGIN_LEFT_TEXT_COLOR_MODE = "light"
DEFAULT_LOGIN_LEFT_CONTENT_WIDTH = 400
MIN_LOGIN_LEFT_CONTENT_WIDTH = 240
MAX_LOGIN_LEFT_CONTENT_WIDTH = 720
DEFAULT_LOGIN_LOGO_ASPECT_MODE = "square"
DEFAULT_LOGIN_LOGO_HEIGHT = 48
MIN_LOGIN_LOGO_HEIGHT = 24
MAX_LOGIN_LOGO_HEIGHT = 96

_LOGIN_PAGE_BOOL_KEYS = (
    "login_left_vignette_enabled",
    "login_logo_circle_background_enabled",
)
_LOGIN_PAGE_INT_RANGES = {
    "login_left_content_width": (MIN_LOGIN_LEFT_CONTENT_WIDTH, MAX_LOGIN_LEFT_CONTENT_WIDTH),
    "login_logo_height": (MIN_LOGIN_LOGO_HEIGHT, MAX_LOGIN_LOGO_HEIGHT),
}
_LOGIN_PAGE_ENUM_VALUES = {
    "login_left_text_color_mode": LOGIN_LEFT_TEXT_COLOR_MODES,
    "login_logo_aspect_mode": LOGIN_LOGO_ASPECT_MODES,
}


def validate_login_page_appearance_settings(payload: Mapping[str, Any]) -> None:
    """校验组织站点 JSON 中的登录页外观配置；None 表示清除组织覆盖并回退平台。"""
    for key in _LOGIN_PAGE_BOOL_KEYS:
        if key in payload and payload[key] is not None and not isinstance(payload[key], bool):
            raise ValueError(f"{key} 必须为布尔值")

    for key, (minimum, maximum) in _LOGIN_PAGE_INT_RANGES.items():
        if key not in payload or payload[key] is None:
            continue
        value = payload[key]
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{key} 必须为整数")
        if value < minimum or value > maximum:
            raise ValueError(f"{key} 必须在 {minimum} 到 {maximum} 之间")

    for key, allowed in _LOGIN_PAGE_ENUM_VALUES.items():
        if key in payload and payload[key] is not None and payload[key] not in allowed:
            raise ValueError(f"{key} 取值无效")

    if "login_left_background_color" in payload:
        value = payload["login_left_background_color"]
        if value is not None and (not isinstance(value, str) or len(value) > 20):
            raise ValueError("login_left_background_color 必须为不超过 20 字符的颜色值")


def is_login_visual_layer_enabled(value: Any, *, default: bool = True) -> bool:
    if value is None:
        return default
    return bool(value)


def validate_login_visual_layers(
    decoration_enabled: bool,
    decoration_lottie_enabled: bool,
    background_lines_enabled: bool,
    background_enabled: bool,
    *,
    message: str = "登录页装饰图、动画装饰、装饰线条与背景至少需开启一项",
) -> None:
    if not any(
        (decoration_enabled, decoration_lottie_enabled, background_lines_enabled, background_enabled)
    ):
        raise ValueError(message)


def resolve_login_visual_layers(
    payload: Mapping[str, Any],
    current: Optional[Mapping[str, Any]] = None,
) -> tuple[bool, bool, bool, bool]:
    current = current or {}

    def _flag(key: str) -> bool:
        return is_login_visual_layer_enabled(payload.get(key, current.get(key)))

    return (
        _flag("login_decoration_enabled"),
        _flag("login_decoration_lottie_enabled"),
        _flag("login_background_lines_enabled"),
        _flag("login_background_enabled"),
    )

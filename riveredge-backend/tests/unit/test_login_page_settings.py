import pytest
from pydantic import ValidationError

from core.utils.login_page_settings import validate_login_page_appearance_settings
from infra.schemas.platform_settings import PlatformSettingsCreate, PlatformSettingsUpdate


def test_login_page_appearance_validation_accepts_reset_nulls() -> None:
    validate_login_page_appearance_settings(
        {
            "login_left_background_color": None,
            "login_left_vignette_enabled": None,
            "login_left_text_color_mode": None,
            "login_left_content_width": None,
            "login_logo_circle_background_enabled": None,
            "login_logo_aspect_mode": None,
            "login_logo_height": None,
        }
    )


@pytest.mark.parametrize(
    "payload",
    [
        {"login_left_text_color_mode": "blue"},
        {"login_left_content_width": 239},
        {"login_left_content_width": 721},
        {"login_logo_aspect_mode": "wide"},
        {"login_logo_height": 23},
        {"login_logo_height": 97},
        {"login_left_vignette_enabled": "true"},
        {"login_logo_circle_background_enabled": 1},
    ],
)
def test_login_page_appearance_validation_rejects_invalid_values(payload: dict) -> None:
    with pytest.raises(ValueError):
        validate_login_page_appearance_settings(payload)


def test_platform_settings_create_uses_login_appearance_defaults() -> None:
    payload = PlatformSettingsCreate(platform_name="星技谷")
    assert payload.login_left_background_color is None
    assert payload.login_left_vignette_enabled is True
    assert payload.login_left_text_color_mode == "light"
    assert payload.login_left_content_width == 400
    assert payload.login_logo_circle_background_enabled is True
    assert payload.login_logo_aspect_mode == "square"
    assert payload.login_logo_height == 48


def test_platform_settings_update_accepts_boundary_values() -> None:
    payload = PlatformSettingsUpdate(
        login_left_background_color="#ffffff",
        login_left_vignette_enabled=False,
        login_left_text_color_mode="auto",
        login_left_content_width=240,
        login_logo_circle_background_enabled=False,
        login_logo_aspect_mode="original",
        login_logo_height=96,
    )
    assert payload.login_left_content_width == 240
    assert payload.login_logo_height == 96


@pytest.mark.parametrize(
    "kwargs",
    [
        {"login_left_text_color_mode": "blue"},
        {"login_left_content_width": 239},
        {"login_left_content_width": 721},
        {"login_logo_aspect_mode": "wide"},
        {"login_logo_height": 23},
        {"login_logo_height": 97},
        {"login_left_content_width": None},
        {"login_logo_height": None},
    ],
)
def test_platform_settings_update_rejects_invalid_values(kwargs: dict) -> None:
    with pytest.raises(ValidationError):
        PlatformSettingsUpdate(**kwargs)

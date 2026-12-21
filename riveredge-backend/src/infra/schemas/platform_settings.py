"""
平台设置数据验证Schema模块

提供平台设置相关的数据验证和序列化。

Author: Auto (AI Assistant)
Date: 2026-01-06
"""

from typing import Dict, Literal, Optional
from datetime import datetime
from pydantic import Field, field_validator
from core.utils.login_page_settings import (
    DEFAULT_LOGIN_LEFT_CONTENT_WIDTH,
    DEFAULT_LOGIN_LEFT_TEXT_COLOR_MODE,
    DEFAULT_LOGIN_LOGO_ASPECT_MODE,
    DEFAULT_LOGIN_LOGO_HEIGHT,
    MAX_LOGIN_LEFT_CONTENT_WIDTH,
    MAX_LOGIN_LOGO_HEIGHT,
    MIN_LOGIN_LEFT_CONTENT_WIDTH,
    MIN_LOGIN_LOGO_HEIGHT,
)
from core.utils.login_quick_providers import default_login_quick_providers, normalize_login_quick_providers
from core.schemas.base import BaseSchema
from core.utils.timezone_utils import site_timezone_name


class PlatformSettingsBase(BaseSchema):
    """平台设置基础schema"""
    platform_name: str = Field(..., max_length=200, description="平台名称")
    platform_name_en: Optional[str] = Field(None, max_length=200, description="平台名称（英文）")
    platform_logo: Optional[str] = Field(None, max_length=500, description="平台Logo URL")
    favicon: Optional[str] = Field(None, max_length=500, description="网站 Favicon URL（浏览器标签页图标）")
    platform_description: Optional[str] = Field(None, description="平台描述")
    platform_contact_email: Optional[str] = Field(None, max_length=255, description="平台联系邮箱")
    platform_contact_phone: Optional[str] = Field(None, max_length=50, description="平台联系电话")
    platform_website: Optional[str] = Field(None, max_length=500, description="平台网站")
    login_title: Optional[str] = Field(None, max_length=200, description="登录页标题")
    login_title_en: Optional[str] = Field(None, max_length=200, description="登录页标题（英文）")
    login_content: Optional[str] = Field(None, description="登录页内容描述")
    login_content_en: Optional[str] = Field(None, description="登录页内容描述（英文）")
    login_decoration_image: Optional[str] = Field(None, max_length=500, description="登录页装饰图（URL或文件UUID）")
    login_background_image: Optional[str] = Field(None, max_length=500, description="登录页左栏背景图（URL或文件UUID）")
    login_decoration_enabled: Optional[bool] = Field(True, description="是否启用登录页装饰图")
    login_decoration_lottie_enabled: Optional[bool] = Field(True, description="是否启用登录页默认动画装饰")
    login_decoration_lottie_json: Optional[str] = Field(
        None, max_length=500, description="登录页动画装饰 Lottie JSON（URL 或文件 UUID）"
    )
    login_background_lines_enabled: Optional[bool] = Field(True, description="是否启用登录页背景装饰线条")
    login_background_enabled: Optional[bool] = Field(True, description="是否启用登录页背景图")
    login_left_background_color: Optional[str] = Field(
        None, max_length=20, description="登录页左栏独立背景色；为空时使用主题色"
    )
    login_left_vignette_enabled: bool = Field(True, description="是否启用登录页左栏暗角渐变")
    login_left_text_color_mode: Literal["light", "auto", "dark"] = Field(
        DEFAULT_LOGIN_LEFT_TEXT_COLOR_MODE, description="登录页左栏文字颜色模式"
    )
    login_left_content_width: int = Field(
        DEFAULT_LOGIN_LEFT_CONTENT_WIDTH,
        ge=MIN_LOGIN_LEFT_CONTENT_WIDTH,
        le=MAX_LOGIN_LEFT_CONTENT_WIDTH,
        description="登录页左栏内容宽度（240-720px）",
    )
    login_logo_circle_background_enabled: bool = Field(True, description="登录页 Logo 是否使用圆形底色")
    login_logo_aspect_mode: Literal["original", "square"] = Field(
        DEFAULT_LOGIN_LOGO_ASPECT_MODE, description="登录页 Logo 比例模式"
    )
    login_logo_height: int = Field(
        DEFAULT_LOGIN_LOGO_HEIGHT,
        ge=MIN_LOGIN_LOGO_HEIGHT,
        le=MAX_LOGIN_LOGO_HEIGHT,
        description="登录页 Logo 高度（24-96px）",
    )
    icp_license: Optional[str] = Field(None, max_length=100, description="ICP备案信息")
    icp_license_en: Optional[str] = Field(None, max_length=100, description="ICP备案信息（英文）")
    theme_color: Optional[str] = Field("#1890ff", max_length=20, description="主题颜色")
    tenant_auto_approve: Optional[bool] = Field(False, description="是否自动审核：开启后，新注册的租户组织自动通过审核")
    default_tenant_id: Optional[int] = Field(
        None,
        description="平台默认登录租户 ID（私有单体部署时可跳过选组织直接企微扫码）",
    )
    float_button_enabled: Optional[bool] = Field(True, description="是否显示右下角悬浮按钮")
    copyright_menu_enabled: Optional[bool] = Field(True, description="是否显示顶栏用户菜单中的版权声明入口")
    custom_apps_contact_qr_enabled: Optional[bool] = Field(
        False, description="是否显示应用中心定制应用空态的商务咨询二维码"
    )
    search_engine_indexing_enabled: Optional[bool] = Field(
        True, description="是否接受被搜索引擎收录"
    )
    login_guest_enabled: Optional[bool] = Field(True, description="登录页是否显示免注册体验登录")
    login_client_win_enabled: Optional[bool] = Field(True, description="登录页是否显示 Windows 工位机安装包下载")
    login_client_android_enabled: Optional[bool] = Field(True, description="登录页是否显示 Android PDA 安装包下载")
    login_quick_enabled: Optional[bool] = Field(True, description="登录页是否显示快捷登录（社交账号登录）")
    login_quick_providers: Dict[str, bool] = Field(
        default_factory=default_login_quick_providers,
        description="快捷登录分渠道开关",
    )
    gitee_oauth_client_id: Optional[str] = Field(
        None, max_length=200, description="Gitee OAuth Client ID（平台级）"
    )
    enable_register: Optional[bool] = Field(True, description="是否启用公开注册（登录页注册链接）")

    @field_validator("login_quick_providers", mode="before")
    @classmethod
    def _normalize_login_quick_providers(cls, value: object) -> dict[str, bool]:
        return normalize_login_quick_providers(value)
    official_api_library_host: Optional[str] = Field(
        None,
        max_length=200,
        description="官方接口库域名，默认 kuaigeyun.com",
    )


class PlatformSettingsCreate(PlatformSettingsBase):
    """平台设置创建schema"""
    pass


class PlatformSettingsUpdate(BaseSchema):
    """平台设置更新schema"""
    platform_name: Optional[str] = Field(None, max_length=200, description="平台名称")
    platform_name_en: Optional[str] = Field(None, max_length=200, description="平台名称（英文）")
    platform_logo: Optional[str] = Field(None, max_length=500, description="平台Logo URL")
    favicon: Optional[str] = Field(None, max_length=500, description="网站 Favicon URL（浏览器标签页图标）")
    platform_description: Optional[str] = Field(None, description="平台描述")
    platform_contact_email: Optional[str] = Field(None, max_length=255, description="平台联系邮箱")
    platform_contact_phone: Optional[str] = Field(None, max_length=50, description="平台联系电话")
    platform_website: Optional[str] = Field(None, max_length=500, description="平台网站")
    login_title: Optional[str] = Field(None, max_length=200, description="登录页标题")
    login_title_en: Optional[str] = Field(None, max_length=200, description="登录页标题（英文）")
    login_content: Optional[str] = Field(None, description="登录页内容描述")
    login_content_en: Optional[str] = Field(None, description="登录页内容描述（英文）")
    login_decoration_image: Optional[str] = Field(None, max_length=500, description="登录页装饰图（URL或文件UUID）")
    login_background_image: Optional[str] = Field(None, max_length=500, description="登录页左栏背景图（URL或文件UUID）")
    login_decoration_enabled: Optional[bool] = Field(True, description="是否启用登录页装饰图")
    login_decoration_lottie_enabled: Optional[bool] = Field(True, description="是否启用登录页默认动画装饰")
    login_decoration_lottie_json: Optional[str] = Field(
        None, max_length=500, description="登录页动画装饰 Lottie JSON（URL 或文件 UUID）"
    )
    login_background_lines_enabled: Optional[bool] = Field(True, description="是否启用登录页背景装饰线条")
    login_background_enabled: Optional[bool] = Field(True, description="是否启用登录页背景图")
    login_left_background_color: Optional[str] = Field(
        None, max_length=20, description="登录页左栏独立背景色；传 null 恢复主题色"
    )
    login_left_vignette_enabled: Optional[bool] = Field(None, description="是否启用登录页左栏暗角渐变")
    login_left_text_color_mode: Optional[Literal["light", "auto", "dark"]] = Field(
        None, description="登录页左栏文字颜色模式"
    )
    login_left_content_width: Optional[int] = Field(
        None,
        ge=MIN_LOGIN_LEFT_CONTENT_WIDTH,
        le=MAX_LOGIN_LEFT_CONTENT_WIDTH,
        description="登录页左栏内容宽度（240-720px）",
    )
    login_logo_circle_background_enabled: Optional[bool] = Field(None, description="登录页 Logo 是否使用圆形底色")
    login_logo_aspect_mode: Optional[Literal["original", "square"]] = Field(
        None, description="登录页 Logo 比例模式"
    )
    login_logo_height: Optional[int] = Field(
        None,
        ge=MIN_LOGIN_LOGO_HEIGHT,
        le=MAX_LOGIN_LOGO_HEIGHT,
        description="登录页 Logo 高度（24-96px）",
    )
    icp_license: Optional[str] = Field(None, max_length=100, description="ICP备案信息")
    icp_license_en: Optional[str] = Field(None, max_length=100, description="ICP备案信息（英文）")
    theme_color: Optional[str] = Field(None, max_length=20, description="主题颜色")
    tenant_auto_approve: Optional[bool] = Field(None, description="是否自动审核：开启后，新注册的租户组织自动通过审核")
    default_tenant_id: Optional[int] = Field(
        None,
        description="平台默认登录租户 ID；传 null 清除。私有单体部署时可跳过选组织直接企微扫码",
    )
    # float_button_enabled 不再由平台设置编辑（spec 380：开关迁至组织表 settings.float_button_enabled，
    # 由「编辑组织」维护；模型列与响应字段保留供迁移读取）
    copyright_menu_enabled: Optional[bool] = Field(None, description="是否显示顶栏用户菜单中的版权声明入口")
    custom_apps_contact_qr_enabled: Optional[bool] = Field(
        None, description="是否显示应用中心定制应用空态的商务咨询二维码"
    )
    search_engine_indexing_enabled: Optional[bool] = Field(
        None, description="是否接受被搜索引擎收录"
    )
    login_guest_enabled: Optional[bool] = Field(None, description="登录页是否显示免注册体验登录")
    login_client_win_enabled: Optional[bool] = Field(None, description="登录页是否显示 Windows 工位机安装包下载")
    login_client_android_enabled: Optional[bool] = Field(None, description="登录页是否显示 Android PDA 安装包下载")
    login_quick_enabled: Optional[bool] = Field(None, description="登录页是否显示快捷登录（社交账号登录）")
    login_quick_providers: Optional[Dict[str, bool]] = Field(
        None,
        description="快捷登录分渠道开关",
    )
    gitee_oauth_client_id: Optional[str] = Field(
        None, max_length=200, description="Gitee OAuth Client ID；空字符串清除"
    )
    gitee_oauth_client_secret: Optional[str] = Field(
        None,
        max_length=200,
        description="Gitee OAuth Client Secret；省略或空字符串表示不修改已有密钥",
    )
    enable_register: Optional[bool] = Field(None, description="是否启用公开注册（登录页注册链接）")

    @field_validator(
        "login_left_vignette_enabled",
        "login_left_text_color_mode",
        "login_left_content_width",
        "login_logo_circle_background_enabled",
        "login_logo_aspect_mode",
        "login_logo_height",
        mode="before",
    )
    @classmethod
    def _reject_null_for_non_nullable_login_appearance(cls, value: object) -> object:
        if value is None:
            raise ValueError("登录页外观配置不能传 null；省略字段表示不修改")
        return value

    @field_validator("login_quick_providers", mode="before")
    @classmethod
    def _normalize_login_quick_providers_update(cls, value: object) -> object:
        if value is None:
            return None
        return normalize_login_quick_providers(value)
    official_api_library_host: Optional[str] = Field(
        None,
        max_length=200,
        description="官方接口库域名；空或省略表示使用默认 kuaigeyun.com",
    )


class PlatformSettingsResponse(PlatformSettingsBase):
    """平台设置响应schema"""
    id: int = Field(..., description="设置ID")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")
    gitee_oauth_client_secret_configured: bool = Field(
        False, description="是否已配置 Gitee OAuth Client Secret（不回传明文）"
    )
    timezone: str = Field(
        default_factory=site_timezone_name,
        description="站点时区（infra_settings.TIMEZONE，只读下发；与 configs.timezone 一致）",
    )
    
    class Config:
        from_attributes = True

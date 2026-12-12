"""登录页左栏外观与 Logo 展示配置。"""

from tortoise import BaseDBAsyncClient


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "infra_platform_settings"
        ADD COLUMN IF NOT EXISTS "login_left_background_color" VARCHAR(20);
        ALTER TABLE "infra_platform_settings"
        ADD COLUMN IF NOT EXISTS "login_left_vignette_enabled" BOOL NOT NULL DEFAULT TRUE;
        ALTER TABLE "infra_platform_settings"
        ADD COLUMN IF NOT EXISTS "login_left_text_color_mode" VARCHAR(16) NOT NULL DEFAULT 'light';
        ALTER TABLE "infra_platform_settings"
        ADD COLUMN IF NOT EXISTS "login_left_content_width" INT NOT NULL DEFAULT 400;
        ALTER TABLE "infra_platform_settings"
        ADD COLUMN IF NOT EXISTS "login_logo_circle_background_enabled" BOOL NOT NULL DEFAULT TRUE;
        ALTER TABLE "infra_platform_settings"
        ADD COLUMN IF NOT EXISTS "login_logo_aspect_mode" VARCHAR(16) NOT NULL DEFAULT 'square';
        ALTER TABLE "infra_platform_settings"
        ADD COLUMN IF NOT EXISTS "login_logo_height" INT NOT NULL DEFAULT 48;
        COMMENT ON COLUMN "infra_platform_settings"."login_left_background_color" IS '登录页左栏独立背景色；为空时使用主题色';
        COMMENT ON COLUMN "infra_platform_settings"."login_left_vignette_enabled" IS '是否启用登录页左栏暗角渐变';
        COMMENT ON COLUMN "infra_platform_settings"."login_left_text_color_mode" IS '登录页左栏文字颜色模式：light/auto/dark';
        COMMENT ON COLUMN "infra_platform_settings"."login_left_content_width" IS '登录页左栏内容宽度（240-720px）';
        COMMENT ON COLUMN "infra_platform_settings"."login_logo_circle_background_enabled" IS '登录页 Logo 是否使用圆形底色';
        COMMENT ON COLUMN "infra_platform_settings"."login_logo_aspect_mode" IS '登录页 Logo 比例模式：original/square';
        COMMENT ON COLUMN "infra_platform_settings"."login_logo_height" IS '登录页 Logo 高度（24-96px）';
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "infra_platform_settings" DROP COLUMN IF EXISTS "login_logo_height";
        ALTER TABLE "infra_platform_settings" DROP COLUMN IF EXISTS "login_logo_aspect_mode";
        ALTER TABLE "infra_platform_settings" DROP COLUMN IF EXISTS "login_logo_circle_background_enabled";
        ALTER TABLE "infra_platform_settings" DROP COLUMN IF EXISTS "login_left_content_width";
        ALTER TABLE "infra_platform_settings" DROP COLUMN IF EXISTS "login_left_text_color_mode";
        ALTER TABLE "infra_platform_settings" DROP COLUMN IF EXISTS "login_left_vignette_enabled";
        ALTER TABLE "infra_platform_settings" DROP COLUMN IF EXISTS "login_left_background_color";
    """

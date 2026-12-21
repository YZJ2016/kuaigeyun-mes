"""spec 380（需求 33 的 16-42 / 16-43）：组织初始化标记补登 + 悬浮按钮开关迁到组织。

16-42：已经有菜单（在用）的组织补上 ``settings`` 里的初始化完成标记
（``bootstrap_completed`` / ``init_completed`` + 完成时刻），避免再次拉起首次引导初始化。
不重跑初始化内容、不动菜单。

16-43：右下角悬浮按钮开关从平台设置挪到组织（``settings.float_button_enabled``）。
所有现存组织继承迁移时 ``infra_platform_settings.float_button_enabled`` 的值；
新建组织默认关闭（写在建组织逻辑里，不由本迁移负责）。
"""

from tortoise import BaseDBAsyncClient

from core.utils.timezone_utils import resolve_business_datetime, to_api_isoformat

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    completed_at = to_api_isoformat(resolve_business_datetime())
    return f"""
        -- 16-42：已有菜单的组织视为引导初始化完成（含已有标记的统一覆盖为完成时刻口径）
        UPDATE "infra_tenants" t
        SET "settings" = COALESCE(t."settings", '{{}}'::jsonb)
              || jsonb_build_object(
                   'bootstrap_completed', true,
                   'bootstrap_completed_at', '{completed_at}',
                   'init_completed', true,
                   'init_completed_at', '{completed_at}'
                 )
        WHERE EXISTS (
          SELECT 1
          FROM "core_menus" m
          WHERE m."tenant_id" = t."id"
            AND m."deleted_at" IS NULL
        );

        -- 16-43：现存组织继承迁移时的平台悬浮按钮开关（无平台行时按原默认 true）
        UPDATE "infra_tenants" t
        SET "settings" = COALESCE(t."settings", '{{}}'::jsonb)
              || jsonb_build_object(
                   'float_button_enabled',
                   COALESCE(
                     (SELECT s."float_button_enabled"
                      FROM "infra_platform_settings" s
                      ORDER BY s."id"
                      LIMIT 1),
                     true
                   )
                 );
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    # 数据回填不可还原迁移前的标记缺失状态与原平台开关语义
    return """
SELECT 1;
    """

"""spec 458：物料分组外部同步开关。

material_groups 新增 sync_enabled（默认开启）。关闭后该分组及任一后代分组中的
物料不再对外发送；有效状态沿祖先链判定，见 services/material_group_sync_state.py。
存量分组默认 TRUE，不改变既有发送行为。
"""

from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_master_data_material_groups"
        ADD COLUMN IF NOT EXISTS "sync_enabled" BOOL NOT NULL DEFAULT TRUE;
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_master_data_material_groups"
        DROP COLUMN IF EXISTS "sync_enabled";
    """

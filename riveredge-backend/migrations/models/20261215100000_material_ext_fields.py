"""物料预置扩展字段 ext_field1..ext_field5（显示名/显隐/排序按租户字段管理配置）。"""

from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_master_data_materials"
            ADD COLUMN IF NOT EXISTS "ext_field1" VARCHAR(500),
            ADD COLUMN IF NOT EXISTS "ext_field2" VARCHAR(500),
            ADD COLUMN IF NOT EXISTS "ext_field3" VARCHAR(500),
            ADD COLUMN IF NOT EXISTS "ext_field4" VARCHAR(500),
            ADD COLUMN IF NOT EXISTS "ext_field5" VARCHAR(500);
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_master_data_materials"
            DROP COLUMN IF EXISTS "ext_field1",
            DROP COLUMN IF EXISTS "ext_field2",
            DROP COLUMN IF EXISTS "ext_field3",
            DROP COLUMN IF EXISTS "ext_field4",
            DROP COLUMN IF EXISTS "ext_field5";
    """

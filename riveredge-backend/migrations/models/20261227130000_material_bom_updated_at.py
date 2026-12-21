"""spec 331：物料清单排序改用 BOM 头级更新时间。

materials 表新增 bom_updated_at，并按该物料既有 BOM 子件行
MAX(updated_at) 一次性回填，避免上线后列表顺序全变。
"""

from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_master_data_materials"
        ADD COLUMN IF NOT EXISTS "bom_updated_at" TIMESTAMPTZ NULL;

        UPDATE "apps_master_data_materials" m
        SET "bom_updated_at" = g.max_updated_at
        FROM (
            SELECT material_id, MAX(updated_at) AS max_updated_at
            FROM "apps_master_data_bom"
            WHERE deleted_at IS NULL
            GROUP BY material_id
        ) g
        WHERE m.id = g.material_id;
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_master_data_materials"
        DROP COLUMN IF EXISTS "bom_updated_at";
    """

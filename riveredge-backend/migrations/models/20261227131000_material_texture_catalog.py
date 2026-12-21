"""spec 453：材质档案表 + 物料材质档案引用。

新建 apps_master_data_material_textures（编码 + 显示名，租户内编码唯一、软删除可复用）；
物料表新增 texture_ref_id 引用列（无数据库级外键约束，级联改名由
material_texture_service 在应用层完成，与既有跨模型引用写法一致）。

存量 texture 自由文本不做自动合并/迁移：同名异义风险无法机器判定，
保留原文本（texture_ref_id 为空），由用户在材质档案中建档后逐条重新选择。
"""

from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        CREATE TABLE IF NOT EXISTS "apps_master_data_material_textures" (
            "id" SERIAL PRIMARY KEY,
            "uuid" VARCHAR(36) NOT NULL DEFAULT gen_random_uuid()::text,
            "tenant_id" INT,
            "code" VARCHAR(50) NOT NULL,
            "name" VARCHAR(100) NOT NULL,
            "is_active" BOOL NOT NULL DEFAULT TRUE,
            "sort_order" INT NOT NULL DEFAULT 0,
            "description" VARCHAR(500),
            "created_by" INT,
            "created_by_name" VARCHAR(100),
            "updated_by" INT,
            "updated_by_name" VARCHAR(100),
            "created_at" TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            "updated_at" TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            "deleted_at" TIMESTAMPTZ
        );
        CREATE INDEX IF NOT EXISTS "idx_md_textures_tenant"
            ON "apps_master_data_material_textures" ("tenant_id");
        CREATE INDEX IF NOT EXISTS "idx_md_textures_code"
            ON "apps_master_data_material_textures" ("code");
        CREATE INDEX IF NOT EXISTS "idx_md_textures_active"
            ON "apps_master_data_material_textures" ("is_active");
        CREATE UNIQUE INDEX IF NOT EXISTS "uidx_md_textures_tenant_code"
            ON "apps_master_data_material_textures" ("tenant_id", "code")
            WHERE "deleted_at" IS NULL;

        ALTER TABLE "apps_master_data_materials"
        ADD COLUMN IF NOT EXISTS "texture_ref_id" INT NULL;
        CREATE INDEX IF NOT EXISTS "idx_md_materials_texture_ref"
            ON "apps_master_data_materials" ("texture_ref_id");
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_master_data_materials"
        DROP COLUMN IF EXISTS "texture_ref_id";
        DROP TABLE IF EXISTS "apps_master_data_material_textures";
    """

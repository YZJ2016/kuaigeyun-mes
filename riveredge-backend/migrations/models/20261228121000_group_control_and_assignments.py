"""spec 526：组织集团管控策略与通用分配关系底座。

存量主组织保持 normal/none，不因已有子组织自动获得集团管控权；已有父子关系
仅用于推导子公司类型。集团分配关系表为平台级关系底座，不复制业务记录。
"""

from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "infra_tenants"
            ADD COLUMN IF NOT EXISTS "organization_type" VARCHAR(20) NOT NULL DEFAULT 'normal',
            ADD COLUMN IF NOT EXISTS "group_control_policy" VARCHAR(20) NOT NULL DEFAULT 'none';

        UPDATE "infra_tenants"
        SET "organization_type" = 'subsidiary'
        WHERE "parent_tenant_id" IS NOT NULL OR "is_subtenant" = TRUE;

        UPDATE "infra_tenants"
        SET "group_control_policy" = 'none'
        WHERE "organization_type" <> 'group';

        ALTER TABLE "infra_tenants"
            ADD CONSTRAINT "ck_infra_tenants_group_policy_combo"
            CHECK (
                ("organization_type" = 'normal' AND "group_control_policy" = 'none')
                OR ("organization_type" = 'subsidiary' AND "group_control_policy" = 'none')
                OR ("organization_type" = 'group' AND "group_control_policy" IN ('operating', 'controlling'))
            );

        CREATE INDEX IF NOT EXISTS "idx_infra_tenants_organization_type"
            ON "infra_tenants" ("organization_type");
        CREATE INDEX IF NOT EXISTS "idx_infra_tenants_group_control_policy"
            ON "infra_tenants" ("group_control_policy");

        CREATE TABLE IF NOT EXISTS "infra_group_assignment_relations" (
            "id" SERIAL NOT NULL PRIMARY KEY,
            "uuid" VARCHAR(36) NOT NULL UNIQUE,
            "tenant_id" INT,
            "object_type" VARCHAR(50) NOT NULL,
            "source_tenant_id" INT NOT NULL,
            "source_record_id" INT NOT NULL,
            "source_record_uuid" VARCHAR(36) NOT NULL,
            "source_record_code" VARCHAR(100) NOT NULL,
            "target_tenant_id" INT NOT NULL,
            "target_record_id" INT NOT NULL,
            "target_record_uuid" VARCHAR(36) NOT NULL,
            "status" VARCHAR(20) NOT NULL DEFAULT 'active',
            "locked_fields" JSONB NOT NULL DEFAULT '[]'::jsonb,
            "created_by" INT,
            "created_by_name" VARCHAR(100),
            "updated_by" INT,
            "updated_by_name" VARCHAR(100),
            "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            "updated_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE UNIQUE INDEX IF NOT EXISTS "uidx_group_assignment_source_target"
            ON "infra_group_assignment_relations" (
                "object_type", "source_tenant_id", "source_record_id", "target_tenant_id"
            );
        CREATE INDEX IF NOT EXISTS "idx_group_assignment_source_object"
            ON "infra_group_assignment_relations" ("object_type", "source_tenant_id");
        CREATE INDEX IF NOT EXISTS "idx_group_assignment_target_object"
            ON "infra_group_assignment_relations" ("object_type", "target_tenant_id");
        CREATE INDEX IF NOT EXISTS "idx_group_assignment_status"
            ON "infra_group_assignment_relations" ("status");
        CREATE INDEX IF NOT EXISTS "idx_group_assignment_target_record"
            ON "infra_group_assignment_relations" (
                "target_tenant_id", "object_type", "target_record_id"
            );
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        DROP TABLE IF EXISTS "infra_group_assignment_relations";

        DROP INDEX IF EXISTS "idx_infra_tenants_group_control_policy";
        DROP INDEX IF EXISTS "idx_infra_tenants_organization_type";
        ALTER TABLE "infra_tenants"
            DROP CONSTRAINT IF EXISTS "ck_infra_tenants_group_policy_combo",
            DROP COLUMN IF EXISTS "group_control_policy",
            DROP COLUMN IF EXISTS "organization_type";
    """

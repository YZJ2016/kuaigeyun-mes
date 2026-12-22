"""备件入库头行表与存量租户编码规则。"""

from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True

_RULE_CODE = "spare_part_receipt_code"


def _rule_components_json() -> str:
    return (
        '[{"type":"fixed_text","order":0,"text":"BJRK"},'
        '{"type":"date","order":1,"format_type":"preset","preset_format":"YYYYMMDD"},'
        '{"type":"auto_counter","order":2,"digits":4,"fixed_width":true,'
        '"reset_cycle":"daily","initial_value":1}]'
    )


async def upgrade(db: BaseDBAsyncClient) -> str:
    components = _rule_components_json()
    return f"""
        CREATE TABLE IF NOT EXISTS "apps_kuaizhizao_spare_part_receipts" (
            "id" SERIAL NOT NULL PRIMARY KEY,
            "uuid" VARCHAR(36) NOT NULL UNIQUE,
            "tenant_id" INT NOT NULL,
            "receipt_no" VARCHAR(64) NOT NULL,
            "receipt_date" DATE,
            "supplier_name" VARCHAR(200),
            "reference_no" VARCHAR(100),
            "remark" TEXT,
            "created_by" INT,
            "created_by_name" VARCHAR(100),
            "updated_by" INT,
            "updated_by_name" VARCHAR(100),
            "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            "updated_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            "deleted_at" TIMESTAMPTZ
        );
        CREATE UNIQUE INDEX IF NOT EXISTS "idx_spare_part_receipt_tenant_no"
            ON "apps_kuaizhizao_spare_part_receipts" ("tenant_id", "receipt_no");
        CREATE INDEX IF NOT EXISTS "idx_spare_part_receipt_tenant_date"
            ON "apps_kuaizhizao_spare_part_receipts" ("tenant_id", "receipt_date");

        CREATE TABLE IF NOT EXISTS "apps_kuaizhizao_spare_part_receipt_lines" (
            "id" SERIAL NOT NULL PRIMARY KEY,
            "uuid" VARCHAR(36) NOT NULL UNIQUE,
            "tenant_id" INT NOT NULL,
            "receipt_id" INT NOT NULL REFERENCES "apps_kuaizhizao_spare_part_receipts" ("id") ON DELETE CASCADE,
            "line_no" INT NOT NULL DEFAULT 1,
            "spare_part_id" INT NOT NULL,
            "spare_part_uuid" VARCHAR(36),
            "part_no" VARCHAR(100),
            "part_name" VARCHAR(200),
            "quantity" INT NOT NULL DEFAULT 1,
            "warehouse_location" VARCHAR(100) DEFAULT '默认库位',
            "unit" VARCHAR(20),
            "remark" TEXT,
            "created_by" INT,
            "created_by_name" VARCHAR(100),
            "updated_by" INT,
            "updated_by_name" VARCHAR(100),
            "created_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            "updated_at" TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            "deleted_at" TIMESTAMPTZ
        );
        CREATE INDEX IF NOT EXISTS "idx_spare_part_receipt_line_receipt"
            ON "apps_kuaizhizao_spare_part_receipt_lines" ("tenant_id", "receipt_id");
        CREATE INDEX IF NOT EXISTS "idx_spare_part_receipt_line_part"
            ON "apps_kuaizhizao_spare_part_receipt_lines" ("tenant_id", "spare_part_id");

        INSERT INTO "core_code_rules" (
            "uuid", "tenant_id", "name", "code", "rule_components", "description",
            "seq_start", "seq_step", "seq_reset_rule", "is_system", "is_active",
            "allow_manual_edit", "created_at", "updated_at"
        )
        SELECT
            gen_random_uuid()::text,
            t."tenant_id",
            '备件入库编码规则',
            '{_RULE_CODE}',
            '{components}'::jsonb,
            '备件入库编码规则，格式：BJRK + 日期（YYYYMMDD）+ 4位序号，每日重置',
            1, 1, 'daily', TRUE, TRUE, TRUE, NOW(), NOW()
        FROM (
            SELECT DISTINCT "tenant_id"
            FROM "core_code_rules"
            WHERE "tenant_id" IS NOT NULL AND "deleted_at" IS NULL
        ) t
        WHERE NOT EXISTS (
            SELECT 1 FROM "core_code_rules" r
            WHERE r."tenant_id" = t."tenant_id"
              AND r."code" = '{_RULE_CODE}'
              AND r."deleted_at" IS NULL
        );
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return f"""
        DELETE FROM "core_code_rules"
        WHERE "code" = '{_RULE_CODE}'
          AND "is_system" = TRUE
          AND "deleted_at" IS NULL;
        DROP TABLE IF EXISTS "apps_kuaizhizao_spare_part_receipt_lines";
        DROP TABLE IF EXISTS "apps_kuaizhizao_spare_part_receipts";
    """

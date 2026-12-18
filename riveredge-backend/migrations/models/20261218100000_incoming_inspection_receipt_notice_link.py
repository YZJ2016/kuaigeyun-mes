"""来料检验单：增加收货通知单关联字段与索引（Spec 327）。"""

from tortoise import BaseDBAsyncClient


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_kuaizhizao_incoming_inspections"
        ADD COLUMN IF NOT EXISTS "receipt_notice_id" INT NULL;
        ALTER TABLE "apps_kuaizhizao_incoming_inspections"
        ADD COLUMN IF NOT EXISTS "receipt_notice_code" VARCHAR(50) NULL;
        CREATE INDEX IF NOT EXISTS "idx_iqc_tenant_receipt_notice_id"
        ON "apps_kuaizhizao_incoming_inspections" ("tenant_id", "receipt_notice_id");
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        DROP INDEX IF EXISTS "idx_iqc_tenant_receipt_notice_id";
        ALTER TABLE "apps_kuaizhizao_incoming_inspections" DROP COLUMN IF EXISTS "receipt_notice_code";
        ALTER TABLE "apps_kuaizhizao_incoming_inspections" DROP COLUMN IF EXISTS "receipt_notice_id";
    """

"""消息记录幂等键：审批完成通知使用既有消息表作事务性 outbox。"""

from tortoise import BaseDBAsyncClient


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "core_message_logs"
        ADD COLUMN IF NOT EXISTS "dedupe_key" VARCHAR(200);
        CREATE UNIQUE INDEX IF NOT EXISTS "uidx_core_message_logs_tenant_dedupe_key"
        ON "core_message_logs" ("tenant_id", "dedupe_key")
        WHERE "dedupe_key" IS NOT NULL AND "deleted_at" IS NULL;
        COMMENT ON COLUMN "core_message_logs"."dedupe_key" IS '幂等键（同事务 outbox 去重）';
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        DROP INDEX IF EXISTS "uidx_core_message_logs_tenant_dedupe_key";
        ALTER TABLE "core_message_logs" DROP COLUMN IF EXISTS "dedupe_key";
    """

"""采购入库明细：持久化来源来料检验单ID，并回填单一来源历史明细。"""

from tortoise import BaseDBAsyncClient


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_kuaizhizao_purchase_receipt_items"
        ADD COLUMN IF NOT EXISTS "incoming_inspection_id" INT NULL;
        CREATE INDEX IF NOT EXISTS "idx_kzz_pr_item_incoming_inspection"
        ON "apps_kuaizhizao_purchase_receipt_items" ("incoming_inspection_id");

        UPDATE "apps_kuaizhizao_purchase_receipt_items" pri
        SET "incoming_inspection_id" = rel."source_id"
        FROM (
            SELECT tenant_id, target_id, MIN(source_id) AS source_id
            FROM "apps_kuaizhizao_document_relations"
            WHERE source_type = 'incoming_inspection'
              AND target_type = 'purchase_receipt'
              AND relation_type = 'source'
              AND relation_mode = 'push'
            GROUP BY tenant_id, target_id
            HAVING COUNT(DISTINCT source_id) = 1
        ) rel,
        "apps_kuaizhizao_purchase_receipts" pr
        WHERE pri."receipt_id" = pr."id"
          AND pri."tenant_id" = pr."tenant_id"
          AND rel."target_id" = pr."id"
          AND rel."tenant_id" = pr."tenant_id"
          AND pri."incoming_inspection_id" IS NULL;
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        DROP INDEX IF EXISTS "idx_kzz_pr_item_incoming_inspection";
        ALTER TABLE "apps_kuaizhizao_purchase_receipt_items"
        DROP COLUMN IF EXISTS "incoming_inspection_id";
    """

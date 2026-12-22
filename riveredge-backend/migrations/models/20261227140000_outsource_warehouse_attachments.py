"""委外收货、退料、退货单：附件列表字段（Spec 482）。"""

from tortoise import BaseDBAsyncClient


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_kuaizhizao_outsource_material_receipts"
        ADD COLUMN IF NOT EXISTS "attachments" JSONB NULL;
        ALTER TABLE "apps_kuaizhizao_outsource_material_returns"
        ADD COLUMN IF NOT EXISTS "attachments" JSONB NULL;
        ALTER TABLE "apps_kuaizhizao_outsource_product_returns"
        ADD COLUMN IF NOT EXISTS "attachments" JSONB NULL;
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_kuaizhizao_outsource_product_returns" DROP COLUMN IF EXISTS "attachments";
        ALTER TABLE "apps_kuaizhizao_outsource_material_returns" DROP COLUMN IF EXISTS "attachments";
        ALTER TABLE "apps_kuaizhizao_outsource_material_receipts" DROP COLUMN IF EXISTS "attachments";
    """

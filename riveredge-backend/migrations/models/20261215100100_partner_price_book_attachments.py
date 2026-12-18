"""客户/供应商价格本附件列（最多5个，上传或引用物料图片/图纸）。"""

from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_master_data_partner_price_books"
            ADD COLUMN IF NOT EXISTS "attachments" JSONB;
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_master_data_partner_price_books"
            DROP COLUMN IF EXISTS "attachments";
    """

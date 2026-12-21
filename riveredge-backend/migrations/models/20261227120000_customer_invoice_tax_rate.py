"""spec 391：客户开票资料增加开票税率（invoice_tax_rate）。"""

from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_master_data_customers"
        ADD COLUMN IF NOT EXISTS "invoice_tax_rate" NUMERIC(6, 4) NULL;
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_master_data_customers"
        DROP COLUMN IF EXISTS "invoice_tax_rate";
    """

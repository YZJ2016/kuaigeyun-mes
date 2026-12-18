"""采购发票增加付款账期和付款到期日。历史发票不回算。应付到期日允许为空，以便发票未填到期日时不另写日期。"""

from tortoise import BaseDBAsyncClient


RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    await db.execute_script(
        """
        ALTER TABLE "apps_kuaicaiwu_purchase_invoices"
        ADD COLUMN IF NOT EXISTS "payment_terms_days" INT,
        ADD COLUMN IF NOT EXISTS "payment_due_date" DATE;
        COMMENT ON COLUMN "apps_kuaicaiwu_purchase_invoices"."payment_terms_days" IS '付款账期（天）';
        COMMENT ON COLUMN "apps_kuaicaiwu_purchase_invoices"."payment_due_date" IS '付款到期日';
        ALTER TABLE "apps_kuaicaiwu_payables" ALTER COLUMN "due_date" DROP NOT NULL;
        """
    )
    return "ok"


async def downgrade(db: BaseDBAsyncClient) -> str:
    await db.execute_script(
        """
        ALTER TABLE "apps_kuaicaiwu_purchase_invoices"
        DROP COLUMN IF EXISTS "payment_due_date",
        DROP COLUMN IF EXISTS "payment_terms_days";
        """
    )
    return "ok"

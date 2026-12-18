"""付款申请、其他费用支出：打印按钮成功次数。"""

from tortoise import BaseDBAsyncClient


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_kuaizhizao_payment_applications"
        ADD COLUMN IF NOT EXISTS "print_count" INT NOT NULL DEFAULT 0;
        ALTER TABLE "apps_kuaicaiwu_other_expenses"
        ADD COLUMN IF NOT EXISTS "print_count" INT NOT NULL DEFAULT 0;
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_kuaizhizao_payment_applications" DROP COLUMN IF EXISTS "print_count";
        ALTER TABLE "apps_kuaicaiwu_other_expenses" DROP COLUMN IF EXISTS "print_count";
    """

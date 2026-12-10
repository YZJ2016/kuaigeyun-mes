"""对账行六列金额允许为空。

单据金额、本次对账、未对金额、可开票、借方、贷方与模型 null=True 对齐。
只去掉 NOT NULL。不把已有的 0 改成空，不加开票日期。
回退时恢复这六列为非空，不把空值写成 0。已有空值时回退会失败。
"""

from tortoise import BaseDBAsyncClient


RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_kuaicaiwu_partner_statement_lines"
            ALTER COLUMN "doc_amount" DROP NOT NULL,
            ALTER COLUMN "statement_amount" DROP NOT NULL,
            ALTER COLUMN "remaining_amount" DROP NOT NULL,
            ALTER COLUMN "invoiceable_amount" DROP NOT NULL,
            ALTER COLUMN "debit" DROP NOT NULL,
            ALTER COLUMN "credit" DROP NOT NULL;
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_kuaicaiwu_partner_statement_lines"
            ALTER COLUMN "doc_amount" SET NOT NULL,
            ALTER COLUMN "statement_amount" SET NOT NULL,
            ALTER COLUMN "remaining_amount" SET NOT NULL,
            ALTER COLUMN "invoiceable_amount" SET NOT NULL,
            ALTER COLUMN "debit" SET NOT NULL,
            ALTER COLUMN "credit" SET NOT NULL;
    """

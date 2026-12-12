"""生产领料单新增独立领料业务日字段。

仅加列，不回填历史数据：历史单据无法证明真实业务日，保持空值，
打印按契约落制单/表头日期 picking_time。
"""

from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_kuaizhizao_production_pickings"
        ADD COLUMN IF NOT EXISTS "picking_date" DATE;
        COMMENT ON COLUMN "apps_kuaizhizao_production_pickings"."picking_date" IS '领料业务日（独立字段；空则打印落制单日期）';
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_kuaizhizao_production_pickings"
        DROP COLUMN IF EXISTS "picking_date";
    """

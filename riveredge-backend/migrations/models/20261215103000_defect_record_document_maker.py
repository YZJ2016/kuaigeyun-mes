"""不合格品记录增加制单人与制单日期。

仅加列，不回填历史数据。检验建单之后的新记录写入这两个业务字段；
创建人与创建时间仍是实际保存人和系统时间。
"""

from tortoise import BaseDBAsyncClient


RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_kuaizhizao_defect_records"
        ADD COLUMN IF NOT EXISTS "document_by" INT,
        ADD COLUMN IF NOT EXISTS "document_by_name" VARCHAR(100),
        ADD COLUMN IF NOT EXISTS "document_date" DATE;
        COMMENT ON COLUMN "apps_kuaizhizao_defect_records"."document_by" IS '制单人ID（检验建不合格记录时指定，与创建人审计字段分开）';
        COMMENT ON COLUMN "apps_kuaizhizao_defect_records"."document_by_name" IS '制单人姓名';
        COMMENT ON COLUMN "apps_kuaizhizao_defect_records"."document_date" IS '制单日期（站点日历日）';
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_kuaizhizao_defect_records"
        DROP COLUMN IF EXISTS "document_date",
        DROP COLUMN IF EXISTS "document_by_name",
        DROP COLUMN IF EXISTS "document_by";
    """

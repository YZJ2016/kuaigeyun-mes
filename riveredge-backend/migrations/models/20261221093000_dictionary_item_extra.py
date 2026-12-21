"""字典项：业务扩展数据列（收支类别默认会计科目等）。"""

from tortoise import BaseDBAsyncClient


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "core_dictionary_items"
        ADD COLUMN IF NOT EXISTS "extra" JSONB;
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "core_dictionary_items" DROP COLUMN IF EXISTS "extra";
    """

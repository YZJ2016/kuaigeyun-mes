"""数据集补充用户级数据范围元数据（spec 221）。

data_domain 声明数据域（数据范围资源键），data_scope_field 声明结果集中
承载归属人用户 id 的列名；两列均可空，未声明的数据集维持仅租户隔离。
"""

from tortoise import BaseDBAsyncClient


RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "core_datasets"
            ADD COLUMN "data_domain" VARCHAR(100),
            ADD COLUMN "data_scope_field" VARCHAR(64);
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "core_datasets"
            DROP COLUMN "data_domain",
            DROP COLUMN "data_scope_field";
    """

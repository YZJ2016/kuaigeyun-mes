"""spec 373：付款申请采购员姓名快照 '[object Object]' 按采购员编号写回。

前端曾把采购员选项对象序列化成 '[object Object]' 存进 buyer_name。
只对精确等于该值、且 buyer_id 能在本租户 core_users 里找到人的行写回
姓名（full_name 优先，空则 username）；编号对不上的行不动。
"""

from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        UPDATE "apps_kuaizhizao_payment_applications" d
        SET "buyer_name" = COALESCE(NULLIF(BTRIM(u."full_name"), ''), u."username")
        FROM "core_users" u
        WHERE d."buyer_name" = '[object Object]'
          AND d."buyer_id" IS NOT NULL
          AND d."buyer_id" = u."id"
          AND d."tenant_id" = u."tenant_id";
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    # 数据修复不可还原原错误文本来源
    return """
SELECT 1;
    """

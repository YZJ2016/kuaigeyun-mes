"""销售订单明细客户订单号显式标记。

历史行号原本就是表头同步快照，无法反推用户是否显式填写；存量行统一按继承处理，
新增/编辑后通过本标记区分，禁止用“行值等于表头”猜测。
"""

from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE apps_kuaizhizao_sales_order_items
            ADD COLUMN IF NOT EXISTS customer_order_no_is_explicit BOOLEAN NOT NULL DEFAULT FALSE;
        COMMENT ON COLUMN apps_kuaizhizao_sales_order_items.customer_order_no_is_explicit IS '客户订单号是否行显式填写';
        COMMENT ON COLUMN apps_kuaizhizao_sales_order_items.customer_order_no IS '客户订单号（行显式值或表头继承快照）';
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE apps_kuaizhizao_sales_order_items
            DROP COLUMN IF EXISTS customer_order_no_is_explicit;
        COMMENT ON COLUMN apps_kuaizhizao_sales_order_items.customer_order_no IS '客户订单号（与表头同步快照）';
    """

"""需求计算来源名称快照。

列表来源名称读计算单上的 source_label，不再在列表接口里按来源去查客户。
销售订单、销售预测写入当时的客户名；需求计划写入需求名称。没有快照的名称留空。
存量按同一规则从需求单已有快照回填一次。
"""

from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
ALTER TABLE "apps_kuaizhizao_demand_computations"
    ADD COLUMN IF NOT EXISTS "source_label" VARCHAR(200);

COMMENT ON COLUMN "apps_kuaizhizao_demand_computations"."source_label"
    IS '来源名称快照：销售订单/预测为客户名，需求计划为需求名称';

UPDATE "apps_kuaizhizao_demand_computations" AS c
SET "source_label" = CASE
    WHEN c."demand_type" IN ('sales_order', 'sales_forecast') THEN NULLIF(BTRIM(d."customer_name"), '')
    WHEN c."demand_type" = 'demand_plan' THEN NULLIF(BTRIM(d."demand_name"), '')
    ELSE NULL
END
FROM "apps_kuaizhizao_demands" AS d
WHERE d."tenant_id" = c."tenant_id"
  AND d."id" = c."demand_id"
  AND d."deleted_at" IS NULL
  AND (c."source_label" IS NULL OR BTRIM(c."source_label") = '');
"""


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
ALTER TABLE "apps_kuaizhizao_demand_computations"
    DROP COLUMN IF EXISTS "source_label";
"""

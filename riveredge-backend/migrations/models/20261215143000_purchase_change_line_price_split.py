"""采购变更行保存不含税金额、税额、价税合计。

已有行按来源采购订单价类和行上数量、录入单价、税率回填，拆分与建单同一函数。
回填金额小数位用默认 2 位；之后保存按租户金额精度重算。
"""

from decimal import Decimal

from tortoise import BaseDBAsyncClient

from apps.kuaizhizao.utils.document_line_amounts import calc_document_line_amounts

RUN_IN_TRANSACTION = True


def _money(value) -> str | None:
    if value is None:
        return None
    return str(Decimal(str(value)))


async def upgrade(db: BaseDBAsyncClient) -> str:
    await db.execute_script(
        """
        ALTER TABLE "apps_kuaizhizao_purchase_order_change_items"
        ADD COLUMN IF NOT EXISTS "before_excl_amount" DECIMAL(16,4),
        ADD COLUMN IF NOT EXISTS "before_tax_amount" DECIMAL(16,4),
        ADD COLUMN IF NOT EXISTS "before_incl_amount" DECIMAL(16,4),
        ADD COLUMN IF NOT EXISTS "after_excl_amount" DECIMAL(16,4),
        ADD COLUMN IF NOT EXISTS "after_tax_amount" DECIMAL(16,4),
        ADD COLUMN IF NOT EXISTS "after_incl_amount" DECIMAL(16,4);
        COMMENT ON COLUMN "apps_kuaizhizao_purchase_order_change_items"."before_excl_amount" IS '变更前不含税金额';
        COMMENT ON COLUMN "apps_kuaizhizao_purchase_order_change_items"."before_tax_amount" IS '变更前税额';
        COMMENT ON COLUMN "apps_kuaizhizao_purchase_order_change_items"."before_incl_amount" IS '变更前价税合计';
        COMMENT ON COLUMN "apps_kuaizhizao_purchase_order_change_items"."after_excl_amount" IS '变更后不含税金额';
        COMMENT ON COLUMN "apps_kuaizhizao_purchase_order_change_items"."after_tax_amount" IS '变更后税额';
        COMMENT ON COLUMN "apps_kuaizhizao_purchase_order_change_items"."after_incl_amount" IS '变更后价税合计';
        """
    )
    item_rows = await db.execute_query_dict(
        """
        SELECT
            i."id",
            i."tenant_id",
            i."before_quantity",
            i."after_quantity",
            i."before_unit_price",
            i."after_unit_price",
            i."before_tax_rate",
            i."after_tax_rate",
            COALESCE(o."price_type", 'tax_exclusive') AS price_type
        FROM "apps_kuaizhizao_purchase_order_change_items" AS i
        JOIN "apps_kuaizhizao_purchase_order_change_orders" AS c
          ON c."id" = i."change_order_id" AND c."tenant_id" = i."tenant_id"
        LEFT JOIN "apps_kuaizhizao_purchase_orders" AS o
          ON o."id" = c."source_order_id" AND o."tenant_id" = c."tenant_id"
        WHERE i."before_excl_amount" IS NULL;
        """
    )
    for row in item_rows:
        places = 2
        price_type = str(row.get("price_type") or "tax_exclusive")
        values = []
        for prefix in ("before", "after"):
            excl, tax_amt, incl = calc_document_line_amounts(
                row.get(f"{prefix}_quantity") or 0,
                row.get(f"{prefix}_unit_price") or 0,
                row.get(f"{prefix}_tax_rate") or 0,
                price_type,
                places,
            )
            values.extend([_money(excl), _money(tax_amt), _money(incl)])
        values.append(row["id"])
        await db.execute_query(
            """
            UPDATE "apps_kuaizhizao_purchase_order_change_items"
            SET "before_excl_amount" = $1,
                "before_tax_amount" = $2,
                "before_incl_amount" = $3,
                "after_excl_amount" = $4,
                "after_tax_amount" = $5,
                "after_incl_amount" = $6
            WHERE "id" = $7;
            """,
            values,
        )
    return "SELECT 1;"


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_kuaizhizao_purchase_order_change_items"
        DROP COLUMN IF EXISTS "after_incl_amount",
        DROP COLUMN IF EXISTS "after_tax_amount",
        DROP COLUMN IF EXISTS "after_excl_amount",
        DROP COLUMN IF EXISTS "before_incl_amount",
        DROP COLUMN IF EXISTS "before_tax_amount",
        DROP COLUMN IF EXISTS "before_excl_amount";
    """

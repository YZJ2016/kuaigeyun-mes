"""采购发票与销项发票增加币种。历史行按唯一源单币种回填，否则写 CNY，不留空。"""

from tortoise import BaseDBAsyncClient


RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_kuaicaiwu_purchase_invoices"
        ADD COLUMN IF NOT EXISTS "currency" VARCHAR(10);
        COMMENT ON COLUMN "apps_kuaicaiwu_purchase_invoices"."currency" IS '币种';

        ALTER TABLE "apps_kuaicaiwu_invoices"
        ADD COLUMN IF NOT EXISTS "currency" VARCHAR(10);
        COMMENT ON COLUMN "apps_kuaicaiwu_invoices"."currency" IS '币种';

        WITH purchase_sources AS (
            SELECT pi.id AS invoice_id, NULLIF(BTRIM(po.currency), '') AS currency
            FROM apps_kuaicaiwu_purchase_invoices pi
            JOIN apps_kuaizhizao_purchase_orders po
              ON po.id = pi.purchase_order_id
             AND po.tenant_id = pi.tenant_id
             AND po.deleted_at IS NULL
            WHERE pi.purchase_order_id IS NOT NULL

            UNION ALL
            SELECT pi.id, NULLIF(BTRIM(pr.currency), '')
            FROM apps_kuaicaiwu_purchase_invoices pi
            JOIN apps_kuaicaiwu_payables p
              ON p.id = pi.payable_id
             AND p.tenant_id = pi.tenant_id
             AND p.deleted_at IS NULL
            JOIN apps_kuaizhizao_purchase_receipts pr
              ON pr.id = p.source_id
             AND pr.tenant_id = pi.tenant_id
             AND pr.deleted_at IS NULL
            WHERE pi.payable_id IS NOT NULL
              AND p.source_type IN ('采购入库', 'purchase_receipt', 'PurchaseReceipt')

            UNION ALL
            SELECT pi.id, NULLIF(BTRIM(owo.currency), '')
            FROM apps_kuaicaiwu_purchase_invoices pi
            JOIN apps_kuaicaiwu_payables p
              ON p.id = pi.payable_id
             AND p.tenant_id = pi.tenant_id
             AND p.deleted_at IS NULL
            JOIN apps_kuaizhizao_outsource_material_receipts omr
              ON omr.id = p.source_id
             AND omr.tenant_id = pi.tenant_id
             AND omr.deleted_at IS NULL
            JOIN apps_kuaizhizao_outsource_work_orders owo
              ON owo.id = omr.outsource_work_order_id
             AND owo.tenant_id = pi.tenant_id
             AND owo.deleted_at IS NULL
            WHERE pi.payable_id IS NOT NULL
              AND p.source_type = '委外收货'

            UNION ALL
            SELECT pi.id, NULLIF(BTRIM(oo.currency), '')
            FROM apps_kuaicaiwu_purchase_invoices pi
            JOIN apps_kuaicaiwu_payables p
              ON p.id = pi.payable_id
             AND p.tenant_id = pi.tenant_id
             AND p.deleted_at IS NULL
            JOIN apps_kuaizhizao_outsource_order_receipts oor
              ON oor.id = p.source_id
             AND oor.tenant_id = pi.tenant_id
             AND oor.deleted_at IS NULL
            JOIN apps_kuaizhizao_outsource_orders oo
              ON oo.id = oor.outsource_order_id
             AND oo.tenant_id = pi.tenant_id
             AND oo.deleted_at IS NULL
            WHERE pi.payable_id IS NOT NULL
              AND p.source_type = '工序委外收货'

            UNION ALL
            SELECT pii.purchase_invoice_id, NULLIF(BTRIM(pr.currency), '')
            FROM apps_kuaicaiwu_purchase_invoice_items pii
            JOIN apps_kuaizhizao_purchase_receipts pr
              ON pr.id = pii.source_doc_id
             AND pr.tenant_id = pii.tenant_id
             AND pr.deleted_at IS NULL
            WHERE pii.deleted_at IS NULL
              AND pii.source_doc_type = 'purchase_receipt'

            UNION ALL
            SELECT pii.purchase_invoice_id, NULLIF(BTRIM(po.currency), '')
            FROM apps_kuaicaiwu_purchase_invoice_items pii
            JOIN apps_kuaizhizao_purchase_orders po
              ON po.id = pii.source_doc_id
             AND po.tenant_id = pii.tenant_id
             AND po.deleted_at IS NULL
            WHERE pii.deleted_at IS NULL
              AND pii.source_doc_type = 'purchase_order'

            UNION ALL
            SELECT pii.purchase_invoice_id, NULLIF(BTRIM(oo.currency), '')
            FROM apps_kuaicaiwu_purchase_invoice_items pii
            JOIN apps_kuaizhizao_outsource_order_receipts oor
              ON oor.id = pii.source_doc_id
             AND oor.tenant_id = pii.tenant_id
             AND oor.deleted_at IS NULL
            JOIN apps_kuaizhizao_outsource_orders oo
              ON oo.id = oor.outsource_order_id
             AND oo.tenant_id = pii.tenant_id
             AND oo.deleted_at IS NULL
            WHERE pii.deleted_at IS NULL
              AND pii.source_doc_type = 'outsource_order_receipt'

            UNION ALL
            SELECT rel.target_id, NULLIF(BTRIM(po.currency), '')
            FROM apps_kuaizhizao_document_relations rel
            JOIN apps_kuaizhizao_purchase_orders po
              ON po.id = rel.source_id
             AND po.tenant_id = rel.tenant_id
             AND po.deleted_at IS NULL
            WHERE rel.target_type = 'purchase_invoice'
              AND rel.source_type = 'purchase_order'

            UNION ALL
            SELECT rel.target_id, NULLIF(BTRIM(pr.currency), '')
            FROM apps_kuaizhizao_document_relations rel
            JOIN apps_kuaizhizao_purchase_receipts pr
              ON pr.id = rel.source_id
             AND pr.tenant_id = rel.tenant_id
             AND pr.deleted_at IS NULL
            WHERE rel.target_type = 'purchase_invoice'
              AND rel.source_type = 'purchase_receipt'

            UNION ALL
            SELECT rel.target_id, NULLIF(BTRIM(oo.currency), '')
            FROM apps_kuaizhizao_document_relations rel
            JOIN apps_kuaizhizao_outsource_order_receipts oor
              ON oor.id = rel.source_id
             AND oor.tenant_id = rel.tenant_id
             AND oor.deleted_at IS NULL
            JOIN apps_kuaizhizao_outsource_orders oo
              ON oo.id = oor.outsource_order_id
             AND oo.tenant_id = rel.tenant_id
             AND oo.deleted_at IS NULL
            WHERE rel.target_type = 'purchase_invoice'
              AND rel.source_type = 'outsource_order_receipt'

            UNION ALL
            SELECT rel.target_id, src.currency
            FROM apps_kuaizhizao_document_relations rel
            JOIN (
                SELECT p.id AS payable_id, p.tenant_id, NULLIF(BTRIM(pr.currency), '') AS currency
                FROM apps_kuaicaiwu_payables p
                JOIN apps_kuaizhizao_purchase_receipts pr
                  ON pr.id = p.source_id
                 AND pr.tenant_id = p.tenant_id
                 AND pr.deleted_at IS NULL
                WHERE p.deleted_at IS NULL
                  AND p.source_type IN ('采购入库', 'purchase_receipt', 'PurchaseReceipt')
                UNION ALL
                SELECT p.id, p.tenant_id, NULLIF(BTRIM(owo.currency), '')
                FROM apps_kuaicaiwu_payables p
                JOIN apps_kuaizhizao_outsource_material_receipts omr
                  ON omr.id = p.source_id
                 AND omr.tenant_id = p.tenant_id
                 AND omr.deleted_at IS NULL
                JOIN apps_kuaizhizao_outsource_work_orders owo
                  ON owo.id = omr.outsource_work_order_id
                 AND owo.tenant_id = p.tenant_id
                 AND owo.deleted_at IS NULL
                WHERE p.deleted_at IS NULL
                  AND p.source_type = '委外收货'
                UNION ALL
                SELECT p.id, p.tenant_id, NULLIF(BTRIM(oo.currency), '')
                FROM apps_kuaicaiwu_payables p
                JOIN apps_kuaizhizao_outsource_order_receipts oor
                  ON oor.id = p.source_id
                 AND oor.tenant_id = p.tenant_id
                 AND oor.deleted_at IS NULL
                JOIN apps_kuaizhizao_outsource_orders oo
                  ON oo.id = oor.outsource_order_id
                 AND oo.tenant_id = p.tenant_id
                 AND oo.deleted_at IS NULL
                WHERE p.deleted_at IS NULL
                  AND p.source_type = '工序委外收货'
            ) src
              ON src.payable_id = rel.source_id
             AND src.tenant_id = rel.tenant_id
            WHERE rel.target_type = 'purchase_invoice'
              AND rel.source_type IN ('payable', 'Payable')
        ),
        purchase_unique AS (
            SELECT invoice_id, MIN(currency) AS currency
            FROM purchase_sources
            WHERE currency IS NOT NULL
            GROUP BY invoice_id
            HAVING COUNT(DISTINCT currency) = 1
        )
        UPDATE apps_kuaicaiwu_purchase_invoices pi
        SET currency = purchase_unique.currency
        FROM purchase_unique
        WHERE pi.id = purchase_unique.invoice_id
          AND (pi.currency IS NULL OR BTRIM(pi.currency) = '');

        UPDATE apps_kuaicaiwu_purchase_invoices red
        SET currency = orig.currency
        FROM apps_kuaicaiwu_purchase_invoices orig
        WHERE red.original_invoice_id = orig.id
          AND red.tenant_id = orig.tenant_id
          AND orig.currency IS NOT NULL
          AND BTRIM(orig.currency) <> ''
          AND (red.currency IS NULL OR BTRIM(red.currency) = '');

        UPDATE apps_kuaicaiwu_purchase_invoices
        SET currency = 'CNY'
        WHERE currency IS NULL OR BTRIM(currency) = '';

        ALTER TABLE "apps_kuaicaiwu_purchase_invoices"
        ALTER COLUMN "currency" SET DEFAULT 'CNY',
        ALTER COLUMN "currency" SET NOT NULL;

        WITH sales_sources AS (
            SELECT inv.id AS invoice_id, NULLIF(BTRIM(sd.currency_code), '') AS currency
            FROM apps_kuaicaiwu_invoices inv
            JOIN apps_kuaicaiwu_receivables r
              ON r.id = inv.receivable_id
             AND r.tenant_id = inv.tenant_id
             AND r.deleted_at IS NULL
            JOIN apps_kuaizhizao_sales_deliveries sd
              ON sd.id = r.source_id
             AND sd.tenant_id = inv.tenant_id
             AND sd.deleted_at IS NULL
            WHERE inv.receivable_id IS NOT NULL
              AND r.source_type IN ('销售出库', 'sales_delivery', 'SalesDelivery')

            UNION ALL
            SELECT ii.invoice_id, NULLIF(BTRIM(sd.currency_code), '')
            FROM apps_kuaicaiwu_invoice_items ii
            JOIN apps_kuaizhizao_sales_deliveries sd
              ON sd.id = ii.source_doc_id
             AND sd.tenant_id = ii.tenant_id
             AND sd.deleted_at IS NULL
            WHERE ii.deleted_at IS NULL
              AND ii.source_doc_type = 'sales_delivery'

            UNION ALL
            SELECT ii.invoice_id, NULLIF(BTRIM(so.currency_code), '')
            FROM apps_kuaicaiwu_invoice_items ii
            JOIN apps_kuaizhizao_sales_orders so
              ON so.id = ii.source_doc_id
             AND so.tenant_id = ii.tenant_id
             AND so.deleted_at IS NULL
            WHERE ii.deleted_at IS NULL
              AND ii.source_doc_type = 'sales_order'

            UNION ALL
            SELECT rel.target_id, NULLIF(BTRIM(so.currency_code), '')
            FROM apps_kuaizhizao_document_relations rel
            JOIN apps_kuaizhizao_sales_orders so
              ON so.id = rel.source_id
             AND so.tenant_id = rel.tenant_id
             AND so.deleted_at IS NULL
            WHERE rel.target_type = 'sales_invoice'
              AND rel.source_type = 'sales_order'

            UNION ALL
            SELECT rel.target_id, NULLIF(BTRIM(sd.currency_code), '')
            FROM apps_kuaizhizao_document_relations rel
            JOIN apps_kuaizhizao_sales_deliveries sd
              ON sd.id = rel.source_id
             AND sd.tenant_id = rel.tenant_id
             AND sd.deleted_at IS NULL
            WHERE rel.target_type = 'sales_invoice'
              AND rel.source_type = 'sales_delivery'

            UNION ALL
            SELECT rel.target_id, NULLIF(BTRIM(sd.currency_code), '')
            FROM apps_kuaizhizao_document_relations rel
            JOIN apps_kuaicaiwu_receivables r
              ON r.id = rel.source_id
             AND r.tenant_id = rel.tenant_id
             AND r.deleted_at IS NULL
            JOIN apps_kuaizhizao_sales_deliveries sd
              ON sd.id = r.source_id
             AND sd.tenant_id = r.tenant_id
             AND sd.deleted_at IS NULL
            WHERE rel.target_type = 'sales_invoice'
              AND rel.source_type IN ('receivable', 'Receivable')
              AND r.source_type IN ('销售出库', 'sales_delivery', 'SalesDelivery')
        ),
        sales_unique AS (
            SELECT invoice_id, MIN(currency) AS currency
            FROM sales_sources
            WHERE currency IS NOT NULL
            GROUP BY invoice_id
            HAVING COUNT(DISTINCT currency) = 1
        )
        UPDATE apps_kuaicaiwu_invoices inv
        SET currency = sales_unique.currency
        FROM sales_unique
        WHERE inv.id = sales_unique.invoice_id
          AND (inv.currency IS NULL OR BTRIM(inv.currency) = '');

        UPDATE apps_kuaicaiwu_invoices red
        SET currency = orig.currency
        FROM apps_kuaicaiwu_invoices orig
        WHERE red.original_invoice_id = orig.id
          AND red.tenant_id = orig.tenant_id
          AND orig.currency IS NOT NULL
          AND BTRIM(orig.currency) <> ''
          AND (red.currency IS NULL OR BTRIM(red.currency) = '');

        UPDATE apps_kuaicaiwu_invoices
        SET currency = 'CNY'
        WHERE currency IS NULL OR BTRIM(currency) = '';

        ALTER TABLE "apps_kuaicaiwu_invoices"
        ALTER COLUMN "currency" SET DEFAULT 'CNY',
        ALTER COLUMN "currency" SET NOT NULL;
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_kuaicaiwu_purchase_invoices"
        DROP COLUMN IF EXISTS "currency";
        ALTER TABLE "apps_kuaicaiwu_invoices"
        DROP COLUMN IF EXISTS "currency";
    """

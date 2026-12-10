"""核销、往来对账、月结定价保存来源字段快照，并回填仍存在的来源单据。

来源单据已删除的行保持空。税额只复制来源行上已有的列，不按税率重算。
销售出库表头的未税金额和税额复制到对账行不在本文件，见 20261210190000。
"""

from tortoise import BaseDBAsyncClient


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_kuaicaiwu_settlements"
            ADD COLUMN IF NOT EXISTS "source_exchange_rate" NUMERIC(12, 6),
            ADD COLUMN IF NOT EXISTS "department_id" INT,
            ADD COLUMN IF NOT EXISTS "department_name" VARCHAR(200),
            ADD COLUMN IF NOT EXISTS "owner_user_id" INT,
            ADD COLUMN IF NOT EXISTS "owner_user_name" VARCHAR(100),
            ADD COLUMN IF NOT EXISTS "owner_role" VARCHAR(20);

        ALTER TABLE "apps_kuaicaiwu_partner_statements"
            ADD COLUMN IF NOT EXISTS "department_id" INT,
            ADD COLUMN IF NOT EXISTS "department_name" VARCHAR(200),
            ADD COLUMN IF NOT EXISTS "owner_user_id" INT,
            ADD COLUMN IF NOT EXISTS "owner_user_name" VARCHAR(100),
            ADD COLUMN IF NOT EXISTS "owner_role" VARCHAR(20),
            ADD COLUMN IF NOT EXISTS "contract_id" INT,
            ADD COLUMN IF NOT EXISTS "contract_code" VARCHAR(50);

        ALTER TABLE "apps_kuaicaiwu_partner_statement_lines"
            ADD COLUMN IF NOT EXISTS "tax_rate" NUMERIC(6, 2),
            ADD COLUMN IF NOT EXISTS "untaxed_amount" NUMERIC(16, 4),
            ADD COLUMN IF NOT EXISTS "tax_amount" NUMERIC(16, 4);

        ALTER TABLE "apps_kuaicaiwu_price_settlement_lines"
            ADD COLUMN IF NOT EXISTS "tax_rate" NUMERIC(6, 2),
            ADD COLUMN IF NOT EXISTS "price_type" VARCHAR(20);

        UPDATE "apps_kuaicaiwu_settlements" s
        SET source_exchange_rate = d.exchange_rate,
            department_id = d.department_id,
            department_name = NULLIF(btrim(d.department_name), ''),
            owner_user_id = d.salesman_id,
            owner_user_name = NULLIF(btrim(d.salesman_name), ''),
            owner_role = CASE WHEN d.salesman_id IS NOT NULL THEN 'salesman' END
        FROM "apps_kuaicaiwu_receivables" r
        JOIN "apps_kuaizhizao_sales_deliveries" d
          ON d.id = r.source_id
         AND d.tenant_id = r.tenant_id
         AND d.deleted_at IS NULL
        WHERE s.tenant_id = r.tenant_id
          AND s.debit_doc_type = 'Receivable'
          AND s.debit_doc_id = r.id
          AND s.deleted_at IS NULL
          AND r.deleted_at IS NULL
          AND r.source_type IN ('销售出库', 'sales_delivery', 'SalesDelivery');

        UPDATE "apps_kuaicaiwu_settlements" s
        SET source_exchange_rate = d.exchange_rate,
            department_id = d.department_id,
            department_name = NULLIF(btrim(d.department_name), ''),
            owner_user_id = d.salesman_id,
            owner_user_name = NULLIF(btrim(d.salesman_name), ''),
            owner_role = CASE WHEN d.salesman_id IS NOT NULL THEN 'salesman' END
        FROM "apps_kuaicaiwu_receivables" r
        JOIN "apps_kuaizhizao_sales_returns" d
          ON d.id = r.source_id
         AND d.tenant_id = r.tenant_id
         AND d.deleted_at IS NULL
        WHERE s.tenant_id = r.tenant_id
          AND s.debit_doc_type = 'Receivable'
          AND s.debit_doc_id = r.id
          AND s.deleted_at IS NULL
          AND r.deleted_at IS NULL
          AND r.source_type IN ('销售退货', 'sales_return', 'SalesReturn');

        UPDATE "apps_kuaicaiwu_settlements" s
        SET department_id = d.department_id,
            department_name = NULLIF(btrim(d.department_name), '')
        FROM "apps_kuaicaiwu_receivables" r
        JOIN "apps_kuaicaiwu_invoices" d
          ON d.id = r.source_id
         AND d.tenant_id = r.tenant_id
         AND d.deleted_at IS NULL
        WHERE s.tenant_id = r.tenant_id
          AND s.debit_doc_type = 'Receivable'
          AND s.debit_doc_id = r.id
          AND s.deleted_at IS NULL
          AND r.deleted_at IS NULL
          AND r.source_type IN ('SalesInvoice', 'sales_invoice', '销售发票');

        UPDATE "apps_kuaicaiwu_settlements" s
        SET source_exchange_rate = d.exchange_rate,
            department_id = d.department_id,
            department_name = NULLIF(btrim(d.department_name), ''),
            owner_user_id = d.buyer_id,
            owner_user_name = NULLIF(btrim(d.buyer_name), ''),
            owner_role = CASE WHEN d.buyer_id IS NOT NULL THEN 'buyer' END
        FROM "apps_kuaicaiwu_payables" p
        JOIN "apps_kuaizhizao_purchase_receipts" d
          ON d.id = p.source_id
         AND d.tenant_id = p.tenant_id
         AND d.deleted_at IS NULL
        WHERE s.tenant_id = p.tenant_id
          AND s.debit_doc_type = 'Payable'
          AND s.debit_doc_id = p.id
          AND s.deleted_at IS NULL
          AND p.deleted_at IS NULL
          AND p.source_type IN ('采购入库', 'purchase_receipt', 'PurchaseReceipt');

        UPDATE "apps_kuaicaiwu_settlements" s
        SET source_exchange_rate = d.exchange_rate,
            department_id = d.department_id,
            department_name = NULLIF(btrim(d.department_name), ''),
            owner_user_id = d.buyer_id,
            owner_user_name = NULLIF(btrim(d.buyer_name), ''),
            owner_role = CASE WHEN d.buyer_id IS NOT NULL THEN 'buyer' END
        FROM "apps_kuaicaiwu_payables" p
        JOIN "apps_kuaizhizao_purchase_returns" d
          ON d.id = p.source_id
         AND d.tenant_id = p.tenant_id
         AND d.deleted_at IS NULL
        WHERE s.tenant_id = p.tenant_id
          AND s.debit_doc_type = 'Payable'
          AND s.debit_doc_id = p.id
          AND s.deleted_at IS NULL
          AND p.deleted_at IS NULL
          AND p.source_type IN ('采购退货', 'purchase_return', 'PurchaseReturn');

        UPDATE "apps_kuaicaiwu_settlements" s
        SET department_id = d.department_id,
            department_name = NULLIF(btrim(d.department_name), '')
        FROM "apps_kuaicaiwu_payables" p
        JOIN "apps_kuaicaiwu_purchase_invoices" d
          ON d.id = p.source_id
         AND d.tenant_id = p.tenant_id
         AND d.deleted_at IS NULL
        WHERE s.tenant_id = p.tenant_id
          AND s.debit_doc_type = 'Payable'
          AND s.debit_doc_id = p.id
          AND s.deleted_at IS NULL
          AND p.deleted_at IS NULL
          AND p.source_type IN ('PurchaseInvoice', 'purchase_invoice', '采购发票');

        UPDATE "apps_kuaicaiwu_partner_statement_lines" l
        SET tax_rate = i.tax_rate
        FROM "apps_kuaizhizao_sales_delivery_items" i
        JOIN "apps_kuaizhizao_sales_deliveries" d
          ON d.id = i.delivery_id
         AND d.tenant_id = i.tenant_id
         AND d.deleted_at IS NULL
        WHERE l.tenant_id = i.tenant_id
          AND l.source_doc_id = i.delivery_id
          AND l.source_line_id = i.id
          AND l.source_line_id > 0
          AND l.deleted_at IS NULL
          AND i.deleted_at IS NULL
          AND l.source_doc_type IN ('sales_delivery', '销售出库');

        -- 表头未税/税额复制到 source_line_id = 0 的对账行在 20261210190000，排在出库表头回填之后。

        UPDATE "apps_kuaicaiwu_partner_statement_lines" l
        SET tax_rate = i.tax_rate,
            untaxed_amount = i.total_amount,
            tax_amount = i.tax_amount
        FROM "apps_kuaizhizao_purchase_receipt_items" i
        JOIN "apps_kuaizhizao_purchase_receipts" d
          ON d.id = i.receipt_id
         AND d.tenant_id = i.tenant_id
         AND d.deleted_at IS NULL
        WHERE l.tenant_id = i.tenant_id
          AND l.source_doc_id = i.receipt_id
          AND l.source_line_id = i.id
          AND l.source_line_id > 0
          AND l.deleted_at IS NULL
          AND i.deleted_at IS NULL
          AND l.source_doc_type IN ('purchase_receipt', '采购入库');

        UPDATE "apps_kuaicaiwu_partner_statement_lines" l
        SET tax_rate = d.tax_rate,
            untaxed_amount = d.total_amount,
            tax_amount = d.tax_amount
        FROM "apps_kuaizhizao_purchase_receipts" d
        WHERE l.tenant_id = d.tenant_id
          AND l.source_doc_id = d.id
          AND l.source_line_id = 0
          AND l.deleted_at IS NULL
          AND d.deleted_at IS NULL
          AND l.source_doc_type IN ('purchase_receipt', '采购入库');

        WITH delivery_src AS (
            SELECT DISTINCT l.tenant_id, l.statement_id, l.source_doc_id AS delivery_id
            FROM "apps_kuaicaiwu_partner_statement_lines" l
            JOIN "apps_kuaicaiwu_partner_statements" s
              ON s.id = l.statement_id
             AND s.tenant_id = l.tenant_id
             AND s.deleted_at IS NULL
            WHERE l.deleted_at IS NULL
              AND l.source_doc_id > 0
              AND l.source_doc_type IN ('sales_delivery', '销售出库')
        ),
        resolved AS (
            SELECT
                src.tenant_id,
                src.statement_id,
                d.id AS delivery_row_id,
                so.id AS order_row_id,
                so.contract_id,
                NULLIF(btrim(so.contract_code), '') AS contract_code,
                d.department_id,
                NULLIF(btrim(d.department_name), '') AS department_name,
                d.salesman_id,
                NULLIF(btrim(d.salesman_name), '') AS salesman_name
            FROM delivery_src src
            LEFT JOIN "apps_kuaizhizao_sales_deliveries" d
              ON d.id = src.delivery_id
             AND d.tenant_id = src.tenant_id
             AND d.deleted_at IS NULL
            LEFT JOIN "apps_kuaizhizao_sales_orders" so
              ON so.id = d.sales_order_id
             AND so.tenant_id = d.tenant_id
             AND so.deleted_at IS NULL
        ),
        agg AS (
            SELECT
                tenant_id,
                statement_id,
                COUNT(*) AS delivery_count,
                COUNT(delivery_row_id) AS delivery_found,
                COUNT(order_row_id) AS order_found,
                COUNT(contract_id) AS contract_found,
                COUNT(DISTINCT contract_id) AS contract_distinct,
                MIN(contract_id) AS contract_id,
                COUNT(DISTINCT contract_code) AS contract_code_distinct,
                MAX(contract_code) AS contract_code,
                COUNT(department_id) AS dept_found,
                COUNT(DISTINCT department_id) AS dept_distinct,
                MIN(department_id) AS department_id,
                COUNT(DISTINCT department_name) AS dept_name_distinct,
                MAX(department_name) AS department_name,
                COUNT(salesman_id) AS owner_found,
                COUNT(DISTINCT salesman_id) AS owner_distinct,
                MIN(salesman_id) AS owner_user_id,
                COUNT(DISTINCT salesman_name) AS owner_name_distinct,
                MAX(salesman_name) AS owner_user_name
            FROM resolved
            GROUP BY tenant_id, statement_id
        )
        UPDATE "apps_kuaicaiwu_partner_statements" s
        SET contract_id = CASE
                WHEN a.delivery_count > 0
                 AND a.delivery_found = a.delivery_count
                 AND a.order_found = a.delivery_count
                 AND a.contract_found = a.delivery_count
                 AND a.contract_distinct = 1
                THEN a.contract_id
            END,
            contract_code = CASE
                WHEN a.delivery_count > 0
                 AND a.delivery_found = a.delivery_count
                 AND a.order_found = a.delivery_count
                 AND a.contract_found = a.delivery_count
                 AND a.contract_distinct = 1
                 AND a.contract_code_distinct <= 1
                THEN a.contract_code
            END,
            department_id = CASE
                WHEN s.partner_type = 'Customer'
                 AND a.delivery_found = a.delivery_count
                 AND a.dept_found = a.delivery_count
                 AND a.dept_distinct = 1
                THEN a.department_id
            END,
            department_name = CASE
                WHEN s.partner_type = 'Customer'
                 AND a.delivery_found = a.delivery_count
                 AND a.dept_found = a.delivery_count
                 AND a.dept_distinct = 1
                 AND a.dept_name_distinct <= 1
                THEN a.department_name
            END,
            owner_user_id = CASE
                WHEN s.partner_type = 'Customer'
                 AND a.delivery_found = a.delivery_count
                 AND a.owner_found = a.delivery_count
                 AND a.owner_distinct = 1
                THEN a.owner_user_id
            END,
            owner_user_name = CASE
                WHEN s.partner_type = 'Customer'
                 AND a.delivery_found = a.delivery_count
                 AND a.owner_found = a.delivery_count
                 AND a.owner_distinct = 1
                 AND a.owner_name_distinct <= 1
                THEN a.owner_user_name
            END,
            owner_role = CASE
                WHEN s.partner_type = 'Customer'
                 AND a.delivery_found = a.delivery_count
                 AND a.owner_found = a.delivery_count
                 AND a.owner_distinct = 1
                THEN 'salesman'
            END
        FROM agg a
        WHERE s.id = a.statement_id
          AND s.tenant_id = a.tenant_id;

        WITH receipt_src AS (
            SELECT DISTINCT l.tenant_id, l.statement_id, l.source_doc_id AS receipt_id
            FROM "apps_kuaicaiwu_partner_statement_lines" l
            JOIN "apps_kuaicaiwu_partner_statements" s
              ON s.id = l.statement_id
             AND s.tenant_id = l.tenant_id
             AND s.deleted_at IS NULL
            WHERE l.deleted_at IS NULL
              AND l.source_doc_id > 0
              AND s.partner_type <> 'Customer'
              AND l.source_doc_type IN ('purchase_receipt', '采购入库')
        ),
        resolved AS (
            SELECT
                src.tenant_id,
                src.statement_id,
                d.id AS receipt_row_id,
                d.department_id,
                NULLIF(btrim(d.department_name), '') AS department_name,
                d.buyer_id,
                NULLIF(btrim(d.buyer_name), '') AS buyer_name
            FROM receipt_src src
            LEFT JOIN "apps_kuaizhizao_purchase_receipts" d
              ON d.id = src.receipt_id
             AND d.tenant_id = src.tenant_id
             AND d.deleted_at IS NULL
        ),
        agg AS (
            SELECT
                tenant_id,
                statement_id,
                COUNT(*) AS receipt_count,
                COUNT(receipt_row_id) AS receipt_found,
                COUNT(department_id) AS dept_found,
                COUNT(DISTINCT department_id) AS dept_distinct,
                MIN(department_id) AS department_id,
                COUNT(DISTINCT department_name) AS dept_name_distinct,
                MAX(department_name) AS department_name,
                COUNT(buyer_id) AS owner_found,
                COUNT(DISTINCT buyer_id) AS owner_distinct,
                MIN(buyer_id) AS owner_user_id,
                COUNT(DISTINCT buyer_name) AS owner_name_distinct,
                MAX(buyer_name) AS owner_user_name
            FROM resolved
            GROUP BY tenant_id, statement_id
        )
        UPDATE "apps_kuaicaiwu_partner_statements" s
        SET department_id = CASE
                WHEN a.receipt_found = a.receipt_count
                 AND a.dept_found = a.receipt_count
                 AND a.dept_distinct = 1
                THEN a.department_id
            END,
            department_name = CASE
                WHEN a.receipt_found = a.receipt_count
                 AND a.dept_found = a.receipt_count
                 AND a.dept_distinct = 1
                 AND a.dept_name_distinct <= 1
                THEN a.department_name
            END,
            owner_user_id = CASE
                WHEN a.receipt_found = a.receipt_count
                 AND a.owner_found = a.receipt_count
                 AND a.owner_distinct = 1
                THEN a.owner_user_id
            END,
            owner_user_name = CASE
                WHEN a.receipt_found = a.receipt_count
                 AND a.owner_found = a.receipt_count
                 AND a.owner_distinct = 1
                 AND a.owner_name_distinct <= 1
                THEN a.owner_user_name
            END,
            owner_role = CASE
                WHEN a.receipt_found = a.receipt_count
                 AND a.owner_found = a.receipt_count
                 AND a.owner_distinct = 1
                THEN 'buyer'
            END
        FROM agg a
        WHERE s.id = a.statement_id
          AND s.tenant_id = a.tenant_id
          AND s.partner_type <> 'Customer';

        UPDATE "apps_kuaicaiwu_price_settlement_lines" l
        SET tax_rate = i.tax_rate,
            price_type = CASE
                WHEN o.price_type IN ('tax_inclusive', 'tax_exclusive') THEN o.price_type
            END
        FROM "apps_kuaizhizao_sales_order_items" i
        JOIN "apps_kuaizhizao_sales_orders" o
          ON o.id = i.sales_order_id
         AND o.tenant_id = i.tenant_id
         AND o.deleted_at IS NULL
        CROSS JOIN "apps_kuaicaiwu_price_settlement_batches" b
        WHERE b.id = l.batch_id
          AND b.tenant_id = l.tenant_id
          AND b.side = 'sales'
          AND i.id = l.source_line_id
          AND i.tenant_id = l.tenant_id
          AND i.deleted_at IS NULL;

        UPDATE "apps_kuaicaiwu_price_settlement_lines" l
        SET tax_rate = i.tax_rate,
            price_type = CASE
                WHEN o.price_type IN ('tax_inclusive', 'tax_exclusive') THEN o.price_type
            END
        FROM "apps_kuaizhizao_purchase_order_items" i
        JOIN "apps_kuaizhizao_purchase_orders" o
          ON o.id = i.order_id
         AND o.tenant_id = i.tenant_id
         AND o.deleted_at IS NULL
        CROSS JOIN "apps_kuaicaiwu_price_settlement_batches" b
        WHERE b.id = l.batch_id
          AND b.tenant_id = l.tenant_id
          AND b.side = 'purchase'
          AND i.id = l.source_line_id
          AND i.tenant_id = l.tenant_id
          AND i.deleted_at IS NULL;
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        ALTER TABLE "apps_kuaicaiwu_price_settlement_lines"
            DROP COLUMN IF EXISTS "price_type",
            DROP COLUMN IF EXISTS "tax_rate";
        ALTER TABLE "apps_kuaicaiwu_partner_statement_lines"
            DROP COLUMN IF EXISTS "tax_amount",
            DROP COLUMN IF EXISTS "untaxed_amount",
            DROP COLUMN IF EXISTS "tax_rate";
        ALTER TABLE "apps_kuaicaiwu_partner_statements"
            DROP COLUMN IF EXISTS "contract_code",
            DROP COLUMN IF EXISTS "contract_id",
            DROP COLUMN IF EXISTS "owner_role",
            DROP COLUMN IF EXISTS "owner_user_name",
            DROP COLUMN IF EXISTS "owner_user_id",
            DROP COLUMN IF EXISTS "department_name",
            DROP COLUMN IF EXISTS "department_id";
        ALTER TABLE "apps_kuaicaiwu_settlements"
            DROP COLUMN IF EXISTS "owner_role",
            DROP COLUMN IF EXISTS "owner_user_name",
            DROP COLUMN IF EXISTS "owner_user_id",
            DROP COLUMN IF EXISTS "department_name",
            DROP COLUMN IF EXISTS "department_id",
            DROP COLUMN IF EXISTS "source_exchange_rate";
    """

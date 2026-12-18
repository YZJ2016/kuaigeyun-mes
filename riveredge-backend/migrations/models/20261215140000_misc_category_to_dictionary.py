"""把其他收入/支出类别迁入两个数据字典。同一租户同一编码只插入一次。"""

from tortoise import BaseDBAsyncClient


RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        INSERT INTO core_data_dictionaries (
            uuid, tenant_id, name, code, description, is_system, is_active, created_at, updated_at
        )
        SELECT
            gen_random_uuid()::text,
            t.id,
            '其他收入类别',
            'FINANCE_MISC_INCOME_CATEGORY',
            '其他费用收入的类别',
            TRUE,
            TRUE,
            NOW(),
            NOW()
        FROM infra_tenants t
        WHERE NOT EXISTS (
            SELECT 1 FROM core_data_dictionaries d
            WHERE d.tenant_id = t.id
              AND d.code = 'FINANCE_MISC_INCOME_CATEGORY'
              AND d.deleted_at IS NULL
        );

        INSERT INTO core_data_dictionaries (
            uuid, tenant_id, name, code, description, is_system, is_active, created_at, updated_at
        )
        SELECT
            gen_random_uuid()::text,
            t.id,
            '其他支出类别',
            'FINANCE_MISC_EXPENSE_CATEGORY',
            '其他费用支出与支出申请的类别',
            TRUE,
            TRUE,
            NOW(),
            NOW()
        FROM infra_tenants t
        WHERE NOT EXISTS (
            SELECT 1 FROM core_data_dictionaries d
            WHERE d.tenant_id = t.id
              AND d.code = 'FINANCE_MISC_EXPENSE_CATEGORY'
              AND d.deleted_at IS NULL
        );

        INSERT INTO core_dictionary_items (
            uuid, tenant_id, dictionary_id, label, value, sort_order, is_active, created_at, updated_at
        )
        SELECT
            gen_random_uuid()::text,
            src.tenant_id,
            d.id,
            src.label,
            src.code,
            src.sort_order,
            src.is_active,
            NOW(),
            NOW()
        FROM (
            SELECT DISTINCT ON (tenant_id, BTRIM(code))
                tenant_id,
                BTRIM(code) AS code,
                LEFT(BTRIM(name), 100) AS label,
                sort_order,
                is_active
            FROM apps_kuaicaiwu_misc_income_categories
            WHERE deleted_at IS NULL
              AND BTRIM(code) <> ''
            ORDER BY tenant_id, BTRIM(code), id
        ) src
        JOIN core_data_dictionaries d
          ON d.tenant_id = src.tenant_id
         AND d.code = 'FINANCE_MISC_INCOME_CATEGORY'
         AND d.deleted_at IS NULL
        WHERE NOT EXISTS (
            SELECT 1 FROM core_dictionary_items i
            WHERE i.tenant_id = src.tenant_id
              AND i.dictionary_id = d.id
              AND i.value = src.code
              AND i.deleted_at IS NULL
        );

        INSERT INTO core_dictionary_items (
            uuid, tenant_id, dictionary_id, label, value, sort_order, is_active, created_at, updated_at
        )
        SELECT
            gen_random_uuid()::text,
            src.tenant_id,
            d.id,
            src.label,
            src.code,
            src.sort_order,
            src.is_active,
            NOW(),
            NOW()
        FROM (
            SELECT DISTINCT ON (tenant_id, BTRIM(code))
                tenant_id,
                BTRIM(code) AS code,
                LEFT(BTRIM(name), 100) AS label,
                sort_order,
                is_active
            FROM apps_kuaicaiwu_misc_expense_categories
            WHERE deleted_at IS NULL
              AND BTRIM(code) <> ''
            ORDER BY tenant_id, BTRIM(code), id
        ) src
        JOIN core_data_dictionaries d
          ON d.tenant_id = src.tenant_id
         AND d.code = 'FINANCE_MISC_EXPENSE_CATEGORY'
         AND d.deleted_at IS NULL
        WHERE NOT EXISTS (
            SELECT 1 FROM core_dictionary_items i
            WHERE i.tenant_id = src.tenant_id
              AND i.dictionary_id = d.id
              AND i.value = src.code
              AND i.deleted_at IS NULL
        );
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        DELETE FROM core_dictionary_items i
        USING core_data_dictionaries d
        WHERE i.dictionary_id = d.id
          AND d.code IN ('FINANCE_MISC_INCOME_CATEGORY', 'FINANCE_MISC_EXPENSE_CATEGORY');

        DELETE FROM core_data_dictionaries
        WHERE code IN ('FINANCE_MISC_INCOME_CATEGORY', 'FINANCE_MISC_EXPENSE_CATEGORY');
    """

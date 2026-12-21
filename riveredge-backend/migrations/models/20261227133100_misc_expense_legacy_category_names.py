"""补齐其他支出历史预置类别，并只修复无有效中文快照的明细行。

- 字典已有同编码项（含租户自定义名称）时不覆盖。
- 明细行已有与编码不同的 category_name 时视为历史有效快照，不覆盖。
- 仅在 category_name 为空或仍等于原始编码时，用当前字典标签补齐。
"""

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
            d.tenant_id,
            d.id,
            legacy.label,
            legacy.code,
            legacy.sort_order,
            TRUE,
            NOW(),
            NOW()
        FROM core_data_dictionaries d
        CROSS JOIN (
            VALUES
                ('OFFICE', '办公费', 10),
                ('TRAVEL', '差旅费', 20),
                ('ENTERTAIN', '业务招待费', 30),
                ('WELFARE', '福利费', 40),
                ('OTHER_EXPENSE', '其他支出', 900)
        ) AS legacy(code, label, sort_order)
        WHERE d.code = 'FINANCE_MISC_EXPENSE_CATEGORY'
          AND d.deleted_at IS NULL
          AND NOT EXISTS (
              SELECT 1
              FROM core_dictionary_items i
              WHERE i.tenant_id = d.tenant_id
                AND i.dictionary_id = d.id
                AND i.value = legacy.code
                AND i.deleted_at IS NULL
          );

        UPDATE apps_kuaicaiwu_other_expense_lines line
        SET category_name = item.label,
            updated_at = NOW()
        FROM core_data_dictionaries d,
             core_dictionary_items item
        WHERE d.tenant_id = line.tenant_id
          AND d.code = 'FINANCE_MISC_EXPENSE_CATEGORY'
          AND d.deleted_at IS NULL
          AND item.tenant_id = line.tenant_id
          AND item.dictionary_id = d.id
          AND item.value = line.category_code
          AND item.deleted_at IS NULL
          AND line.category_code IN ('OFFICE', 'TRAVEL', 'ENTERTAIN', 'WELFARE', 'OTHER_EXPENSE')
          AND (
              line.category_name IS NULL
              OR BTRIM(line.category_name) = ''
              OR BTRIM(line.category_name) = BTRIM(line.category_code)
          );

        UPDATE apps_kuaicaiwu_other_expense_application_lines line
        SET category_name = item.label,
            updated_at = NOW()
        FROM core_data_dictionaries d,
             core_dictionary_items item
        WHERE d.tenant_id = line.tenant_id
          AND d.code = 'FINANCE_MISC_EXPENSE_CATEGORY'
          AND d.deleted_at IS NULL
          AND item.tenant_id = line.tenant_id
          AND item.dictionary_id = d.id
          AND item.value = line.category_code
          AND item.deleted_at IS NULL
          AND line.category_code IN ('OFFICE', 'TRAVEL', 'ENTERTAIN', 'WELFARE', 'OTHER_EXPENSE')
          AND (
              line.category_name IS NULL
              OR BTRIM(line.category_name) = ''
              OR BTRIM(line.category_name) = BTRIM(line.category_code)
          );
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    # 不删除租户字典项，也不把已修复的中文快照改回编码；该数据修复不可逆。
    return "SELECT 1;"

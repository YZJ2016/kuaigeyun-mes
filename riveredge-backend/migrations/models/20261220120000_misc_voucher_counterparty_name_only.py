"""spec 349：其他费用支出/收入/费用申请的往来对象只存主档名称。

历史把「编码 - 名称」写进 counterparty_name 的行，且能对上本租户主档
（客户、供应商、员工）时改回名称。不带空格的「编码-名称」、
名称本身含连字符的自由文本一律不动。
"""

from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True

# 三类单据 × 三种往来对象主档
_DOC_TABLES = (
    "apps_kuaicaiwu_other_expenses",
    "apps_kuaicaiwu_other_incomes",
    "apps_kuaicaiwu_other_expense_applications",
)
_MASTERS = (
    ("customer", "apps_master_data_customers", "code", "name"),
    ("supplier", "apps_master_data_suppliers", "code", "name"),
    ("employee", "core_users", "username", "full_name"),
)


def _update_sql(doc_table: str, kind: str, master: str, code_col: str, name_col: str) -> str:
    return f"""
        UPDATE "{doc_table}" d
        SET "counterparty_name" = m."{name_col}"
        FROM "{master}" m
        WHERE d."tenant_id" = m."tenant_id"
          AND d."counterparty_kind" = '{kind}'
          AND d."counterparty_id" = m."id"
          AND d."counterparty_name" IS NOT NULL
          AND d."counterparty_name" = m."{code_col}" || ' - ' || m."{name_col}";
    """


async def upgrade(db: BaseDBAsyncClient) -> str:
    parts = []
    for doc_table in _DOC_TABLES:
        for kind, master, code_col, name_col in _MASTERS:
            parts.append(_update_sql(doc_table, kind, master, code_col, name_col))
    return "\n".join(parts)


async def downgrade(db: BaseDBAsyncClient) -> str:
    # 数据修复不可还原原拼接文本
    return ""

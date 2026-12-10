"""订单评审、发货通知、销售出库、销售退货表头未税/税额回填，再复制出库表头到对账行。

1119 已加上 untaxed_amount / tax_amount，并回填报价单、销售合同、销售订单。
这四张单据的 price_type 晚于 1119 的排序键，回填必须等那些列存在。
销售出库表头复制到往来对账行原在 20261210170000；若排在本次回填之前，复制到的是列默认值。
"""

from tortoise import BaseDBAsyncClient


def _backfill(
    header: str,
    line: str,
    fk: str,
    amount: str,
    *,
    by_price_type: bool,
    line_has_deleted_at: bool,
) -> str:
    """生成一张单据的回填 SQL：与 services 写路径同一个拆分口径（逐行 ROUND 到分再求和）。"""
    amt = f'i."{amount}"'
    rate = 'COALESCE(i."tax_rate", 0)'
    rate_pct = f'({rate} / 100)'
    excl_of_incl = f'ROUND(ROUND({amt}, 2) / (1 + {rate_pct}), 2)'
    if by_price_type:
        incl = "h2.\"price_type\" = 'tax_inclusive'"
        untaxed = f"CASE WHEN {incl} THEN {excl_of_incl} ELSE ROUND({amt}, 2) END"
        tax = (
            f"CASE WHEN {incl} THEN ROUND({amt}, 2) - {excl_of_incl} "
            f"ELSE ROUND(ROUND({amt}, 2) * {rate_pct}, 2) END"
        )
        join_header = f'JOIN "{header}" h2 ON h2."id" = i."{fk}"'
    else:
        untaxed = excl_of_incl
        tax = f"ROUND({amt}, 2) - {excl_of_incl}"
        join_header = ""
    where = [f'i."{amount}" IS NOT NULL']
    if line_has_deleted_at:
        where.append('i."deleted_at" IS NULL')
    return f"""
        UPDATE "{header}" h
        SET "untaxed_amount" = s.untaxed, "tax_amount" = s.tax
        FROM (
            SELECT i."{fk}" AS doc_id,
                   SUM({untaxed}) AS untaxed,
                   SUM({tax}) AS tax
            FROM "{line}" i
            {join_header}
            WHERE {' AND '.join(where)}
            GROUP BY i."{fk}"
        ) s
        WHERE h."id" = s.doc_id;
    """


async def upgrade(db: BaseDBAsyncClient) -> str:
    backfill = "\n".join([
        _backfill(
            "apps_kuaizhizao_sales_reviews", "apps_kuaizhizao_sales_review_items", "sales_review_id",
            "amount", by_price_type=True, line_has_deleted_at=False,
        ),
        _backfill(
            "apps_kuaizhizao_shipment_notices", "apps_kuaizhizao_shipment_notice_items", "notice_id",
            "total_amount", by_price_type=True, line_has_deleted_at=True,
        ),
        _backfill(
            "apps_kuaizhizao_sales_deliveries", "apps_kuaizhizao_sales_delivery_items", "delivery_id",
            "total_amount", by_price_type=True, line_has_deleted_at=True,
        ),
        _backfill(
            "apps_kuaizhizao_sales_returns", "apps_kuaizhizao_sales_return_items", "return_id",
            "total_amount", by_price_type=True, line_has_deleted_at=True,
        ),
    ])
    return f"""
        {backfill}

        UPDATE "apps_kuaicaiwu_partner_statement_lines" l
        SET untaxed_amount = d.untaxed_amount,
            tax_amount = d.tax_amount
        FROM "apps_kuaizhizao_sales_deliveries" d
        WHERE l.tenant_id = d.tenant_id
          AND l.source_doc_id = d.id
          AND l.source_line_id = 0
          AND l.deleted_at IS NULL
          AND d.deleted_at IS NULL
          AND l.source_doc_type IN ('sales_delivery', '销售出库');
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return ""

"""销售链表头金额拆分：按明细行上已存的行金额与行税率拆出未税金额 / 税额，落到表头列。

与 total_amount 一样只由明细汇总（写路径派生，不在读侧回查）：
- 两列是已存行金额的分解，恒有 未税金额 + 税额 = 明细行金额之和（赠品行金额本就为 0）。
- 逐行取整后求和，不重算数量 × 单价（行金额允许手填覆盖）。
- 行上已存金额的口径各单据不同（见 stored 参数）：多数单据含税单存价税合计、不含税单存未税金额；
  报价单的行金额恒为价税合计。
- 整单折扣不在这两列里体现（它们是折扣前的行合计，折扣见 discount_amount）。
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, Iterable, Literal, Sequence

from apps.kuaizhizao.utils.document_line_amounts import (
    calc_document_amounts_from_excl_total,
    calc_document_amounts_from_incl_total,
)

HEADER_AMOUNT_SPLIT_FIELDS: Sequence[str] = ("untaxed_amount", "tax_amount")

# 已存行金额的口径：按价类 / 恒为价税合计 / 恒为未税金额
StoredAmountKind = Literal["by_price_type", "inclusive", "exclusive"]


def _field(line: Any, name: str) -> Any:
    if isinstance(line, dict):
        return line.get(name)
    return getattr(line, name, None)


def split_stored_line_amount(
    amount: Any,
    tax_rate_percent: Any,
    price_type: Any | None = None,
    amount_places: int = 2,
    *,
    stored: StoredAmountKind = "by_price_type",
) -> tuple[Decimal, Decimal, Decimal]:
    """把已存的行金额拆成 (未税金额, 税额, 价税合计)。"""
    value = Decimal(str(amount or 0))
    if value == 0:
        return Decimal("0"), Decimal("0"), Decimal("0")
    inclusive = stored == "inclusive" or (
        stored == "by_price_type" and price_type == "tax_inclusive"
    )
    if inclusive:
        return calc_document_amounts_from_incl_total(value, tax_rate_percent, amount_places)
    return calc_document_amounts_from_excl_total(value, tax_rate_percent, amount_places)


def header_amount_split(
    lines: Iterable[Any],
    *,
    price_type: Any | None = None,
    stored: StoredAmountKind = "by_price_type",
    amount_attr: str = "total_amount",
    tax_rate_attr: str = "tax_rate",
    amount_places: int = 2,
) -> Dict[str, Decimal]:
    """表头未税金额 / 税额：逐行拆分已存行金额后求和。lines 的元素是模型行、schema 行或字典。"""
    untaxed = Decimal("0")
    tax = Decimal("0")
    for line in lines:
        excl, line_tax, _ = split_stored_line_amount(
            _field(line, amount_attr),
            _field(line, tax_rate_attr),
            price_type,
            amount_places,
            stored=stored,
        )
        untaxed += excl
        tax += line_tax
    return {"untaxed_amount": untaxed, "tax_amount": tax}


__all__ = ["HEADER_AMOUNT_SPLIT_FIELDS", "header_amount_split", "split_stored_line_amount"]

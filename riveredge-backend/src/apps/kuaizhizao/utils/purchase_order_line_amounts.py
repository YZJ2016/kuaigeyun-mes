"""采购下推共用的税率与小数位。金额只调用 document_line_amounts 计算一次。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

DEFAULT_PURCHASE_TAX_RATE_PERCENT = Decimal("13")


def coalesce_purchase_tax_percent(
    *candidates: Any,
    default: Decimal = DEFAULT_PURCHASE_TAX_RATE_PERCENT,
) -> Decimal:
    """取第一个已经给出的税率，显式 0 保持 0。都没有给出时用默认 13%。"""
    from apps.kuaicaiwu.services.purchase_settlement import (
        normalize_po_tax_rate_to_percent,
    )

    for raw in candidates:
        if raw is None or raw == "":
            continue
        return normalize_po_tax_rate_to_percent(raw)
    return default


async def load_price_amount_places(tenant_id: int) -> tuple[int, int]:
    from infra.services.business_config_service import BusinessConfigService

    svc = BusinessConfigService()
    price_places = await svc.get_price_decimal_places(tenant_id)
    amount_places = await svc.get_amount_decimal_places(tenant_id)
    return price_places, amount_places


def purchase_line_entered_amounts(
    qty: Any,
    unit_price: Any,
    *tax_candidates: Any,
    price_type: str | None,
    price_places: int,
    amount_places: int,
    default_tax: Decimal = DEFAULT_PURCHASE_TAX_RATE_PERCENT,
) -> tuple[Decimal, Decimal, Decimal, Decimal, Decimal]:
    """采购行：税率、录入单价、未税、税额、价税合计。显式 0 税率保持 0。"""
    tax_pct = coalesce_purchase_tax_percent(*tax_candidates, default=default_tax)
    unit, excl, tax_amt, incl = split_purchase_entered_line(
        qty,
        unit_price,
        tax_pct,
        price_type,
        price_places=price_places,
        amount_places=amount_places,
    )
    return tax_pct, unit, excl, tax_amt, incl


def split_purchase_entered_line(
    qty: Any,
    unit_price: Any,
    tax_percent: Any,
    price_type: str | None,
    *,
    price_places: int,
    amount_places: int,
) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    """按录入单价计算一次。返回 (录入单价, 未税, 税额, 价税合计)。

    单价保持录入值，不把未税反除数量后再算一遍。
    """
    from apps.kuaizhizao.constants.price_type import (
        DEFAULT_PURCHASE_PRICE_TYPE,
        normalize_price_type,
    )
    from apps.kuaizhizao.utils.document_line_amounts import calc_document_line_amounts
    from core.utils.price_precision import quantize_business_price

    unit = quantize_business_price(unit_price or 0, price_places)
    pt = normalize_price_type(price_type, fallback=DEFAULT_PURCHASE_PRICE_TYPE)
    excl, tax, incl = calc_document_line_amounts(
        qty, unit, tax_percent or 0, pt, amount_places
    )
    return unit, excl, tax, incl

"""委外工单 / 工序委外的表头取值（写路径真源）。

- 价格类型：采购口径，默认含税；
- 税率：百分数。没填税率时不拆未税金额 / 税额（两项留空）；填了按价格类型拆分。
  单价与总金额口径不变（总金额 = 数量 × 单价，含税时它就是价税合计）；
- 币种 / 汇率：没传币种按单据本币 CNY、汇率 1（委外单价是本币口径）；币种恰是供应商默认币种而汇率没传时取供应商默认汇率；
- 供应商联系人 / 电话：没传取供应商 contacts 明细的第一条有姓名的联系人（与采购单据同一真源，不读 legacy 头字段）；
- 销售订单 / 客户：关联销售订单时补编号、客户、客户订单号（缺省取销售订单号）与项目名称。

Author: RiverEdge Team
Date: 2026-12-07
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, Optional

from apps.kuaizhizao.constants.price_type import DEFAULT_PURCHASE_PRICE_TYPE, normalize_price_type
from apps.kuaizhizao.utils.document_line_amounts import (
    calc_document_amounts_from_excl_total,
    calc_document_amounts_from_incl_total,
)
from apps.kuaizhizao.utils.production_record_snapshot import clean_snapshot_text

DEFAULT_OUTSOURCE_CURRENCY = "CNY"


def resolve_outsource_price_fields(
    *,
    total_amount: Any,
    price_type: Any,
    tax_rate: Any,
) -> Dict[str, Any]:
    """价格类型 / 税率 / 未税金额 / 税额（表头 create / update 关键字）。"""
    resolved_price_type = normalize_price_type(price_type, fallback=DEFAULT_PURCHASE_PRICE_TYPE)
    rate = None if tax_rate in (None, "") else Decimal(str(tax_rate))
    net_amount: Optional[Decimal] = None
    tax_amount: Optional[Decimal] = None
    if rate is not None:
        if resolved_price_type == "tax_inclusive":
            net_amount, tax_amount, _ = calc_document_amounts_from_incl_total(total_amount, rate)
        else:
            net_amount, tax_amount, _ = calc_document_amounts_from_excl_total(total_amount, rate)
    return {
        "price_type": resolved_price_type,
        "tax_rate": rate,
        "net_amount": net_amount,
        "tax_amount": tax_amount,
    }


def resolve_outsource_currency_fields(
    supplier: Any,
    *,
    currency: Any = None,
    exchange_rate: Any = None,
) -> Dict[str, Any]:
    """币种 / 汇率：请求体传了的用请求体；没传币种按单据本币 CNY、汇率 1。

    币种是供应商主数据的默认币种而汇率没传时，取供应商的默认汇率。
    委外单价来自物料来源配置 / 手工录入，都是本币口径，所以没传币种时不拿供应商默认币种顶替
    （表单选中供应商时会按采购单据的同一套规则回填币种与汇率，随请求体显式传上来）。
    """
    resolved_currency = str(currency or "").strip().upper() or DEFAULT_OUTSOURCE_CURRENCY
    supplier_currency = str(getattr(supplier, "default_currency_code", None) or "").strip().upper()
    supplier_rate = getattr(supplier, "default_exchange_rate", None)
    if exchange_rate not in (None, ""):
        resolved_rate = Decimal(str(exchange_rate))
    elif resolved_currency == supplier_currency and supplier_rate is not None:
        resolved_rate = Decimal(str(supplier_rate))
    else:
        resolved_rate = Decimal("1")
    return {"currency": resolved_currency, "exchange_rate": resolved_rate}


def first_supplier_contact_row(supplier: Any) -> Optional[Dict[str, Any]]:
    """供应商 contacts 明细里第一条有联系人姓名的行（表头 create / update 关键字）。

    与采购单据表头同一真源：只认联系人明细，不读供应商的 legacy 单联系人头字段，也不拿只有电话没有姓名的行顶替。
    """
    rows = getattr(supplier, "contacts", None)
    if not isinstance(rows, list):
        return None
    for row in rows:
        if not isinstance(row, dict):
            continue
        person = clean_snapshot_text(row.get("contact_person") or row.get("contactPerson"), 100)
        if person:
            return {"supplier_contact": person, "supplier_phone": clean_snapshot_text(row.get("phone"), 30)}
    return None


def resolve_outsource_supplier_contact_fields(
    supplier: Any,
    *,
    supplier_contact: Any = None,
    supplier_phone: Any = None,
) -> Dict[str, Any]:
    """供应商联系人 / 电话：请求体显式传了的用请求体，否则供应商 contacts 明细的第一条有姓名的联系人。"""
    first = first_supplier_contact_row(supplier) or {"supplier_contact": None, "supplier_phone": None}
    return {
        "supplier_contact": clean_snapshot_text(supplier_contact, 100) or first["supplier_contact"],
        "supplier_phone": clean_snapshot_text(supplier_phone, 30) or first["supplier_phone"],
    }

"""表头物流组沿链路带入：请求体传了用请求体的，没传从来源单据表头带入并落库（写路径继承）。

只做写路径继承，不在读侧回查上游。用于发货通知 / 销售出库 / 销售退货 / 送货单的建单与保存：
下游单据的联系人、电话、客户订单号、收货地址、发货方式等物流字段此前要么没有列、要么没传就空着。
"""

from typing import Any, Dict, Iterable, Optional, Sequence

LOGISTICS_TEXT_FIELDS: Sequence[str] = (
    "customer_contact",
    "customer_phone",
    "customer_order_no",
    "shipping_address",
    "shipping_method",
    "carrier",
    "tracking_number",
)


def _text(value: Any) -> str:
    return str(value or "").strip()


def logistics_kwargs(
    data: Any,
    *sources: Any,
    fields: Iterable[str] = LOGISTICS_TEXT_FIELDS,
    inherit_when_blank: bool = True,
) -> Dict[str, Optional[str]]:
    """按字段逐个取值：请求体传了非空值用请求体的；否则按顺序取来源单据上第一个非空值；都没有则不返回该字段。

    inherit_when_blank=True（建单）：请求体里显式传了空值也视为没填，仍从来源带入。
    inherit_when_blank=False（保存）：请求体里显式传了的字段以请求体为准（含清空），只有没传的字段才从来源带入。
    """
    fields_set = getattr(data, "model_fields_set", set()) or set()
    out: Dict[str, Optional[str]] = {}
    for name in fields:
        if name in fields_set:
            provided = _text(getattr(data, name, None))
            if provided:
                out[name] = provided
                continue
            if not inherit_when_blank:
                continue
        for source in sources:
            if source is None:
                continue
            inherited = _text(getattr(source, name, None))
            if inherited:
                out[name] = inherited
                break
    return out

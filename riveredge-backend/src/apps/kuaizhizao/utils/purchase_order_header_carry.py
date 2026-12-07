"""转采购订单草稿头：从供应商带出的表头字段（请购转单 / 询价转单共用）。"""

from __future__ import annotations

from typing import Any, Dict, Optional


def supplier_header_contact_fields(sup: Optional[Any]) -> Dict[str, str]:
    """供应商联系人/电话（contacts 明细首条）。"""
    if not sup:
        return {}
    from apps.master_data.services.supply_chain_service import _partner_contacts_for_response

    rows = _partner_contacts_for_response(sup)
    if not rows:
        return {}
    first = rows[0]
    out: Dict[str, str] = {}
    contact = str(first.get("contact_person") or "").strip()
    phone = str(first.get("phone") or "").strip()
    if contact:
        out["supplier_contact"] = contact[:100]
    if phone:
        out["supplier_phone"] = phone[:20]
    return out

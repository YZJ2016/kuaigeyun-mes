"""自定义申请审核节点按业务类型分流。

业务类型申请走 ``kuaioa_form_request_{bt}`` 独立节点（配置中心分别启用），
无业务类型的普通自定义申请走 ``kuaioa_form_request``。
"""

from __future__ import annotations

from typing import Optional

from apps.kuaioa.services.approval_helper import AUDIT_NODE_FORM_REQUEST

__all__ = ["AUDIT_NODE_FORM_REQUEST", "resolve_form_request_audit_node_key"]


def resolve_form_request_audit_node_key(business_type: Optional[str]) -> str:
    bt = (business_type or "").strip()
    if bt:
        return f"{AUDIT_NODE_FORM_REQUEST}_{bt}"
    return AUDIT_NODE_FORM_REQUEST

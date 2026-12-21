"""客户 / 供应商详情「往来」汇总（spec 383）。

按主档聚合现有单据，按单据资源 :read 权限过滤分组，
金额列按角色字段权限脱敏（masked/hidden 均不返回金额）。
只读查询，不复制单据。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Type

from core.config.field_permission_resource_registry import FIELD_KIND_AMOUNT
from core.models.field_permission_policy import FieldMaskLevel
from core.services.authorization.permission_policy_service import (
    PermissionPolicyService,
)
from core.services.authorization.user_permission_service import UserPermissionService
from infra.exceptions.exceptions import NotFoundError
from infra.models.user import User

from apps.master_data.models.customer import Customer
from apps.master_data.models.supplier import Supplier


@dataclass(frozen=True)
class _DocSpec:
    """一类往来单据的查询配置。"""

    tab: str  # history / transactions / accounts / invoices / afterSales / quality
    doc_type: str  # 前端 openLinkedDocumentDetail / 路由映射用 snake_case 类型
    permission_code: str  # {app}:{module}:read
    model: Type[Any]
    party_field: str  # customer_id / supplier_id / partner_id
    code_field: Optional[str]  # 单号字段；None 表示无单号（如跟进记录）
    date_field: Optional[str]  # 业务日期字段；None 回退 created_at
    status_field: Optional[str]
    amount_field: Optional[str]
    summary_field: Optional[str] = None  # 摘要字段（跟进内容等）
    extra_filters: Optional[Dict[str, Any]] = None


def _doc_specs() -> Dict[str, List[_DocSpec]]:
    from apps.kuaicaiwu.models.invoice import Invoice
    from apps.kuaicaiwu.models.payable import Payable
    from apps.kuaicaiwu.models.payment import Payment
    from apps.kuaicaiwu.models.purchase_invoice import PurchaseInvoice
    from apps.kuaicaiwu.models.receipt import Receipt
    from apps.kuaicaiwu.models.receivable import Receivable
    from apps.kuaizhizao.models.after_sales_ticket import AfterSalesTicket
    from apps.kuaizhizao.models.customer_follow_up import CustomerFollowUp
    from apps.kuaizhizao.models.incoming_inspection import IncomingInspection
    from apps.kuaizhizao.models.purchase_order import PurchaseOrder
    from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt
    from apps.kuaizhizao.models.purchase_return import PurchaseReturn
    from apps.kuaizhizao.models.sales_delivery import SalesDelivery
    from apps.kuaizhizao.models.sales_order import SalesOrder
    from apps.kuaizhizao.models.sales_return import SalesReturn
    from apps.kuaizhizao.models.supplier_evaluation import SupplierEvaluation

    return {
        "customer": [
            _DocSpec(
                "history", "customer_follow_up", "kuaizhizao:customer-follow-up",
                CustomerFollowUp, "customer_id", None, "occurred_at", None, None,
                summary_field="content",
            ),
            _DocSpec(
                "transactions", "sales_order", "kuaizhizao:sales-order",
                SalesOrder, "customer_id", "order_code", "order_date", "status", "total_amount",
            ),
            _DocSpec(
                "transactions", "sales_delivery", "kuaizhizao:outbound",
                SalesDelivery, "customer_id", "delivery_code", "delivery_time", "status", "total_amount",
            ),
            _DocSpec(
                "transactions", "sales_return", "kuaizhizao:sales-return",
                SalesReturn, "customer_id", "return_code", "return_time", "status", "total_amount",
            ),
            _DocSpec(
                "accounts", "receivable", "kuaicaiwu:receivable",
                Receivable, "customer_id", "receivable_code", "business_date", "status", "total_amount",
            ),
            _DocSpec(
                "accounts", "receipt", "kuaicaiwu:receipt",
                Receipt, "customer_id", "receipt_code", "receipt_date", "status", "total_amount",
            ),
            _DocSpec(
                "invoices", "sales_invoice", "kuaicaiwu:sales-invoice",
                Invoice, "partner_id", "invoice_code", "invoice_date", "status", "total_amount",
                extra_filters={"category": "OUT"},
            ),
            _DocSpec(
                "afterSales", "after_sales_ticket", "kuaizhizao:after-sales-ticket",
                AfterSalesTicket, "customer_id", "ticket_code", "registered_at", "status", "claim_amount",
            ),
        ],
        "supplier": [
            _DocSpec(
                "history", "supplier_evaluation", "kuaizhizao:supplier-eval",
                SupplierEvaluation, "supplier_id", "code", "created_at", "status", None,
            ),
            _DocSpec(
                "transactions", "purchase_order", "kuaizhizao:purchase-order",
                PurchaseOrder, "supplier_id", "order_code", "order_date", "status", "total_amount",
            ),
            _DocSpec(
                "transactions", "purchase_receipt", "kuaizhizao:inbound",
                PurchaseReceipt, "supplier_id", "receipt_code", "receipt_time", "status", "total_amount",
            ),
            _DocSpec(
                "transactions", "purchase_return", "kuaizhizao:purchase-return",
                PurchaseReturn, "supplier_id", "return_code", "return_time", "status", "total_amount",
            ),
            _DocSpec(
                "accounts", "payable", "kuaicaiwu:payable",
                Payable, "supplier_id", "payable_code", "business_date", "status", "total_amount",
            ),
            _DocSpec(
                "accounts", "payment", "kuaicaiwu:payment",
                Payment, "supplier_id", "payment_code", "payment_date", "status", "total_amount",
            ),
            _DocSpec(
                "invoices", "purchase_invoice", "kuaicaiwu:purchase-invoice",
                PurchaseInvoice, "supplier_id", "invoice_code", "invoice_date", "status", "total_amount",
            ),
            _DocSpec(
                "quality", "incoming_inspection", "kuaizhizao:quality-management-incoming-inspection",
                IncomingInspection, "supplier_id", "inspection_code", "inspection_time", "status", None,
            ),
        ],
    }


# 各页签下 doc_type 输出顺序
_TAB_ORDER = ("history", "transactions", "accounts", "invoices", "afterSales", "quality")

_LIMIT_PER_GROUP = 50


def _iso(value: Any) -> Optional[str]:
    if value is None:
        return None
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


class PartnerRelationsService:
    """客户/供应商详情往来页签汇总。"""

    @staticmethod
    async def list_customer_relations(
        tenant_id: int, customer_uuid: str, current_user: User
    ) -> Dict[str, Any]:
        customer = await Customer.filter(
            tenant_id=tenant_id, uuid=customer_uuid, deleted_at__isnull=True
        ).first()
        if not customer:
            raise NotFoundError(f"客户 {customer_uuid} 不存在")
        return await PartnerRelationsService._build(
            tenant_id, "customer", customer.id, current_user
        )

    @staticmethod
    async def list_supplier_relations(
        tenant_id: int, supplier_uuid: str, current_user: User
    ) -> Dict[str, Any]:
        supplier = await Supplier.filter(
            tenant_id=tenant_id, uuid=supplier_uuid, deleted_at__isnull=True
        ).first()
        if not supplier:
            raise NotFoundError(f"供应商 {supplier_uuid} 不存在")
        return await PartnerRelationsService._build(
            tenant_id, "supplier", supplier.id, current_user
        )

    @staticmethod
    async def _build(
        tenant_id: int, party: str, party_id: int, current_user: User
    ) -> Dict[str, Any]:
        specs = _doc_specs()[party]
        user = await User.get_or_none(id=current_user.id)
        admin = bool(
            user and await UserPermissionService.is_admin_bypass(user, tenant_id)
        )
        codes: set[str] = set()
        if not admin:
            codes = await UserPermissionService.get_user_permissions(
                current_user.id, tenant_id
            )

        # 金额字段是否脱敏：同一资源一次有效策略加载
        amount_masked_cache: Dict[str, bool] = {}

        async def amount_masked(spec: _DocSpec) -> bool:
            if spec.amount_field is None:
                return False
            res = spec.permission_code.rsplit(":", 1)[0]
            if res not in amount_masked_cache:
                masks = await PermissionPolicyService.get_user_effective_field_masks(
                    tenant_id=tenant_id, user_id=current_user.id, resource=res
                )
                level = (masks.get(res) or {}).get(FIELD_KIND_AMOUNT) or (
                    masks.get(res) or {}
                ).get("amount")
                amount_masked_cache[res] = level in (
                    FieldMaskLevel.MASKED,
                    FieldMaskLevel.HIDDEN,
                )
            return amount_masked_cache[res]

        tab_groups: Dict[str, List[Dict[str, Any]]] = {}
        for spec in specs:
            if not admin and spec.permission_code not in codes:
                continue
            query = spec.model.filter(
                tenant_id=tenant_id,
                deleted_at__isnull=True,
                **{spec.party_field: party_id},
            )
            if spec.extra_filters:
                query = query.filter(**spec.extra_filters)
            order_field = spec.date_field or "created_at"
            rows = (
                await query.order_by(f"-{order_field}", "-id")
                .limit(_LIMIT_PER_GROUP)
                .all()
            )
            masked = await amount_masked(spec)
            items: List[Dict[str, Any]] = []
            for row in rows:
                amount = None
                amount_flag = False
                if spec.amount_field is not None:
                    if masked:
                        amount_flag = True
                    else:
                        raw = getattr(row, spec.amount_field, None)
                        amount = float(raw) if raw is not None else None
                items.append(
                    {
                        "id": row.id,
                        "code": getattr(row, spec.code_field, None) if spec.code_field else None,
                        "doc_date": _iso(
                            getattr(row, order_field, None) or getattr(row, "created_at", None)
                        ),
                        "status": getattr(row, spec.status_field, None) if spec.status_field else None,
                        "summary": (
                            getattr(row, spec.summary_field, None)
                            if spec.summary_field
                            else None
                        ),
                        "amount": amount,
                        "amount_masked": amount_flag,
                    }
                )
            tab_groups.setdefault(spec.tab, []).append(
                {"doc_type": spec.doc_type, "items": items}
            )

        tabs = [
            {"key": tab, "groups": tab_groups[tab]}
            for tab in _TAB_ORDER
            if tab in tab_groups
        ]
        return {"party_id": party_id, "tabs": tabs}

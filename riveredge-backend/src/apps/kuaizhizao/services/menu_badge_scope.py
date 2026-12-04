"""菜单徽章 COUNT 与列表数据权限对齐（DataScopeService + manifest data_scope_key）。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from core.services.authorization.data_scope_service import DataScopeService
from infra.models.user import User
# 与 manifest data_scope_key / data_scope_setup 注册一致；None 表示列表无范围收敛，徽章计全租户。
RES_WORK_ORDER = "kuaizhizao:work-order"
RES_REWORK_ORDER = "kuaizhizao:rework-order"
RES_SALES_ORDER = "kuaizhizao:sales-order"
RES_SALES_CONTRACT = "kuaizhizao:sales-contract"
RES_QUOTATION = "kuaizhizao:quotation"
RES_SALES_ORDER_CHANGE = "kuaizhizao:sales-order-change"
RES_SHIPMENT_NOTICE = "kuaizhizao:shipment-notice"
RES_PURCHASE_ORDER = "kuaizhizao:purchase-order"
RES_INBOUND = "kuaizhizao:inbound"
RES_OTHER_INBOUND = "kuaizhizao:other-inbound"
RES_OTHER_OUTBOUND = "kuaizhizao:other-outbound"
RES_MATERIAL_BORROW = "kuaizhizao:material-borrow"
RES_MATERIAL_RETURN = "kuaizhizao:material-return"
RES_OUTBOUND = "kuaizhizao:outbound"
RES_SALES_RETURN = "kuaizhizao:sales-return"
RES_PURCHASE_RETURN = "kuaizhizao:purchase-return"
RES_OUTSOURCE_ORDER = "kuaizhizao:outsource-order"
RES_CUSTOMER_FOLLOW_UP = "kuaizhizao:customer-follow-up"
RES_AFTER_SALES_TICKET = "kuaizhizao:after-sales-ticket"
RES_AFTER_SALES_INSTALL = "kuaizhizao:after-sales-install"
RES_REPAIR_ORDER = "kuaizhizao:repair-order"
RES_SERVICE_DISPATCH = "kuaizhizao:service-dispatch"
RES_AFTER_SALES_SPARE = "kuaizhizao:after-sales-spare-part-requisition"
RES_SERVICE_SETTLEMENT = "kuaizhizao:service-settlement"


@dataclass(frozen=True)
class BadgeScopeCtx:
    tenant_id: int
    user: User


class PendingCount:
    """一次待执行的 COUNT（badge_count 的返回值）。

    单独 ``await`` 时与原先逐条 COUNT 的结果完全相同；交给 menu_badge_counts_service._gather_counts
    时，与同批的 COUNT 合并成一条 SQL（规范 L2）。一个分区的十几个 COUNT 原本是十几次数据库往返。
    """

    __slots__ = ("queryset", "ctx", "resource")

    def __init__(self, queryset: Any, ctx: BadgeScopeCtx, resource: Optional[str]) -> None:
        self.queryset = queryset
        self.ctx = ctx
        self.resource = resource

    async def scoped(self) -> Any:
        queryset = self.queryset
        if self.resource:
            queryset = await DataScopeService.apply(
                queryset,
                tenant_id=self.ctx.tenant_id,
                user=self.ctx.user,
                resource=self.resource,
            )
        return queryset

    async def _resolve(self) -> int:
        return int(await (await self.scoped()).count())

    def __await__(self):
        return self._resolve().__await__()


def badge_count(queryset: Any, ctx: BadgeScopeCtx, resource: Optional[str] = None) -> PendingCount:
    """对 QuerySet 施加与列表相同的数据范围后再 COUNT。"""
    return PendingCount(queryset, ctx, resource)

"""其他收支类别维护：读写数据字典，不再写类别表。"""

from __future__ import annotations

from typing import Any, List, Optional

from apps.kuaicaiwu.models.other_voucher import OtherExpenseLine, OtherIncomeLine
from apps.kuaicaiwu.services.finance_misc_category_service import FinanceMiscCategoryService
from infra.exceptions.exceptions import BusinessLogicError, NotFoundError
from infra.models.user import User


class MiscCategoryService:
    """单据与类别接口共用的字典入口。快速新增仍校验 kuaicaiwu:finance-misc-category:create。"""

    def __init__(self) -> None:
        self._categories = FinanceMiscCategoryService()

    async def list(
        self,
        tenant_id: int,
        kind: str,
        *,
        keyword: Optional[str] = None,
        is_active: Optional[bool] = None,
        ensure_defaults: bool = False,
    ) -> List[Any]:
        return await self._categories.list_categories(
            tenant_id,
            kind,  # type: ignore[arg-type]
            keyword=keyword,
            is_active=is_active,
            ensure_defaults=ensure_defaults,
        )

    async def create(self, tenant_id: int, kind: str, data: Any, user: User):
        payload = data.model_dump() if hasattr(data, "model_dump") else dict(data)
        return await self._categories.create_category(tenant_id, kind, payload, user)  # type: ignore[arg-type]

    async def update(self, tenant_id: int, kind: str, cat_id: int, data: Any, user: User):
        payload = data.model_dump(exclude_unset=True) if hasattr(data, "model_dump") else dict(data)
        try:
            return await self._categories.update_category(
                tenant_id, kind, cat_id, payload, user  # type: ignore[arg-type]
            )
        except NotFoundError as exc:
            raise NotFoundError(f"收支类别不存在: {cat_id}") from exc

    async def delete(self, tenant_id: int, kind: str, cat_id: int) -> None:
        try:
            row = await self._categories._item_in_kind(tenant_id, kind, cat_id)  # type: ignore[arg-type]
        except NotFoundError as exc:
            raise NotFoundError(f"收支类别不存在: {cat_id}") from exc
        in_use = (
            await OtherIncomeLine.filter(tenant_id=tenant_id, category_code=row.value).exists()
            if kind == "income"
            else await OtherExpenseLine.filter(tenant_id=tenant_id, category_code=row.value).exists()
        )
        if in_use:
            raise BusinessLogicError(f"类别已被单据引用，不可删除: {row.value}")
        await self._categories.delete_category(tenant_id, kind, cat_id)  # type: ignore[arg-type]

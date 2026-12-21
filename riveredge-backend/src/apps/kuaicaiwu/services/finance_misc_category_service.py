"""其他收支类别：收入、支出各一个数据字典。"""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from tortoise.expressions import Q

from core.models.data_dictionary import DataDictionary
from core.models.dictionary_item import DictionaryItem
from core.schemas.dictionary_item import DictionaryItemCreate, DictionaryItemUpdate
from core.services.data.data_dictionary_service import DataDictionaryService
from infra.exceptions.exceptions import NotFoundError, ValidationError

Kind = Literal["income", "expense"]

INCOME_DICTIONARY_CODE = "FINANCE_MISC_INCOME_CATEGORY"
EXPENSE_DICTIONARY_CODE = "FINANCE_MISC_EXPENSE_CATEGORY"
_LABEL_MAX = 100

# 字典尚无项时写入的预置。与单据列表首次打开时的类别一致。
DEFAULT_MISC_INCOME_CATEGORIES: tuple[dict[str, Any], ...] = (
    {"code": "OI-INT", "name": "利息收入", "sort_order": 1},
    {"code": "OI-INV", "name": "投资收益", "sort_order": 2},
    {"code": "OI-FX", "name": "汇兑收益", "sort_order": 3},
    {"code": "OI-OV", "name": "盘盈收入", "sort_order": 4},
    {"code": "OI-OTH", "name": "其他收入", "sort_order": 5},
)

DEFAULT_MISC_EXPENSE_CATEGORIES: tuple[dict[str, Any], ...] = (
    {"code": "OE-FEE", "name": "银行手续费", "sort_order": 1},
    {"code": "OE-FINE", "name": "罚款及滞纳金", "sort_order": 2},
    {"code": "OE-DON", "name": "捐赠支出", "sort_order": 3},
    {"code": "OE-LOSS", "name": "盘亏损失", "sort_order": 4},
    {"code": "OE-OTH", "name": "其他支出", "sort_order": 5},
)


class ActiveMiscCategory:
    """单据校验用的类别快照。默认科目存于字典项 extra.gl_account_code。"""

    def __init__(self, code: str, name: str, default_gl_account_code: Optional[str] = None):
        self.code = code
        self.name = name
        self.default_gl_account_code = default_gl_account_code


class FinanceMiscCategoryService:
    def dictionary_code(self, kind: Kind) -> str:
        if kind == "income":
            return INCOME_DICTIONARY_CODE
        if kind == "expense":
            return EXPENSE_DICTIONARY_CODE
        raise ValidationError(f"不支持的类别类型: {kind}")

    def _default_catalog(self, kind: Kind) -> tuple[dict[str, Any], ...]:
        if kind == "income":
            return DEFAULT_MISC_INCOME_CATEGORIES
        return DEFAULT_MISC_EXPENSE_CATEGORIES

    async def _dictionary(self, tenant_id: int, kind: Kind) -> DataDictionary:
        code = self.dictionary_code(kind)
        dictionary = await DataDictionaryService.ensure_system_dictionary_exists(tenant_id, code)
        if dictionary is None:
            raise ValidationError(f"数据字典 {code} 不存在")
        return dictionary

    @staticmethod
    def _gl_account_code(item: DictionaryItem) -> Optional[str]:
        extra = item.extra if isinstance(item.extra, dict) else None
        raw = (extra or {}).get("gl_account_code")
        code = str(raw or "").strip()
        return code or None

    def _to_row(self, item: DictionaryItem) -> Dict[str, Any]:
        return {
            "id": item.id,
            "code": item.value,
            "name": item.label,
            "is_active": item.is_active,
            "default_gl_account_code": self._gl_account_code(item),
            "sort_order": item.sort_order,
        }

    async def ensure_default_categories(self, tenant_id: int, kind: Kind, user: Any = None) -> int:
        """该方向字典尚无项时写入预置；已有项不改。"""
        dictionary = await self._dictionary(tenant_id, kind)
        exists = await DictionaryItem.filter(
            tenant_id=tenant_id,
            dictionary_id=dictionary.id,
            deleted_at__isnull=True,
        ).exists()
        if exists:
            return 0
        created = 0
        for item in self._default_catalog(kind):
            await self.create_category(tenant_id, kind, dict(item), user=user)
            created += 1
        return created

    async def _allocate_category_code(self, tenant_id: int, kind: Kind) -> str:
        dictionary = await self._dictionary(tenant_id, kind)
        prefix = "OI-" if kind == "income" else "OE-"
        rows = await DictionaryItem.filter(
            tenant_id=tenant_id,
            dictionary_id=dictionary.id,
            deleted_at__isnull=True,
            value__startswith=prefix,
        ).values_list("value", flat=True)
        max_seq = 0
        for raw in rows:
            suffix = str(raw or "")[len(prefix) :]
            if suffix.isdigit():
                max_seq = max(max_seq, int(suffix))
        return f"{prefix}{max_seq + 1:03d}"

    async def list_categories(
        self,
        tenant_id: int,
        kind: Kind,
        *,
        keyword: Optional[str] = None,
        is_active: Optional[bool] = None,
        ensure_defaults: bool = False,
        user: Any = None,
    ) -> List[Dict[str, Any]]:
        if ensure_defaults:
            await self.ensure_default_categories(tenant_id, kind, user)
        dictionary = await self._dictionary(tenant_id, kind)
        q = DictionaryItem.filter(
            tenant_id=tenant_id,
            dictionary_id=dictionary.id,
            deleted_at__isnull=True,
        )
        if is_active is not None:
            q = q.filter(is_active=is_active)
        kw = (keyword or "").strip()
        if kw:
            q = q.filter(Q(value__icontains=kw) | Q(label__icontains=kw))
        rows = await q.order_by("sort_order", "value")
        return [self._to_row(row) for row in rows]

    async def get_active_by_code(self, tenant_id: int, kind: Kind, code: str) -> ActiveMiscCategory:
        dictionary = await self._dictionary(tenant_id, kind)
        row = await DictionaryItem.get_or_none(
            tenant_id=tenant_id,
            dictionary_id=dictionary.id,
            value=code.strip(),
            deleted_at__isnull=True,
            is_active=True,
        )
        if not row:
            raise ValidationError(f"类别 {code} 不存在或已停用")
        return ActiveMiscCategory(code=row.value, name=row.label, default_gl_account_code=self._gl_account_code(row))

    async def _item_in_kind(self, tenant_id: int, kind: Kind, category_id: int) -> DictionaryItem:
        dictionary = await self._dictionary(tenant_id, kind)
        row = await DictionaryItem.get_or_none(
            tenant_id=tenant_id,
            dictionary_id=dictionary.id,
            id=category_id,
            deleted_at__isnull=True,
        )
        if not row:
            raise NotFoundError("类别不存在")
        return row

    async def create_category(
        self, tenant_id: int, kind: Kind, payload: Dict[str, Any], user: Any = None
    ) -> Dict[str, Any]:
        name = str(payload.get("name") or "").strip()
        if not name:
            raise ValidationError("名称必填")
        if len(name) > _LABEL_MAX:
            raise ValidationError(f"类别名称不能超过{_LABEL_MAX}个字")
        dictionary = await self._dictionary(tenant_id, kind)
        code = str(payload.get("code") or "").strip()
        if not code:
            code = await self._allocate_category_code(tenant_id, kind)
        gl_code = str(payload.get("default_gl_account_code") or "").strip()
        item = await DataDictionaryService.create_item(
            tenant_id,
            DictionaryItemCreate(
                dictionary_uuid=str(dictionary.uuid),
                label=name,
                value=code,
                sort_order=int(payload.get("sort_order") or 0),
                is_active=bool(payload.get("is_active", True)),
                extra={"gl_account_code": gl_code} if gl_code else None,
            ),
            user=user,
        )
        await DataDictionaryService._clear_dictionary_cache(
            tenant_id,
            dictionary_code=dictionary.code,
            dictionary_uuid=str(dictionary.uuid),
        )
        return self._to_row(item)

    async def update_category(
        self,
        tenant_id: int,
        kind: Kind,
        category_id: int,
        payload: Dict[str, Any],
        user: Any = None,
    ) -> Dict[str, Any]:
        row = await self._item_in_kind(tenant_id, kind, category_id)
        data: Dict[str, Any] = {}
        if payload.get("name") is not None:
            name = str(payload.get("name") or "").strip()
            if not name:
                raise ValidationError("名称必填")
            if len(name) > _LABEL_MAX:
                raise ValidationError(f"类别名称不能超过{_LABEL_MAX}个字")
            data["label"] = name
        if payload.get("code"):
            data["value"] = str(payload["code"]).strip()
        if payload.get("is_active") is not None:
            data["is_active"] = bool(payload["is_active"])
        if payload.get("sort_order") is not None:
            data["sort_order"] = int(payload["sort_order"])
        if "default_gl_account_code" in payload:
            gl_code = str(payload.get("default_gl_account_code") or "").strip()
            extra = dict(row.extra) if isinstance(row.extra, dict) else {}
            if gl_code:
                extra["gl_account_code"] = gl_code
            else:
                extra.pop("gl_account_code", None)
            data["extra"] = extra or None
        if data:
            row = await DataDictionaryService.update_item(
                tenant_id,
                str(row.uuid),
                DictionaryItemUpdate(**data),
                user=user,
            )
            await row.fetch_related("dictionary")
            await DataDictionaryService._clear_dictionary_cache(
                tenant_id,
                dictionary_code=row.dictionary.code,
                dictionary_uuid=str(row.dictionary.uuid),
            )
        return self._to_row(row)

    async def delete_category(
        self, tenant_id: int, kind: Kind, category_id: int, user: Any = None
    ) -> None:
        del user
        row = await self._item_in_kind(tenant_id, kind, category_id)
        await row.fetch_related("dictionary")
        await DataDictionaryService.delete_item(tenant_id, str(row.uuid))
        await DataDictionaryService._clear_dictionary_cache(
            tenant_id,
            dictionary_code=row.dictionary.code,
            dictionary_uuid=str(row.dictionary.uuid),
        )

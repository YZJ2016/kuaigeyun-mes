"""材质档案服务：CRUD + 改名级联。

物料通过 texture_ref_id 引用档案；texture 文本列是显示名快照。
档案改名时按 texture_ref_id 级联更新引用物料的快照——只改引用了该档案的物料，
历史自由文本（texture_ref_id 为空）不受影响、不静默丢失。
"""

from __future__ import annotations

from typing import Any, Optional

from tortoise.expressions import Q
from tortoise.transactions import in_transaction

from apps.master_data.models.material import Material
from apps.master_data.models.material_texture import MaterialTexture
from core.utils.timezone_utils import resolve_business_datetime
from infra.exceptions.exceptions import NotFoundError, ValidationError
from infra.models.user import User


def _actor_fields(user: Optional[User], *, creating: bool) -> dict[str, Any]:
    if not user:
        return {}
    payload = {
        "updated_by": user.id,
        "updated_by_name": getattr(user, "full_name", None) or getattr(user, "username", None),
    }
    if creating:
        payload["created_by"] = user.id
        payload["created_by_name"] = payload["updated_by_name"]
    return payload


def _normalize_text(value: Any) -> str:
    return str(value or "").strip()


class MaterialTextureService:
    """材质档案 CRUD 与引用级联。"""

    @staticmethod
    async def list_textures(
        tenant_id: int,
        *,
        skip: int = 0,
        limit: int = 50,
        keyword: Optional[str] = None,
        is_active: Optional[bool] = None,
        sort_by: Optional[str] = None,
        sort_order: Optional[str] = None,
    ) -> tuple[list[MaterialTexture], int]:
        q = MaterialTexture.filter(tenant_id=tenant_id, deleted_at=None)
        if is_active is not None:
            q = q.filter(is_active=is_active)
        if keyword and keyword.strip():
            kw = keyword.strip()
            q = q.filter(
                Q(code__icontains=kw) | Q(name__icontains=kw) | Q(description__icontains=kw)
            )
        total = await q.count()
        if sort_by in {"code", "name", "sort_order", "is_active", "created_at", "updated_at"}:
            order = sort_by if (sort_order or "asc").lower() != "desc" else f"-{sort_by}"
        else:
            order = "sort_order"
        items = await q.order_by(order, "id").offset(skip).limit(limit)
        return items, total

    @staticmethod
    async def get_by_uuid(tenant_id: int, texture_uuid: str) -> MaterialTexture:
        row = await MaterialTexture.get_or_none(
            tenant_id=tenant_id, uuid=texture_uuid, deleted_at=None
        )
        if not row:
            raise NotFoundError("材质不存在")
        return row

    @staticmethod
    async def get_active_by_id(tenant_id: int, texture_id: int) -> MaterialTexture:
        row = await MaterialTexture.get_or_none(
            tenant_id=tenant_id, id=texture_id, deleted_at=None
        )
        if not row:
            raise ValidationError("所选材质不存在，请先在材质管理中维护")
        if not row.is_active:
            raise ValidationError(f"材质「{row.name}」已停用，不能选择")
        return row

    @staticmethod
    async def create_texture(
        tenant_id: int,
        data: dict[str, Any],
        *,
        user: Optional[User] = None,
    ) -> MaterialTexture:
        code = _normalize_text(data.get("code"))
        name = _normalize_text(data.get("name"))
        if not code:
            raise ValidationError("材质编码不能为空")
        if not name:
            raise ValidationError("材质名称不能为空")
        exists = await MaterialTexture.filter(
            tenant_id=tenant_id, code=code, deleted_at=None
        ).exists()
        if exists:
            raise ValidationError(f"材质编码已存在: {code}")
        return await MaterialTexture.create(
            tenant_id=tenant_id,
            code=code,
            name=name,
            is_active=bool(data.get("is_active", True)),
            sort_order=int(data.get("sort_order") or 0),
            description=(data.get("description") or None),
            **_actor_fields(user, creating=True),
        )

    @staticmethod
    async def update_texture(
        tenant_id: int,
        texture_uuid: str,
        data: dict[str, Any],
        *,
        user: Optional[User] = None,
    ) -> MaterialTexture:
        row = await MaterialTextureService.get_by_uuid(tenant_id, texture_uuid)
        patch: dict[str, Any] = {}
        old_name = row.name
        new_name: Optional[str] = None

        if "code" in data and data["code"] is not None:
            new_code = _normalize_text(data["code"])
            if not new_code:
                raise ValidationError("材质编码不能为空")
            if new_code != row.code:
                exists = await MaterialTexture.filter(
                    tenant_id=tenant_id, code=new_code, deleted_at=None
                ).exclude(id=row.id).exists()
                if exists:
                    raise ValidationError(f"材质编码已存在: {new_code}")
                patch["code"] = new_code

        if "name" in data and data["name"] is not None:
            new_name = _normalize_text(data["name"])
            if not new_name:
                raise ValidationError("材质名称不能为空")
            if new_name != old_name:
                patch["name"] = new_name
        if "is_active" in data and data["is_active"] is not None:
            patch["is_active"] = bool(data["is_active"])
        if "sort_order" in data and data["sort_order"] is not None:
            patch["sort_order"] = int(data["sort_order"])
        if "description" in data:
            patch["description"] = data["description"]

        if not patch:
            return row

        patch.update(_actor_fields(user, creating=False))
        async with in_transaction():
            await row.update_from_dict(patch).save()
            # 名称变更：级联更新引用本档案的物料 texture 快照（仅 texture_ref_id 命中的行；
            # 历史自由文本 texture_ref_id 为空，不受影响）。
            if new_name and new_name != old_name:
                await Material.filter(
                    tenant_id=tenant_id,
                    texture_ref_id=row.id,
                    deleted_at=None,
                ).update(texture=new_name)
        return await MaterialTextureService.get_by_uuid(tenant_id, texture_uuid)

    @staticmethod
    async def delete_texture(
        tenant_id: int,
        texture_uuid: str,
        *,
        user: Optional[User] = None,
    ) -> None:
        row = await MaterialTextureService.get_by_uuid(tenant_id, texture_uuid)
        in_use = await Material.filter(
            tenant_id=tenant_id,
            texture_ref_id=row.id,
            deleted_at=None,
        ).exists()
        if in_use:
            raise ValidationError("该材质已被物料引用，不能删除；可停用或先调整物料")
        await row.update_from_dict(
            {
                "deleted_at": resolve_business_datetime(),
                "is_active": False,
                **_actor_fields(user, creating=False),
            }
        ).save()

"""材质档案 API。"""

from __future__ import annotations

import uuid
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException as FastAPIHTTPException, Query, status
from loguru import logger

from apps.master_data.api._master_data_route_access import require_master_data_module_access
from apps.master_data.schemas.material_texture_schemas import (
    MaterialTextureCreate,
    MaterialTextureListResponse,
    MaterialTextureResponse,
    MaterialTextureUpdate,
)
from apps.master_data.services.material_texture_service import MaterialTextureService
from core.api.deps.access import require_permission_codes
from core.config.affiliate_read_allowlist import permission_codes_for_entry_id
from core.api.deps.deps import get_current_tenant, get_current_user
from infra.exceptions.exceptions import NotFoundError, ValidationError
from infra.models.user import User

# 下拉/展示：登记 affiliate_read_allowlist；CRUD 仍走 material-texture
_TEXTURE_CATALOG_READ = Depends(
    require_permission_codes(
        *permission_codes_for_entry_id("master_data_texture_catalog_read"),
        require_all=False,
    )
)
_TEXTURE_MANAGE = Depends(require_master_data_module_access("material-texture"))

router = APIRouter(
    prefix="/materials",
    tags=["App - Master Data - Textures"],
)


def _http(status_code: int, message: str) -> FastAPIHTTPException:
    trace_id = uuid.uuid4().hex
    logger.warning(
        "master_data_textures_api_error trace_id={} status_code={} message={}",
        trace_id,
        status_code,
        message,
    )
    return FastAPIHTTPException(
        status_code=status_code,
        detail={"message": message, "trace_id": trace_id},
    )


@router.get(
    "/textures",
    response_model=MaterialTextureListResponse,
    summary="List material textures",
    dependencies=[_TEXTURE_CATALOG_READ],
)
async def list_textures(
    tenant_id: Annotated[int, Depends(get_current_tenant)],
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=500),
    keyword: Optional[str] = Query(None),
    is_active: Optional[bool] = Query(None),
    sort_by: Optional[str] = Query(None),
    sort_order: Optional[str] = Query(None),
):
    items, total = await MaterialTextureService.list_textures(
        tenant_id,
        skip=skip,
        limit=limit,
        keyword=keyword,
        is_active=is_active,
        sort_by=sort_by,
        sort_order=sort_order,
    )
    return MaterialTextureListResponse(
        items=[MaterialTextureResponse.model_validate(i) for i in items],
        total=total,
    )


@router.post(
    "/textures",
    response_model=MaterialTextureResponse,
    summary="Create material texture",
    dependencies=[_TEXTURE_MANAGE],
)
async def create_texture(
    data: MaterialTextureCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    tenant_id: Annotated[int, Depends(get_current_tenant)],
):
    try:
        row = await MaterialTextureService.create_texture(
            tenant_id, data.model_dump(), user=current_user
        )
        return MaterialTextureResponse.model_validate(row)
    except ValidationError as e:
        raise _http(status.HTTP_400_BAD_REQUEST, getattr(e, "message", None) or str(e))


@router.get(
    "/textures/{texture_uuid}",
    response_model=MaterialTextureResponse,
    summary="Get material texture",
    dependencies=[_TEXTURE_CATALOG_READ],
)
async def get_texture(
    texture_uuid: str,
    tenant_id: Annotated[int, Depends(get_current_tenant)],
):
    try:
        row = await MaterialTextureService.get_by_uuid(tenant_id, texture_uuid)
        return MaterialTextureResponse.model_validate(row)
    except NotFoundError as e:
        raise _http(status.HTTP_404_NOT_FOUND, getattr(e, "message", None) or str(e))


@router.put(
    "/textures/{texture_uuid}",
    response_model=MaterialTextureResponse,
    summary="Update material texture",
    dependencies=[_TEXTURE_MANAGE],
)
async def update_texture(
    texture_uuid: str,
    data: MaterialTextureUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    tenant_id: Annotated[int, Depends(get_current_tenant)],
):
    try:
        row = await MaterialTextureService.update_texture(
            tenant_id, texture_uuid, data.model_dump(exclude_unset=True), user=current_user
        )
        return MaterialTextureResponse.model_validate(row)
    except NotFoundError as e:
        raise _http(status.HTTP_404_NOT_FOUND, getattr(e, "message", None) or str(e))
    except ValidationError as e:
        raise _http(status.HTTP_400_BAD_REQUEST, getattr(e, "message", None) or str(e))


@router.delete(
    "/textures/{texture_uuid}",
    summary="Delete material texture",
    dependencies=[_TEXTURE_MANAGE],
)
async def delete_texture(
    texture_uuid: str,
    current_user: Annotated[User, Depends(get_current_user)],
    tenant_id: Annotated[int, Depends(get_current_tenant)],
):
    try:
        await MaterialTextureService.delete_texture(tenant_id, texture_uuid, user=current_user)
        return {"success": True}
    except NotFoundError as e:
        raise _http(status.HTTP_404_NOT_FOUND, getattr(e, "message", None) or str(e))
    except ValidationError as e:
        raise _http(status.HTTP_400_BAD_REQUEST, getattr(e, "message", None) or str(e))

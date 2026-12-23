"""集团主数据分配 API（spec 527）。"""

from __future__ import annotations

import uuid
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from loguru import logger

from apps.master_data.schemas.group_distribution_schemas import (
    GroupAssignmentActionRequest,
    GroupAssignmentResponse,
    GroupDistributeRequest,
    GroupDistributionResultResponse,
    GroupDistributionTargetResponse,
    GroupSyncRequest,
)
from apps.master_data.services.group_distribution_service import (
    GroupDataDistributionService,
    normalize_object_type,
)
from core.api.deps.access import AuthContext, ensure_permission_codes, get_auth_context
from core.api.deps.deps import get_current_tenant, get_current_user
from infra.exceptions.exceptions import AuthorizationError, ConflictError, NotFoundError, ValidationError
from infra.models.tenant import Tenant
from infra.models.user import User

router = APIRouter(prefix="/group-data-distribution", tags=["App - Master Data - Group Distribution"])

_OBJECT_PERMISSION_MODULE = {
    "material": "material",
    "customer": "supply-chain:customer",
    "supplier": "supply-chain:supplier",
}


def require_group_distribution_access(action: str):
    """按路径/查询中的对象类型校验既有主数据权限码。"""

    async def dependency(
        request: Request,
        auth: AuthContext = Depends(get_auth_context),
        tenant_id: int = Depends(get_current_tenant),
    ) -> AuthContext:
        raw_type = request.path_params.get("object_type") or request.query_params.get("objectType")
        try:
            object_type = normalize_object_type(str(raw_type or ""))
        except ValidationError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
        module = _OBJECT_PERMISSION_MODULE[object_type]
        await ensure_permission_codes(
            auth,
            tenant_id,
            request,
            [f"master-data:{module}:{action}"],
            require_all=False,
            check_abac=False,
        )
        auth.tenant_id = tenant_id
        return auth

    return dependency


def _http_error(status_code: int, message: str, route: str, tenant_id: int) -> HTTPException:
    trace_id = uuid.uuid4().hex
    logger.warning(
        "group_distribution_api_error trace_id={} tenant_id={} route={} status_code={} message={}",
        trace_id,
        tenant_id,
        route,
        status_code,
        message,
    )
    return HTTPException(
        status_code=status_code,
        detail={"message": message, "trace_id": trace_id},
    )


def _raise_domain_error(exc: Exception, route: str, tenant_id: int) -> None:
    if isinstance(exc, AuthorizationError):
        raise _http_error(status.HTTP_403_FORBIDDEN, str(exc), route, tenant_id)
    if isinstance(exc, NotFoundError):
        raise _http_error(status.HTTP_404_NOT_FOUND, str(exc), route, tenant_id)
    if isinstance(exc, ConflictError):
        raise _http_error(status.HTTP_409_CONFLICT, str(exc), route, tenant_id)
    if isinstance(exc, ValidationError):
        raise _http_error(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc), route, tenant_id)
    raise exc


@router.get(
    "/targets",
    response_model=list[GroupDistributionTargetResponse],
    response_model_by_alias=True,
    summary="List group distribution target subsidiaries",
    dependencies=[Depends(require_group_distribution_access("read"))],
)
async def list_distribution_targets(
    tenant_id: Annotated[int, Depends(get_current_tenant)],
    object_type: Annotated[str, Query(alias="objectType")],
):
    try:
        rows = await GroupDataDistributionService().list_available_targets(tenant_id)
        return rows
    except (AuthorizationError, ValidationError, NotFoundError, ConflictError) as exc:
        _raise_domain_error(exc, "/group-data-distribution/targets", tenant_id)


@router.post(
    "/{object_type}/distribute",
    response_model=list[GroupDistributionResultResponse],
    response_model_by_alias=True,
    summary="Distribute master data to subsidiaries",
    dependencies=[Depends(require_group_distribution_access("assign"))],
)
async def distribute_master_data(
    object_type: str,
    data: GroupDistributeRequest,
    tenant_id: Annotated[int, Depends(get_current_tenant)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    try:
        return await GroupDataDistributionService().distribute(
            source_tenant_id=tenant_id,
            object_type=object_type,
            source_record_uuids=data.source_record_uuids,
            target_tenant_ids=data.target_tenant_ids,
            same_code_strategy=data.same_code_strategy,
            current_user_id=current_user.id,
        )
    except (AuthorizationError, ValidationError, NotFoundError, ConflictError) as exc:
        _raise_domain_error(exc, "/group-data-distribution/distribute", tenant_id)


@router.post(
    "/{object_type}/sync",
    response_model=list[GroupDistributionResultResponse],
    response_model_by_alias=True,
    summary="Synchronize locked fields to subsidiaries",
    dependencies=[Depends(require_group_distribution_access("assign"))],
)
async def sync_master_data(
    object_type: str,
    data: GroupSyncRequest,
    tenant_id: Annotated[int, Depends(get_current_tenant)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    try:
        return await GroupDataDistributionService().sync_assignments(
            source_tenant_id=tenant_id,
            object_type=object_type,
            source_record_uuids=data.source_record_uuids,
            target_tenant_ids=data.target_tenant_ids,
            current_user_id=current_user.id,
        )
    except (AuthorizationError, ValidationError, NotFoundError, ConflictError) as exc:
        _raise_domain_error(exc, "/group-data-distribution/sync", tenant_id)


async def _finish_assignments(
    object_type: str,
    data: GroupAssignmentActionRequest,
    tenant_id: int,
    current_user: User,
    action: str,
):
    try:
        return await GroupDataDistributionService().finish_assignments(
            source_tenant_id=tenant_id,
            object_type=object_type,
            source_record_uuids=data.source_record_uuids,
            target_tenant_ids=data.target_tenant_ids,
            action=action,
            current_user_id=current_user.id,
        )
    except (AuthorizationError, ValidationError, NotFoundError, ConflictError) as exc:
        _raise_domain_error(exc, f"/group-data-distribution/{action}", tenant_id)


@router.post(
    "/{object_type}/release",
    response_model=list[GroupDistributionResultResponse],
    response_model_by_alias=True,
    summary="Release master data from group control",
    dependencies=[Depends(require_group_distribution_access("assign"))],
)
async def release_master_data(
    object_type: str,
    data: GroupAssignmentActionRequest,
    tenant_id: Annotated[int, Depends(get_current_tenant)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    return await _finish_assignments(object_type, data, tenant_id, current_user, "release")


@router.post(
    "/{object_type}/cancel",
    response_model=list[GroupDistributionResultResponse],
    response_model_by_alias=True,
    summary="Cancel master data distribution",
    dependencies=[Depends(require_group_distribution_access("assign"))],
)
async def cancel_master_data_distribution(
    object_type: str,
    data: GroupAssignmentActionRequest,
    tenant_id: Annotated[int, Depends(get_current_tenant)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    return await _finish_assignments(object_type, data, tenant_id, current_user, "cancel")


@router.get(
    "/{object_type}/assignments",
    response_model=list[GroupAssignmentResponse],
    response_model_by_alias=True,
    summary="List group distribution assignments",
    dependencies=[Depends(require_group_distribution_access("read"))],
)
async def list_master_data_assignments(
    object_type: str,
    tenant_id: Annotated[int, Depends(get_current_tenant)],
    source_record_uuids: Annotated[Optional[str], Query(alias="sourceRecordUuids")] = None,
):
    try:
        uuids = [
            item.strip()
            for item in (source_record_uuids or "").split(",")
            if item.strip()
        ] or None
        relations = await GroupDataDistributionService().list_assignments(
            source_tenant_id=tenant_id,
            object_type=object_type,
            source_record_uuids=uuids,
        )
        tenant_ids = list({row.target_tenant_id for row in relations})
        tenants = {
            row.id: row
            for row in await Tenant.filter(id__in=tenant_ids).all()
        } if tenant_ids else {}
        return [
            GroupAssignmentResponse(
                id=row.id,
                objectType=row.object_type,
                sourceTenantId=row.source_tenant_id,
                sourceRecordId=row.source_record_id,
                sourceRecordUuid=row.source_record_uuid,
                sourceRecordCode=row.source_record_code,
                targetTenantId=row.target_tenant_id,
                targetTenantName=getattr(tenants.get(row.target_tenant_id), "name", None),
                targetRecordId=row.target_record_id,
                targetRecordUuid=row.target_record_uuid,
                status=row.status.value if hasattr(row.status, "value") else str(row.status),
                lockedFields=list(row.locked_fields or []),
                createdAt=row.created_at,
                updatedAt=row.updated_at,
            )
            for row in relations
        ]
    except (AuthorizationError, ValidationError, NotFoundError, ConflictError) as exc:
        _raise_domain_error(exc, "/group-data-distribution/assignments", tenant_id)

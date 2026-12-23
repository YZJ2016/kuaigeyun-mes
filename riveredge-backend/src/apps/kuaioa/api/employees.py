"""员工档案 API。"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status

from apps.common.bulk_import import BulkCreateResponse
from apps.kuaioa.schemas.employee import (
    EmployeeAccountQuickCreateRequest,
    EmployeeAccountQuickCreateResponse,
    EmployeeBulkCreateRequest,
    EmployeeProfileCreate,
    EmployeeProfileUpdate,
)
from apps.kuaioa.services.employee_service import EmployeeProfileService
from core.api.deps.access import require_permission_codes
from core.api.deps.deps import get_current_tenant
from core.schemas.group_assignment import (
    GroupAssignmentBatchResponse,
    GroupAssignmentRelationListResponse,
    GroupAssignmentTargetsResponse,
    GroupEmployeeActionRequest,
    GroupEmployeeBatchAssignRequest,
)
from core.services.organization.group_account_distribution_service import (
    GroupAccountDistributionService,
)
from infra.api.deps.deps import get_current_user
from infra.exceptions.exceptions import (
    AuthorizationError,
    BusinessLogicError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from infra.models.group_assignment import GroupAssignmentStatus
from infra.models.user import User

router = APIRouter(prefix="/employees", tags=["App - Kuaioa - Employees"])
service = EmployeeProfileService()


@router.get("", summary="List employee profiles")
async def list_employees(
    keyword: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    employment_type: Optional[str] = Query(None),
    workshop_name: Optional[str] = Query(None),
    department_name: Optional[str] = Query(None),
    _auth=Depends(require_permission_codes("kuaioa:employee:read")),
    tenant_id: int = Depends(get_current_tenant),
):
    rows = await service.list_profiles(
        tenant_id,
        keyword=keyword,
        status=status_filter,
        employment_type=employment_type,
        workshop_name=workshop_name,
        department_name=department_name,
    )
    return {"data": rows, "total": len(rows), "success": True}


@router.get("/movements", summary="List hire/leave movements in month")
async def list_employee_movements(
    year_month: str = Query(..., min_length=7, max_length=7),
    workshop_name: Optional[str] = Query(None),
    movement_type: Optional[str] = Query(None),
    _auth=Depends(require_permission_codes("kuaioa:employee:read")),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        rows = await service.list_movements(
            tenant_id,
            year_month,
            workshop_name=workshop_name,
            movement_type=movement_type,
        )
        return {"data": rows, "total": len(rows), "success": True}
    except BusinessLogicError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"message": str(e)})


@router.post(
    "/batch-create",
    response_model=BulkCreateResponse,
    response_model_by_alias=True,
    summary="Batch create employee profiles",
)
async def bulk_create_employees(
    data: EmployeeBulkCreateRequest,
    current_user: User = Depends(get_current_user),
    _auth=Depends(require_permission_codes("kuaioa:employee:create")),
    tenant_id: int = Depends(get_current_tenant),
):
    """
    批量创建员工档案（Excel / UniImport 分片）。

    - 单次最多 200 条；前端按分片循环调用。
    - 单条失败不回滚已成功行，失败原因见 failedItems。
    """
    result = await service.bulk_create_profiles(
        tenant_id, list(data.items), current_user.id
    )
    return result


@router.post(
    "/quick-create-account",
    response_model=EmployeeAccountQuickCreateResponse,
    summary="Quick-create a PC Web login account for an employee",
)
async def quick_create_employee_account(
    data: EmployeeAccountQuickCreateRequest,
    current_user: User = Depends(get_current_user),
    _auth=Depends(require_permission_codes("kuaioa:employee:create")),
    tenant_id: int = Depends(get_current_tenant),
):
    """
    员工档案旁「一键创建账号」：生成登录账号 + 随机初始密码，无角色。

    initial_password 仅在本次响应中返回，需管理员交付员工本人。
    """
    try:
        return await service.create_linked_account(
            tenant_id, data, operator_user_id=current_user.id
        )
    except BusinessLogicError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"message": str(e)})


def _raise_group_assignment_http_error(exc: Exception) -> None:
    if isinstance(exc, AuthorizationError):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    if isinstance(exc, NotFoundError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    if isinstance(exc, ConflictError):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    if isinstance(exc, ValidationError):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    raise exc


@router.get("/group-assignments/targets", summary="List group assignment target subsidiaries")
async def list_employee_group_assignment_targets(
    _auth=Depends(require_permission_codes("kuaioa:employee:read")),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        items = await GroupAccountDistributionService().list_available_targets(
            source_tenant_id=tenant_id
        )
        return {"data": GroupAssignmentTargetsResponse(items=items), "success": True}
    except Exception as exc:
        _raise_group_assignment_http_error(exc)


@router.post("/group-assignments/assign", summary="Assign employees to subsidiaries")
async def assign_employees_to_group_targets(
    data: GroupEmployeeBatchAssignRequest,
    current_user: User = Depends(get_current_user),
    _auth=Depends(require_permission_codes("kuaioa:employee:assign")),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        result = await GroupAccountDistributionService().assign_employees(
            source_tenant_id=tenant_id,
            source_record_ids=data.source_record_ids,
            target_tenant_ids=data.target_tenant_ids,
            same_code_strategy=data.same_code_strategy,
            current_user_id=current_user.id,
        )
        return {"data": GroupAssignmentBatchResponse(**result), "success": True}
    except Exception as exc:
        _raise_group_assignment_http_error(exc)


@router.post("/group-assignments/sync", summary="Sync assigned employees")
async def sync_employees_to_group_targets(
    data: GroupEmployeeActionRequest,
    current_user: User = Depends(get_current_user),
    _auth=Depends(require_permission_codes("kuaioa:employee:assign")),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        result = await GroupAccountDistributionService().sync_employees(
            source_tenant_id=tenant_id,
            source_record_ids=data.source_record_ids,
            target_tenant_ids=data.target_tenant_ids,
            current_user_id=current_user.id,
        )
        return {"data": GroupAssignmentBatchResponse(**result), "success": True}
    except Exception as exc:
        _raise_group_assignment_http_error(exc)


@router.post("/group-assignments/release", summary="Release assigned employees")
async def release_employees_from_group_control(
    data: GroupEmployeeActionRequest,
    current_user: User = Depends(get_current_user),
    _auth=Depends(require_permission_codes("kuaioa:employee:assign")),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        result = await GroupAccountDistributionService().finish_employees(
            source_tenant_id=tenant_id,
            source_record_ids=data.source_record_ids,
            target_tenant_ids=data.target_tenant_ids,
            finish_status=GroupAssignmentStatus.RELEASED,
            current_user_id=current_user.id,
        )
        return {"data": GroupAssignmentBatchResponse(**result), "success": True}
    except Exception as exc:
        _raise_group_assignment_http_error(exc)


@router.post("/group-assignments/cancel", summary="Cancel employee assignments")
async def cancel_employees_group_assignment(
    data: GroupEmployeeActionRequest,
    current_user: User = Depends(get_current_user),
    _auth=Depends(require_permission_codes("kuaioa:employee:assign")),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        result = await GroupAccountDistributionService().finish_employees(
            source_tenant_id=tenant_id,
            source_record_ids=data.source_record_ids,
            target_tenant_ids=data.target_tenant_ids,
            finish_status=GroupAssignmentStatus.CANCELLED,
            current_user_id=current_user.id,
        )
        return {"data": GroupAssignmentBatchResponse(**result), "success": True}
    except Exception as exc:
        _raise_group_assignment_http_error(exc)


@router.get(
    "/group-assignments/by-source/{profile_id}",
    summary="List employee group assignments",
)
async def list_employee_group_assignments(
    profile_id: int = Path(..., ge=1),
    _auth=Depends(require_permission_codes("kuaioa:employee:read")),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        items = await GroupAccountDistributionService().list_employee_assignments(
            source_tenant_id=tenant_id,
            source_record_id=profile_id,
        )
        return {"data": GroupAssignmentRelationListResponse(items=items), "success": True}
    except Exception as exc:
        _raise_group_assignment_http_error(exc)


@router.get("/{profile_id}", summary="Get employee profile")
async def get_employee(
    profile_id: int = Path(..., ge=1),
    _auth=Depends(require_permission_codes("kuaioa:employee:read")),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        row = await service.get_profile(tenant_id, profile_id)
        return {"data": row, "success": True}
    except NotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"message": str(e)})


@router.post("", status_code=status.HTTP_201_CREATED, summary="Create employee profile")
async def create_employee(
    data: EmployeeProfileCreate,
    current_user: User = Depends(get_current_user),
    _auth=Depends(require_permission_codes("kuaioa:employee:create")),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        row = await service.create_profile(tenant_id, data, current_user.id)
        return {"data": row, "success": True}
    except BusinessLogicError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"message": str(e)})


@router.put("/{profile_id}", summary="Update employee profile")
async def update_employee(
    data: EmployeeProfileUpdate,
    profile_id: int = Path(..., ge=1),
    current_user: User = Depends(get_current_user),
    _auth=Depends(require_permission_codes("kuaioa:employee:update")),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        row = await service.update_profile(tenant_id, profile_id, data, current_user.id)
        return {"data": row, "success": True}
    except NotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"message": str(e)})
    except AuthorizationError as e:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"message": str(e)})
    except BusinessLogicError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"message": str(e)})


@router.delete("/{profile_id}", summary="Delete employee profile")
async def delete_employee(
    profile_id: int = Path(..., ge=1),
    current_user: User = Depends(get_current_user),
    _auth=Depends(require_permission_codes("kuaioa:employee:delete")),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        await service.delete_profile(tenant_id, profile_id, current_user.id)
        return {"success": True}
    except NotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"message": str(e)})

"""费用报销单 API。"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status

from apps.kuaioa.schemas.expense import ExpenseRequestCreate, ExpenseRequestUpdate
from apps.kuaioa.services.expense_service import ExpenseRequestService
from core.api.deps.access import require_permission_codes
from core.api.deps.deps import get_current_tenant
from infra.api.deps.deps import get_current_user
from infra.exceptions.exceptions import BusinessLogicError, NotFoundError
from infra.models.user import User

router = APIRouter(prefix="/expenses", tags=["App - Kuaioa - Expense"])
service = ExpenseRequestService()


@router.get("/requests", summary="List expense requests")
async def list_expense_requests(
    keyword: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    _auth=Depends(require_permission_codes("kuaioa:expense:read")),
    tenant_id: int = Depends(get_current_tenant),
):
    rows = await service.list_requests(tenant_id, keyword=keyword, status=status_filter)
    return {"data": rows, "total": len(rows), "success": True}


@router.get("/requests/{request_id}", summary="Get expense request")
async def get_expense_request(
    request_id: int = Path(..., ge=1),
    _auth=Depends(require_permission_codes("kuaioa:expense:read")),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        row = await service.get_request(tenant_id, request_id)
        return {"data": row, "success": True}
    except NotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"message": str(e)})


@router.post("/requests", status_code=status.HTTP_201_CREATED, summary="Create expense request")
async def create_expense_request(
    data: ExpenseRequestCreate,
    current_user: User = Depends(get_current_user),
    _auth=Depends(require_permission_codes("kuaioa:expense:create")),
    tenant_id: int = Depends(get_current_tenant),
):
    row = await service.create_request(tenant_id, data, current_user)
    return {"data": row, "success": True}


@router.put("/requests/{request_id}", summary="Update expense request")
async def update_expense_request(
    data: ExpenseRequestUpdate,
    request_id: int = Path(..., ge=1),
    current_user: User = Depends(get_current_user),
    _auth=Depends(require_permission_codes("kuaioa:expense:update")),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        row = await service.update_request(tenant_id, request_id, data, current_user)
        return {"data": row, "success": True}
    except (NotFoundError, BusinessLogicError) as e:
        code = status.HTTP_404_NOT_FOUND if isinstance(e, NotFoundError) else status.HTTP_409_CONFLICT
        raise HTTPException(status_code=code, detail={"message": str(e)})


@router.delete("/requests/{request_id}", summary="Delete expense request")
async def delete_expense_request(
    request_id: int = Path(..., ge=1),
    current_user: User = Depends(get_current_user),
    _auth=Depends(require_permission_codes("kuaioa:expense:delete")),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        await service.delete_request(tenant_id, request_id, current_user)
        return {"success": True}
    except (NotFoundError, BusinessLogicError) as e:
        code = status.HTTP_404_NOT_FOUND if isinstance(e, NotFoundError) else status.HTTP_409_CONFLICT
        raise HTTPException(status_code=code, detail={"message": str(e)})


@router.post("/requests/{request_id}/submit", summary="Submit expense request")
async def submit_expense_request(
    request_id: int = Path(..., ge=1),
    current_user: User = Depends(get_current_user),
    _auth=Depends(require_permission_codes("kuaioa:expense:submit")),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        row = await service.submit_request(tenant_id, request_id, current_user.id)
        return {"data": row, "success": True}
    except (NotFoundError, BusinessLogicError) as e:
        code = status.HTTP_404_NOT_FOUND if isinstance(e, NotFoundError) else status.HTTP_409_CONFLICT
        raise HTTPException(status_code=code, detail={"message": str(e)})


@router.post("/requests/{request_id}/revoke", summary="Revoke expense request")
async def revoke_expense_request(
    request_id: int = Path(..., ge=1),
    current_user: User = Depends(get_current_user),
    _auth=Depends(require_permission_codes("kuaioa:expense:revoke")),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        row = await service.revoke_request(tenant_id, request_id, current_user.id)
        return {"data": row, "success": True}
    except (NotFoundError, BusinessLogicError) as e:
        code = status.HTTP_404_NOT_FOUND if isinstance(e, NotFoundError) else status.HTTP_409_CONFLICT
        raise HTTPException(status_code=code, detail={"message": str(e)})

"""备件入库单 API。"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from core.api.deps.access import require_permission_codes
from core.api.deps.deps import get_current_tenant
from infra.api.deps.deps import get_current_user as soil_get_current_user
from infra.exceptions.exceptions import NotFoundError, ValidationError
from infra.models.user import User

from apps.kuaizhizao.schemas.spare_part_receipt import (
    SparePartReceiptCreate,
    SparePartReceiptLineResponse,
    SparePartReceiptListResponse,
    SparePartReceiptResponse,
    SparePartReceiptUpdate,
)
from apps.kuaizhizao.services.spare_part_receipt_service import SparePartReceiptService

router = APIRouter(prefix="/spare-part-receipts", tags=["App - Kuaige Zhizao - Spare Part Receipts"])
service = SparePartReceiptService()


def _response(header, lines=None) -> SparePartReceiptResponse:
    resp = SparePartReceiptResponse.model_validate(header)
    if lines is not None:
        resp.lines = [SparePartReceiptLineResponse.model_validate(line) for line in lines]
    return resp


def _raise_service_error(exc: Exception):
    code = status.HTTP_404_NOT_FOUND if isinstance(exc, NotFoundError) else status.HTTP_422_UNPROCESSABLE_ENTITY
    raise HTTPException(status_code=code, detail=str(exc))


@router.post(
    "",
    response_model=SparePartReceiptResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permission_codes("kuaizhizao:spare-part-receipt:create"))],
)
async def create_spare_part_receipt(
    data: SparePartReceiptCreate,
    current_user: User = Depends(soil_get_current_user),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        header = await service.create(
            tenant_id,
            data,
            operator_id=current_user.id,
            operator_name=current_user.full_name or current_user.username,
            current_user=current_user,
        )
        lines = await service._load_lines(tenant_id, header.id)
        return _response(header, lines)
    except (ValidationError, NotFoundError) as exc:
        _raise_service_error(exc)


@router.get(
    "",
    response_model=SparePartReceiptListResponse,
    dependencies=[Depends(require_permission_codes("kuaizhizao:spare-part-receipt:read"))],
)
async def list_spare_part_receipts(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=200),
    keyword: Optional[str] = Query(None, description="模糊搜索"),
    search: Optional[str] = Query(None, description="搜索关键词（与 keyword 等价）"),
    order_by: Optional[str] = Query(None, description="排序字段"),
    receipt_start_date: Optional[str] = Query(None, description="入库日期起"),
    receipt_end_date: Optional[str] = Query(None, description="入库日期止"),
    created_start_date: Optional[str] = Query(None, description="创建日期起"),
    created_end_date: Optional[str] = Query(None, description="创建日期止"),
    updated_start_date: Optional[str] = Query(None, description="更新日期起"),
    updated_end_date: Optional[str] = Query(None, description="更新日期止"),
    tenant_id: int = Depends(get_current_tenant),
):
    rows, total = await service.list(
        tenant_id,
        skip,
        limit,
        keyword=keyword,
        search=search,
        order_by=order_by,
        receipt_start_date=receipt_start_date,
        receipt_end_date=receipt_end_date,
        created_start_date=created_start_date,
        created_end_date=created_end_date,
        updated_start_date=updated_start_date,
        updated_end_date=updated_end_date,
    )
    items = []
    for row in rows:
        lines = await service._load_lines(tenant_id, row.id)
        items.append(_response(row, lines))
    return SparePartReceiptListResponse(items=items, total=total, skip=skip, limit=limit)


@router.get(
    "/{row_id}",
    response_model=SparePartReceiptResponse,
    dependencies=[Depends(require_permission_codes("kuaizhizao:spare-part-receipt:read"))],
)
async def get_spare_part_receipt(row_id: int, tenant_id: int = Depends(get_current_tenant)):
    try:
        header = await service.get(tenant_id, row_id)
        lines = await service._load_lines(tenant_id, header.id)
        return _response(header, lines)
    except NotFoundError as exc:
        _raise_service_error(exc)


@router.put(
    "/{row_id}",
    response_model=SparePartReceiptResponse,
    dependencies=[Depends(require_permission_codes("kuaizhizao:spare-part-receipt:update"))],
)
async def update_spare_part_receipt(
    row_id: int,
    data: SparePartReceiptUpdate,
    current_user: User = Depends(soil_get_current_user),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        header = await service.update(
            tenant_id,
            row_id,
            data,
            operator_id=current_user.id,
            operator_name=current_user.full_name or current_user.username,
            current_user=current_user,
        )
        lines = await service._load_lines(tenant_id, header.id)
        return _response(header, lines)
    except (ValidationError, NotFoundError) as exc:
        _raise_service_error(exc)


@router.delete(
    "/{row_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_permission_codes("kuaizhizao:spare-part-receipt:delete"))],
)
async def delete_spare_part_receipt(
    row_id: int,
    current_user: User = Depends(soil_get_current_user),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        await service.delete(
            tenant_id,
            row_id,
            operator_id=current_user.id,
            operator_name=current_user.full_name or current_user.username,
            current_user=current_user,
        )
    except (ValidationError, NotFoundError) as exc:
        _raise_service_error(exc)

"""销售订单员工评论。鉴权沿用销售订单路由，动作固定为 read。"""

from fastapi import APIRouter, Depends, Path
from fastapi import HTTPException

from core.api.deps import get_current_tenant, get_current_user
from infra.exceptions.exceptions import AuthorizationError, NotFoundError, ValidationError
from infra.models.user import User

from apps.kuaizhizao.schemas.document_staff_comment import (
    DocumentStaffCommentCreate,
    DocumentStaffCommentOut,
)
from apps.kuaizhizao.services import document_staff_comment_service as comment_service

router = APIRouter()


def _http(exc: NotFoundError | AuthorizationError | ValidationError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get(
    "/{sales_order_id}/staff-comments",
    response_model=list[DocumentStaffCommentOut],
    summary="销售订单员工评论",
)
async def list_staff_comments(
    sales_order_id: int = Path(..., description="销售订单ID"),
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        return await comment_service.list_sales_order_staff_comments(
            tenant_id=tenant_id,
            user=current_user,
            sales_order_id=sales_order_id,
        )
    except (NotFoundError, AuthorizationError, ValidationError) as exc:
        raise _http(exc) from exc


@router.post(
    "/{sales_order_id}/staff-comments",
    response_model=DocumentStaffCommentOut,
    summary="发表销售订单员工评论",
)
async def create_staff_comment(
    payload: DocumentStaffCommentCreate,
    sales_order_id: int = Path(..., description="销售订单ID"),
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        return await comment_service.create_sales_order_staff_comment(
            tenant_id=tenant_id,
            user=current_user,
            sales_order_id=sales_order_id,
            body=payload.body,
            mention_user_ids=payload.mention_user_ids,
        )
    except (NotFoundError, AuthorizationError, ValidationError) as exc:
        raise _http(exc) from exc


@router.delete(
    "/{sales_order_id}/staff-comments/{comment_id}",
    status_code=204,
    summary="删除自己的销售订单员工评论",
)
async def delete_staff_comment(
    sales_order_id: int = Path(..., description="销售订单ID"),
    comment_id: int = Path(..., description="评论ID"),
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        await comment_service.delete_sales_order_staff_comment(
            tenant_id=tenant_id,
            user=current_user,
            sales_order_id=sales_order_id,
            comment_id=comment_id,
        )
    except (NotFoundError, AuthorizationError, ValidationError) as exc:
        raise _http(exc) from exc

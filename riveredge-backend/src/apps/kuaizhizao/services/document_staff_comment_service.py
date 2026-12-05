"""单据员工评论。能读销售订单的内部用户可看、可发；外协不可见。"""

from infra.exceptions.exceptions import AuthorizationError, NotFoundError, ValidationError
from infra.models.user import User

from apps.kuaizhizao.models.document_staff_comment import DocumentStaffComment
from apps.kuaizhizao.models.sales_order import SalesOrder
from apps.kuaizhizao.schemas.document_staff_comment import DocumentStaffCommentOut

SALES_ORDER_DOCUMENT_TYPE = "sales_order"


def _author_name(user: User) -> str:
    full = (user.full_name or "").strip()
    if full:
        return full
    return (user.username or "").strip()


async def _assert_internal_reader(tenant_id: int, user: User) -> None:
    from core.services.authorization.data_scope_service import DataScopeService
    from core.services.authorization.user_permission_service import UserPermissionService

    if await UserPermissionService.is_admin_bypass(user, tenant_id):
        return
    roles = await DataScopeService._load_active_roles(user.id, tenant_id)
    if any(DataScopeService._role_is_external_partner(role) for role in roles):
        raise AuthorizationError("外协账号不能查看或发表单据评论")


async def _assert_sales_order(tenant_id: int, sales_order_id: int) -> None:
    exists = await SalesOrder.filter(
        id=sales_order_id,
        tenant_id=tenant_id,
        deleted_at__isnull=True,
    ).exists()
    if not exists:
        raise NotFoundError("销售订单", str(sales_order_id))


def _to_out(row: DocumentStaffComment) -> DocumentStaffCommentOut:
    return DocumentStaffCommentOut(
        id=row.id,
        body=row.body,
        created_by=row.created_by,
        created_by_name=row.created_by_name,
        created_at=row.created_at,
    )


async def list_sales_order_staff_comments(
    *,
    tenant_id: int,
    user: User,
    sales_order_id: int,
) -> list[DocumentStaffCommentOut]:
    await _assert_internal_reader(tenant_id, user)
    await _assert_sales_order(tenant_id, sales_order_id)
    rows = await DocumentStaffComment.filter(
        tenant_id=tenant_id,
        document_type=SALES_ORDER_DOCUMENT_TYPE,
        document_id=sales_order_id,
    ).order_by("created_at", "id")
    return [_to_out(row) for row in rows]


def _is_external_partner(roles: list) -> bool:
    from core.services.authorization.data_scope_service import DataScopeService

    return any(DataScopeService._role_is_external_partner(role) for role in roles)


async def _mention_recipients(tenant_id: int, author_id: int, mention_user_ids: list[int]) -> list[User]:
    unique_ids = list(dict.fromkeys(user_id for user_id in mention_user_ids if user_id != author_id))
    if not unique_ids:
        return []
    users = await User.filter(
        tenant_id=tenant_id,
        id__in=unique_ids,
        is_active=True,
    ).prefetch_related("roles")
    found = {row.id: row for row in users}
    missing = [user_id for user_id in unique_ids if user_id not in found]
    if missing:
        raise ValidationError("提到的人员不存在")
    recipients: list[User] = []
    for user_id in unique_ids:
        row = found[user_id]
        roles = await row.roles.all()
        if _is_external_partner(roles):
            raise ValidationError("不能提到外协人员")
        recipients.append(row)
    return recipients


async def _notify_mentions(
    *,
    tenant_id: int,
    author: User,
    order: SalesOrder,
    body: str,
    recipients: list[User],
) -> None:
    if not recipients:
        return
    from core.schemas.message_template import SendMessageRequest
    from core.services.messaging.message_service import MessageService

    author_name = _author_name(author) or "同事"
    subject = f"销售订单提到你：{order.order_code}"
    content = f"{author_name} 在销售订单 {order.order_code} 提到了你\n{body}"
    detail_path = f"/apps/kuaizhizao/sales-management/sales-orders/{order.id}"
    for recipient in recipients:
        await MessageService.send_message(
            tenant_id=tenant_id,
            request=SendMessageRequest(
                type="internal",
                recipient=str(recipient.id),
                subject=subject,
                content=content,
                variables={
                    "message_category": "process",
                    "trigger_document": "sales_order",
                    "trigger_action": "mention",
                    "detail_path": detail_path,
                    "sales_order_id": str(order.id),
                },
            ),
        )


async def create_sales_order_staff_comment(
    *,
    tenant_id: int,
    user: User,
    sales_order_id: int,
    body: str,
    mention_user_ids: list[int] | None = None,
) -> DocumentStaffCommentOut:
    await _assert_internal_reader(tenant_id, user)
    order = await SalesOrder.get_or_none(
        id=sales_order_id,
        tenant_id=tenant_id,
        deleted_at__isnull=True,
    )
    if order is None:
        raise NotFoundError("销售订单", str(sales_order_id))
    text = body.strip()
    if not text:
        raise ValidationError("请填写评论")
    if len(text) > 2000:
        raise ValidationError("评论不能超过 2000 字")
    recipients = await _mention_recipients(tenant_id, user.id, mention_user_ids or [])
    row = await DocumentStaffComment.create(
        tenant_id=tenant_id,
        document_type=SALES_ORDER_DOCUMENT_TYPE,
        document_id=sales_order_id,
        body=text,
        created_by=user.id,
        created_by_name=_author_name(user) or None,
        updated_by=user.id,
        updated_by_name=_author_name(user) or None,
    )
    await _notify_mentions(
        tenant_id=tenant_id,
        author=user,
        order=order,
        body=text,
        recipients=recipients,
    )
    return _to_out(row)


async def delete_sales_order_staff_comment(
    *,
    tenant_id: int,
    user: User,
    sales_order_id: int,
    comment_id: int,
) -> None:
    await _assert_internal_reader(tenant_id, user)
    row = await DocumentStaffComment.get_or_none(
        id=comment_id,
        tenant_id=tenant_id,
        document_type=SALES_ORDER_DOCUMENT_TYPE,
        document_id=sales_order_id,
    )
    if row is None:
        raise NotFoundError("评论", str(comment_id))
    if row.created_by != user.id:
        raise AuthorizationError("只能删除自己的评论")
    await row.delete()

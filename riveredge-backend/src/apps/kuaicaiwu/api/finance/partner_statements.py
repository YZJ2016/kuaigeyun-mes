"""
往来对账单 API
"""

import uuid
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from loguru import logger

from apps.kuaicaiwu.schemas.finance import (
    PartnerStatementCreate,
    PartnerStatementDisputeRequest,
    PartnerStatementEligiblePartnersResponse,
    PartnerStatementLineDetailResponse,
    PartnerStatementListResponse,
    PartnerStatementMarkSentRequest,
    PartnerStatementPreviewResponse,
    PartnerStatementRefreshPreviewRequest,
    PartnerStatementRefreshPreviewResponse,
    PartnerStatementResponse,
    PartnerStatementUpdateAttachmentsRequest,
    PartnerStatementUpdateHeaderRequest,
    PartnerStatementUpdateLinesRequest,
)
from apps.kuaicaiwu.services.partner_statement_access import (
    allowed_statement_types,
    assert_statement_permission,
    statement_action_codes,
)
from apps.kuaicaiwu.services.partner_statement_service import PartnerStatementService
from apps.kuaicaiwu.services.finance_settlement_hierarchy import order_lines_by_settlement_hierarchy  # noqa: F401
from core.api.deps.access import require_permission_codes
from core.services.approval.audit_record_enricher import enrich_record
from core.api.deps.deps import get_current_tenant
from infra.api.deps.deps import get_current_user
from infra.exceptions.exceptions import BusinessLogicError, NotFoundError, ValidationError
from infra.models.user import User

router = APIRouter(prefix="/partner-statements", tags=["App - Kuaicaiwu - Partner Statements"])
service = PartnerStatementService()
_READ_CODES = statement_action_codes("read")
_CREATE_CODES = statement_action_codes("create")
_UPDATE_CODES = statement_action_codes("update")
_DELETE_CODES = statement_action_codes("delete")
_PRINT_CODES = statement_action_codes("print")
_EXPORT_CODES = statement_action_codes("export")


async def _load_statement_for_action(tenant_id: int, statement_id: int, user: User, action: str):
    obj = await service.get_statement(tenant_id, statement_id)
    await assert_statement_permission(user, tenant_id, action, obj.partner_type)
    return obj


def _http_exception_with_trace(
    status_code: int,
    message: str,
    route: str,
    tenant_id: Optional[int] = None,
) -> HTTPException:
    trace_id = uuid.uuid4().hex
    logger.warning(
        "kuaicaiwu_partner_statements_api_error trace_id={} tenant_id={} route={} status_code={} message={}",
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


async def _to_response(obj, *, hydrate_lines: bool = True) -> PartnerStatementResponse:
    resp = PartnerStatementResponse.model_validate(obj)
    details = resp.transaction_details
    if hydrate_lines and isinstance(details, dict):
        from apps.kuaicaiwu.services.finance_field_snapshots import (
            build_partner_statement_detail_lines,
        )
        from apps.kuaicaiwu.services.partner_statement_line_service import (
            PartnerStatementLineService,
        )

        stored_rows = await PartnerStatementLineService().stored_tax_rows(
            obj.tenant_id, obj.id
        )
        if stored_rows:
            new_details = dict(details)
            new_details["lines"] = build_partner_statement_detail_lines(stored_rows)
            resp = resp.model_copy(update={"transaction_details": new_details})
    # 供前端展示「立账方式」：客商默认按月结，或本单明细已是月结业务源单
    uses_statement_ledger = await service._statement_supports_ledger_modes(obj)
    resp = resp.model_copy(update={"partner_uses_statement_ledger": uses_statement_ledger})
    return await enrich_record(obj.tenant_id, "partner_statement", resp)


@router.get("/preview-eligible-partners", response_model=PartnerStatementEligiblePartnersResponse)
async def list_preview_eligible_partners(
    partner_type: str = Query(..., description="Customer、Supplier 或 Outsource"),
    start_date: date = Query(...),
    end_date: date = Query(...),
    amount_basis: str = Query("tax_inclusive", description="tax_inclusive 或 tax_exclusive"),
    _auth: object = Depends(require_permission_codes(*_READ_CODES)),
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
):
    await assert_statement_permission(current_user, tenant_id, "read", partner_type)
    try:
        rows = await service.list_preview_eligible_partners(
            tenant_id, partner_type, start_date, end_date, amount_basis
        )
        return PartnerStatementEligiblePartnersResponse.model_validate({"items": rows})
    except ValidationError as e:
        raise _http_exception_with_trace(
            400, str(e), "/partner-statements/preview-eligible-partners", tenant_id
        )


@router.get("/preview", response_model=PartnerStatementPreviewResponse)
async def preview_partner_statement(
    partner_id: int = Query(...),
    partner_type: str = Query(..., description="Customer、Supplier 或 Outsource"),
    start_date: date = Query(...),
    end_date: date = Query(...),
    amount_basis: str = Query("tax_inclusive", description="tax_inclusive 或 tax_exclusive"),
    _auth: object = Depends(require_permission_codes(*_READ_CODES)),
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
):
    await assert_statement_permission(current_user, tenant_id, "read", partner_type)
    try:
        data = await service.preview_statement(
            tenant_id, partner_id, partner_type, start_date, end_date, amount_basis
        )
        return PartnerStatementPreviewResponse.model_validate(data)
    except (ValidationError, NotFoundError) as e:
        raise _http_exception_with_trace(400, str(e), "/partner-statements/preview", tenant_id)


@router.get("/line-detail", response_model=PartnerStatementLineDetailResponse)
async def get_partner_statement_line_detail(
    doc_type: str = Query(..., description="purchase_receipt/采购入库 或 outsource_material_receipt/委外收货"),
    doc_id: int = Query(..., ge=1),
    _auth: object = Depends(require_permission_codes(*_READ_CODES)),
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
):
    normalized = str(doc_type or "").strip()
    if normalized in {"sales_delivery", "销售出库", "sales_deliveries"}:
        line_partner_type = "Customer"
    elif normalized in {
        "outsource_material_receipt",
        "outsource_order_receipt",
        "委外收货",
        "工序委外收货",
        "outsource_receipt",
    }:
        line_partner_type = "Outsource"
    else:
        line_partner_type = "Supplier"
    await assert_statement_permission(current_user, tenant_id, "read", line_partner_type)
    try:
        data = await service.get_statement_line_detail(tenant_id, doc_type, doc_id)
        return PartnerStatementLineDetailResponse.model_validate(data)
    except (ValidationError, NotFoundError) as e:
        code = 404 if isinstance(e, NotFoundError) else 400
        raise _http_exception_with_trace(code, str(e), "/partner-statements/line-detail", tenant_id)


@router.post("", response_model=PartnerStatementResponse, status_code=status.HTTP_201_CREATED)
async def create_partner_statement(
    data: PartnerStatementCreate,
    _auth: object = Depends(require_permission_codes(*_CREATE_CODES)),
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
):
    await assert_statement_permission(current_user, tenant_id, "create", data.partner_type)
    try:
        obj = await service.create_statement(
            tenant_id=tenant_id,
            partner_id=data.partner_id,
            partner_type=data.partner_type,
            period=data.statement_period,
            created_by=current_user.id,
            notes=data.notes,
            attachments=data.attachments,
            start_date=data.start_date,
            end_date=data.end_date,
            line_amounts=[item.model_dump() for item in data.line_amounts] if data.line_amounts else None,
            ledger_posting_mode=str(data.ledger_posting_mode or "by_invoice"),
            amount_basis=str(data.amount_basis or "tax_inclusive"),
        )
        return await _to_response(obj)
    except (ValidationError, NotFoundError, BusinessLogicError) as e:
        raise _http_exception_with_trace(400, str(e), "/partner-statements", tenant_id)


@router.get("", response_model=PartnerStatementListResponse)
async def list_partner_statements(
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=200),
    partner_type: Optional[str] = None,
    partner_id: Optional[int] = None,
    statement_period: Optional[str] = None,
    status: Optional[str] = None,
    keyword: Optional[str] = Query(None),
    statement_code: Optional[str] = Query(None),
    partner_name: Optional[str] = Query(None),
    created_start_date: Optional[str] = Query(None),
    created_end_date: Optional[str] = Query(None),
    updated_start_date: Optional[str] = Query(None),
    updated_end_date: Optional[str] = Query(None),
    sort_field: Optional[str] = Query(None),
    sort_order: Optional[str] = Query(None),
    _auth: object = Depends(require_permission_codes(*_READ_CODES)),
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
):
    allowed_types = await allowed_statement_types(current_user, tenant_id, "read")
    if partner_type:
        await assert_statement_permission(current_user, tenant_id, "read", partner_type)
        list_partner_types = None
    else:
        if not allowed_types:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"message": "无权访问该类对账单", "code": "PERMISSION_DENIED"},
            )
        list_partner_types = allowed_types
    items, total = await service.list_statements(
        tenant_id,
        skip=skip,
        limit=limit,
        partner_type=partner_type,
        partner_types=list_partner_types,
        partner_id=partner_id,
        statement_period=statement_period,
        status=status,
        keyword=keyword,
        statement_code=statement_code,
        partner_name=partner_name,
        created_start_date=created_start_date,
        created_end_date=created_end_date,
        updated_start_date=updated_start_date,
        updated_end_date=updated_end_date,
        sort_field=sort_field,
        sort_order=sort_order,
    )
    # 列表不展开明细层级，避免对每行做核销关联查询
    return PartnerStatementListResponse(
        items=[PartnerStatementResponse.model_validate(i) for i in items],
        total=total,
        skip=skip,
        limit=limit,
    )


@router.get("/{id}", response_model=PartnerStatementResponse)
async def get_partner_statement(
    id: int,
    _auth: object = Depends(require_permission_codes(*_READ_CODES)),
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        obj = await _load_statement_for_action(tenant_id, id, current_user, "read")
        return await _to_response(obj)
    except NotFoundError as e:
        raise _http_exception_with_trace(404, str(e), "/partner-statements/{id}", tenant_id)


@router.get("/{id}/print", summary="打印往来对账单")
async def print_partner_statement(
    id: int,
    template_code: Optional[str] = Query(None, description="打印模板代码"),
    template_uuid: Optional[str] = Query(None, description="打印模板UUID"),
    output_format: str = Query("html", description="输出格式"),
    response_format: str = Query("json", description="响应格式"),
    _auth: object = Depends(require_permission_codes(*_PRINT_CODES)),
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
):
    """打印往来对账单（统一打印模板渲染）"""
    obj = await _load_statement_for_action(tenant_id, id, current_user, "print")
    import base64

    from apps.kuaizhizao.services.print_service import DocumentPrintService
    from fastapi.responses import HTMLResponse, JSONResponse, Response

    # 详情页打印按钮只打印对账 PDF，版式与导出 PDF 同一真源；不占用导出权限。
    if (
        (output_format or "html").lower() == "pdf"
        and (response_format or "json").lower() in {"pdf", "binary", "raw"}
    ):
        content, media_type = await service.export_pdf(obj)
        return Response(
            content=content,
            media_type=media_type,
            headers={"Content-Disposition": f'inline; filename="partner-statement-{id}.pdf"'},
        )

    try:
        result = await DocumentPrintService().print_document(
            tenant_id=tenant_id,
            document_type="partner_statement",
            document_id=id,
            template_code=template_code,
            template_uuid=template_uuid,
            output_format=output_format,
        )
    except NotFoundError as e:
        raise _http_exception_with_trace(404, str(e), "/partner-statements/{id}/print", tenant_id) from e
    except (ValidationError, BusinessLogicError) as e:
        raise _http_exception_with_trace(400, str(e), "/partner-statements/{id}/print", tenant_id) from e

    if (
        (output_format or "html").lower() == "pdf"
        and (response_format or "json").lower() in {"pdf", "binary", "raw"}
        and result.get("mime_type") == "application/pdf"
    ):
        raw = base64.b64decode(result.get("content") or "")
        return Response(
            content=raw,
            media_type="application/pdf",
            headers={"Content-Disposition": f'inline; filename="partner-statement-{id}.pdf"'},
        )
    if response_format == "html":
        return HTMLResponse(content=result.get("content", ""), status_code=200)
    return JSONResponse(content=result, status_code=200)


@router.get("/{id}/material-lines")
async def list_partner_statement_material_lines(
    id: int,
    _auth: object = Depends(require_permission_codes(*_READ_CODES)),
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
):
    from apps.kuaicaiwu.services.partner_statement_line_service import (
        PartnerStatementLineService,
    )

    await _load_statement_for_action(tenant_id, id, current_user, "read")
    rows = await PartnerStatementLineService().list_line_dicts(tenant_id, id)
    return {"items": rows, "total": len(rows)}


@router.patch("/{id}/header", response_model=PartnerStatementResponse)
async def update_partner_statement_header(
    id: int,
    body: PartnerStatementUpdateHeaderRequest,
    _auth: object = Depends(require_permission_codes(*_UPDATE_CODES)),
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        await _load_statement_for_action(tenant_id, id, current_user, "update")
        obj = await service.update_statement_header(
            tenant_id,
            id,
            ledger_posting_mode=body.ledger_posting_mode,
            user_id=current_user.id,
        )
        return await _to_response(obj)
    except (NotFoundError, BusinessLogicError, ValidationError) as e:
        code = 404 if isinstance(e, NotFoundError) else 400
        raise _http_exception_with_trace(code, str(e), "/partner-statements/{id}/header", tenant_id)


@router.patch("/{id}/attachments", response_model=PartnerStatementResponse)
async def update_partner_statement_attachments(
    id: int,
    body: PartnerStatementUpdateAttachmentsRequest,
    _auth: object = Depends(require_permission_codes(*_UPDATE_CODES)),
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        await _load_statement_for_action(tenant_id, id, current_user, "update")
        obj = await service.update_statement_attachments(
            tenant_id,
            id,
            attachments=body.attachments,
            user_id=current_user.id,
        )
        return await _to_response(obj)
    except (NotFoundError, BusinessLogicError, ValidationError) as e:
        code = 404 if isinstance(e, NotFoundError) else 400
        raise _http_exception_with_trace(code, str(e), "/partner-statements/{id}/attachments", tenant_id)


@router.post("/{id}/refresh-preview", response_model=PartnerStatementRefreshPreviewResponse)
async def refresh_partner_statement_preview(
    id: int,
    body: PartnerStatementRefreshPreviewRequest,
    _auth: object = Depends(require_permission_codes(*_UPDATE_CODES)),
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        await _load_statement_for_action(tenant_id, id, current_user, "update")
        obj, warnings = await service.refresh_statement_preview(
            tenant_id, id, body.amount_basis, current_user.id
        )
        statement = await _to_response(obj)
        return PartnerStatementRefreshPreviewResponse(
            warnings=warnings,
            statement=statement,
        )
    except (NotFoundError, BusinessLogicError, ValidationError) as e:
        code = 404 if isinstance(e, NotFoundError) else 400
        raise _http_exception_with_trace(
            code, str(e), "/partner-statements/{id}/refresh-preview", tenant_id
        )


@router.post("/{id}/realign-lines", response_model=PartnerStatementResponse)
async def realign_partner_statement_lines(
    id: int,
    _auth: object = Depends(require_permission_codes(*_UPDATE_CODES)),
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        await _load_statement_for_action(tenant_id, id, current_user, "update")
        obj = await service.realign_statement_lines_from_preview(
            tenant_id, id, current_user.id
        )
        return await _to_response(obj)
    except (NotFoundError, BusinessLogicError, ValidationError) as e:
        code = 404 if isinstance(e, NotFoundError) else 400
        raise _http_exception_with_trace(
            code, str(e), "/partner-statements/{id}/realign-lines", tenant_id
        )


@router.patch("/{id}/lines", response_model=PartnerStatementResponse)
async def update_partner_statement_lines(
    id: int,
    body: PartnerStatementUpdateLinesRequest,
    _auth: object = Depends(require_permission_codes(*_UPDATE_CODES)),
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        await _load_statement_for_action(tenant_id, id, current_user, "update")
        obj = await service.update_statement_lines(
            tenant_id,
            id,
            [item.model_dump() for item in body.lines],
            current_user.id,
        )
        return await _to_response(obj)
    except (NotFoundError, BusinessLogicError, ValidationError) as e:
        code = 404 if isinstance(e, NotFoundError) else 400
        raise _http_exception_with_trace(code, str(e), "/partner-statements/{id}/lines", tenant_id)


@router.post("/{id}/confirm", response_model=PartnerStatementResponse)
async def confirm_partner_statement(
    id: int,
    _auth: object = Depends(require_permission_codes(*_UPDATE_CODES)),
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
):
    """业务确认对账：status=Confirmed，未送审前 review 为草稿。"""
    try:
        await _load_statement_for_action(tenant_id, id, current_user, "update")
        obj = await service.confirm_statement(tenant_id, id, current_user.id)
        return await _to_response(obj)
    except (NotFoundError, BusinessLogicError) as e:
        code = 404 if isinstance(e, NotFoundError) else 400
        raise _http_exception_with_trace(code, str(e), "/partner-statements/{id}/confirm", tenant_id)


@router.post("/{id}/mark-sent", response_model=PartnerStatementResponse)
async def mark_partner_statement_sent(
    id: int,
    body: PartnerStatementMarkSentRequest,
    _auth: object = Depends(require_permission_codes(*_UPDATE_CODES)),
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        await _load_statement_for_action(tenant_id, id, current_user, "update")
        obj = await service.mark_sent(
            tenant_id, id, current_user.id, body.channel, body.notes
        )
        return await _to_response(obj)
    except (NotFoundError, BusinessLogicError, ValidationError) as e:
        code = 404 if isinstance(e, NotFoundError) else 400
        raise _http_exception_with_trace(code, str(e), "/partner-statements/{id}/mark-sent", tenant_id)


@router.post("/{id}/dispute", response_model=PartnerStatementResponse)
async def dispute_partner_statement(
    id: int,
    body: PartnerStatementDisputeRequest,
    _auth: object = Depends(require_permission_codes(*_UPDATE_CODES)),
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        await _load_statement_for_action(tenant_id, id, current_user, "update")
        obj = await service.dispute_statement(tenant_id, id, body.reason, user_id=current_user.id)
        return await _to_response(obj)
    except (NotFoundError, BusinessLogicError) as e:
        code = 404 if isinstance(e, NotFoundError) else 400
        raise _http_exception_with_trace(code, str(e), "/partner-statements/{id}/dispute", tenant_id)


@router.post("/{id}/post-ledger", response_model=PartnerStatementResponse)
async def post_partner_statement_ledger(
    id: int,
    _auth: object = Depends(require_permission_codes(*_UPDATE_CODES)),
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        await _load_statement_for_action(tenant_id, id, current_user, "update")
        obj = await service.post_ledger(tenant_id, id, current_user.id)
        return await _to_response(obj)
    except (NotFoundError, BusinessLogicError, ValidationError) as e:
        code = 404 if isinstance(e, NotFoundError) else 400
        raise _http_exception_with_trace(code, str(e), "/partner-statements/{id}/post-ledger", tenant_id)


@router.delete("/{id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_partner_statement(
    id: int,
    _auth: object = Depends(require_permission_codes(*_DELETE_CODES)),
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        await _load_statement_for_action(tenant_id, id, current_user, "delete")
        await service.delete_statement(tenant_id, id)
    except (NotFoundError, BusinessLogicError) as e:
        code = 404 if isinstance(e, NotFoundError) else 400
        raise _http_exception_with_trace(code, str(e), "/partner-statements/{id}", tenant_id)


@router.get("/{id}/export")
async def export_partner_statement(
    id: int,
    format: str = Query("xlsx", description="xlsx 或 pdf"),
    _auth: object = Depends(require_permission_codes(*_EXPORT_CODES)),
    current_user: User = Depends(get_current_user),
    tenant_id: int = Depends(get_current_tenant),
):
    try:
        obj = await _load_statement_for_action(tenant_id, id, current_user, "export")
    except NotFoundError as e:
        raise _http_exception_with_trace(404, str(e), "/partner-statements/{id}/export", tenant_id)

    fmt = (format or "xlsx").lower()
    filename_base = f"对账单-{obj.statement_code}"

    if fmt == "xlsx":
        stream = await service.export_excel(obj)
        return StreamingResponse(
            stream,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{filename_base}.xlsx"'},
        )

    if fmt == "pdf":
        content, media_type = await service.export_pdf(obj)
        ext = "pdf" if "pdf" in media_type else "html"
        return StreamingResponse(
            iter([content]),
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename_base}.{ext}"'},
        )

    raise _http_exception_with_trace(422, "format 仅支持 xlsx 或 pdf", "/partner-statements/{id}/export", tenant_id)

"""来料检验保存窗口的来源占用校验（内存桩）。"""

from __future__ import annotations

import asyncio
from contextlib import ExitStack
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from apps.kuaizhizao.services import quality_service as quality_svc
from infra.exceptions.exceptions import BusinessLogicError


class _AllQuery:
    def __init__(self, rows):
        self._rows = list(rows)

    async def all(self):
        return list(self._rows)


def _inspection(**overrides):
    base = dict(
        id=701,
        material_id=11,
        qualified_quantity=Decimal("10"),
        source_type="purchase_order",
        purchase_order_id=501,
        status="已检验",
        review_status="审核通过",
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _receipt_item(quantity: str, **overrides):
    base = dict(
        incoming_inspection_id=701,
        material_id=11,
        receipt_quantity=Decimal(quantity),
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _patch_sources(stack, inspection_rows, occupied=None):
    stack.enter_context(
        patch.object(
            quality_svc.IncomingInspection,
            "filter",
            new=lambda *args, **kwargs: _AllQuery(inspection_rows),
        )
    )
    stack.enter_context(
        patch.object(
            quality_svc,
            "incoming_inspection_inbound_occupancy",
            new=AsyncMock(return_value=occupied or {}),
        )
    )
    stack.enter_context(
        patch.object(
            quality_svc,
            "_is_quality_audit_required",
            new=AsyncMock(return_value=False),
        )
    )


def test_validate_incoming_receipt_items_allows_duplicate_lines_within_remaining():
    with ExitStack() as stack:
        _patch_sources(stack, [_inspection()], occupied={701: Decimal("4")})
        asyncio.run(
            quality_svc.validate_incoming_inspection_receipt_items(
                1,
                [_receipt_item("3"), _receipt_item("3")],
            )
        )


def test_validate_incoming_receipt_items_rejects_over_remaining():
    with ExitStack() as stack:
        _patch_sources(stack, [_inspection()], occupied={701: Decimal("4")})
        with pytest.raises(BusinessLogicError, match="超过可下推数量"):
            asyncio.run(
                quality_svc.validate_incoming_inspection_receipt_items(
                    1,
                    [_receipt_item("6.0001")],
                )
            )


def test_validate_incoming_receipt_items_rejects_material_mismatch():
    with ExitStack() as stack:
        _patch_sources(stack, [_inspection()])
        with pytest.raises(BusinessLogicError, match="物料必须"):
            asyncio.run(
                quality_svc.validate_incoming_inspection_receipt_items(
                    1,
                    [_receipt_item("1", material_id=12)],
                )
            )


def test_validate_incoming_receipt_items_rejects_non_purchase_order_source():
    with ExitStack() as stack:
        _patch_sources(stack, [_inspection(source_type="purchase_receipt", purchase_order_id=None)])
        with pytest.raises(BusinessLogicError):
            asyncio.run(
                quality_svc.validate_incoming_inspection_receipt_items(
                    1,
                    [_receipt_item("1")],
                )
            )

"""生产入库通知保存窗口的来源行占用校验（内存桩）。"""

from __future__ import annotations

import asyncio
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from apps.kuaizhizao.services import production_inbound_notice_service as notice_svc
from infra.exceptions.exceptions import BusinessLogicError


class _AllQuery:
    def __init__(self, rows):
        self._rows = list(rows)

    async def all(self):
        return list(self._rows)


def _source_line(**overrides):
    base = dict(
        id=3001,
        notice_id=201,
        material_id=11,
        notice_quantity=Decimal("10"),
        receipt_kind="finished_goods",
        aux_quantity=None,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _notice(**overrides):
    base = dict(
        id=201,
        status="待入库",
        review_status="审核通过",
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _receipt_line(quantity: str, **overrides):
    base = dict(
        production_inbound_notice_item_id=3001,
        material_id=11,
        receipt_quantity=Decimal(quantity),
        aux_quantity=None,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _patch_sources(stack, source_rows, notice_rows, occupied=None, occupied_aux=None):
    stack.enter_context(
        patch.object(
            notice_svc.ProductionInboundNoticeItem,
            "filter",
            new=lambda *args, **kwargs: _AllQuery(source_rows),
        )
    )
    stack.enter_context(
        patch.object(
            notice_svc.ProductionInboundNotice,
            "filter",
            new=lambda *args, **kwargs: _AllQuery(notice_rows),
        )
    )
    stack.enter_context(
        patch.object(
            notice_svc,
            "production_inbound_notice_item_occupancy",
            new=AsyncMock(return_value=(occupied or {}, occupied_aux or {})),
        )
    )


def test_validate_notice_receipt_items_allows_duplicate_lines_within_remaining():
    from contextlib import ExitStack

    with ExitStack() as stack:
        _patch_sources(
            stack,
            [_source_line()],
            [_notice()],
            occupied={3001: Decimal("4")},
        )
        asyncio.run(
            notice_svc.validate_production_inbound_notice_receipt_items(
                1,
                [_receipt_line("3"), _receipt_line("3")],
                receipt_kind="finished_goods",
            )
        )


def test_validate_notice_receipt_items_rejects_over_remaining():
    from contextlib import ExitStack

    with ExitStack() as stack:
        _patch_sources(
            stack,
            [_source_line()],
            [_notice()],
            occupied={3001: Decimal("4")},
        )
        with pytest.raises(BusinessLogicError, match="超过可入库数量"):
            asyncio.run(
                notice_svc.validate_production_inbound_notice_receipt_items(
                    1,
                    [_receipt_line("6.0001")],
                    receipt_kind="finished_goods",
                )
            )


def test_validate_notice_receipt_items_rejects_kind_or_material_mismatch():
    from contextlib import ExitStack

    with ExitStack() as stack:
        _patch_sources(stack, [_source_line()], [_notice()])
        with pytest.raises(BusinessLogicError, match="类型必须"):
            asyncio.run(
                notice_svc.validate_production_inbound_notice_receipt_items(
                    1,
                    [_receipt_line("1")],
                    receipt_kind="semi_finished_goods",
                )
            )
        with pytest.raises(BusinessLogicError, match="物料必须"):
            asyncio.run(
                notice_svc.validate_production_inbound_notice_receipt_items(
                    1,
                    [_receipt_line("1", material_id=12)],
                    receipt_kind="finished_goods",
                )
            )


def test_validate_notice_receipt_items_update_may_keep_notified_source():
    from contextlib import ExitStack

    with ExitStack() as stack:
        _patch_sources(
            stack,
            [_source_line()],
            [_notice(status="已通知")],
        )
        with pytest.raises(BusinessLogicError, match="当前不可下推"):
            asyncio.run(
                notice_svc.validate_production_inbound_notice_receipt_items(
                    1,
                    [_receipt_line("1")],
                    receipt_kind="finished_goods",
                )
            )
        asyncio.run(
            notice_svc.validate_production_inbound_notice_receipt_items(
                1,
                [_receipt_line("1")],
                receipt_kind="finished_goods",
                require_pullable_source=False,
            )
        )

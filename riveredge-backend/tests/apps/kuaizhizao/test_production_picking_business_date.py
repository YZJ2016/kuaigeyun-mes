"""生产领料业务日期：缺省保留原值，显式改期/清空按请求写入。"""

from contextlib import asynccontextmanager
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from apps.kuaizhizao.models.production_picking import ProductionPicking
from apps.kuaizhizao.schemas.warehouse import ProductionPickingUpdate


@asynccontextmanager
async def _transaction():
    yield


class _UpdateQuery:
    def __init__(self, updates):
        self.updates = updates

    async def update(self, **kwargs):
        self.updates.append(dict(kwargs))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "data,expect_present,expect_date",
    [
        # 未重选时前端缺省 picking_date；后端不得在保存时覆盖/清空原值。
        (ProductionPickingUpdate(notes="只是再次保存"), False, None),
        # 显式改选业务日仍生效。
        (
            ProductionPickingUpdate(picking_date=date(2026, 12, 21)),
            True,
            date(2026, 12, 21),
        ),
        # 前端只在用户把已有日期清空时显式传 null；null 是清空，不是未重选。
        (ProductionPickingUpdate(picking_date=None), True, None),
    ],
)
async def test_update_picking_date_write_follows_request_presence(
    monkeypatch, data, expect_present, expect_date
):
    import apps.kuaizhizao.services.warehouse_service as warehouse_module
    from apps.kuaizhizao.services.warehouse_service import ProductionPickingService
    from infra.services.business_config_service import BusinessConfigService

    updates = []
    picking = SimpleNamespace(
        id=5,
        status="待领料",
        review_status="已通过",
        picking_date=date(2026, 12, 1),
    )

    monkeypatch.setattr(warehouse_module, "in_transaction", _transaction)
    monkeypatch.setattr(
        ProductionPicking,
        "get_or_none",
        AsyncMock(return_value=picking),
    )
    monkeypatch.setattr(
        ProductionPicking,
        "filter",
        lambda **_kwargs: _UpdateQuery(updates),
    )
    monkeypatch.setattr(
        BusinessConfigService,
        "check_audit_required",
        AsyncMock(return_value=False),
    )
    monkeypatch.setattr(
        "apps.kuaizhizao.services.document_action_policy.warehouse_outbound_hub.assert_outbound_hub_capability",
        lambda *_args, **_kwargs: None,
    )
    service = ProductionPickingService()
    service.get_user_info = AsyncMock(return_value={"name": "李四"})
    service.get_production_picking_by_id = AsyncMock(return_value=SimpleNamespace(id=5))
    kingdee_sync = AsyncMock()
    monkeypatch.setattr(
        "apps.kuaizhizao.services.kingdee_warehouse_write_hooks.sync_production_picking_kingdee_after_update_if_configured",
        kingdee_sync,
    )

    result = await service.update_production_picking(1, 5, data, 9)

    assert result.id == 5
    assert len(updates) == 1
    payload = updates[0]
    assert payload["updated_by"] == 9
    assert payload["updated_by_name"] == "李四"
    if expect_present:
        assert payload["picking_date"] == expect_date
    else:
        assert "picking_date" not in payload
    kingdee_sync.assert_awaited_once_with(1, 5, acting_user_id=9)


def test_confirm_withdraw_generation_and_print_have_no_unconditional_date_write():
    """回归实证边界：除编辑/确认显式给值外，不写 picking_date。"""
    import inspect

    import apps.kuaizhizao.services.print_service as print_module
    import apps.kuaizhizao.services.warehouse_service as warehouse_module
    from apps.kuaizhizao.services.warehouse_service import ProductionPickingService

    confirm_source = inspect.getsource(ProductionPickingService.confirm_picking)
    withdraw_source = inspect.getsource(ProductionPickingService.withdraw_picking_confirmation)
    assert 'header_update["picking_date"] = confirm_picking_date' in confirm_source
    assert "confirm_picking_date is not None" in confirm_source
    assert "picking_date" not in withdraw_source

    warehouse_source = inspect.getsource(warehouse_module)
    assert 'header_patch["picking_date"] = picking_date' in warehouse_source
    assert "if picking_date is not None" in warehouse_source

    print_source = inspect.getsource(print_module)
    assert "绝不用当前日期代填" in print_source

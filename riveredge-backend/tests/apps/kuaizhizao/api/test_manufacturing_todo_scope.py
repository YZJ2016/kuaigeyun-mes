"""制造待办：查询前只放行六个前缀，并在服务日志写下三条观测。"""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from loguru import logger
from tortoise import Tortoise

from apps.kuaizhizao.api.dashboards import dashboards
from apps.kuaizhizao.models.delivery_delay_exception import DeliveryDelayException
from apps.kuaizhizao.models.equipment_fault import EquipmentFault
from apps.kuaizhizao.models.finished_goods_inspection import FinishedGoodsInspection
from apps.kuaizhizao.models.finished_goods_receipt import FinishedGoodsReceipt
from apps.kuaizhizao.models.incoming_inspection import IncomingInspection
from apps.kuaizhizao.models.inventory_alert import InventoryAlert
from apps.kuaizhizao.models.material_borrow import MaterialBorrow
from apps.kuaizhizao.models.material_call_request import MaterialCallRequest
from apps.kuaizhizao.models.material_return import MaterialReturn
from apps.kuaizhizao.models.material_shortage_exception import MaterialShortageException
from apps.kuaizhizao.models.other_inbound import OtherInbound
from apps.kuaizhizao.models.other_outbound import OtherOutbound
from apps.kuaizhizao.models.process_inspection import ProcessInspection
from apps.kuaizhizao.models.production_picking import ProductionPicking
from apps.kuaizhizao.models.production_return import ProductionReturn
from apps.kuaizhizao.models.purchase_receipt import PurchaseReceipt
from apps.kuaizhizao.models.purchase_return import PurchaseReturn
from apps.kuaizhizao.models.quality_exception import QualityException
from apps.kuaizhizao.models.receipt_notice import ReceiptNotice
from apps.kuaizhizao.models.sales_delivery import SalesDelivery
from apps.kuaizhizao.models.sales_return import SalesReturn
from apps.kuaizhizao.models.shipment_notice import ShipmentNotice
from apps.kuaizhizao.models.work_order import WorkOrder
from apps.kuaizhizao.services.dashboard_todo_permission import TODO_SOURCE_PREFIXES
from core.utils import api_cache

MANUFACTURING_DOC_PREFIXES = (
    "exception_material_",
    "exception_delay_",
    "production_return_",
    "material_call_",
    "production_picking_",
)
OUT_OF_SCOPE_PREFIXES = (
    "sales_delivery_",
    "purchase_return_",
    "inspection_incoming_",
    "equipment_fault_",
)

_DOCUMENT_MODELS = {
    "exception_material_": MaterialShortageException,
    "exception_delay_": DeliveryDelayException,
    "exception_quality_": QualityException,
    "inventory_alert_": InventoryAlert,
    "purchase_receipt_": PurchaseReceipt,
    "finished_goods_receipt_": FinishedGoodsReceipt,
    "production_return_": ProductionReturn,
    "other_inbound_": OtherInbound,
    "material_borrow_": MaterialBorrow,
    "material_return_": MaterialReturn,
    "material_call_": MaterialCallRequest,
    "receipt_notice_": ReceiptNotice,
    "production_picking_": ProductionPicking,
    "sales_delivery_": SalesDelivery,
    "other_outbound_": OtherOutbound,
    "purchase_return_": PurchaseReturn,
    "shipment_notice_": ShipmentNotice,
    "sales_return_": SalesReturn,
    "equipment_fault_": EquipmentFault,
    "inspection_incoming_": IncomingInspection,
    "inspection_process_": ProcessInspection,
    "inspection_finished_": FinishedGoodsInspection,
}


class _Query:
    def __init__(self, prefix: str, awaited: list[str]):
        self.prefix = prefix
        self._awaited = awaited

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)
        return lambda *_args, **_kwargs: self

    def __await__(self):
        self._awaited.append(self.prefix)

        async def _rows():
            return []

        return _rows().__await__()


class _SilentQuery:
    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)
        return lambda *_args, **_kwargs: self


class _WorkOrderQuery:
    def only(self, *_args, **_kwargs):
        return self

    def order_by(self, *_args, **_kwargs):
        return self

    def limit(self, *_args, **_kwargs):
        return self

    def all(self):
        return self

    def __await__(self):
        async def _rows():
            return []

        return _rows().__await__()


def _install_document_spies(monkeypatch, awaited: list[str]) -> None:
    for prefix, model in _DOCUMENT_MODELS.items():

        def _filter(cls, *args, prefix=prefix, **kwargs):
            return _Query(prefix, awaited)

        monkeypatch.setattr(model, "filter", classmethod(_filter))


def _capture_logs():
    lines: list[str] = []
    handle = logger.add(lambda message: lines.append(str(message)), format="{message}")
    return lines, handle


async def _call_todos(monkeypatch, *, module, allowed, count_many):
    awaited: list[str] = []
    prescreen: list[list[str]] = []
    cache_keys: list[str] = []
    _install_document_spies(monkeypatch, awaited)
    monkeypatch.setattr(WorkOrder, "filter", classmethod(lambda cls, *args, **kwargs: _SilentQuery()))

    async def _count(sources):
        prescreen.append([source.prefix for source in sources])
        return await count_many(sources)

    async def _scope(_query, **_kwargs):
        awaited.append("work_order_")
        return _WorkOrderQuery()

    async def _cache_get(*_args, **_kwargs):
        return None

    async def _cache_set(_namespace, key, *_args, **_kwargs):
        cache_keys.append(key)

    monkeypatch.setattr("core.utils.multi_count.count_many", _count)
    monkeypatch.setattr(
        "apps.kuaizhizao.services.kuaizhizao_data_scope.apply_kuaizhizao_list_scope",
        _scope,
    )
    monkeypatch.setattr(api_cache.cache_manager, "get", _cache_get)
    monkeypatch.setattr(api_cache.cache_manager, "set", _cache_set)
    monkeypatch.setattr(
        dashboards,
        "resolve_allowed_todo_prefixes",
        AsyncMock(return_value=frozenset(allowed)),
    )
    monkeypatch.setattr(dashboards, "fetch_user_approval_todos", AsyncMock(return_value=[]))
    monkeypatch.setattr(
        dashboards,
        "mask_dashboard_todo_items",
        AsyncMock(side_effect=lambda **kwargs: kwargs["items"]),
    )
    user = SimpleNamespace(id=7)
    result = await dashboards.get_todos(
        current_user=user,
        tenant_id=1,
        approver_user_id=7,
        limit=20,
        module=module,
    )
    return result, awaited, prescreen, cache_keys


def _observation_lines(lines: list[str]) -> list[str]:
    return [line for line in lines if "制造待办观测" in line]


@pytest.mark.asyncio
async def test_manufacturing_limits_fetchers_and_logs_observation(monkeypatch):
    async def _counts(sources):
        return [1] * len(sources)

    monkeypatch.setattr(Tortoise, "_inited", False)
    lines, handle = _capture_logs()
    try:
        result, awaited, prescreen, cache_keys = await _call_todos(
            monkeypatch,
            module="manufacturing",
            allowed=TODO_SOURCE_PREFIXES,
            count_many=_counts,
        )
    finally:
        logger.remove(handle)

    assert prescreen == [list(MANUFACTURING_DOC_PREFIXES)]
    assert set(awaited) == set(MANUFACTURING_DOC_PREFIXES) | {"work_order_"}
    for prefix in OUT_OF_SCOPE_PREFIXES:
        assert prefix not in awaited
    observations = _observation_lines(lines)
    assert len(observations) == 1
    line = observations[0]
    assert "process_rss_bytes=" in line
    assert "awaited_fetchers=7" in line
    assert "db_pool_occupancy=unreadable:tortoise_not_initialized" in line
    rss = line.split("process_rss_bytes=", 1)[1].split(" ", 1)[0]
    assert rss.isdigit() and int(rss) > 0
    assert "title=" not in line
    assert result.total == 0
    assert cache_keys and "module=manufacturing" in cache_keys[0]


@pytest.mark.asyncio
async def test_without_module_still_awaits_other_fetchers(monkeypatch):
    async def _counts(sources):
        return [1] * len(sources)

    lines, handle = _capture_logs()
    try:
        _result, awaited, prescreen, cache_keys = await _call_todos(
            monkeypatch,
            module=None,
            allowed=TODO_SOURCE_PREFIXES,
            count_many=_counts,
        )
    finally:
        logger.remove(handle)

    assert prescreen[0] and len(prescreen[0]) == len(_DOCUMENT_MODELS)
    for prefix in OUT_OF_SCOPE_PREFIXES:
        assert prefix in prescreen[0]
        assert prefix in awaited
    assert "work_order_" in awaited
    assert _observation_lines(lines) == []
    assert cache_keys and "module=None" in cache_keys[0]
    assert "module=manufacturing" not in cache_keys[0]


@pytest.mark.asyncio
async def test_manufacturing_prescreen_fallback_stays_in_scope(monkeypatch):
    async def _counts(_sources):
        raise RuntimeError("count_many down")

    _result, awaited, prescreen, _cache_keys = await _call_todos(
        monkeypatch,
        module=" Manufacturing ",
        allowed=TODO_SOURCE_PREFIXES,
        count_many=_counts,
    )
    assert prescreen == [list(MANUFACTURING_DOC_PREFIXES)]
    assert set(awaited) == set(MANUFACTURING_DOC_PREFIXES) | {"work_order_"}
    for prefix in OUT_OF_SCOPE_PREFIXES:
        assert prefix not in awaited


@pytest.mark.asyncio
async def test_manufacturing_read_permission_still_gates_prefixes(monkeypatch):
    async def _counts(sources):
        return [1] * len(sources)

    _result, awaited, prescreen, _cache_keys = await _call_todos(
        monkeypatch,
        module="manufacturing",
        allowed=frozenset({"sales_delivery_", "exception_material_", "work_order_"}),
        count_many=_counts,
    )
    assert prescreen == [["exception_material_"]]
    assert set(awaited) == {"exception_material_", "work_order_"}
    assert "sales_delivery_" not in awaited


def test_pool_occupancy_reads_driver_or_marks_unreadable(monkeypatch):
    monkeypatch.setattr(Tortoise, "_inited", False)
    assert dashboards._db_pool_occupancy_for_log() == "unreadable:tortoise_not_initialized"

    class _Pool:
        def get_size(self):
            return 4

        def get_idle_size(self):
            return 1

    class _Client:
        _pool = _Pool()

    monkeypatch.setattr(Tortoise, "_inited", True)
    monkeypatch.setattr(Tortoise, "get_connection", staticmethod(lambda _name: _Client()))
    assert dashboards._db_pool_occupancy_for_log() == "3"

    class _NoOccupancy:
        _pool = object()

    monkeypatch.setattr(
        Tortoise,
        "get_connection",
        staticmethod(lambda _name: _NoOccupancy()),
    )
    assert (
        dashboards._db_pool_occupancy_for_log()
        == "unreadable:driver_does_not_expose_pool_occupancy"
    )


@pytest.mark.asyncio
async def test_manufacturing_log_uses_exposed_pool_occupancy(monkeypatch):
    class _Pool:
        def get_size(self):
            return 5

        def get_idle_size(self):
            return 5

    class _Client:
        _pool = _Pool()

    monkeypatch.setattr(Tortoise, "_inited", True)
    monkeypatch.setattr(Tortoise, "get_connection", staticmethod(lambda _name: _Client()))

    async def _counts(sources):
        return [0] * len(sources)

    lines, handle = _capture_logs()
    try:
        _result, awaited, _prescreen, _cache_keys = await _call_todos(
            monkeypatch,
            module="manufacturing",
            allowed=TODO_SOURCE_PREFIXES,
            count_many=_counts,
        )
    finally:
        logger.remove(handle)

    assert awaited == ["work_order_"]
    observations = _observation_lines(lines)
    assert len(observations) == 1
    assert "awaited_fetchers=2" in observations[0]
    assert "db_pool_occupancy=0" in observations[0]

"""数据集用户级数据范围注入（spec 221）：声明数据域 + 范围字段后按用户 DataScope 外包。"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from core.services.data.dataset_service import DatasetService


def test_scope_filter_wraps_outer_and_binds_params():
    sql = "SELECT id, created_by, tenant_id FROM orders"
    wrapped = DatasetService._inject_scope_filter_sql(
        sql, field="created_by", value_count=3
    )
    inner, outer = wrapped.split(") AS dataset_scope_q", 1)
    assert "FROM orders" in inner
    assert (
        "WHERE dataset_scope_q.created_by IN (:__scope_0, :__scope_1, :__scope_2)"
        in outer
    )


def test_scope_filter_empty_set_denies_all():
    sql = "SELECT id FROM orders;"
    wrapped = DatasetService._inject_scope_filter_sql(
        sql, field="created_by", value_count=0
    )
    assert wrapped.endswith("WHERE 1=0")
    assert not wrapped.rstrip().endswith(";")


def test_scope_wrap_composes_with_tenant_wrap():
    sql = "SELECT id, created_by, tenant_id FROM orders"
    tenant_wrapped = DatasetService._inject_tenant_filter_sql(sql)
    wrapped = DatasetService._inject_scope_filter_sql(
        tenant_wrapped, field="created_by", value_count=1
    )
    assert "WHERE dataset_q.tenant_id = :tenant_id" in wrapped
    assert "WHERE dataset_scope_q.created_by IN (:__scope_0)" in wrapped


def _dataset(*, domain=None, field=None):
    config = SimpleNamespace(
        type="postgresql",
        is_active=True,
        is_connected=True,
        get_config=lambda: {"_system_default": True},
    )
    return SimpleNamespace(
        query_type="sql",
        query_config={"sql": "SELECT id, created_by FROM orders"},
        integration_config=config,
        data_domain=domain,
        data_scope_field=field,
        output_type="list",
        display_config=None,
        fetch_related=AsyncMock(),
        save=AsyncMock(),
        last_executed_at=None,
        last_error=None,
    )


def _request():
    from core.schemas.dataset import ExecuteQueryRequest

    return ExecuteQueryRequest(parameters=None, limit=10, offset=0)


@pytest.mark.asyncio
async def test_execute_query_injects_scope_restriction_for_declared_domain():
    dataset = _dataset(domain="kuaizhizao:sales-order", field="created_by")
    svc = DatasetService()
    captured = {}

    async def fake_sql_query(**kwargs):
        captured["scope_restriction"] = kwargs.get("scope_restriction")
        return {"success": True, "data": [], "total": 0, "columns": []}

    with patch.object(
        svc, "get_dataset_by_uuid", new=AsyncMock(return_value=dataset)
    ), patch.object(
        svc, "_execute_sql_query", new=fake_sql_query
    ), patch(
        "core.services.authorization.data_scope_service.DataScopeService.resolve_scope_user_ids",
        new=AsyncMock(return_value=[7, 9]),
    ):
        resp = await svc.execute_query(
            1,
            __import__("uuid").uuid4(),
            _request(),
            user=SimpleNamespace(id=7),
        )

    assert resp.success is True
    assert captured["scope_restriction"] == ("created_by", [7, 9])


@pytest.mark.asyncio
async def test_execute_query_without_user_keeps_tenant_only():
    """免登/系统调用（分享页、订阅调度）：仅租户隔离，不注入范围。"""
    dataset = _dataset(domain="kuaizhizao:sales-order", field="created_by")
    svc = DatasetService()
    captured = {}

    async def fake_sql_query(**kwargs):
        captured["scope_restriction"] = kwargs.get("scope_restriction")
        return {"success": True, "data": [], "total": 0, "columns": []}

    with patch.object(
        svc, "get_dataset_by_uuid", new=AsyncMock(return_value=dataset)
    ), patch.object(svc, "_execute_sql_query", new=fake_sql_query):
        await svc.execute_query(1, __import__("uuid").uuid4(), _request(), user=None)

    assert captured["scope_restriction"] is None


@pytest.mark.asyncio
async def test_execute_query_undeclared_domain_keeps_tenant_only():
    dataset = _dataset()
    svc = DatasetService()
    captured = {}

    async def fake_sql_query(**kwargs):
        captured["scope_restriction"] = kwargs.get("scope_restriction")
        return {"success": True, "data": [], "total": 0, "columns": []}

    with patch.object(
        svc, "get_dataset_by_uuid", new=AsyncMock(return_value=dataset)
    ), patch.object(svc, "_execute_sql_query", new=fake_sql_query):
        await svc.execute_query(
            1,
            __import__("uuid").uuid4(),
            _request(),
            user=SimpleNamespace(id=7),
        )

    assert captured["scope_restriction"] is None


@pytest.mark.asyncio
async def test_execute_query_unrestricted_scope_passes_none():
    """范围解析为 None（全部可见）时不外包。"""
    dataset = _dataset(domain="kuaizhizao:sales-order", field="created_by")
    svc = DatasetService()
    captured = {}

    async def fake_sql_query(**kwargs):
        captured["scope_restriction"] = kwargs.get("scope_restriction")
        return {"success": True, "data": [], "total": 0, "columns": []}

    with patch.object(
        svc, "get_dataset_by_uuid", new=AsyncMock(return_value=dataset)
    ), patch.object(
        svc, "_execute_sql_query", new=fake_sql_query
    ), patch(
        "core.services.authorization.data_scope_service.DataScopeService.resolve_scope_user_ids",
        new=AsyncMock(return_value=None),
    ):
        await svc.execute_query(
            1,
            __import__("uuid").uuid4(),
            _request(),
            user=SimpleNamespace(id=7),
        )

    assert captured["scope_restriction"] is None


@pytest.mark.asyncio
async def test_execute_query_invalid_scope_field_fails_closed():
    dataset = _dataset(domain="kuaizhizao:sales-order", field="1; DROP TABLE x")
    svc = DatasetService()
    with patch.object(
        svc, "get_dataset_by_uuid", new=AsyncMock(return_value=dataset)
    ):
        resp = await svc.execute_query(
            1,
            __import__("uuid").uuid4(),
            _request(),
            user=SimpleNamespace(id=7),
        )
    assert resp.success is False
    assert "范围字段" in (resp.error or "")


@pytest.mark.asyncio
async def test_execute_query_half_configured_domain_fails_closed():
    """只声明 data_domain 不声明范围字段：无法注入，失败关闭（不可放开）。"""
    dataset = _dataset(domain="kuaizhizao:sales-order", field=None)
    svc = DatasetService()
    with patch.object(
        svc, "get_dataset_by_uuid", new=AsyncMock(return_value=dataset)
    ):
        resp = await svc.execute_query(
            1,
            __import__("uuid").uuid4(),
            _request(),
            user=SimpleNamespace(id=7),
        )
    assert resp.success is False
    assert "数据域" in (resp.error or "")


@pytest.mark.asyncio
async def test_execute_query_non_sql_declared_domain_fails_closed():
    """api 类型数据集声明数据域：非 SQL 执行器无法注入，失败关闭。"""
    dataset = _dataset(domain="kuaizhizao:sales-order", field="created_by")
    dataset.query_type = "api"
    dataset.query_config = {"api_uuid": "00000000-0000-0000-0000-000000000000"}
    svc = DatasetService()
    with patch.object(
        svc, "get_dataset_by_uuid", new=AsyncMock(return_value=dataset)
    ):
        resp = await svc.execute_query(
            1,
            __import__("uuid").uuid4(),
            _request(),
            user=SimpleNamespace(id=7),
        )
    assert resp.success is False
    assert "数据域" in (resp.error or "")

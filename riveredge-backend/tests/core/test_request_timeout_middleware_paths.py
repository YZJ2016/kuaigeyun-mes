"""RequestTimeoutMiddleware 长请求路径归类（须与网关 300s 读超时对齐）。"""

from types import SimpleNamespace

import pytest

from core.middleware.request_timeout_middleware import (
    RequestTimeoutMiddleware,
    _is_connector_test_path,
    _is_long_request_path,
    _tenant_id_from_scope,
)
from core.models.site_setting import SiteSetting
from core.utils.request_timeout_setting import (
    effective_normal_timeout_seconds,
    invalidate_request_timeout_cache,
    resolve_normal_request_timeout_seconds,
    timeout_seconds_from_network_ms,
)
from core.utils.site_setting_merge import merge_site_settings
from infra.domain.tenant_context import (
    clear_tenant_context,
    get_current_tenant_id,
    resolve_tenant_for_query,
)
from infra.domain.tenant_isolation import TenantEnforcedQuerySet


def test_sync_from_source_is_long_request() -> None:
    assert _is_long_request_path("/api/v1/apps/master-data/materials/sync-from-source")



def test_storage_migrate_is_long_request() -> None:
    assert _is_long_request_path("/api/v1/core/files/storage-migrate")


def test_file_upload_is_long_request() -> None:
    assert _is_long_request_path("/api/v1/core/files/upload")
    assert _is_long_request_path("/api/v1/core/files/upload/multiple")


def test_client_release_package_upload_is_long_request() -> None:
    assert _is_long_request_path("/api/v1/infra/client-releases/upload-package")
    assert _is_long_request_path("/api/v1/infra/client-releases/inspect-package")


def test_file_download_is_long_request() -> None:
    uuid = "550e8400-e29b-41d4-a716-446655440000"
    assert _is_long_request_path(f"/api/v1/core/files/{uuid}/download")


def test_file_download_match_is_precise() -> None:
    uuid = "550e8400-e29b-41d4-a716-446655440000"
    # 其他模块的 download 路径不得被放宽
    assert not _is_long_request_path("/api/v1/apps/kuaizhizao/purchase-orders/1/download")
    assert not _is_long_request_path(f"/api/v1/core/data-backups/{uuid}/download")
    # files 下的非 download 子资源保持普通时限
    assert not _is_long_request_path(f"/api/v1/core/files/{uuid}")
    assert not _is_long_request_path(f"/api/v1/core/files/{uuid}/preview")
    assert not _is_long_request_path("/api/v1/core/files/batch-delete")
    # 多层路径段不属于文件下载动态路由
    assert not _is_long_request_path(f"/api/v1/core/files/{uuid}/extra/download")
    # 非 /api 版本前缀不匹配
    assert not _is_long_request_path(f"/static/core/files/{uuid}/download")


def test_client_release_non_transfer_paths_are_not_long_request() -> None:
    assert not _is_long_request_path("/api/v1/infra/client-releases")
    assert not _is_long_request_path("/api/v1/infra/client-releases/products")
    assert not _is_long_request_path("/api/v1/infra/client-releases/1/activate")


def test_unrelated_confirm_is_not_long_request() -> None:
    assert not _is_long_request_path("/api/v1/apps/kuaizhizao/purchase-orders/1/confirm")


def test_application_connection_test_is_long_request() -> None:
    uuid = "550e8400-e29b-41d4-a716-446655440000"
    path = f"/api/v1/core/application-connections/{uuid}/test"
    assert _is_connector_test_path(path)
    assert _is_long_request_path(path)


def test_application_connection_test_config_is_long_request() -> None:
    path = "/api/v1/core/application-connections/test-config"
    assert _is_connector_test_path(path)
    assert _is_long_request_path(path)


def test_nas_webdav_trial_upload_is_long_request() -> None:
    path = "/api/v1/core/application-connections/nas-webdav/trial-upload"
    assert _is_connector_test_path(path)
    assert _is_long_request_path(path)


def test_nas_webdav_trial_upload_auto_is_long_request() -> None:
    path = "/api/v1/core/application-connections/nas-webdav/trial-upload-auto"
    assert _is_connector_test_path(path)
    assert _is_long_request_path(path)


def test_integration_config_test_is_long_request() -> None:
    path = "/api/v1/core/integration-configs/test-config"
    assert _is_connector_test_path(path)
    assert _is_long_request_path(path)


def test_application_and_menu_sync_paths_are_long_requests() -> None:
    assert _is_long_request_path("/api/v1/core/applications/scan")
    assert _is_long_request_path("/api/v1/core/applications/sync-all-manifests-and-menus")
    assert _is_long_request_path("/api/v1/core/applications/sync-manifest/kuaizhizao")
    assert _is_long_request_path("/api/v1/core/menus/sync-all")
    assert not _is_long_request_path("/api/v1/core/applications/menu-sync-status")


def test_normal_path_keeps_previous_server_floor() -> None:
    middleware = RequestTimeoutMiddleware(lambda *a, **k: None, timeout_seconds=30.0)
    assert middleware._timeout_for_path("/api/v1/apps/kuaizhizao/sales-orders") == 30.0


def test_site_timeout_cannot_undercut_previous_floor() -> None:
    assert effective_normal_timeout_seconds(10.0, 30.0) == 30.0
    assert effective_normal_timeout_seconds(60.0, 30.0) == 60.0


def test_network_timeout_ms_converts_and_clamps() -> None:
    assert timeout_seconds_from_network_ms(10000, ceiling_seconds=280.0) == 10.0
    assert timeout_seconds_from_network_ms(None, ceiling_seconds=280.0) == 10.0
    assert timeout_seconds_from_network_ms(60000, ceiling_seconds=280.0) == 60.0
    assert timeout_seconds_from_network_ms(999999999, ceiling_seconds=280.0) == 280.0
    assert timeout_seconds_from_network_ms(1, ceiling_seconds=280.0) == 1.0


def test_tenant_id_header_parsed_for_timeout() -> None:
    scope = {"headers": [(b"x-tenant-id", b"71")]}
    assert _tenant_id_from_scope(scope) == 71
    assert _tenant_id_from_scope({"headers": [(b"x-tenant-id", b"nope")]}) is None


def test_dotted_network_timeout_merges_into_nested_object() -> None:
    merged = merge_site_settings(
        {"network": {"timeout": 10000, "keep": 1}, "site_name": "A"},
        {"network.timeout": 60000},
    )
    assert merged["network"] == {"timeout": 60000, "keep": 1}
    assert "network.timeout" not in merged
    assert merged["site_name"] == "A"


@pytest.mark.asyncio
async def test_resolve_normal_timeout_binds_tenant_scope_without_leaking(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """最外层中间件尚无请求级组织上下文，读 SiteSetting 须显式 with_tenant 且退出还原。"""
    clear_tenant_context()
    invalidate_request_timeout_cache(71)
    observed: dict[str, object] = {}

    async def fake_get_or_none(**kwargs):
        # 触发真实的租户强制隔离校验，确认不会再抛出 TenantContextError
        qs = SimpleNamespace(model=SiteSetting, _q_objects=[])
        TenantEnforcedQuerySet._inject_tenant_filter(qs)
        observed["query_tenant"] = resolve_tenant_for_query()
        observed["q_count"] = len(qs._q_objects)
        observed["kwargs"] = kwargs
        return SimpleNamespace(settings={"network": {"timeout": 45000}})

    monkeypatch.setattr(SiteSetting, "get_or_none", fake_get_or_none)

    try:
        seconds = await resolve_normal_request_timeout_seconds(71, ceiling_seconds=280.0)
        assert seconds == 45.0
        assert observed["query_tenant"] == 71
        assert observed["q_count"] == 1
        assert observed["kwargs"] == {"tenant_id": 71, "deleted_at__isnull": True}
        # 退出 with_tenant 后不得向后续中间件/路由泄漏未认证的 X-Tenant-ID
        assert get_current_tenant_id() is None
        assert resolve_tenant_for_query() is None
    finally:
        invalidate_request_timeout_cache(71)
        clear_tenant_context()

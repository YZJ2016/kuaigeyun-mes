"""RequestTimeoutMiddleware 长请求路径归类（须与网关 300s 读超时对齐）。"""

from core.middleware.request_timeout_middleware import (
    RequestTimeoutMiddleware,
    _is_connector_test_path,
    _is_long_request_path,
    _tenant_id_from_scope,
)
from core.utils.request_timeout_setting import (
    effective_normal_timeout_seconds,
    timeout_seconds_from_network_ms,
)
from core.utils.site_setting_merge import merge_site_settings


def test_sync_from_source_is_long_request() -> None:
    assert _is_long_request_path("/api/v1/apps/master-data/materials/sync-from-source")



def test_storage_migrate_is_long_request() -> None:
    assert _is_long_request_path("/api/v1/core/files/storage-migrate")


def test_file_upload_is_long_request() -> None:
    assert _is_long_request_path("/api/v1/core/files/upload")
    assert _is_long_request_path("/api/v1/core/files/upload/multiple")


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

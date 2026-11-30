"""RequestTimeoutMiddleware 长请求路径归类（须与网关 300s 读超时对齐）。"""

from core.middleware.request_timeout_middleware import (
    _is_connector_test_path,
    _is_long_request_path,
)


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




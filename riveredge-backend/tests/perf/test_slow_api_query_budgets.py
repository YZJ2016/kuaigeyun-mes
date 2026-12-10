"""慢 API 根因优化的查询预算回归测试。"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from tortoise import Tortoise

from core.models.im_conversation import (
    ImConversation,
    ImConversationMember,
    ImConversationModule,
)
from core.models.im_message import ImMessage
from core.models.menu import Menu
from core.models.message_log import MessageLog
from core.services.application.application_service import ApplicationService
from core.services.im.im_service import ImService
from core.services.user.user_message_service import UserMessageService
from infra.domain.tenant_context import with_tenant
from infra.infrastructure.cache.cache import cache, clear_l1_cache

from query_budget import count_queries, init_sqlite_models


@pytest_asyncio.fixture
async def db():
    await init_sqlite_models(
        "core.models.cache_entry",
        "core.models.message_log",
        "core.models.menu",
        "core.models.im_conversation",
        "core.models.im_message",
        "core.models.permission_version",
        "core.models.system_parameter",
        "infra.models.package",
    )
    clear_l1_cache()
    await cache.connect()
    yield
    await cache.disconnect()
    await Tortoise.close_connections()


@pytest.mark.asyncio
async def test_user_message_stats_uses_single_sql_when_user_provided(db):
    async with with_tenant(1, reason="test"):
        await MessageLog.create(
            tenant_id=1,
            type="internal",
            recipient="1",
            content="msg-1",
            status="pending",
        )
        await MessageLog.create(
            tenant_id=1,
            type="internal",
            recipient="u1@example.com",
            content="msg-2",
            status="read",
        )
        await MessageLog.create(
            tenant_id=1,
            type="internal",
            recipient="1",
            content="msg-3",
            status="failed",
        )
        user = SimpleNamespace(id=1, tenant_id=1, email="u1@example.com")

        async with count_queries() as counter:
            stats = await UserMessageService.get_user_message_stats(
                tenant_id=1,
                user_id=1,
                user=user,
            )

        assert stats.total == 3
        assert stats.unread == 1
        assert stats.read == 1
        assert stats.failed == 1
        assert counter.count == 1


@pytest.mark.asyncio
async def test_dashboard_cache_hits_l1_without_db_roundtrip(db):
    key = "riveredge:dashboard:sales_summary:get_sales_summary|t1"
    await cache.set(key, '{"ok": true}', expire=45)

    async with count_queries() as counter:
        val = await cache.get(key)

    assert val == '{"ok": true}'
    assert counter.count == 0

    # 覆盖已存在键走单条 UPDATE（1 SQL）
    async with count_queries() as counter:
        await cache.set(key, '{"ok": false}', expire=45)
    assert counter.count == 1
    assert await cache.get(key) == '{"ok": false}'


@pytest.mark.asyncio
async def test_menu_sync_status_batches_menu_lookup_for_multiple_apps(db):
    async with with_tenant(1, reason="test"):
        app_a_uuid = "00000000-0000-0000-0000-00000000000a"
        app_b_uuid = "00000000-0000-0000-0000-00000000000b"
        menu_a = {"title": "AppA", "path": "/apps/app-a", "children": []}
        menu_b = {"title": "AppB", "path": "/apps/app-b", "children": []}

        await Menu.create(
            tenant_id=1,
            name="AppA",
            path="/apps/app-a",
            application_uuid=app_a_uuid,
        )
        await Menu.create(
            tenant_id=1,
            name="AppB",
            path="/apps/app-b",
            application_uuid=app_b_uuid,
        )

        fake_apps = [
            {"code": "app-a", "uuid": app_a_uuid, "menu_config": menu_a},
            {"code": "app-b", "uuid": app_b_uuid, "menu_config": menu_b},
        ]
        manifests = {
            "app-a": {"code": "app-a", "menu_config": menu_a},
            "app-b": {"code": "app-b", "menu_config": menu_b},
        }

        with (
            patch.object(
                ApplicationService,
                "_scan_plugin_manifests",
                return_value=list(manifests.values()),
            ),
            patch.object(
                ApplicationService,
                "_get_manifest_by_code",
                side_effect=lambda code: manifests.get(code),
            ),
            patch.object(
                ApplicationService,
                "list_applications",
                new=AsyncMock(return_value=fake_apps),
            ),
            patch(
                "core.services.system.menu_service.MenuService._get_manifest_fingerprint",
                return_value="fp-test",
            ),
        ):
            async with count_queries() as counter:
                status = await ApplicationService.get_menu_sync_status(1)

        assert status["needs_sync"] is False
        assert status["stale_app_codes"] == []
        # 无论多少个应用，core_menus 仅批量查询 1 次
        assert counter.count == 1


@pytest.mark.asyncio
async def test_im_list_conversations_skips_ensure_public_group_when_already_member(db):
    async with with_tenant(1, reason="test"):
        conv = await ImConversation.create(
            tenant_id=1,
            kind="group",
            title="公共群聊",
            is_public=True,
            created_by_id=1,
        )
        await ImConversationMember.create(
            tenant_id=1,
            conversation_id=conv.id,
            user_id=1,
            role="owner",
            is_pinned=True,
        )

        with patch.object(
            ImService,
            "ensure_public_group",
            new=AsyncMock(side_effect=AssertionError("should not call ensure_public_group")),
        ):
            resp = await ImService.list_conversations(tenant_id=1, user_id=1, skip=0, limit=50)

        assert resp.total == 1
        assert len(resp.items) == 1
        assert resp.items[0].is_public is True
        assert resp.items[0].member_count == 1


@pytest.mark.asyncio
async def test_permission_version_composite_uses_single_sql_on_cold_l1(db):
    from core.models.permission_version import PermissionVersion
    from core.services.authorization.permission_version_service import (
        PermissionVersionService,
        invalidate_permission_version_cache,
    )

    async with with_tenant(1, reason="test"):
        await PermissionVersion.create(tenant_id=1, user_id=None, version=7)
        await PermissionVersion.create(tenant_id=1, user_id=1, version=3)
        invalidate_permission_version_cache()

        async with count_queries() as counter:
            ver = await PermissionVersionService.get_composite_version(tenant_id=1, user_id=1)

        assert ver == "7.3"
        assert counter.count == 1

        # 命中 L1 后 0 SQL
        async with count_queries() as counter:
            ver2 = await PermissionVersionService.get_composite_version(tenant_id=1, user_id=1)
        assert ver2 == "7.3"
        assert counter.count == 0


@pytest.mark.asyncio
async def test_navigation_menu_tree_reuses_visible_apps_without_n_plus_1(db):
    from core.config.system_menu_config import SYSTEM_CONFIG_ROOT_SORT_ORDER
    from core.services.system.menu_service import MenuService, NAV_TREE_CACHE_SUFFIX

    async with with_tenant(1, reason="test"):
        await Menu.create(
            tenant_id=1,
            name="menu.system",
            path="/system",
            application_uuid=None,
            parent_id=None,
            sort_order=SYSTEM_CONFIG_ROOT_SORT_ORDER,
            is_active=True,
        )
        root_app_menu = await Menu.create(
            tenant_id=1,
            name="app.kuaizhizao.name",
            path="/apps/kuaizhizao",
            application_uuid="app-uuid-kzz",
            parent_id=None,
            sort_order=10,
            is_active=True,
        )
        await Menu.create(
            tenant_id=1,
            name="app.kuaizhizao.menu.dashboard",
            path="/apps/kuaizhizao/dashboard",
            application_uuid="app-uuid-kzz",
            parent_id=root_app_menu.id,
            sort_order=1,
            is_active=True,
        )

        visible_apps = [
            {
                "uuid": "app-uuid-kzz",
                "code": "kuaizhizao",
                "sort_order": 10,
                "is_installed": True,
                "is_active": True,
            }
        ]
        manifest_stub = {
            "code": "kuaizhizao",
            "menu_config": {
                "title": "app.kuaizhizao.name",
                "path": "/apps/kuaizhizao",
                "sort_order": 10,
                "children": [
                    {
                        "title": "app.kuaizhizao.menu.dashboard",
                        "path": "/apps/kuaizhizao/dashboard",
                        "sort_order": 1,
                    }
                ],
            },
        }

        with (
            patch.object(
                ApplicationService,
                "get_installed_applications",
                new=AsyncMock(return_value=visible_apps),
            ),
            patch.object(
                ApplicationService,
                "get_application_by_uuid_optional",
                new=AsyncMock(side_effect=AssertionError("should not N+1 query apps by uuid")),
            ),
            patch.object(
                ApplicationService,
                "get_applications_uuid_sort_order",
                new=AsyncMock(side_effect=AssertionError("should reuse visible_apps sort_order")),
            ),
            patch.object(
                ApplicationService,
                "_get_manifest_by_code",
                return_value=manifest_stub,
            ),
            patch.object(
                ApplicationService,
                "is_manifest_deployed_on_node",
                return_value=False,
            ),
        ):
            async with count_queries() as counter:
                tree = await MenuService.get_menu_tree(
                    tenant_id=1,
                    is_active=True,
                    use_cache=False,
                    cache_key_suffix=NAV_TREE_CACHE_SUFFIX,
                )

        assert [n.path for n in tree] == ["/apps/kuaizhizao", "/system"]
        # 仅 1 次 core_menus 全量查询，不再重复查 /system 根行
        assert counter.count == 1


@pytest.mark.asyncio
async def test_package_service_effective_config_uses_l1_and_invalidates(db):
    from infra.models.tenant import TenantPlan
    from infra.services.package_service import PackageService, invalidate_package_config_cache

    invalidate_package_config_cache()
    svc = PackageService()

    async with count_queries() as counter:
        cfg1 = await svc.get_effective_package_config_for_plan(TenantPlan.PROFESSIONAL)
    assert counter.count == 1
    assert cfg1["allow_pro_apps"] is True

    # 命中 L1：0 SQL，且返回副本不受调用方修改污染
    cfg1["allowed_app_codes"].append("mutated")
    async with count_queries() as counter:
        cfg2 = await svc.get_effective_package_config_for_plan(TenantPlan.PROFESSIONAL)
    assert counter.count == 0
    assert "mutated" not in cfg2["allowed_app_codes"]

    # 失效后重新回源
    invalidate_package_config_cache(TenantPlan.PROFESSIONAL)
    async with count_queries() as counter:
        await svc.get_effective_package_config_for_plan(TenantPlan.PROFESSIONAL)
    assert counter.count == 1


@pytest.mark.asyncio
async def test_system_parameter_get_parameter_value_caches_missing_and_invalidates(db):
    from core.schemas.system_parameter import SystemParameterCreate
    from core.services.system.system_parameter_service import (
        SystemParameterService,
        invalidate_system_parameter_value_cache,
    )

    invalidate_system_parameter_value_cache()
    async with with_tenant(1, reason="test"):
        # 首次读取未配置键：1 SQL 并写入负缓存
        async with count_queries() as counter:
            val1 = await SystemParameterService.get_parameter_value(1, "missing_key", default={})
        assert val1 == {}
        assert counter.count == 1

        # 命中负缓存：0 SQL
        async with count_queries() as counter:
            val2 = await SystemParameterService.get_parameter_value(1, "missing_key", default={})
        assert val2 == {}
        assert counter.count == 0

        # 创建后自动失效并命中新值：0 SQL
        await SystemParameterService.create_parameter(
            tenant_id=1,
            data=SystemParameterCreate(
                key="missing_key",
                value={"apps": {"kuaiai": True}},
                type="json",
                is_active=True,
            ),
        )
        async with count_queries() as counter:
            val3 = await SystemParameterService.get_parameter_value(1, "missing_key", default={})
        assert val3 == {"apps": {"kuaiai": True}}
        assert counter.count == 0


@pytest.mark.asyncio
async def test_reporting_statistics_empty_skips_extra_queries_when_no_breakdowns():
    from apps.kuaizhizao.services.reporting_service import ReportingService

    await init_sqlite_models("apps.kuaizhizao.models.reporting_record")
    try:
        async with with_tenant(1, reason="test"):
            async with count_queries() as counter:
                stats = await ReportingService().get_reporting_statistics(
                    tenant_id=1,
                    include_breakdowns=False,
                )
            assert stats["total_count"] == 0
            assert stats["total_reported_quantity"] == 0.0
            assert stats["qualification_rate"] == 0
            # 空区间且 include_breakdowns=False 时仅 1 次汇总 SQL，不再查站点配置/分组明细
            assert counter.count == 1
    finally:
        await Tortoise.close_connections()

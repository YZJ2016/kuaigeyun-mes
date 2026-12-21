"""仪表板功能导航：四应用菜单目录，不含业务单据数据。"""

from __future__ import annotations

from typing import Any, Iterable, Optional

from core.services.authorization.user_permission_service import UserPermissionService
from core.services.system.menu_service import MenuService, NAV_TREE_CACHE_SUFFIX
from infra.models.user import User

APP_MANUFACTURING = "manufacturing"
APP_QUALITY = "quality"
APP_EQUIPMENT = "equipment"
APP_MASTER_DATA = "master-data"

LANE_PREPARE = "prepare"
LANE_SALES = "sales"
LANE_PLAN = "plan"
LANE_PURCHASE = "purchase"
LANE_PRODUCTION = "production"
LANE_WAREHOUSE = "warehouse"
LANE_OTHER = "other"

APP_ORDER = (APP_MANUFACTURING, APP_QUALITY, APP_EQUIPMENT, APP_MASTER_DATA)
LANE_ORDER = (
    LANE_PREPARE,
    LANE_SALES,
    LANE_PLAN,
    LANE_PURCHASE,
    LANE_PRODUCTION,
    LANE_WAREHOUSE,
    LANE_OTHER,
)


def _node_get(node: Any, key: str, default: Any = None) -> Any:
    if isinstance(node, dict):
        return node.get(key, default)
    return getattr(node, key, default)


def classify_app(path: str) -> Optional[str]:
    if path.startswith("/apps/master-data"):
        return APP_MASTER_DATA
    if path.startswith("/apps/kuaizhizao/quality-management"):
        return APP_QUALITY
    if path.startswith("/apps/kuaizhizao/equipment-management"):
        return APP_EQUIPMENT
    if path.startswith("/apps/kuaizhizao"):
        return APP_MANUFACTURING
    return None


def classify_lane(path: str, app_code: str) -> str:
    if app_code == APP_MASTER_DATA:
        return LANE_PREPARE
    if "/sales-management" in path:
        return LANE_SALES
    if "/plan-management" in path:
        return LANE_PLAN
    if "/purchase-management" in path:
        return LANE_PURCHASE
    if "/production-execution" in path or "/outsource-management" in path:
        return LANE_PRODUCTION
    if "/warehouse-management" in path:
        return LANE_WAREHOUSE
    if app_code in {APP_QUALITY, APP_EQUIPMENT}:
        return LANE_PREPARE
    return LANE_OTHER


def _is_accessible(
    permission_code: Optional[str],
    permission_codes: set[str],
    admin_bypass: bool,
) -> bool:
    if admin_bypass:
        return True
    code = (permission_code or "").strip()
    if not code:
        return True
    return code in permission_codes or code.lower() in {c.lower() for c in permission_codes}


def _collect_pages(node: Any) -> list[Any]:
    children = list(_node_get(node, "children") or [])
    path = str(_node_get(node, "path") or "").strip()
    if path and not children:
        return [node]
    pages: list[Any] = []
    for child in children:
        pages.extend(_collect_pages(child))
    if path and children:
        pages.insert(0, node)
    return pages


def _walk_groups(nodes: Iterable[Any], inherited_app: Optional[str] = None) -> list[dict[str, Any]]:
    groups: list[dict[str, Any]] = []
    for node in nodes:
        path = str(_node_get(node, "path") or "").strip()
        app_code = classify_app(path) if path else inherited_app
        children = list(_node_get(node, "children") or [])
        if children:
            child_groups = _walk_groups(children, app_code)
            pages = []
            for page in _collect_pages(node):
                page_path = str(_node_get(page, "path") or "").strip()
                page_app = classify_app(page_path)
                if page_app:
                    pages.append(page)
            if pages and app_code:
                groups.append(
                    {
                        "name": str(_node_get(node, "name") or ""),
                        "path": path or None,
                        "app": app_code,
                        "pages": pages,
                    }
                )
            elif child_groups:
                groups.extend(child_groups)
            elif pages:
                for page in pages:
                    page_path = str(_node_get(page, "path") or "").strip()
                    page_app = classify_app(page_path)
                    if not page_app:
                        continue
                    groups.append(
                        {
                            "name": str(_node_get(page, "name") or ""),
                            "path": page_path,
                            "app": page_app,
                            "pages": [page],
                        }
                    )
        elif path:
            page_app = classify_app(path)
            if page_app:
                groups.append(
                    {
                        "name": str(_node_get(node, "name") or ""),
                        "path": path,
                        "app": page_app,
                        "pages": [node],
                    }
                )
    return groups


class FunctionNavigationService:
    @staticmethod
    async def build_catalog(tenant_id: int, current_user: User) -> dict[str, Any]:
        tree = await MenuService.get_menu_tree(
            tenant_id=tenant_id,
            is_active=True,
            use_cache=True,
            cache_key_suffix=NAV_TREE_CACHE_SUFFIX,
        )
        admin_bypass = await UserPermissionService.is_admin_bypass(current_user, tenant_id)
        permission_codes = set()
        if not admin_bypass:
            permission_codes = await UserPermissionService.get_user_permissions(
                current_user.id,
                tenant_id,
            )

        lanes: dict[str, dict[str, list[dict[str, Any]]]] = {
            lane: {app: [] for app in APP_ORDER} for lane in LANE_ORDER
        }
        for group in _walk_groups(tree):
            pages_out: list[dict[str, Any]] = []
            for page in group["pages"]:
                page_path = str(_node_get(page, "path") or "").strip()
                page_app = classify_app(page_path)
                if page_app != group["app"]:
                    continue
                permission_code = _node_get(page, "permission_code")
                pages_out.append(
                    {
                        "name": str(_node_get(page, "name") or ""),
                        "path": page_path,
                        "permission_code": permission_code,
                        "accessible": _is_accessible(
                            str(permission_code) if permission_code else None,
                            permission_codes,
                            admin_bypass,
                        ),
                    }
                )
            if not pages_out:
                continue
            sample_path = pages_out[0]["path"]
            lane = classify_lane(sample_path, group["app"])
            lanes[lane][group["app"]].append(
                {
                    "name": group["name"],
                    "path": group["path"],
                    "description": group["name"],
                    "accessible": all(item["accessible"] for item in pages_out),
                    "pages": pages_out,
                }
            )

        return {
            "apps": [
                {"code": APP_MANUFACTURING, "name": "manufacturing"},
                {"code": APP_QUALITY, "name": "quality"},
                {"code": APP_EQUIPMENT, "name": "equipment"},
                {"code": APP_MASTER_DATA, "name": "master-data"},
            ],
            "lanes": [
                {
                    "code": lane,
                    "apps": lanes[lane],
                }
                for lane in LANE_ORDER
                if any(lanes[lane][app] for app in APP_ORDER)
            ],
        }

from core.services.system.function_navigation_service import (
    APP_EQUIPMENT,
    APP_MANUFACTURING,
    APP_MASTER_DATA,
    APP_QUALITY,
    LANE_PREPARE,
    LANE_PRODUCTION,
    LANE_SALES,
    classify_app,
    classify_lane,
)


def test_classify_four_base_apps_by_existing_path_prefixes():
    assert classify_app("/apps/master-data/materials") == APP_MASTER_DATA
    assert classify_app("/apps/kuaizhizao/quality-management/incoming") == APP_QUALITY
    assert classify_app("/apps/kuaizhizao/equipment-management/equipment") == APP_EQUIPMENT
    assert classify_app("/apps/kuaizhizao/sales-management/sales-orders") == APP_MANUFACTURING
    assert classify_app("/system/users") is None


def test_classify_lanes_follow_existing_kuaizhizao_menu_groups():
    assert classify_lane("/apps/master-data/factory/plants", APP_MASTER_DATA) == LANE_PREPARE
    assert classify_lane("/apps/kuaizhizao/sales-management/sales-orders", APP_MANUFACTURING) == LANE_SALES
    assert (
        classify_lane("/apps/kuaizhizao/production-execution/work-orders", APP_MANUFACTURING)
        == LANE_PRODUCTION
    )
    assert (
        classify_lane("/apps/kuaizhizao/outsource-management/outsource-orders", APP_MANUFACTURING)
        == LANE_PRODUCTION
    )

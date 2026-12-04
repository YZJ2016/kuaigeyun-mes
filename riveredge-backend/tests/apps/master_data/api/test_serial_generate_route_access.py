"""单据规则生成序列号认 material-serial:create，不认物料新建。"""

from apps.master_data.api._master_data_route_access import resolve_master_data_required_codes


def test_serial_generate_requires_material_serial_create():
    codes = resolve_master_data_required_codes(
        "material",
        "POST",
        "/api/v1/apps/master-data/materials/serials/generate",
    )
    assert codes == ["master-data:material-serial:create"]


def test_serial_list_stays_on_material_read():
    codes = resolve_master_data_required_codes(
        "material",
        "GET",
        "/api/v1/apps/master-data/materials/serials",
    )
    assert codes == ["master-data:material:read"]

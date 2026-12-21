"""材质档案路由认 material-texture 权限。"""

from apps.master_data.api._master_data_route_access import resolve_master_data_required_codes


def test_texture_list_allows_texture_or_material_read():
    codes = resolve_master_data_required_codes(
        "material",
        "GET",
        "/api/v1/apps/master-data/materials/textures",
    )
    assert codes == [
        "master-data:material-texture:read",
        "master-data:material:read",
    ]


def test_texture_create_requires_material_texture_create():
    codes = resolve_master_data_required_codes(
        "material",
        "POST",
        "/api/v1/apps/master-data/materials/textures",
    )
    assert codes == ["master-data:material-texture:create"]

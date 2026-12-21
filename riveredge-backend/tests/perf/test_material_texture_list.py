"""材质列表：分页查询条数不随行数增长。

apps.master_data.api.textures
src/apps/master_data/api/textures.py
"""

import pytest

from apps.master_data.models.material_texture import MaterialTexture
from apps.master_data.services.material_texture_service import MaterialTextureService
from infra.domain.tenant_context import with_tenant

from query_budget import assert_constant_query_count

TENANT = 1


async def _seed(size: int) -> None:
    for index in range(size):
        await MaterialTexture.create(
            tenant_id=TENANT,
            code=f"TX-{size}-{index}",
            name=f"材质{size}-{index}",
            sort_order=index,
        )


@pytest.mark.asyncio
async def test_texture_list_query_count_is_independent_of_row_count(sqlite_models):
    await sqlite_models("apps.master_data.models.material_texture")

    async def run() -> None:
        async with with_tenant(TENANT, reason="perf 材质列表"):
            items, total = await MaterialTextureService.list_textures(TENANT, skip=0, limit=20)
        assert total >= 1
        assert items

    counts = await assert_constant_query_count(
        seed=_seed,
        run=run,
        sizes=(1, 12),
        label="材质列表",
    )
    assert max(counts.values()) == 2

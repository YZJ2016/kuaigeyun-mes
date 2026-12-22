"""备件入库单列表：分页查询条数不随行数增长。

apps.kuaizhizao.api.equipment_inspections.spare_part_receipts
src/apps/kuaizhizao/api/equipment_inspections/spare_part_receipts.py
"""

import pytest

from apps.kuaizhizao.models.spare_part import SparePartReceipt
from apps.kuaizhizao.services.spare_part_receipt_service import SparePartReceiptService
from infra.domain.tenant_context import with_tenant

from query_budget import assert_constant_query_count

TENANT = 1


async def _seed(size: int) -> None:
    for index in range(size):
        await SparePartReceipt.create(
            tenant_id=TENANT,
            receipt_no=f"BJRK-{size}-{index}",
            remark=f"备件入库{size}-{index}",
        )


@pytest.mark.asyncio
async def test_spare_part_receipt_list_query_count_is_independent_of_row_count(sqlite_models):
    await sqlite_models("apps.kuaizhizao.models.spare_part")

    service = SparePartReceiptService()

    async def run() -> None:
        async with with_tenant(TENANT, reason="perf 备件入库单列表"):
            items, total = await service.list(TENANT, skip=0, limit=20)
        assert total >= 1
        assert items

    counts = await assert_constant_query_count(
        seed=_seed,
        run=run,
        sizes=(1, 12),
        label="备件入库单列表",
    )
    assert max(counts.values()) == 2

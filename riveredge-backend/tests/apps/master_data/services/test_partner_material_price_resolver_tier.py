"""有数量时价本标准价不得短路阶梯价。"""

from decimal import Decimal
from unittest.mock import AsyncMock, patch

import pytest

from apps.master_data.schemas.partner_price_book_schemas import PartnerPriceResolveResponse
from apps.master_data.services.partner_material_price_resolver import PartnerMaterialPriceResolver


@pytest.mark.asyncio
async def test_book_standard_before_tier_still_hits_tier_when_quantity_present():
    """配置顺序为标准→阶梯时，有数量应一次 auto 命中阶梯，而不是先返回标准价。"""
    book_resp = PartnerPriceResolveResponse(
        found=True,
        unit_price=Decimal("1.1"),
        tax_rate=Decimal("13"),
        price_source="book_tier",
        material_id=10,
    )
    resolve_mock = AsyncMock(return_value=book_resp)

    with (
        patch(
            "apps.master_data.services.partner_material_price_resolver.get_partner_price_resolution_order",
            new=AsyncMock(return_value=["book_standard", "book_tier"]),
        ),
        patch(
            "apps.master_data.services.partner_material_price_resolver.PartnerPriceBookService.resolve",
            new=resolve_mock,
        ),
        patch(
            "apps.master_data.services.partner_material_price_resolver.Material.filter",
            new=lambda **_kwargs: type("Q", (), {"first": AsyncMock(return_value=None)})(),
        ),
        patch(
            "apps.master_data.services.partner_price_book_service.PartnerPriceBookService._get_partner_alias",
            new=AsyncMock(return_value=None),
        ),
    ):
        result = await PartnerMaterialPriceResolver.resolve(
            tenant_id=1,
            side="sales",
            partner_id=2,
            material_id=10,
            quantity=Decimal("200"),
        )

    assert result.found is True
    assert result.unit_price == Decimal("1.1")
    assert result.price_source == "book_tier"
    assert resolve_mock.await_count == 1
    req = resolve_mock.await_args.args[2]
    assert req.resolve_mode == "auto"
    assert req.quantity == Decimal("200")


@pytest.mark.asyncio
async def test_book_without_quantity_uses_standard_only():
    book_resp = PartnerPriceResolveResponse(
        found=True,
        unit_price=Decimal("2"),
        price_source="book_standard",
        material_id=10,
    )
    resolve_mock = AsyncMock(return_value=book_resp)

    with (
        patch(
            "apps.master_data.services.partner_material_price_resolver.get_partner_price_resolution_order",
            new=AsyncMock(return_value=["book_standard", "book_tier"]),
        ),
        patch(
            "apps.master_data.services.partner_material_price_resolver.PartnerPriceBookService.resolve",
            new=resolve_mock,
        ),
        patch(
            "apps.master_data.services.partner_material_price_resolver.Material.filter",
            new=lambda **_kwargs: type("Q", (), {"first": AsyncMock(return_value=None)})(),
        ),
        patch(
            "apps.master_data.services.partner_price_book_service.PartnerPriceBookService._get_partner_alias",
            new=AsyncMock(return_value=None),
        ),
    ):
        result = await PartnerMaterialPriceResolver.resolve(
            tenant_id=1,
            side="sales",
            partner_id=2,
            material_id=10,
            quantity=None,
        )

    assert result.unit_price == Decimal("2")
    req = resolve_mock.await_args.args[2]
    assert req.resolve_mode == "standard_only"


@pytest.mark.asyncio
async def test_resolve_many_keeps_quantity_sensitive_book_prices_separate():
    from apps.master_data.services.partner_material_price_resolver import (
        PartnerMaterialPriceResolveLine,
    )

    book_responses = [
        PartnerPriceResolveResponse(
            found=True,
            unit_price=Decimal("2"),
            tax_rate=Decimal("13"),
            price_source="book_standard",
            material_id=10,
        ),
        PartnerPriceResolveResponse(
            found=True,
            unit_price=Decimal("1.1"),
            tax_rate=Decimal("13"),
            price_source="book_tier",
            material_id=10,
        ),
    ]
    resolve_many_mock = AsyncMock(return_value=book_responses)
    with (
        patch(
            "apps.master_data.services.partner_material_price_resolver.get_partner_price_resolution_order",
            new=AsyncMock(return_value=["book_standard", "book_tier"]),
        ),
        patch(
            "apps.master_data.services.partner_material_price_resolver.PartnerPriceBookService.resolve_many",
            new=resolve_many_mock,
        ),
        patch(
            "apps.master_data.services.partner_material_price_resolver.PartnerPriceBookService._get_partner_aliases_batch",
            new=AsyncMock(return_value={}),
        ),
    ):
        results = await PartnerMaterialPriceResolver.resolve_many(
            1,
            "purchase",
            [
                PartnerMaterialPriceResolveLine(
                    partner_id=5,
                    material_id=10,
                    quantity=Decimal("1"),
                ),
                PartnerMaterialPriceResolveLine(
                    partner_id=5,
                    material_id=10,
                    quantity=Decimal("200"),
                ),
            ],
        )

    assert [row.unit_price for row in results] == [Decimal("2"), Decimal("1.1")]
    assert [row.price_source for row in results] == ["book_standard", "book_tier"]
    requests = resolve_many_mock.await_args.args[-1]
    assert [req.quantity for req in requests] == [Decimal("1"), Decimal("200")]
    assert all(req.resolve_mode == "auto" for req in requests)


@pytest.mark.asyncio
async def test_resolve_many_uses_one_recent_batch_and_only_books_unresolved_pairs():
    from apps.master_data.services.partner_material_price_resolver import (
        PartnerMaterialPriceResolveLine,
    )

    recent_batch = AsyncMock(
        return_value={
            (5, 10): (Decimal("9"), Decimal("13")),
            (6, 10): (None, None),
        }
    )
    book_batch = AsyncMock(
        return_value=[
            PartnerPriceResolveResponse(
                found=True,
                unit_price=Decimal("3"),
                tax_rate=Decimal("0"),
                price_source="book_standard",
                material_id=10,
            )
        ]
    )
    with (
        patch(
            "apps.master_data.services.partner_material_price_resolver.get_partner_price_resolution_order",
            new=AsyncMock(return_value=["recent", "book_standard", "book_tier"]),
        ),
        patch.object(
            PartnerMaterialPriceResolver._trend,
            "get_latest_purchase_exclusive_unit_prices",
            new=recent_batch,
        ),
        patch(
            "apps.master_data.services.partner_material_price_resolver.PartnerPriceBookService.resolve_many",
            new=book_batch,
        ),
        patch(
            "apps.master_data.services.partner_material_price_resolver.PartnerPriceBookService._get_partner_aliases_batch",
            new=AsyncMock(return_value={}),
        ),
    ):
        results = await PartnerMaterialPriceResolver.resolve_many(
            1,
            "purchase",
            [
                PartnerMaterialPriceResolveLine(
                    partner_id=5,
                    material_id=10,
                    quantity=Decimal("2"),
                ),
                PartnerMaterialPriceResolveLine(
                    partner_id=6,
                    material_id=10,
                    quantity=Decimal("2"),
                ),
            ],
        )

    assert [(row.price_source, row.unit_price) for row in results] == [
        ("recent", Decimal("9")),
        ("book_standard", Decimal("3")),
    ]
    assert recent_batch.await_count == 1
    assert recent_batch.await_args.args[-1] == [(5, 10), (6, 10)]
    assert book_batch.await_count == 1
    book_requests = book_batch.await_args.args[-1]
    assert len(book_requests) == 1
    assert book_requests[0].partner_id == 6


class _RowsQuery:
    def __init__(self, rows):
        self._rows = rows

    async def all(self):
        return self._rows

    def order_by(self, *_fields):
        return self

    def __await__(self):
        async def _rows():
            return self._rows

        return _rows().__await__()


@pytest.mark.asyncio
async def test_price_book_resolve_many_batches_queries_and_preserves_quantity_results():
    from types import SimpleNamespace

    from apps.master_data.models.material_code_alias import MaterialCodeAlias
    from apps.master_data.models.material import Material
    from apps.master_data.models.partner_price_book import PartnerPriceBook
    from apps.master_data.schemas.partner_price_book_schemas import PartnerPriceResolveRequest
    from apps.master_data.services.partner_price_book_service import PartnerPriceBookService

    material = SimpleNamespace(
        id=10,
        main_code="M-10",
        variant_attributes=None,
        variant_managed=False,
    )
    alias = SimpleNamespace(
        external_entity_id=5,
        material_id=10,
        code="SUP-M-10",
        name="供应商物料十",
    )
    price_row = SimpleNamespace(
        id=7,
        uuid="price-book-uuid",
        tenant_id=1,
        partner_type="supplier",
        partner_id=5,
        material_id=10,
        is_active=True,
        effective_from=None,
        effective_to=None,
        unit_price=Decimal("3"),
        tax_rate=Decimal("0"),
        price_type="tax_exclusive",
        variant_prices=None,
        tier_prices=[
            {"minQuantity": 1, "maxQuantity": 99, "unitPrice": "2"},
            {"minQuantity": 100, "maxQuantity": None, "unitPrice": "1.1"},
        ],
        currency_code="CNY",
        unit="件",
    )
    material_filter_calls = []
    alias_filter_calls = []
    price_filter_calls = []

    def material_filter(**kwargs):
        material_filter_calls.append(kwargs)
        return _RowsQuery([material])

    def alias_filter(**kwargs):
        alias_filter_calls.append(kwargs)
        return _RowsQuery([alias])

    def price_filter(**kwargs):
        price_filter_calls.append(kwargs)
        return _RowsQuery([price_row])

    with (
        patch.object(Material, "filter", new=material_filter),
        patch.object(MaterialCodeAlias, "filter", new=alias_filter),
        patch.object(PartnerPriceBook, "filter", new=price_filter),
    ):
        results = await PartnerPriceBookService.resolve_many(
            1,
            "supplier",
            [
                PartnerPriceResolveRequest(
                    partner_id=5,
                    material_id=10,
                    quantity=Decimal("1"),
                    resolve_mode="auto",
                ),
                PartnerPriceResolveRequest(
                    partner_id=5,
                    material_id=10,
                    quantity=Decimal("200"),
                    resolve_mode="auto",
                ),
            ],
        )

    assert [row.unit_price for row in results] == [Decimal("2"), Decimal("1.1")]
    assert [row.price_source for row in results] == ["book_tier", "book_tier"]
    assert [row.partner_material_code for row in results] == ["SUP-M-10", "SUP-M-10"]
    assert len(material_filter_calls) == 1
    assert len(alias_filter_calls) == 1
    assert len(price_filter_calls) == 1


@pytest.mark.asyncio
async def test_resolve_many_default_as_of_uses_business_site_date():
    from datetime import date as date_type

    from apps.master_data.services.partner_material_price_resolver import (
        PartnerMaterialPriceResolveLine,
    )

    site_today = date_type(2026, 3, 4)
    resolve_many_mock = AsyncMock(return_value=[
        PartnerPriceResolveResponse(
            found=True,
            unit_price=Decimal("2"),
            price_source="book_standard",
            material_id=10,
        )
    ])
    with (
        patch(
            "apps.master_data.services.partner_material_price_resolver.get_partner_price_resolution_order",
            new=AsyncMock(return_value=["book_standard"]),
        ),
        patch(
            "apps.master_data.services.partner_material_price_resolver.to_site_date",
            return_value=site_today,
        ),
        patch(
            "apps.master_data.services.partner_material_price_resolver.PartnerPriceBookService.resolve_many",
            new=resolve_many_mock,
        ),
        patch(
            "apps.master_data.services.partner_material_price_resolver.PartnerPriceBookService._get_partner_aliases_batch",
            new=AsyncMock(return_value={}),
        ),
    ):
        await PartnerMaterialPriceResolver.resolve_many(
            1,
            "purchase",
            [PartnerMaterialPriceResolveLine(partner_id=5, material_id=10)],
        )

    requests = resolve_many_mock.await_args.args[-1]
    assert requests[0].as_of == site_today

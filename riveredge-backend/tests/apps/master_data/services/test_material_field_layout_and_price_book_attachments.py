"""物料字段管理布局归一化与价格本附件上限（需求 15-14/15-16/15-09/15-02）。"""

import pytest

from apps.master_data.services.material_field_layout_service import (
    CONFIGURABLE_FIELD_CODES,
    DEFAULT_DIRECT,
    DEFAULT_EXT_NAMES,
    DEFAULT_MORE,
    MaterialFieldLayoutService,
)
from apps.master_data.services.partner_price_book_service import PartnerPriceBookService
from infra.exceptions.exceptions import ValidationError


def test_layout_default_when_empty():
    layout = MaterialFieldLayoutService._normalize({})
    assert layout["direct"] == DEFAULT_DIRECT
    assert layout["more"] == DEFAULT_MORE
    assert layout["extNames"] == DEFAULT_EXT_NAMES


def test_layout_fill_missing_codes_into_more():
    layout = MaterialFieldLayoutService._normalize(
        {
            "direct": ["brand", "specification"],
            "more": [],
            "ext_names": {"ext_field1": "图号"},
        }
    )
    assert layout["direct"] == ["brand", "specification"]
    assert set(layout["direct"]) | set(layout["more"]) == set(CONFIGURABLE_FIELD_CODES)
    assert layout["extNames"]["ext_field1"] == "图号"
    assert layout["extNames"]["ext_field5"] == "扩展字段5"


def test_attachments_normalize_caps_at_five():
    ok = PartnerPriceBookService._normalize_attachments_for_storage(
        [{"uid": f"u{i}", "name": f"f{i}"} for i in range(5)]
    )
    assert ok is not None and len(ok) == 5
    with pytest.raises(ValidationError):
        PartnerPriceBookService._normalize_attachments_for_storage(
            [{"uid": f"u{i}", "name": f"f{i}"} for i in range(6)]
        )


def test_attachments_normalize_drops_invalid_and_none():
    assert PartnerPriceBookService._normalize_attachments_for_storage(None) is None
    assert PartnerPriceBookService._normalize_attachments_for_storage([]) is None
    kept = PartnerPriceBookService._normalize_attachments_for_storage(
        ["junk", {"uuid": "u1", "name": "图", "source": "material_image", "extra": 1}]
    )
    assert kept == [{"uuid": "u1", "name": "图", "source": "material_image"}]

"""金蝶多单位入站同步的固定换算边界校验。"""

from apps.kuaiconnect.services.inbound_sync.material_multi_unit_sync_service import (
    _build_aux_unit_row,
)


def test_build_aux_unit_row_accepts_positive_integer_ratio():
    row, warning = _build_aux_unit_row(
        {
            "unit_code": "BOX",
            "conversion_type": "1",
            "numerator": "12",
            "denominator": "1",
        }
    )

    assert warning is None
    assert row == {"unit": "BOX", "conversionType": "fixed", "numerator": 12, "denominator": 1}


def test_build_aux_unit_row_rejects_zero_denominator_instead_of_defaulting():
    row, warning = _build_aux_unit_row(
        {
            "unit_code": "BOX",
            "conversion_type": "1",
            "numerator": 12,
            "denominator": 0,
        }
    )

    assert row is None
    assert warning is not None
    assert "正整数" in warning


def test_build_aux_unit_row_rejects_missing_or_fractional_ratio():
    for mapped in (
        {"unit_code": "BOX", "conversion_type": "1", "numerator": 12},
        {"unit_code": "BOX", "conversion_type": "1", "numerator": 1.5, "denominator": 1},
    ):
        row, warning = _build_aux_unit_row(mapped)
        assert row is None
        assert warning is not None
        assert "正整数" in warning


def test_build_aux_unit_row_floating_conversion_does_not_require_ratio():
    row, warning = _build_aux_unit_row(
        {"unit_code": "BOX", "conversion_type": "2", "numerator": 0, "denominator": 0}
    )

    assert warning is None
    assert row == {"unit": "BOX", "conversionType": "floating"}

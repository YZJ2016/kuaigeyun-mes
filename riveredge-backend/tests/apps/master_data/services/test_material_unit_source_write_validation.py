"""物料单位换算与来源多选的服务端写入边界校验。"""

import pytest

from apps.master_data.services.material_service import (
    _normalize_material_source_config_types,
    _normalize_material_units_json,
)
from infra.exceptions.exceptions import ValidationError


def test_fixed_conversion_accepts_positive_integer_pair_and_decimal_display_input():
    units = {
        "units": [
            {
                "unit": "箱",
                "conversionType": "fixed",
                "numerator": 2,
                "denominator": 19,
                "numeratorInput": 1,
                "denominatorInput": 9.5,
            }
        ]
    }

    result = _normalize_material_units_json(units)

    row = result["units"][0]
    assert row["numerator"] == 2
    assert row["denominator"] == 19
    assert row["numeratorInput"] == 1
    assert row["denominatorInput"] == 9.5


@pytest.mark.parametrize(
    "row",
    [
        {"unit": "箱", "conversionType": "fixed", "numerator": 1, "denominator": 0},
        {"unit": "箱", "conversionType": "fixed", "numerator": None, "denominator": 1},
        {"unit": "箱", "conversionType": "fixed", "numerator": 1.5, "denominator": 1},
        {
            "unit": "箱",
            "conversionType": "fixed",
            "numerator": 1,
            "denominator": 1,
            "denominatorInput": None,
        },
    ],
)
def test_fixed_conversion_rejects_invalid_ratio_without_defaulting(row):
    with pytest.raises(ValidationError, match="固定换算"):
        _normalize_material_units_json({"units": [row]})


def test_floating_conversion_strips_ratio_fields_without_validating_them():
    result = _normalize_material_units_json(
        {
            "units": [
                {
                    "unit": "箱",
                    "conversionType": "floating",
                    "numerator": 0,
                    "denominator": 0,
                    "numeratorInput": None,
                }
            ]
        }
    )

    row = result["units"][0]
    assert "numerator" not in row
    assert "denominator" not in row
    assert "numeratorInput" not in row


def test_source_types_are_trimmed_normalized_and_deduped_in_cell_order():
    data = {
        "source_type": "Make",
        "source_config": {"source_types": [" Buy ", "Make", "Buy", "Configure"], "default_supplier_id": 7},
    }

    _normalize_material_source_config_types(data)

    assert data["source_type"] == "Make"
    assert data["source_config"]["source_types"] == ["Buy", "Make"]
    assert data["source_config"]["default_supplier_id"] == 7


def test_source_types_reject_unknown_values():
    data = {
        "source_type": "Buy",
        "source_config": {"source_types": ["Buy", "不存在的来源"]},
    }

    with pytest.raises(ValidationError, match="不存在的来源"):
        _normalize_material_source_config_types(data)


def test_primary_source_must_be_in_multi_source_values():
    data = {
        "source_type": "Outsource",
        "source_config": {"source_types": ["Buy", "Make"]},
    }

    with pytest.raises(ValidationError, match="主来源"):
        _normalize_material_source_config_types(data)


def test_blank_source_type_tokens_are_meaningless_and_empty_list_is_removed():
    data = {
        "source_type": "Buy",
        "source_config": {"source_types": [" ", ""]},
    }

    _normalize_material_source_config_types(data)

    assert "source_types" not in data["source_config"]

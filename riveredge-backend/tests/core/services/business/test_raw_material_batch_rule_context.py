"""工单原材料批次规则取值：单批次可省略物料编码，多批次必须指定。"""

import pytest

from core.services.business.code_generation_service import (
    _get_raw_material_batch_for_render,
    validate_strict_rule_context,
)
from infra.exceptions.exceptions import ValidationError


def test_single_raw_batch_without_material_code():
    value = _get_raw_material_batch_for_render(
        {
            "raw_material_batch_lines": [
                {"material_code": "RM-01", "batch_no": "B001"},
            ]
        },
        {"field_name": "raw_material_batch"},
    )
    assert value == "B001"


def test_multi_raw_batch_requires_material_code():
    with pytest.raises(ValidationError, match="多个原材料批次"):
        _get_raw_material_batch_for_render(
            {
                "raw_material_batch_lines": [
                    {"material_code": "RM-01", "batch_no": "B001"},
                    {"material_code": "RM-02", "batch_no": "B002"},
                ]
            },
            {"field_name": "raw_material_batch"},
        )


def test_multi_raw_batch_uses_component_material_code():
    value = _get_raw_material_batch_for_render(
        {
            "raw_material_batch_lines": [
                {"material_code": "RM-01", "batch_no": "B001"},
                {"material_code": "RM-02", "batch_no": "B002"},
            ]
        },
        {"field_name": "raw_material_batch", "material_code": "RM-02"},
    )
    assert value == "B002"


def test_strict_context_rejects_empty_texture_code():
    with pytest.raises(ValidationError, match="材质编码"):
        validate_strict_rule_context(
            [{"type": "form_field", "field_name": "texture_code", "order": 0}],
            {"texture_code": ""},
        )

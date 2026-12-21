"""示范库预置组件渲染：刀片序列号、原材料批次号、原材料批次序列号。"""

from core.services.code_rule.code_rule_component_service import CodeRuleComponentService


BLADE_SERIAL_COMPONENTS = [
    {"type": "date", "order": 0, "format_type": "preset", "preset_format": "YYYYMMDD"},
    {"type": "form_field", "order": 1, "field_name": "drawing_number"},
    {"type": "form_field", "order": 2, "field_name": "texture_code"},
    {"type": "form_field", "order": 3, "field_name": "supplier_serial_identifier"},
    {
        "type": "auto_counter",
        "order": 4,
        "digits": 4,
        "fixed_width": True,
        "reset_cycle": "daily",
        "initial_value": 1,
    },
]

RAW_BATCH_NUMBER_COMPONENTS = [
    {"type": "form_field", "order": 0, "field_name": "texture_code"},
    {"type": "form_field", "order": 1, "field_name": "supplier_serial_identifier"},
    {
        "type": "auto_counter",
        "order": 2,
        "digits": 4,
        "fixed_width": True,
        "reset_cycle": "never",
        "initial_value": 1,
    },
]

RAW_BATCH_SERIAL_COMPONENTS = [
    {"type": "form_field", "order": 0, "field_name": "raw_material_batch"},
    {
        "type": "auto_counter",
        "order": 1,
        "digits": 4,
        "fixed_width": True,
        "reset_cycle": "never",
        "initial_value": 1,
    },
]


def test_blade_serial_demo_renders_date_drawing_texture_supplier_and_daily_seq():
    rendered = CodeRuleComponentService.render_components(
        BLADE_SERIAL_COMPONENTS,
        7,
        {
            "drawing_number": "DWG01",
            "texture_code": "TC02",
            "supplier_serial_identifier": "S9",
            "business_date": "2026-12-18",
        },
    )
    assert rendered == "20261218DWG01TC02S90007"


def test_raw_batch_number_demo_renders_texture_supplier_and_four_digit_seq():
    rendered = CodeRuleComponentService.render_components(
        RAW_BATCH_NUMBER_COMPONENTS,
        12,
        {
            "texture_code": "TC02",
            "supplier_serial_identifier": "S9",
        },
    )
    assert rendered == "TC02S90012"


def test_raw_batch_serial_demo_renders_work_order_raw_batch_and_four_digit_seq():
    context = {
        "raw_material_batch_lines": [
            {"material_code": "RM-01", "batch_no": "TC02S90012"},
        ]
    }
    first = CodeRuleComponentService.render_components(
        RAW_BATCH_SERIAL_COMPONENTS,
        1,
        context,
    )
    second = CodeRuleComponentService.render_components(
        RAW_BATCH_SERIAL_COMPONENTS,
        2,
        context,
    )
    assert first == "TC02S900120001"
    assert second == "TC02S900120002"
    assert first != second

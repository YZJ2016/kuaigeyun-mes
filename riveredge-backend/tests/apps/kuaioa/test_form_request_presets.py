"""自定义申请分类型：约定字段预设 + 审核节点分流 + manifest 注册校验。"""

import pytest

from apps.kuaioa.services.form_request_audit_nodes import (
    AUDIT_NODE_FORM_REQUEST,
    resolve_form_request_audit_node_key,
)
from apps.kuaioa.services.form_request_field_presets import (
    FORM_REQUEST_FIELD_PRESETS,
    assert_business_preset_fields,
    merge_missing_preset_fields,
    missing_preset_field_labels,
    preset_fields_for_business_type,
)
from core.config.audit_registry import (
    entry_by_entity_type,
    entry_by_entity_type_and_business,
)
from infra.exceptions.exceptions import BusinessLogicError


def test_resolve_audit_node_key_by_business_type():
    assert resolve_form_request_audit_node_key(None) == AUDIT_NODE_FORM_REQUEST
    assert resolve_form_request_audit_node_key("") == AUDIT_NODE_FORM_REQUEST
    assert resolve_form_request_audit_node_key("  ") == AUDIT_NODE_FORM_REQUEST
    assert (
        resolve_form_request_audit_node_key("five_m_change")
        == "kuaioa_form_request_five_m_change"
    )


def test_registry_resolves_every_typed_node():
    """manifest 中每个分类型节点必须带 business_type，否则与基础节点重复声明。"""
    for bt in FORM_REQUEST_FIELD_PRESETS:
        entry = entry_by_entity_type_and_business("kuaioa_form_request", bt)
        assert entry is not None, f"缺少分类型节点 {bt}"
        assert entry.node_key == f"kuaioa_form_request_{bt}"
    base = entry_by_entity_type("kuaioa_form_request")
    assert base.node_key == "kuaioa_form_request"


def test_preset_merge_appends_missing_only():
    schema = [{"name": "change_item", "label": "自定义改名", "type": "select"}]
    merged = merge_missing_preset_fields(schema, "five_m_change")
    names = [item["name"] for item in merged]
    # 已有字段保留（不覆盖 label），约定字段补齐
    assert merged[0]["label"] == "自定义改名"
    for preset in FORM_REQUEST_FIELD_PRESETS["five_m_change"]:
        assert preset["name"] in names


def test_preset_merge_without_business_type_is_noop():
    schema = [{"name": "x", "label": "X", "type": "text"}]
    assert merge_missing_preset_fields(schema, None) == schema
    assert merge_missing_preset_fields(schema, "unknown_bt") == schema


def test_missing_labels_and_assert():
    assert missing_preset_field_labels([], "material_request") == [
        "申请事由",
        "物料明细",
        "期望到货日期",
    ]
    assert missing_preset_field_labels(None, None) == []

    with pytest.raises(BusinessLogicError) as exc:
        assert_business_preset_fields("sample_inspection", [])
    assert "样品名称" in str(exc.value)

    full = [dict(item) for item in FORM_REQUEST_FIELD_PRESETS["sample_inspection"]]
    assert_business_preset_fields("sample_inspection", full)


def test_preset_names_unique_per_business_type():
    for bt, presets in FORM_REQUEST_FIELD_PRESETS.items():
        names = [p["name"] for p in presets]
        assert len(names) == len(set(names)), f"{bt} 预设字段名重复"

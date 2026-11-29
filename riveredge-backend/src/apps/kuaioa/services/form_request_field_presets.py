"""自定义申请按业务类型的约定字段预设。

与 FE ``formRequestFieldPresets.ts`` 对齐；业务类型 → 字段契约唯一真源。
模板绑定业务类型时 ``merge_missing_preset_fields`` 补齐缺失字段；
提交时 ``assert_business_preset_fields`` 强校验模板结构，旧模板须在设计器补齐。
"""

from __future__ import annotations

from typing import Any, Optional

from infra.exceptions.exceptions import BusinessLogicError


# business_type → 约定字段（OaFormFieldSchema 形状：name/label/type/required/options/span）
FORM_REQUEST_FIELD_PRESETS: dict[str, list[dict[str, Any]]] = {
    "five_m_change": [
        {
            "name": "change_item",
            "label": "变更项目",
            "type": "select",
            "required": True,
            "options": [
                {"label": "人员", "value": "man"},
                {"label": "设备", "value": "machine"},
                {"label": "物料", "value": "material"},
                {"label": "方法", "value": "method"},
                {"label": "测量", "value": "measurement"},
            ],
        },
        {"name": "change_before", "label": "变更前内容", "type": "textarea", "required": True},
        {"name": "change_after", "label": "变更后内容", "type": "textarea", "required": True},
        {"name": "change_reason", "label": "变更原因", "type": "textarea"},
        {"name": "countersign_department_ids", "label": "会签部门", "type": "department_ids"},
        {"name": "countersign_user_ids", "label": "会签人员", "type": "user_ids"},
    ],
    "material_request": [
        {"name": "request_reason", "label": "申请事由", "type": "textarea", "required": True},
        {"name": "request_lines", "label": "物料明细", "type": "textarea", "required": True},
        {"name": "expected_date", "label": "期望到货日期", "type": "date"},
    ],
    "sample_inspection": [
        {"name": "sample_name", "label": "样品名称", "type": "text", "required": True},
        {"name": "sample_spec", "label": "规格型号", "type": "text"},
        {"name": "inspection_items", "label": "检验项目", "type": "textarea", "required": True},
    ],
    "tech_work_contact": [
        {"name": "contact_subject", "label": "联系主题", "type": "text", "required": True},
        {"name": "contact_content", "label": "联系内容", "type": "textarea", "required": True},
        {"name": "contact_target_department_ids", "label": "接收部门", "type": "department_ids"},
    ],
    "confirmation": [
        {
            "name": "confirmation_kind",
            "label": "确认书类型",
            "type": "select",
            "required": True,
            "options": [
                {"label": "材料确认", "value": "material"},
                {"label": "整机确认", "value": "complete_machine"},
            ],
        },
        {"name": "confirmation_subject", "label": "确认主题", "type": "text"},
        {"name": "confirmation_content", "label": "确认内容", "type": "textarea"},
        {"name": "confirmation_attachment", "label": "确认书附件", "type": "file"},
        {
            "name": "confirmation_result",
            "label": "确认结论",
            "type": "select",
            "options": [
                {"label": "同意", "value": "agree"},
                {"label": "拒绝", "value": "reject"},
                {"label": "有条件同意", "value": "conditional"},
            ],
        },
    ],
    "review_sheet": [
        {
            "name": "review_type",
            "label": "评审类型",
            "type": "select",
            "required": True,
            "options": [
                {"label": "样件评审", "value": "prototype"},
                {"label": "试产评审", "value": "trial_production"},
                {"label": "量产评审", "value": "mass_production"},
                {"label": "变更评审", "value": "change"},
            ],
        },
        {"name": "review_subject", "label": "评审主题", "type": "text", "required": True},
        {"name": "review_content", "label": "评审内容", "type": "textarea", "required": True},
        {"name": "countersign_department_ids", "label": "会签部门", "type": "department_ids"},
        {"name": "countersign_user_ids", "label": "会签人员", "type": "user_ids"},
    ],
    "material_issue": [
        {"name": "issue_purpose", "label": "领料说明", "type": "textarea", "required": True},
        {"name": "issue_lines", "label": "领料明细", "type": "textarea", "required": True},
        {"name": "countersign_user_ids", "label": "会签人员（采购/销售/计划）", "type": "user_ids"},
    ],
}


def preset_fields_for_business_type(business_type: Optional[str]) -> list[dict[str, Any]]:
    return FORM_REQUEST_FIELD_PRESETS.get((business_type or "").strip()) or []


def merge_missing_preset_fields(
    fields_schema: Any, business_type: Optional[str]
) -> list[dict[str, Any]]:
    """把业务类型约定字段并入模板 schema；已有同名字段保留，不覆盖。"""
    presets = preset_fields_for_business_type(business_type)
    schema = [dict(item) for item in fields_schema or [] if isinstance(item, dict)]
    if not presets:
        return schema
    existing = {str(item.get("name") or "").strip() for item in schema}
    for preset in presets:
        if preset["name"] not in existing:
            schema.append(dict(preset))
    return schema


def missing_preset_field_labels(
    fields_schema: Any, business_type: Optional[str]
) -> list[str]:
    """模板结构校验：返回缺失的约定字段 label 列表。"""
    presets = preset_fields_for_business_type(business_type)
    if not presets:
        return []
    existing = {
        str(item.get("name") or "").strip()
        for item in fields_schema or []
        if isinstance(item, dict)
    }
    return [p["label"] for p in presets if p["name"] not in existing]


def assert_business_preset_fields(
    business_type: Optional[str], fields_schema: Any
) -> None:
    """提交前强校验：模板缺约定字段时给出可操作的明确报错。"""
    missing = missing_preset_field_labels(fields_schema, business_type)
    if missing:
        raise BusinessLogicError(
            "表单模板缺少约定字段（{}），请在模板设计器套用约定字段后重新提交".format(
                "、".join(missing)
            )
        )

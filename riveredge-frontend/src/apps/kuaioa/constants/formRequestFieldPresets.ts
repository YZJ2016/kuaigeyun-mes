/** 自定义申请按业务类型的约定字段预设；与后端 form_request_field_presets 对齐 */

import type { OaFormFieldSchema } from '../utils/oaFormSchema';

export const FORM_REQUEST_FIELD_PRESETS: Record<string, OaFormFieldSchema[]> = {
  five_m_change: [
    {
      name: 'change_item',
      label: '变更项目',
      type: 'select',
      required: true,
      options: [
        { label: '人员', value: 'man' },
        { label: '设备', value: 'machine' },
        { label: '物料', value: 'material' },
        { label: '方法', value: 'method' },
        { label: '测量', value: 'measurement' },
      ],
    },
    { name: 'change_before', label: '变更前内容', type: 'textarea', required: true },
    { name: 'change_after', label: '变更后内容', type: 'textarea', required: true },
    { name: 'change_reason', label: '变更原因', type: 'textarea' },
    { name: 'countersign_department_ids', label: '会签部门', type: 'department_ids' },
    { name: 'countersign_user_ids', label: '会签人员', type: 'user_ids' },
  ],
  material_request: [
    { name: 'request_reason', label: '申请事由', type: 'textarea', required: true },
    { name: 'request_lines', label: '物料明细', type: 'textarea', required: true },
    { name: 'expected_date', label: '期望到货日期', type: 'date' },
  ],
  sample_inspection: [
    { name: 'sample_name', label: '样品名称', type: 'text', required: true },
    { name: 'sample_spec', label: '规格型号', type: 'text' },
    { name: 'inspection_items', label: '检验项目', type: 'textarea', required: true },
  ],
  tech_work_contact: [
    { name: 'contact_subject', label: '联系主题', type: 'text', required: true },
    { name: 'contact_content', label: '联系内容', type: 'textarea', required: true },
    { name: 'contact_target_department_ids', label: '接收部门', type: 'department_ids' },
  ],
  confirmation: [
    {
      name: 'confirmation_kind',
      label: '确认书类型',
      type: 'select',
      required: true,
      options: [
        { label: '材料确认', value: 'material' },
        { label: '整机确认', value: 'complete_machine' },
      ],
    },
    { name: 'confirmation_subject', label: '确认主题', type: 'text' },
    { name: 'confirmation_content', label: '确认内容', type: 'textarea' },
    { name: 'confirmation_attachment', label: '确认书附件', type: 'file' },
    {
      name: 'confirmation_result',
      label: '确认结论',
      type: 'select',
      options: [
        { label: '同意', value: 'agree' },
        { label: '拒绝', value: 'reject' },
        { label: '有条件同意', value: 'conditional' },
      ],
    },
  ],
  review_sheet: [
    {
      name: 'review_type',
      label: '评审类型',
      type: 'select',
      required: true,
      options: [
        { label: '样件评审', value: 'prototype' },
        { label: '试产评审', value: 'trial_production' },
        { label: '量产评审', value: 'mass_production' },
        { label: '变更评审', value: 'change' },
      ],
    },
    { name: 'review_subject', label: '评审主题', type: 'text', required: true },
    { name: 'review_content', label: '评审内容', type: 'textarea', required: true },
    { name: 'countersign_department_ids', label: '会签部门', type: 'department_ids' },
    { name: 'countersign_user_ids', label: '会签人员', type: 'user_ids' },
  ],
  material_issue: [
    { name: 'issue_purpose', label: '领料说明', type: 'textarea', required: true },
    { name: 'issue_lines', label: '领料明细', type: 'textarea', required: true },
    { name: 'countersign_user_ids', label: '会签人员（采购/销售/计划）', type: 'user_ids' },
  ],
};

export function presetFieldsForBusinessType(
  businessType?: string | null,
): OaFormFieldSchema[] {
  return FORM_REQUEST_FIELD_PRESETS[String(businessType ?? '').trim()] ?? [];
}

/** 把业务类型约定字段并入字段列表；已有同名字段保留，不覆盖 */
export function mergeMissingPresetFields(
  fields: OaFormFieldSchema[],
  businessType?: string | null,
): OaFormFieldSchema[] {
  const presets = presetFieldsForBusinessType(businessType);
  if (!presets.length) return fields;
  const existing = new Set(fields.map((item) => item.name));
  const merged = [...fields];
  for (const preset of presets) {
    if (!existing.has(preset.name)) merged.push({ ...preset });
  }
  return merged;
}

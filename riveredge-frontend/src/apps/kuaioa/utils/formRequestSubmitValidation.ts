/** 自定义申请提交前业务类型校验；与后端 assert_business_preset_fields / validate_form_data 对齐 */

import type { TFunction } from 'i18next';
import {
  presetFieldsForBusinessType,
} from '../constants/formRequestFieldPresets';
import type { OaFormFieldSchema } from './oaFormSchema';

function fieldValueEmpty(field: OaFormFieldSchema, value: unknown): boolean {
  if (field.type === 'switch') return false;
  if (field.type === 'user') {
    const id = value && typeof value === 'object' ? (value as { id?: unknown }).id : null;
    return id == null || id === '' || id === 0;
  }
  if (field.type === 'user_ids' || field.type === 'department_ids') {
    return !Array.isArray(value) || !value.length;
  }
  if (value == null) return true;
  return String(value).trim() === '';
}

/** 返回错误文案则中断提交；校验模板结构与表单值两层 */
export function validateFormRequestBusinessBeforeSubmit(
  t: TFunction,
  businessType: string | null | undefined,
  formData: Record<string, unknown> | null | undefined,
  fieldsSchema?: OaFormFieldSchema[] | null,
): string | null {
  const presets = presetFieldsForBusinessType(businessType);
  if (!presets.length) return null;
  if (fieldsSchema) {
    const existing = new Set(fieldsSchema.map((item) => item.name));
    const missing = presets.filter((item) => !existing.has(item.name));
    if (missing.length) {
      return t('app.kuaioa.formRequest.presetFieldsMissing', {
        fields: missing.map((item) => item.label).join('、'),
      });
    }
  }
  const data = formData ?? {};
  for (const field of presets) {
    if (!field.required) continue;
    if (fieldValueEmpty(field, data[field.name])) {
      return t('app.kuaioa.formRequest.fieldRequired', { label: field.label });
    }
  }
  return null;
}

/**
 * 采购单据表头「部门」选择（与杂项凭证 / 其他出库同一套部门树扁平选项）。
 */
import React, { useEffect, useMemo, useState } from 'react';
import { Form } from 'antd';
import { ProFormSelect, type ProFormSelectProps } from '@ant-design/pro-components';
import { useTranslation } from 'react-i18next';
import { getDepartmentTree } from '../../../../../services/department';
import {
  flattenDepartmentTreeOptions,
  type DepartmentPickerOption,
} from '../../../../master-data/utils/flattenDepartmentTreeOptions';

export type PurchaseDepartmentOption = Pick<DepartmentPickerOption, 'label' | 'value' | 'uuid'>;

/** 放宽的部门候选项：warehouseDepartmentOptions 等来源 uuid 可选，helper 只用 uuid 做匹配。 */
export type DepartmentOptionLike = { label: string; value: number; uuid?: string | null };

export function usePurchaseDepartmentOptions(enabled = true): {
  options: PurchaseDepartmentOption[];
  loading: boolean;
  resolveName: (departmentId: number | null | undefined) => string | undefined;
} {
  const [options, setOptions] = useState<PurchaseDepartmentOption[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!enabled) {
      return undefined;
    }
    let cancelled = false;
    setLoading(true);
    void getDepartmentTree({ is_active: true })
      .then((res) => {
        if (cancelled) return;
        setOptions(
          flattenDepartmentTreeOptions(res?.items ?? []).map((d) => ({
            label: d.label,
            value: d.value,
            uuid: d.uuid,
          })),
        );
      })
      .catch(() => {
        if (!cancelled) setOptions([]);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [enabled]);

  const resolveName = (departmentId: number | null | undefined) => {
    if (departmentId == null || !Number.isFinite(Number(departmentId))) return undefined;
    const hit = options.find((o) => Number(o.value) === Number(departmentId));
    const label = String(hit?.label ?? '').trim();
    return label || undefined;
  };

  return { options, loading, resolveName };
}

/** 按申请人所在部门 uuid 映射采购表头 department_id/name（选项未就绪时返回空）。 */
export function resolvePurchaseDepartmentFromApplicant(
  departmentUuid: string | null | undefined,
  options: DepartmentOptionLike[],
): { department_id?: number; department_name?: string } {
  const uuid = String(departmentUuid ?? '').trim();
  if (!uuid || !options.length) {
    return { department_id: undefined, department_name: undefined };
  }
  const hit = options.find((o) => o.uuid === uuid);
  if (!hit) {
    return { department_id: undefined, department_name: undefined };
  }
  return { department_id: hit.value, department_name: hit.label };
}

/** 人员任职部门（主部门在前）。 */
export type PersonMembershipDepartment = {
  uuid: string;
  name?: string;
  is_primary?: boolean;
};

/** 任职部门 uuid 限定候选；null/undefined 表示不限定（未选人或未知任职）。 */
export function filterPurchaseDepartmentOptionsByMembershipUuids(
  membershipUuids: readonly string[] | null | undefined,
  options: DepartmentOptionLike[],
): DepartmentOptionLike[] {
  if (membershipUuids == null) return options;
  const uuids = new Set(membershipUuids.map((u) => String(u)));
  return options.filter((o) => o.uuid != null && uuids.has(String(o.uuid)));
}

/** 任职自动带出：唯一任职或有主部门时给出部门，多个任职无主部门不默认第一项。 */
export function resolveAutoPurchaseDepartmentFromMembership(
  memberships: readonly PersonMembershipDepartment[] | null | undefined,
  options: DepartmentOptionLike[],
): { department_id?: number; department_name?: string } {
  const list = memberships ?? [];
  const target =
    list.find((m) => m.is_primary) ?? (list.length === 1 ? list[0] : undefined);
  if (!target) {
    return { department_id: undefined, department_name: undefined };
  }
  return resolvePurchaseDepartmentFromApplicant(target.uuid, options);
}

/** 人员变化统一入口：返回任职限定 uuid 集与应写入表单的部门（无任职/多任职无默认 → null）。 */
export function resolveDepartmentOnPersonChange(
  user: { department_uuid?: string | null; membership_departments?: PersonMembershipDepartment[] | null } | null | undefined,
  options: DepartmentOptionLike[],
): {
  membershipUuids: string[] | null;
  department_id?: number;
  department_name?: string;
} {
  const memberships = user?.membership_departments;
  if (Array.isArray(memberships)) {
    const auto = resolveAutoPurchaseDepartmentFromMembership(memberships, options);
    return {
      membershipUuids: memberships.map((m) => m.uuid),
      department_id: auto.department_id,
      department_name: auto.department_name,
    };
  }
  // 旧数据形态：无任职信息时按人员主部门 uuid 带出，候选不限定
  const legacy = resolvePurchaseDepartmentFromApplicant(user?.department_uuid, options);
  return {
    membershipUuids: null,
    department_id: legacy.department_id,
    department_name: legacy.department_name,
  };
}

export function resolvePurchaseDepartmentPayload(
  departmentId: unknown,
  resolveName: (id: number | null | undefined) => string | undefined,
  fallbackName?: string | null,
): { department_id?: number; department_name?: string } {
  if (departmentId == null || departmentId === '') {
    return { department_id: undefined, department_name: undefined };
  }
  const id = Number(departmentId);
  if (!Number.isFinite(id) || id <= 0) {
    return { department_id: undefined, department_name: undefined };
  }
  const name = resolveName(id) ?? (String(fallbackName ?? '').trim() || undefined);
  return { department_id: id, department_name: name };
}

type PurchaseDepartmentFormFieldProps = {
  name?: string;
  disabled?: boolean;
  required?: boolean;
  /** 覆盖默认 common.required 文案 */
  requiredMessage?: string;
  options: PurchaseDepartmentOption[];
  loading?: boolean;
  colProps?: ProFormSelectProps['colProps'];
};

/** 表头部门下拉；外层自行包 Col。 */
export const PurchaseDepartmentFormField: React.FC<PurchaseDepartmentFormFieldProps> = ({
  name = 'department_id',
  disabled,
  required = false,
  requiredMessage,
  options,
  loading,
  colProps,
}) => {
  const { t } = useTranslation();
  const form = Form.useFormInstance();
  const watchedDeptId = Form.useWatch(name, form);
  const watchedDeptName = Form.useWatch('department_name', form);
  const mergedOptions = useMemo(() => {
    const id = Number(watchedDeptId);
    if (!Number.isFinite(id) || id <= 0) return options;
    if (options.some((o) => Number(o.value) === id)) return options;
    const fallbackLabel = String(watchedDeptName ?? '').trim();
    if (!fallbackLabel) return options;
    return [{ value: id, label: fallbackLabel, uuid: '' }, ...options];
  }, [options, watchedDeptId, watchedDeptName]);
  const departmentRequiredMsg =
    requiredMessage ?? t('app.kuaizhizao.purchaseOrder.form.departmentRequired', '请选择部门');

  return (
    <ProFormSelect
      name={name}
      label={t('app.kuaizhizao.purchase.field.department')}
      colProps={colProps}
      options={mergedOptions}
      disabled={disabled}
      rules={required ? [{ required: true, message: departmentRequiredMsg }] : undefined}
      fieldProps={{
        showSearch: true,
        optionFilterProp: 'label',
        allowClear: !required,
        loading,
      }}
    />
  );
};

export default PurchaseDepartmentFormField;

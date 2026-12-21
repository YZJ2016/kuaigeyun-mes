/**
 * 出库取单录入页 — 共享表单项与出库人选择
 */

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Form } from 'antd';
import { useTranslation } from 'react-i18next';
import { UniDropdown } from '../../../../../components/uni-dropdown';
import {
  getDepartmentTree,
  type DepartmentTreeItem,
} from '../../../../../services/department';
import {
  InboundEntryAttachmentsSection,
  InboundEntryReceiverField,
  InboundEntryRemarksSection,
  ReadOnlyFormValue,
  mapWarehouseSelectOptions,
  readOnlyFieldProps,
  useInboundReceiverSelect,
  type WarehouseSelectOption,
} from '../inbound/inboundEntryShared';
import type { Material } from '../../../../master-data/types/material';
import {
  filterPurchaseDepartmentOptionsByMembershipUuids,
  resolveAutoPurchaseDepartmentFromMembership,
  type PersonMembershipDepartment,
} from '../../purchase-management/shared/PurchaseDepartmentFormField';

function flattenDepartmentTree(items: DepartmentTreeItem[]): DepartmentTreeItem[] {
  const out: DepartmentTreeItem[] = [];
  const walk = (nodes: DepartmentTreeItem[]) => {
    for (const node of nodes) {
      out.push(node);
      if (node.children?.length) walk(node.children);
    }
  };
  walk(items);
  return out;
}

export type OutboundPickDepartmentOption = {
  value: number;
  label: string;
  code?: string;
  uuid?: string;
};

export type PersonDepartmentFields = {
  uuid?: string;
  name?: string;
  code?: string;
} | null;

export type PickDepartmentFormValues = {
  pick_department_id: number | null;
  pick_department_code: string | null;
  pick_department_name: string | null;
};

function departmentNameFromOptionLabel(label: string): string | null {
  const text = label.trim();
  if (!text) return null;
  if (!text.includes(' - ')) return text;
  return text.split(' - ').slice(1).join(' - ').trim() || null;
}

/** 换领用人时写入该人部门。没有部门则清空。部门 id 来自领用部门下拉已加载的选项，不另查组织架构。 */
export function pickDepartmentFormValues(
  personDepartment: PersonDepartmentFields | undefined,
  departmentOptions: OutboundPickDepartmentOption[],
): PickDepartmentFormValues {
  const uuid = String(personDepartment?.uuid ?? '').trim();
  const code = String(personDepartment?.code ?? '').trim();
  const name = String(personDepartment?.name ?? '').trim();
  if (!uuid && !code && !name) {
    return {
      pick_department_id: null,
      pick_department_code: null,
      pick_department_name: null,
    };
  }
  const row =
    (uuid ? departmentOptions.find((item) => item.uuid && item.uuid === uuid) : undefined)
    ?? (code ? departmentOptions.find((item) => item.code && item.code === code) : undefined);
  if (!row) {
    return {
      pick_department_id: null,
      pick_department_code: code || null,
      pick_department_name: name || null,
    };
  }
  return {
    pick_department_id: row.value,
    pick_department_code: row.code || code || null,
    pick_department_name: name || departmentNameFromOptionLabel(row.label),
  };
}

export function pickDepartmentFormValuesFromMemberships(
  memberships: readonly PersonMembershipDepartment[] | null | undefined,
  departmentOptions: OutboundPickDepartmentOption[],
): PickDepartmentFormValues {
  if (memberships == null) {
    return {
      pick_department_id: null,
      pick_department_code: null,
      pick_department_name: null,
    };
  }
  const scoped = filterPurchaseDepartmentOptionsByMembershipUuids(
    memberships.map((item) => item.uuid),
    departmentOptions,
  );
  const auto = resolveAutoPurchaseDepartmentFromMembership(memberships, scoped);
  if (!auto.department_id) {
    return {
      pick_department_id: null,
      pick_department_code: null,
      pick_department_name: null,
    };
  }
  const row = scoped.find((item) => item.value === auto.department_id);
  return {
    pick_department_id: auto.department_id,
    pick_department_code: row?.code || null,
    pick_department_name: row
      ? departmentNameFromOptionLabel(row.label)
      : auto.department_name || null,
  };
}

export function useApplyPickDepartmentFromPerson(
  departmentOptions: OutboundPickDepartmentOption[] | undefined,
) {
  const form = Form.useFormInstance();
  return useCallback((
    personDepartmentOrMemberships:
      | PersonDepartmentFields
      | readonly PersonMembershipDepartment[]
      | null,
  ) => {
    const options = departmentOptions ?? [];
    if (Array.isArray(personDepartmentOrMemberships) || personDepartmentOrMemberships == null) {
      form.setFieldsValue(
        pickDepartmentFormValuesFromMemberships(personDepartmentOrMemberships, options),
      );
      return;
    }
    form.setFieldsValue(pickDepartmentFormValues(personDepartmentOrMemberships, options));
  }, [departmentOptions, form]);
}

export function useOutboundPickDepartmentSelect(enabled = true) {
  const [options, setOptions] = useState<OutboundPickDepartmentOption[]>([]);
  const [loading, setLoading] = useState(false);
  const [departmentId, setDepartmentId] = useState<number | undefined>();
  const [departmentCode, setDepartmentCode] = useState<string | undefined>();
  const [departmentName, setDepartmentName] = useState<string | undefined>();
  const [memberships, setMemberships] = useState<PersonMembershipDepartment[] | null>(null);

  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    setLoading(true);
    void (async () => {
      try {
        const deptRes = await getDepartmentTree({ is_active: true });
        if (!cancelled) {
          setOptions(
            flattenDepartmentTree(deptRes.items || []).map((d) => ({
              value: d.id,
              label: d.code ? `${d.code} - ${d.name}` : d.name,
              code: d.code,
              uuid: d.uuid,
            })),
          );
        }
      } catch {
        if (!cancelled) setOptions([]);
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [enabled]);

  const restoreFromDetail = useCallback(
    (detail: {
      pick_department_id?: unknown;
      pick_department_code?: unknown;
      pick_department_name?: unknown;
    }) => {
      const id = Number(detail.pick_department_id);
      setDepartmentId(id > 0 ? id : undefined);
      const code = String(detail.pick_department_code ?? '').trim();
      setDepartmentCode(code || undefined);
      const name = String(detail.pick_department_name ?? '').trim();
      setDepartmentName(name || undefined);
    },
    [],
  );

  const reset = useCallback(() => {
    setDepartmentId(undefined);
    setDepartmentCode(undefined);
    setDepartmentName(undefined);
    setMemberships(null);
  }, []);

  const scopedOptions = useMemo(() => {
    if (memberships == null) return options;
    return filterPurchaseDepartmentOptionsByMembershipUuids(
      memberships.map((item) => item.uuid),
      options,
    ) as OutboundPickDepartmentOption[];
  }, [memberships, options]);

  const mergedOptions = useMemo(() => {
    if (departmentId == null || departmentId <= 0) return scopedOptions;
    if (scopedOptions.some((o) => o.value === departmentId)) return scopedOptions;
    const fallbackLabel =
      departmentCode && departmentName
        ? `${departmentCode} - ${departmentName}`
        : departmentName || departmentCode || `#${departmentId}`;
    return [
      { value: departmentId, label: fallbackLabel, code: departmentCode },
      ...scopedOptions,
    ];
  }, [departmentCode, departmentId, departmentName, scopedOptions]);

  const applyPersonDepartment = useCallback((personDepartment: PersonDepartmentFields) => {
    const fields = pickDepartmentFormValues(personDepartment, scopedOptions);
    setDepartmentId(fields.pick_department_id ?? undefined);
    setDepartmentCode(fields.pick_department_code ?? undefined);
    setDepartmentName(fields.pick_department_name ?? undefined);
  }, [scopedOptions]);

  const scopePersonMemberships = useCallback((
    nextMemberships: readonly PersonMembershipDepartment[] | null,
  ) => {
    setMemberships(nextMemberships == null ? null : [...nextMemberships]);
  }, []);

  const applyPersonMemberships = useCallback((
    nextMemberships: readonly PersonMembershipDepartment[] | null,
  ) => {
    const list = nextMemberships == null ? null : [...nextMemberships];
    setMemberships(list);
    const scoped =
      list == null
        ? options
        : (filterPurchaseDepartmentOptionsByMembershipUuids(
            list.map((item) => item.uuid),
            options,
          ) as OutboundPickDepartmentOption[]);
    const fields = pickDepartmentFormValuesFromMemberships(list, scoped);
    setDepartmentId(fields.pick_department_id ?? undefined);
    setDepartmentCode(fields.pick_department_code ?? undefined);
    setDepartmentName(fields.pick_department_name ?? undefined);
  }, [options]);

  const handleDepartmentChange = useCallback(
    (val: number | undefined) => {
      setDepartmentId(val);
      const row = mergedOptions.find((d) => d.value === val);
      setDepartmentCode(row?.code);
      const label = row?.label ?? '';
      setDepartmentName(
        label.includes(' - ') ? label.split(' - ').slice(1).join(' - ').trim() : label || undefined,
      );
    },
    [mergedOptions],
  );

  const toPayload = useCallback(
    () => ({
      pick_department_id: departmentId,
      pick_department_code: departmentCode,
      pick_department_name: departmentName,
    }),
    [departmentCode, departmentId, departmentName],
  );

  return {
    options: mergedOptions,
    loading,
    departmentId,
    handleDepartmentChange,
    applyPersonDepartment,
    applyPersonMemberships,
    scopePersonMemberships,
    restoreFromDetail,
    reset,
    toPayload,
  };
}

type OutboundEntryPickDepartmentFieldProps = {
  hook: ReturnType<typeof useOutboundPickDepartmentSelect>;
};

export function OutboundEntryPickDepartmentField({ hook }: OutboundEntryPickDepartmentFieldProps) {
  const { t } = useTranslation();
  const { options, loading, departmentId, handleDepartmentChange } = hook;
  return (
    <Form.Item
      label={t('app.kuaizhizao.warehouseOutbound.field.pickDepartment')}
      required
    >
      <UniDropdown
        placeholder={t('app.kuaizhizao.warehouseOutbound.field.pickDepartmentPlaceholder')}
        showSearch
        allowClear={false}
        loading={loading}
        style={{ width: '100%' }}
        options={options}
        value={departmentId}
        onChange={(val) => handleDepartmentChange(val != null ? Number(val) : undefined)}
      />
    </Form.Item>
  );
}

export {
  readOnlyFieldProps,
  ReadOnlyFormValue,
  mapWarehouseSelectOptions,
  type WarehouseSelectOption,
  useInboundReceiverSelect as useOutboundOperatorSelect,
  InboundEntryAttachmentsSection as OutboundEntryAttachmentsSection,
};

type OutboundEntryOperatorFieldProps = {
  label?: string;
  hook: ReturnType<typeof useInboundReceiverSelect>;
};

export function OutboundEntryOperatorField({ label, hook }: OutboundEntryOperatorFieldProps) {
  const { t } = useTranslation();
  return <InboundEntryReceiverField label={label ?? t('app.kuaizhizao.warehouseOutbound.field.operator')} hook={hook} />;
}

type OutboundEntryRemarksSectionProps = {
  value: string;
  onChange: (value: string) => void;
  label?: string;
  placeholder?: string;
};

export function OutboundEntryRemarksSection({
  value,
  onChange,
  label,
  placeholder,
}: OutboundEntryRemarksSectionProps) {
  const { t } = useTranslation();
  return (
    <InboundEntryRemarksSection
      value={value}
      onChange={onChange}
      label={label ?? t('app.kuaizhizao.warehouseOutbound.field.remarks')}
      placeholder={placeholder ?? t('app.kuaizhizao.warehouseOutbound.field.remarksPlaceholder')}
    />
  );
}

/** 物料主数据默认出库仓（领料/出库取单共用） */
export function resolvePrimaryDefaultWarehouse(
  material: Material,
): { id: number; name: string } | null {
  const wh = material.defaultWarehouse ?? material.default_warehouse;
  if (wh && typeof wh === 'object' && 'id' in wh && wh.id) {
    return { id: Number(wh.id), name: String((wh as { name?: string }).name ?? '') };
  }
  return null;
}

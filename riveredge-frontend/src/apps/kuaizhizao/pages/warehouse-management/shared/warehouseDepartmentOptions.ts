/**
 * 仓储单据表头「部门」下拉选项（部门树扁平化，层级拼在名称里），供其他入库 / 调拨 / 盘点 /
 * 借还料 / 组装拆卸 / 配料 / 来料登记等页面的表头部门字段共用。
 */
import { useEffect, useState } from 'react';
import { getDepartmentTree } from '../../../../../services/department';
import { flattenDepartmentTreeOptions } from '../../../../master-data/utils/flattenDepartmentTreeOptions';

export type WarehouseDepartmentOption = { value: number; label: string; uuid?: string };

export function useWarehouseDepartmentOptions(enabled: boolean): {
  options: WarehouseDepartmentOption[];
  loading: boolean;
} {
  const [options, setOptions] = useState<WarehouseDepartmentOption[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!enabled) return undefined;
    let cancelled = false;
    setLoading(true);
    void getDepartmentTree({ is_active: true })
      .then((res) => {
        if (cancelled) return;
        setOptions(
          flattenDepartmentTreeOptions(res?.items ?? []).map((d) => ({
            value: d.value,
            label: d.label,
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

  return { options, loading };
}

/** 部门选项里的名称；选项未就绪或已删除的部门沿用单据上存的名称快照。 */
export function resolveWarehouseDepartmentName(
  options: WarehouseDepartmentOption[],
  departmentId: number | null | undefined,
  fallbackName?: string | null,
): string | undefined {
  const hit = options.find((o) => Number(o.value) === Number(departmentId));
  const label = String(hit?.label ?? '').split(' / ').pop()?.trim();
  return label || String(fallbackName ?? '').trim() || undefined;
}

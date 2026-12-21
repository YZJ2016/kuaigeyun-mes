import type { ProColumns } from '@ant-design/pro-components';
import type { Key } from 'react';
import React from 'react';
import { UniTableColumnHeaderFilterDropdown } from '../components/uni-table/UniTableColumnHeaderFilterDropdown';

type ValueEnumItem = { text: string } | string;

/** 将 ProColumns valueEnum 转为 Ant Design Table 表头筛选项 */
export function valueEnumToColumnFilters(
  valueEnum: Record<string, ValueEnumItem>,
): { text: string; value: string }[] {
  return Object.entries(valueEnum).map(([value, item]) => ({
    text:
      typeof item === 'object' && item !== null && 'text' in item
        ? String(item.text)
        : String(item),
    value,
  }));
}

export function pickProTableFilterValues(
  filter: Record<string, (Key | boolean)[] | null> | undefined,
  field: string,
): string[] {
  const values = filter?.[field];
  if (!values?.length) return [];
  return values.map((value) => String(value)).filter((value) => value !== '');
}

/**
 * 将 ProTable request 的 filter 参数转为 API 单值查询。
 * 同一字段出现两个及以上值时不写入，避免静默只传首项。
 */
export function mergeProTableFilterParams(
  filter: Record<string, (Key | boolean)[] | null> | undefined,
): Record<string, string> {
  const out: Record<string, string> = {};
  if (!filter) return out;
  for (const [field, values] of Object.entries(filter)) {
    if (!values?.length) continue;
    if (values.length > 1) continue;
    out[field] = String(values[0]);
  }
  return out;
}

/**
 * 列表多值筛选沿用现有 status_in 约定：单值仍走原字段，多值走 `${field}_in` 逗号串。
 */
export function encodeSingleOrInQuery(
  field: string,
  values: string[],
): Record<string, string> {
  const cleaned = values.map((value) => value.trim()).filter((value) => value !== '');
  if (cleaned.length === 0) return {};
  if (cleaned.length === 1) return { [field]: cleaned[0] };
  return { [`${field}_in`]: cleaned.join(',') };
}

export type WithColumnHeaderFiltersOptions = {
  filterMultiple?: boolean;
  filteredValue?: Key[] | null;
};

/** 为枚举列启用表头筛选（服务端筛选，不设 onFilter） */
export function withColumnHeaderFilters<T>(
  column: ProColumns<T>,
  valueEnum: Record<string, ValueEnumItem>,
  options?: WithColumnHeaderFiltersOptions,
): ProColumns<T> {
  const filters = valueEnumToColumnFilters(valueEnum);
  const filterMultiple = options?.filterMultiple === true;
  return {
    ...column,
    filters,
    filterMultiple,
    filteredValue: options?.filteredValue,
    filterDropdown: (props) =>
      React.createElement(UniTableColumnHeaderFilterDropdown, {
        ...props,
        options: filters,
        multiple: filterMultiple,
      }),
  };
}

/**
 * 物料表单材质下拉：读材质档案，选项显示名称。
 */

import React, { useEffect, useState } from 'react';
import { UniDropdown } from '../../../components/uni-dropdown';
import { materialTextureApi } from '../services/material-texture';
import type { MaterialTexture } from '../types/material-texture';

export interface MaterialTextureSelectProps {
  value?: number | null;
  onChange?: (value: number | null) => void;
  placeholder?: string;
  disabled?: boolean;
  allowClear?: boolean;
}

export const MaterialTextureSelect: React.FC<MaterialTextureSelectProps> = ({
  value,
  onChange,
  placeholder,
  disabled,
  allowClear = true,
}) => {
  const [options, setOptions] = useState<Array<{ label: string; value: number }>>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    materialTextureApi
      .list({ limit: 500, is_active: true })
      .then((res) => {
        if (cancelled) return;
        setOptions(
          (res.items ?? []).map((row: MaterialTexture) => ({
            label: row.name,
            value: row.id,
          })),
        );
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <UniDropdown
      value={value ?? undefined}
      onChange={(next) => onChange?.(next == null || next === '' ? null : Number(next))}
      options={options}
      loading={loading}
      showSearch
      allowClear={allowClear}
      disabled={disabled}
      placeholder={placeholder}
      style={{ width: '100%' }}
      optionFilterProp="label"
    />
  );
};

export default MaterialTextureSelect;

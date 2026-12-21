/**
 * 列表表头筛选下拉：选项用单元格文案，带搜索；多选时搜索框下全选。
 * 候选随文字变宽，超出上限后省略。
 */

import React, { useMemo, useState } from 'react';
import { SearchOutlined } from '@ant-design/icons';
import { Button, Checkbox, Input, Radio, Space } from 'antd';
import type { FilterDropdownProps } from 'antd/es/table/interface';
import { useTranslation } from 'react-i18next';

export type UniTableColumnHeaderFilterOption = {
  text: string;
  value: string;
};

const FILTER_DROPDOWN_MIN_WIDTH = 168;
const FILTER_DROPDOWN_MAX_WIDTH = 360;

function estimateFilterDropdownWidth(options: UniTableColumnHeaderFilterOption[]): number {
  const longest = options.reduce((max, item) => Math.max(max, item.text.length), 0);
  return Math.min(
    FILTER_DROPDOWN_MAX_WIDTH,
    Math.max(FILTER_DROPDOWN_MIN_WIDTH, longest * 14 + 72),
  );
}

export function UniTableColumnHeaderFilterDropdown({
  options,
  multiple,
  selectedKeys,
  setSelectedKeys,
  confirm,
  clearFilters,
}: FilterDropdownProps & {
  options: UniTableColumnHeaderFilterOption[];
  multiple: boolean;
}) {
  const { t } = useTranslation();
  const [keyword, setKeyword] = useState('');
  const selected = selectedKeys.map((key) => String(key));
  const visible = useMemo(() => {
    const q = keyword.trim().toLowerCase();
    if (!q) return options;
    return options.filter((item) => item.text.toLowerCase().includes(q));
  }, [keyword, options]);
  const visibleValues = visible.map((item) => item.value);
  const allVisibleSelected =
    visibleValues.length > 0 && visibleValues.every((value) => selected.includes(value));
  const someVisibleSelected = visibleValues.some((value) => selected.includes(value));
  const width = estimateFilterDropdownWidth(options);

  const apply = () => {
    confirm({ closeDropdown: true });
  };

  const clear = () => {
    clearFilters?.();
    confirm({ closeDropdown: true });
  };

  return (
    <div style={{ padding: 8, width }} onKeyDown={(e) => e.stopPropagation()}>
      <Space orientation="vertical" size={8} style={{ width: '100%' }}>
        <Input
          size="small"
          allowClear
          value={keyword}
          prefix={<SearchOutlined style={{ color: 'rgba(0,0,0,0.35)' }} />}
          placeholder={t('common.search')}
          onChange={(e) => setKeyword(e.target.value)}
        />
        <div style={{ maxHeight: 280, overflowY: 'auto', paddingRight: 4 }}>
          {multiple ? (
            <div style={{ marginBottom: 6 }}>
              <Checkbox
                indeterminate={someVisibleSelected && !allVisibleSelected}
                checked={allVisibleSelected}
                onChange={(e) => {
                  const checked = e.target.checked;
                  const next = new Set(selected);
                  if (checked) {
                    visibleValues.forEach((value) => next.add(value));
                  } else {
                    visibleValues.forEach((value) => next.delete(value));
                  }
                  setSelectedKeys([...next]);
                }}
              >
                {t('components.uniReport.columnFilter.selectAll')}
              </Checkbox>
            </div>
          ) : null}
          {visible.map((item) => (
            <div
              key={item.value}
              style={{
                marginBottom: 4,
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
              }}
              title={item.text}
            >
              {multiple ? (
                <Checkbox
                  checked={selected.includes(item.value)}
                  onChange={(e) => {
                    const next = new Set(selected);
                    if (e.target.checked) next.add(item.value);
                    else next.delete(item.value);
                    setSelectedKeys([...next]);
                  }}
                >
                  {item.text}
                </Checkbox>
              ) : (
                <Radio
                  checked={selected[0] === item.value}
                  onChange={() => setSelectedKeys([item.value])}
                >
                  {item.text}
                </Radio>
              )}
            </div>
          ))}
          {!visible.length ? (
            <div style={{ color: 'rgba(0,0,0,0.45)', fontSize: 12, padding: '4px 0' }}>
              {t('components.uniReport.columnFilter.emptyOptions')}
            </div>
          ) : null}
        </div>
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
          <Button size="small" onClick={() => confirm({ closeDropdown: true })}>
            {t('common.cancel')}
          </Button>
          <Button size="small" onClick={clear}>
            {t('components.uniReport.columnFilter.clear')}
          </Button>
          <Button type="primary" size="small" onClick={apply}>
            {t('components.uniReport.columnFilter.apply')}
          </Button>
        </div>
      </Space>
    </div>
  );
}

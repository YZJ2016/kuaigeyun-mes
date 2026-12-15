import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ProForm } from '@ant-design/pro-components';
import { Form as AntForm, Input } from 'antd';
import { useTranslation } from 'react-i18next';
import { UniDropdown } from '../../../../../components/uni-dropdown';
import { resolveUserDisplay, searchUserDisplay } from '../../../../../services/user';
import { normalizeUserDisplayName } from '../../../../../utils/userDisplay';

/** 销售单据归属业务员：远端每次 20 条，已选名称用单据保存的姓名。 */
export const SalesDocumentSalesmanField: React.FC<{
  label: string;
}> = ({ label }) => {
  const { t } = useTranslation();
  const form = AntForm.useFormInstance();
  const salesmanId = AntForm.useWatch('salesman_id', form);
  const salesmanName = AntForm.useWatch('salesman_name', form);
  const [options, setOptions] = useState<Array<{ value: number; label: string }>>([]);
  const [loading, setLoading] = useState(false);
  const searchTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const salesmanIdRef = useRef(salesmanId);
  const salesmanNameRef = useRef(salesmanName);
  salesmanIdRef.current = salesmanId;
  salesmanNameRef.current = salesmanName;

  const loadSalesmen = useCallback(async (keyword: string) => {
    setLoading(true);
    try {
      const res = await searchUserDisplay({
        page: 1,
        page_size: 20,
        is_active: true,
        keyword: keyword.trim() || undefined,
      });
      const next = (res.items || []).map((user) => ({
        value: Number(user.id),
        label: normalizeUserDisplayName(user.full_name || user.username || user.label),
      }));
      const sid = Number(salesmanIdRef.current);
      if (Number.isFinite(sid) && sid > 0) {
        const snapshot = normalizeUserDisplayName(salesmanNameRef.current);
        const existing = next.find((option) => option.value === sid);
        if (snapshot) {
          if (existing) existing.label = snapshot;
          else next.unshift({ value: sid, label: snapshot });
        } else if (!existing) {
          const resolved = await resolveUserDisplay({ user_ids: [sid] });
          const resolvedLabel = normalizeUserDisplayName(
            resolved[0]?.full_name || resolved[0]?.label || resolved[0]?.username,
          );
          if (resolvedLabel) next.unshift({ value: sid, label: resolvedLabel });
        }
      }
      setOptions(next);
    } catch {
      setOptions([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadSalesmen('');
  }, [loadSalesmen, salesmanId, salesmanName]);

  return (
    <>
      <ProForm.Item
        name="salesman_id"
        label={label}
        normalize={(v) =>
          v != null && v !== '' && Number.isFinite(Number(v)) ? Number(v) : undefined
        }
      >
        <UniDropdown
          placeholder={t('field.customer.salesmanPlaceholder')}
          showSearch
          filterOption={false}
          allowClear
          loading={loading}
          style={{ width: '100%' }}
          options={options}
          onSearch={(text) => {
            if (searchTimerRef.current) clearTimeout(searchTimerRef.current);
            searchTimerRef.current = setTimeout(() => {
              void loadSalesmen(text);
            }, 300);
          }}
          onChange={(_val, opt: { label?: string }) => {
            form.setFieldsValue({ salesman_name: opt?.label });
          }}
        />
      </ProForm.Item>
      <AntForm.Item name="salesman_name" hidden>
        <Input />
      </AntForm.Item>
    </>
  );
};

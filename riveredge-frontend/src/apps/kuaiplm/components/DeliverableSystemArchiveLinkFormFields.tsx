/**
 * 体系归档关联弹窗字段：目标类型 + 可检索单据下拉（9 类，消灭手填 ID）。
 */

import React, { useCallback, useMemo, useState } from 'react';
import { ProFormSelect } from '@ant-design/pro-components';
import { useTranslation } from 'react-i18next';
import type { RdProjectDeliverable } from '../services/rd-project';
import {
  loadLinkTargetOptions,
  type LinkTargetOption,
} from '../utils/deliverableSystemArchiveLinkForm';

export interface DeliverableSystemArchiveLinkFormFieldsProps {
  linkTargetTypes?: string[];
  projectId: number;
  projectCode?: string;
  archiveTypeCode?: string;
  projectDeliverables?: RdProjectDeliverable[];
  formRef: React.MutableRefObject<any>;
}

export const DeliverableSystemArchiveLinkFormFields: React.FC<
  DeliverableSystemArchiveLinkFormFieldsProps
> = ({
  linkTargetTypes,
  projectId,
  projectCode,
  archiveTypeCode,
  projectDeliverables,
  formRef,
}) => {
  const { t } = useTranslation();
  const types = useMemo(
    () => (linkTargetTypes ?? []).map((x) => String(x).trim()).filter(Boolean),
    [linkTargetTypes],
  );
  const [targetType, setTargetType] = useState<string | undefined>(types[0]);
  const [allOptions, setAllOptions] = useState<LinkTargetOption[]>([]);
  const [keyword, setKeyword] = useState('');

  const loadOptions = useCallback(async () => {
    const type = targetType ?? types[0];
    if (!type) {
      setAllOptions([]);
      return;
    }
    const loaded = await loadLinkTargetOptions(type, {
      projectId,
      projectCode,
      archiveTypeCode,
      projectDeliverables,
    });
    setAllOptions(loaded);
  }, [archiveTypeCode, projectCode, projectDeliverables, projectId, targetType, types]);

  const options = useMemo(() => {
    const kw = keyword.trim().toLowerCase();
    return kw
      ? allOptions.filter((o) => o.label.toLowerCase().includes(kw))
      : allOptions;
  }, [allOptions, keyword]);

  if (types.length === 0) return null;

  return (
    <>
      <ProFormSelect
        name="linked_target_type"
        label={t('app.kuaiplm.rdProjects.systemArchive.linkType')}
        rules={[{ required: true }]}
        initialValue={types[0]}
        options={types.map((x) => ({
          value: x,
          label: t(`app.kuaiplm.rdProjects.systemArchive.linkTargetTypes.${x}`, x),
        }))}
        fieldProps={{
          onChange: (v) => {
            setTargetType(String(v));
            formRef?.current?.setFieldsValue({ _linked_target_pick: undefined });
          },
        }}
      />
      <ProFormSelect
        name="_linked_target_pick"
        label={t('app.kuaiplm.rdProjects.systemArchive.linkTargetId')}
        rules={[{ required: true }]}
        options={options.map((o) => ({ value: o.value, label: o.label }))}
        showSearch
        fieldProps={{
          labelInValue: true,
          showSearch: true,
          filterOption: false,
          onSearch: (kw) => setKeyword(kw),
          onOpenChange: (open) => {
            if (open) void loadOptions();
          },
        }}
      />
    </>
  );
};

/**
 * 单据行属性组合：统一 Modal 内选择 SKU 或单独配置属性
 */

import React, { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Button, Form, Modal, Space, Tabs, Tag, Typography, App } from 'antd';
import { SettingOutlined } from '@ant-design/icons';
import type { FormInstance } from 'antd/es/form';
import { VariantSkuPickerPanel } from '../../../components/uni-variant-sku-batch-picker/VariantSkuPickerPanel';
import {
  getMaterialVariantAttrs,
  normalizeScalarAttrs,
  resolveMaterialVariantManaged,
} from './MaterialVariantCombinationsTable';
import { variantAttributeApi } from '../services/variant-attribute';
import type { Material } from '../types/material';
import type { VariantAttributeDefinition } from '../types/variant-attribute';
import { VariantAttributeFields, parseVariantAttributesValue } from './VariantAttributeFields';
import { normalizeFormListItems } from '../../../utils/formListItems';
import { MODAL_ISOLATE_POINTER_PROPS } from '../../../utils/modalEventIsolation';
import { DOCUMENT_DETAIL_LINE_EMPTY_PLACEHOLDER } from '../../kuaizhizao/components/document-detail-table/documentDetailTable';
import { MODAL_CONFIG } from '../../../components/layout-templates';

/** Form.List 内注册 variant_attributes，不渲染 UI */
const VariantAttributesFormBridge: React.FC<{
  value?: Record<string, unknown>;
  onChange?: (value?: Record<string, unknown>) => void;
}> = () => null;

export interface OrderLineVariantAttributesCellProps {
  /** Form.List 行（表单明细表）用；受控模式下不传 */
  form?: FormInstance;
  rowIndex?: number;
  fieldName?: string;
  materials: Material[];
  onAttributesChange?: (attrs: Record<string, unknown> | undefined) => void;
  /**
   * 受控模式（状态行明细表用，如销售订单变更单）：属性直接读写 value，不经过表单。
   * 行上的物料用 materialId 在 materials 里找。
   */
  value?: Record<string, unknown> | null;
  onValueChange?: (next: Record<string, unknown> | undefined) => void;
  materialId?: number | string | null;
  sourceType?: string | null;
  masterMaterialUuid?: string | null;
}

type VariantModalTab = 'sku' | 'manual';

function isPrecombinedSku(material?: Material | null): boolean {
  const attrs = parseVariantAttributesValue(
    material?.variantAttributes ?? (material as any)?.variant_attributes,
  );
  return !!attrs && Object.keys(attrs).length > 0;
}

function AttributeSummaryTags({
  attrs,
  definitions,
}: {
  attrs?: Record<string, unknown> | null;
  definitions: VariantAttributeDefinition[];
}) {
  if (!attrs || Object.keys(attrs).length === 0) {
    return null;
  }
  const labelMap = new Map(definitions.map((d) => [d.attribute_name, d.display_name]));
  return (
    <Space size={[4, 4]} wrap style={{ maxWidth: '100%' }}>
      {Object.entries(attrs).map(([key, value]) => (
        <Tag key={key} color="purple" style={{ margin: 0 }}>
          {labelMap.get(key) ?? key}: {Array.isArray(value) ? value.join(',') : String(value)}
        </Tag>
      ))}
    </Space>
  );
}

export const OrderLineVariantAttributesCell: React.FC<OrderLineVariantAttributesCellProps> = ({
  form,
  rowIndex,
  fieldName = 'variant_attributes',
  materials,
  onAttributesChange,
  value,
  onValueChange,
  materialId: materialIdProp,
  sourceType: sourceTypeProp,
  masterMaterialUuid: masterMaterialUuidProp,
}) => {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const [definitions, setDefinitions] = useState<VariantAttributeDefinition[]>([]);
  const [modalOpen, setModalOpen] = useState(false);
  const [activeTab, setActiveTab] = useState<VariantModalTab>('sku');
  const [defsLoading, setDefsLoading] = useState(false);
  const [selectedSkuUuid, setSelectedSkuUuid] = useState<string | null>(null);
  const [selectedSku, setSelectedSku] = useState<Material | null>(null);
  const [manualForm] = Form.useForm<Record<string, unknown>>();

  const controlled = onValueChange != null;
  const [isolatedForm] = Form.useForm();
  // 受控模式下表单监听落到一个独立的空表单上：不依赖宿主表单，也不在宿主表单上注册监听；取值统一用受控入参
  const watchForm = form ?? isolatedForm;
  const watchedMaterialId = Form.useWatch(['items', rowIndex ?? -1, 'material_id'], watchForm);
  const watchedSourceType = Form.useWatch(['items', rowIndex ?? -1, '_sourceType'], watchForm);
  const watchedMasterMaterialUuid = Form.useWatch(
    ['items', rowIndex ?? -1, '_masterMaterialUuid'],
    watchForm,
  ) as string | undefined;
  const watchedAttrs = Form.useWatch(['items', rowIndex ?? -1, fieldName], watchForm);

  const materialId = controlled ? materialIdProp : watchedMaterialId;
  const sourceType = controlled ? sourceTypeProp : watchedSourceType;
  const masterMaterialUuid = controlled ? masterMaterialUuidProp : watchedMasterMaterialUuid;
  const rawAttrs = controlled ? value : watchedAttrs;

  const material = useMemo(
    () => materials.find((m) => m.id === Number(materialId)),
    [materials, materialId],
  );

  const st = sourceType ?? material?.sourceType ?? (material as any)?.source_type;
  const variantManaged = resolveMaterialVariantManaged(material);
  const showEditor =
    st === 'Configure' || variantManaged || isPrecombinedSku(material);
  const resolvedMasterUuid = masterMaterialUuid || material?.uuid;

  const applyAttributes = (next: Record<string, unknown> | undefined) => {
    if (controlled) {
      onValueChange?.(next);
      return;
    }
    if (!form) return;
    const index = rowIndex ?? -1;
    const items = normalizeFormListItems<Record<string, unknown>>(form.getFieldValue('items'));
    if (!items[index]) return;
    const nextItems = items.slice();
    nextItems[index] = { ...nextItems[index], [fieldName]: next };
    form.setFieldsValue({ items: nextItems });
    onAttributesChange?.(next);
  };

  useEffect(() => {
    if (!showEditor) return;
    let cancelled = false;
    (async () => {
      setDefsLoading(true);
      try {
        const { items: list } = await variantAttributeApi.list({ is_active: true, limit: 1000 });
        list.sort((a, b) => a.display_order - b.display_order);
        if (!cancelled) setDefinitions(list);
      } finally {
        if (!cancelled) setDefsLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [showEditor]);

  useEffect(() => {
    if (!material || !isPrecombinedSku(material)) return;
    const skuAttrs = parseVariantAttributesValue(
      material.variantAttributes ?? (material as any).variant_attributes,
    );
    if (skuAttrs && !parseVariantAttributesValue(rawAttrs)) {
      applyAttributes(skuAttrs);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- applyAttributes 依赖 rowIndex/fieldName
  }, [material, rawAttrs]);

  const openModal = () => {
    const current = parseVariantAttributesValue(rawAttrs) ?? {};
    manualForm.setFieldsValue(current);
    setSelectedSkuUuid(null);
    setSelectedSku(null);
    setActiveTab('sku');
    setModalOpen(true);
  };

  const closeModal = () => {
    setModalOpen(false);
    setSelectedSkuUuid(null);
    setSelectedSku(null);
  };

  const handleConfirm = async () => {
    if (activeTab === 'sku') {
      if (!selectedSku) {
        message.warning(t('app.master-data.priceBook.batchSelectSkuNone', '请至少选择一条 SKU'));
        return;
      }
      const attrs = normalizeScalarAttrs(getMaterialVariantAttrs(selectedSku) as Record<string, unknown>);
      if (Object.keys(attrs).length === 0) {
        message.warning(
          t('app.kuaizhizao.salesOrder.variantAttrsEmpty', '所选 SKU 未包含有效属性，请重新选择或手动配置'),
        );
        return;
      }
      applyAttributes(attrs);
      closeModal();
      return;
    }

    const values = await manualForm.validateFields().catch(() => null);
    if (!values) return;
    const cleaned = Object.fromEntries(
      Object.entries(values).filter(
        ([, v]) => v != null && v !== '' && !(Array.isArray(v) && v.length === 0),
      ),
    );
    const next = Object.keys(cleaned).length ? normalizeScalarAttrs(cleaned) : undefined;
    applyAttributes(next);
    closeModal();
  };

  useEffect(() => {
    if (activeTab !== 'manual' || !selectedSku) return;
    const attrs = normalizeScalarAttrs(getMaterialVariantAttrs(selectedSku) as Record<string, unknown>);
    manualForm.setFieldsValue(attrs);
  }, [activeTab, selectedSku, manualForm]);

  if (!showEditor) {
    return (
      <Typography.Text type="secondary" ellipsis>
        {DOCUMENT_DETAIL_LINE_EMPTY_PLACEHOLDER}
      </Typography.Text>
    );
  }

  if (isPrecombinedSku(material)) {
    const attrs =
      parseVariantAttributesValue(rawAttrs) ??
      parseVariantAttributesValue(material?.variantAttributes ?? (material as any)?.variant_attributes);
    return <AttributeSummaryTags attrs={attrs} definitions={definitions} />;
  }

  const attrs = parseVariantAttributesValue(rawAttrs);

  return (
    <>
      {/* 受控模式下不能往表单里注册明细字段（变更单的表单没有明细列表） */}
      {controlled ? null : (
        <Form.Item name={[rowIndex ?? -1, fieldName]} noStyle>
          <VariantAttributesFormBridge />
        </Form.Item>
      )}
      <div style={{ minWidth: 140, maxWidth: 260 }}>
        {attrs ? (
          <div style={{ marginBottom: 6 }}>
            <AttributeSummaryTags attrs={attrs} definitions={definitions} />
          </div>
        ) : null}
        <Button
          type="link"
          size="small"
          icon={<SettingOutlined />}
          style={{ padding: 0, height: 'auto' }}
          disabled={!resolvedMasterUuid}
          onClick={openModal}
        >
          {t('app.kuaizhizao.salesOrder.setVariantAttrs', '设置属性组合')}
        </Button>
      </div>

      <Modal
        title={t('app.kuaizhizao.salesOrder.variantAttrsModalTitle', '属性组合')}
        open={modalOpen}
        onCancel={closeModal}
        onOk={() => void handleConfirm()}
        width={MODAL_CONFIG.L}
        destroyOnHidden
        zIndex={1200}
        okText={t('common.confirm')}
        cancelText={t('common.cancel')}
        okButtonProps={{ disabled: !resolvedMasterUuid }}
        maskProps={{ ...MODAL_ISOLATE_POINTER_PROPS }}
        wrapProps={{ ...MODAL_ISOLATE_POINTER_PROPS }}
      >
        <Tabs
          activeKey={activeTab}
          onChange={(key) => setActiveTab(key as VariantModalTab)}
          items={[
            {
              key: 'sku',
              label: t('app.kuaizhizao.salesOrder.selectVariantSku', '选择 SKU'),
              children: (
                <VariantSkuPickerPanel
                  active={modalOpen && activeTab === 'sku'}
                  masterMaterialUuid={resolvedMasterUuid}
                  selectionMode="single"
                  selectedUuid={selectedSkuUuid}
                  onSelectedUuidChange={setSelectedSkuUuid}
                  onSelectedSkuChange={setSelectedSku}
                  tableScrollY={320}
                />
              ),
            },
            {
              key: 'manual',
              label: t('app.kuaizhizao.salesOrder.configureVariantAttrs', '配置属性'),
              children: (
                <Form form={manualForm} layout="vertical" style={{ paddingTop: 4 }}>
                  <Typography.Paragraph type="secondary" style={{ fontSize: 12, marginBottom: 16 }}>
                    {t(
                      'app.kuaizhizao.salesOrder.configureVariantAttrsHint',
                      '逐项选择属性值；也可在「选择 SKU」页签中选取已维护组合后再微调。',
                    )}
                  </Typography.Paragraph>
                  <VariantAttributeFields
                    definitions={definitions}
                    onDefinitionsChange={setDefinitions}
                    loading={defsLoading}
                    singleValueOnly
                    enableEnumQuickAdd
                    parentModalZIndex={1200}
                    colSpan={{ xs: 24, sm: 12, md: 8 }}
                  />
                </Form>
              ),
            },
          ]}
        />
      </Modal>
    </>
  );
};

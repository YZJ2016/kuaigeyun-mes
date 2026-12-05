/**
 * 质检项新建/编辑弹窗（质检项列表页与质检方案的「质检项库管理弹窗」共用）
 */

import React, { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { App, Form, Spin } from 'antd';
import { FormModalTemplate, MODAL_CONFIG } from '../../../../../components/layout-templates';
import { qualityInspectionItemsApi } from '../../../services/quality-execution';
import {
  buildQualityInspectionItemPayloadFromForm,
  qualityInspectionItemToFormValues,
  type QualityInspectionItemRecord,
} from '../../../utils/qualityInspectionItemSnapshot';
import { defaultValueSpec, normalizeSamplingSpec } from '../../../types/inspectionStepSpec';
import { QualityInspectionItemFormFields } from './QualityInspectionItemFormFields';

const P = 'app.kuaizhizao.quality.inspectionItem';

export interface QualityInspectionItemFormModalProps {
  open: boolean;
  /** 要编辑的记录（只需要 id，打开后拉详情回填）；null 表示新建 */
  editingItem: QualityInspectionItemRecord | null;
  onClose: () => void;
  /** 保存成功后回调 */
  onSaved?: () => void;
}

export const QualityInspectionItemFormModal: React.FC<QualityInspectionItemFormModalProps> = ({
  open,
  editingItem,
  onClose,
  onSaved,
}) => {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const [form] = Form.useForm();
  const formRef = useRef<any>(null);
  const initKeyRef = useRef<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [current, setCurrent] = useState<QualityInspectionItemRecord | null>(null);
  const [createCodeSessionKey, setCreateCodeSessionKey] = useState(0);
  const editingId = editingItem?.id ?? null;
  const isCreate = editingId == null;

  useEffect(() => {
    if (!open) {
      initKeyRef.current = null;
      setLoading(false);
      return;
    }
    // 同一次打开只初始化一次：父组件重渲染或依赖变化不能把已填内容冲掉
    const initKey = isCreate ? 'create' : `edit-${editingId}`;
    if (initKeyRef.current === initKey) return;
    initKeyRef.current = initKey;
    form.resetFields();
    if (isCreate) {
      setCurrent(null);
      setLoading(false);
      setCreateCodeSessionKey((k) => k + 1);
      form.setFieldsValue({
        value_type: 'boolean',
        value_spec: defaultValueSpec('boolean', t),
        sampling_type: 'full',
        sampling_spec: normalizeSamplingSpec(undefined),
        is_active: true,
      });
      return;
    }
    setCurrent(null);
    setLoading(true);
    void qualityInspectionItemsApi
      .get(Number(editingId))
      .then((detail) => {
        // 加载期间已切换到别的记录或关闭：丢弃过期结果
        if (initKeyRef.current !== initKey) return;
        setCurrent(detail as QualityInspectionItemRecord);
        form.resetFields();
        form.setFieldsValue(qualityInspectionItemToFormValues(detail as QualityInspectionItemRecord, t));
      })
      .catch((e: unknown) => {
        if (initKeyRef.current !== initKey) return;
        message.error(e instanceof Error ? e.message : t('common.loadFailed'));
        onClose();
      })
      .finally(() => {
        if (initKeyRef.current === initKey) setLoading(false);
      });
  }, [editingId, form, isCreate, message, onClose, open, t]);

  const handleSubmit = async (values: Record<string, unknown>) => {
    try {
      const payload = buildQualityInspectionItemPayloadFromForm(values, t);
      if (editingId == null) {
        await qualityInspectionItemsApi.create(payload);
        message.success(t('common.createSuccess'));
      } else {
        await qualityInspectionItemsApi.update(editingId, payload);
        message.success(t('common.updateSuccess'));
      }
      onClose();
      onSaved?.();
    } catch (e: unknown) {
      message.error(e instanceof Error ? e.message : t('common.saveFailed'));
    }
  };

  return (
    <FormModalTemplate
      title={isCreate ? t(`${P}.create`) : t(`${P}.edit`)}
      open={open}
      onClose={onClose}
      onFinish={handleSubmit}
      isEdit={!isCreate}
      width={MODAL_CONFIG.EXTRA_LARGE_WIDTH}
      formRef={formRef}
      form={form}
      grid={false}
    >
      <Spin spinning={loading}>
        <QualityInspectionItemFormFields
          form={form}
          formRef={formRef}
          isCreate={isCreate}
          editingId={editingId}
          current={current}
          createCodeSessionKey={createCodeSessionKey}
        />
      </Spin>
    </FormModalTemplate>
  );
};

export default QualityInspectionItemFormModal;

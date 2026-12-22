/**
 * 物料字段管理弹窗：扩展字段改名、「直接显示 / 查看更多」两组内拖动排序。
 * 租户级保存（后端 infra_tenant_configs），分组/主编号/名称/基础单位不参与。
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { App, Button, Input, Modal, Space, Table, Typography } from 'antd';
import { HolderOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { useTranslation } from 'react-i18next';
import {
  extFieldDisplayName,
  getMaterialFieldLayout,
  saveMaterialFieldLayout,
  type MaterialFieldLayout,
  type MaterialFieldStorageCode,
} from '../services/materialFieldLayout';
import { MODAL_CONFIG } from '../../../components/layout-templates';

const P = 'app.master-data.materials.fieldSettings';

const FIXED_FIELD_LABEL_KEYS: Partial<Record<MaterialFieldStorageCode, string>> = {
  specification: 'app.master-data.materialForm.specification',
  model: 'app.master-data.materialForm.model',
  brand: 'app.master-data.materialForm.brand',
  weight: 'app.master-data.materialForm.weight',
  barcode: 'app.master-data.materialForm.barcode',
};

interface FieldRow {
  key: MaterialFieldStorageCode;
}

interface Props {
  open: boolean;
  onClose: () => void;
  onSaved?: (layout: MaterialFieldLayout) => void;
}

export const MaterialFieldSettingsModal: React.FC<Props> = ({ open, onClose, onSaved }) => {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [direct, setDirect] = useState<MaterialFieldStorageCode[]>([]);
  const [more, setMore] = useState<MaterialFieldStorageCode[]>([]);
  const [extNames, setExtNames] = useState<Record<string, string>>({});
  const [dragging, setDragging] = useState<{ group: 'direct' | 'more'; key: string } | null>(null);

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    getMaterialFieldLayout()
      .then((layout) => {
        setDirect([...layout.direct]);
        setMore([...layout.more]);
        setExtNames({ ...layout.extNames });
      })
      .catch(() => message.error(t(`${P}.saveFailed`)))
      .finally(() => setLoading(false));
  }, [open, message, t]);

  const fieldLabel = useCallback(
    (code: MaterialFieldStorageCode) => {
      const key = FIXED_FIELD_LABEL_KEYS[code];
      if (key) return t(key);
      return extFieldDisplayName(
        { extNames, direct: [], more: [] },
        code as 'ext_field1',
      );
    },
    [extNames, t],
  );

  const moveRow = useCallback(
    (group: 'direct' | 'more', fromKey: string, toKey: string) => {
      if (fromKey === toKey) return;
      const setter = group === 'direct' ? setDirect : setMore;
      setter((prev) => {
        const from = prev.indexOf(fromKey as MaterialFieldStorageCode);
        const to = prev.indexOf(toKey as MaterialFieldStorageCode);
        if (from < 0 || to < 0) return prev;
        const next = [...prev];
        const [moved] = next.splice(from, 1);
        next.splice(to, 0, moved);
        return next;
      });
    },
    [],
  );

  const moveToGroup = useCallback(
    (code: MaterialFieldStorageCode, target: 'direct' | 'more') => {
      if (target === 'direct') {
        setMore((prev) => prev.filter((c) => c !== code));
        setDirect((prev) => (prev.includes(code) ? prev : [...prev, code]));
      } else {
        setDirect((prev) => prev.filter((c) => c !== code));
        setMore((prev) => (prev.includes(code) ? prev : [...prev, code]));
      }
    },
    [],
  );

  const columns = useCallback(
    (group: 'direct' | 'more'): ColumnsType<FieldRow> => [
      {
        title: '',
        width: 42,
        render: (_, record) => (
          <span
            draggable
            style={{ cursor: 'grab', color: '#999' }}
            onDragStart={(e) => {
              e.stopPropagation();
              setDragging({ group, key: record.key });
            }}
            onDragEnd={() => setDragging(null)}
          >
            <HolderOutlined />
          </span>
        ),
      },
      {
        title: t(`${P}.fieldName`),
        render: (_, record) =>
          record.key.startsWith('ext_field') ? (
            <Input
              size="small"
              value={extNames[record.key] ?? ''}
              maxLength={100}
              onChange={(e) =>
                setExtNames((prev) => ({ ...prev, [record.key]: e.target.value }))
              }
            />
          ) : (
            fieldLabel(record.key)
          ),
      },
      {
        title: t('common.action'),
        width: 130,
        render: (_, record) => (
          <Button
            type="link"
            size="small"
            onClick={() => moveToGroup(record.key, group === 'direct' ? 'more' : 'direct')}
          >
            {group === 'direct' ? t(`${P}.moveToMore`) : t(`${P}.moveToDirect`)}
          </Button>
        ),
      },
    ],
    [extNames, fieldLabel, moveToGroup, t],
  );

  const handleSave = async () => {
    for (const code of [...direct, ...more]) {
      if (code.startsWith('ext_field') && !(extNames[code] ?? '').trim()) {
        message.error(t(`${P}.extNameRequired`));
        return;
      }
    }
    setSaving(true);
    try {
      const saved = await saveMaterialFieldLayout({ extNames, direct, more });
      message.success(t(`${P}.saveSuccess`));
      onSaved?.(saved);
      onClose();
    } catch {
      message.error(t(`${P}.saveFailed`));
    } finally {
      setSaving(false);
    }
  };

  const renderGroup = (group: 'direct' | 'more', data: MaterialFieldStorageCode[]) => (
    <>
      <Typography.Text strong>
        {group === 'direct' ? t(`${P}.directGroup`) : t(`${P}.moreGroup`)}
      </Typography.Text>
      <Table<FieldRow>
        size="small"
        rowKey="key"
        loading={loading}
        dataSource={data.map((key) => ({ key }))}
        pagination={false}
        columns={columns(group)}
        onRow={(record) => ({
          onDragOver: (e) => e.preventDefault(),
          onDrop: (e) => {
            e.preventDefault();
            if (dragging && dragging.group === group) moveRow(group, dragging.key, record.key);
          },
        })}
      />
    </>
  );

  return (
    <Modal
      open={open}
      title={t(`${P}.title`)}
      width={MODAL_CONFIG.S}
      destroyOnHidden
      onCancel={onClose}
      footer={
        <Space>
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button type="primary" loading={saving} onClick={() => void handleSave()}>
            {t('common.save')}
          </Button>
        </Space>
      }
    >
      <Space orientation="vertical" size={12} style={{ width: '100%' }}>
        <Typography.Text type="secondary">{t(`${P}.fixedHint`)}</Typography.Text>
        {renderGroup('direct', direct)}
        {renderGroup('more', more)}
      </Space>
    </Modal>
  );
};

export default MaterialFieldSettingsModal;

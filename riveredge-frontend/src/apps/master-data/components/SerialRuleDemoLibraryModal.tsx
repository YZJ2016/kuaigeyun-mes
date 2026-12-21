/**
 * 序列号/批号示范库。预置按保留编码写入对应规则，重复预置覆盖同一编码的组件。
 */

import React, { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { App, Button, Modal, Table, Typography } from 'antd';
import {
  BATCH_DEMOS,
  SERIAL_DEMOS,
  applyRuleDemoPreset,
  type RuleDemoLibraryKind,
  type RuleDemoPreset,
} from '../constants/ruleDemoPresets';

export type { RuleDemoLibraryKind };

export interface SerialRuleDemoLibraryModalProps {
  open: boolean;
  kind: RuleDemoLibraryKind;
  onClose: () => void;
  onPresetApplied?: () => void;
}

export const SerialRuleDemoLibraryModal: React.FC<SerialRuleDemoLibraryModalProps> = ({
  open,
  kind,
  onClose,
  onPresetApplied,
}) => {
  const { t } = useTranslation();
  const { message: messageApi } = App.useApp();
  const [presettingKey, setPresettingKey] = useState<string | null>(null);
  const rows = kind === 'serial' ? SERIAL_DEMOS : BATCH_DEMOS;

  const handlePreset = async (demo: RuleDemoPreset) => {
    setPresettingKey(demo.key);
    try {
      await applyRuleDemoPreset(demo);
      messageApi.success(t('app.master-data.seqRules.demoLibraryPresetSuccess'));
      onPresetApplied?.();
    } catch (e: any) {
      messageApi.error(e?.message || t('app.master-data.seqRules.demoLibraryPresetFailed'));
    } finally {
      setPresettingKey(null);
    }
  };

  return (
    <Modal
      title={t('app.master-data.seqRules.demoLibraryTitle')}
      open={open}
      onCancel={onClose}
      footer={null}
      width={800}
      destroyOnHidden
    >
      <Typography.Paragraph type="secondary">
        {t('app.master-data.seqRules.demoLibraryHint')}
      </Typography.Paragraph>
      <Table<RuleDemoPreset>
        rowKey="key"
        pagination={false}
        dataSource={rows}
        columns={[
          {
            title: t('app.master-data.seqRules.demoLibraryName'),
            dataIndex: 'name',
            width: 180,
          },
          {
            title: t('app.master-data.seqRules.demoLibraryFormat'),
            dataIndex: 'format',
          },
          {
            title: t('common.actions'),
            key: 'action',
            width: 96,
            render: (_, record) => (
              <Button
                type="link"
                size="small"
                loading={presettingKey === record.key}
                disabled={presettingKey !== null && presettingKey !== record.key}
                onClick={() => {
                  void handlePreset(record);
                }}
              >
                {t('app.master-data.seqRules.demoLibraryPreset')}
              </Button>
            ),
          },
        ]}
      />
    </Modal>
  );
};

export default SerialRuleDemoLibraryModal;

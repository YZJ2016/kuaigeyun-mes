/**
 * 右下角悬浮按钮
 *
 * 系统说明：仅保留开发者微信咨询。不再展示版本信息、代码仓库和交流群二维码。
 * 是否显示由当前组织 settings.float_button_enabled 控制（经站点设置下发进 configStore；
 * 仅显式为 true 时展示）。
 * 二维码使用站点自带静态资源；资源缺失时不显示二维码，只留说明文字。
 */

import React, { useState } from 'react';
import { FloatButton, Modal, Typography } from 'antd';
import { InfoCircleOutlined } from '@ant-design/icons';
import { useTranslation } from 'react-i18next';
import { useConfigStore } from '../../stores/configStore';
import { MODAL_CONFIG } from '../layout-templates';

const { Paragraph } = Typography;

type IterationFloatButtonProps = {
  /** 与在线消息悬浮球同时出现时上移，把右下角让给 IM */
  elevated?: boolean;
};

export default function IterationFloatButton({ elevated = false }: IterationFloatButtonProps) {
  const { t } = useTranslation();
  const [visible, setVisible] = useState(false);

  const enabled = useConfigStore((s) => s.configs?.float_button_enabled === true);

  /** static 目录通过 Vite publicDir 挂载到站点根路径（与应用中心咨询二维码同一约定） */
  const wechatQrSrc = `${import.meta.env.BASE_URL}img/qr_code.png`;

  if (!enabled) return null;

  return (
    <>
      <FloatButton
        icon={<InfoCircleOutlined />}
        type="primary"
        tooltip={t('components.iterationFloatButton.tooltip')}
        onClick={() => setVisible(true)}
        style={{ right: 24, bottom: elevated ? 96 : 24 }}
      />
      <Modal
        title={t('components.iterationFloatButton.modalTitle')}
        open={visible}
        onCancel={() => setVisible(false)}
        footer={null}
        width={MODAL_CONFIG.S}
        destroyOnHidden
      >
        <Paragraph style={{ marginBottom: 16, color: 'rgba(0,0,0,0.85)' }}>
          {t('components.iterationFloatButton.feedbackDesc')}
        </Paragraph>
        <img
          src={wechatQrSrc}
          alt={t('components.iterationFloatButton.wechatQrAlt')}
          width={160}
          height={160}
          style={{ display: 'block' }}
          onError={(e) => {
            // 没有现成开发者微信资源时不显示二维码，只留说明文字
            (e.target as HTMLImageElement).style.display = 'none';
          }}
        />
      </Modal>
    </>
  );
}

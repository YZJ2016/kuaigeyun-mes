/**
 * 智能实施引导页（/apps/kuaiai/guide，spec 231 / G5-AI-GUIDE）。
 *
 * - 按角色（管理员/生产/采购/仓储）分组陈列实施提问入口；
 * - 点击问题 → 打开既有 KU-Ask 抽屉并经 pendingAssistant 自动发送，
 *   context 携带 capability_mode=guide（后端注入 KUAI_GUIDE_APPEND
 *   实施顾问提示词）；不新建会话通道、不走第二套入口；
 * - 发送权限沿用 kuaiai:act:execute 与 KU-AI 入口可用性判定，与智能体库一致。
 */

import React, { useCallback, useState } from 'react';
import { Alert, Button, Card, Col, Row, Typography } from 'antd';
import { SendOutlined } from '@ant-design/icons';
import { useTranslation } from 'react-i18next';
import OperationalPageHeader from '../../components/OperationalPageHeader';
import { openAssistantDrawer } from '../../assistant';
import { useAiContext } from '../../../../contexts/AiContext';
import { useCurrentUser } from '../../../../hooks/useCurrentUser';
import { hasPermission } from '../../../../utils/permission';
import { useKuaiaiEntryAvailable } from '../../hooks/useKuaiaiEntryAvailable';
import '../../ops.less';

const GUIDE_ROLES = ['admin', 'production', 'purchase', 'warehouse'] as const;
type GuideRole = (typeof GUIDE_ROLES)[number];

const GUIDE_QUESTIONS: Record<GuideRole, string[]> = {
  admin: ['q1', 'q2', 'q3', 'q4'],
  production: ['q1', 'q2', 'q3'],
  purchase: ['q1', 'q2', 'q3'],
  warehouse: ['q1', 'q2', 'q3'],
};

export default function KuaiaiGuidePage() {
  const { t } = useTranslation();
  const user = useCurrentUser();
  const kuaiaiEntryAvailable = useKuaiaiEntryAvailable();
  const { setContext, setPendingAssistant } = useAiContext();
  const [sendingKey, setSendingKey] = useState<string | null>(null);
  const canSendChat = hasPermission(user, 'kuaiai:act:execute');
  const screenLabel = t('app.kuaiai.guide.title');

  const handleAsk = useCallback(
    (role: GuideRole, key: string) => {
      if (!kuaiaiEntryAvailable || !canSendChat) return;
      const prompt = t(`app.kuaiai.guide.questions.${role}.${key}`);
      setSendingKey(`${role}.${key}`);
      setContext({ screen: '/apps/kuaiai/guide', screenLabel, capabilityMode: 'guide' });
      setPendingAssistant({
        prompt,
        context: {
          screen: '/apps/kuaiai/guide',
          screenLabel,
          presetPrompt: prompt,
          capabilityMode: 'guide',
        },
      });
      openAssistantDrawer();
      window.setTimeout(() => setSendingKey(null), 1500);
    },
    [canSendChat, kuaiaiEntryAvailable, screenLabel, setContext, setPendingAssistant, t],
  );

  return (
    <div className="kuaiai-ops-page">
      <OperationalPageHeader
        title={t('app.kuaiai.guide.title')}
        subtitle={t('app.kuaiai.guide.subtitle')}
      />
      {!kuaiaiEntryAvailable || !canSendChat ? (
        <Alert
          type="info"
          title={
            !kuaiaiEntryAvailable
              ? t('app.kuaiai.guide.entryUnavailable')
              : t('app.kuaiai.guide.noPermission')
          }
          showIcon
          style={{ marginBottom: 16 }}
        />
      ) : null}
      <Row gutter={[16, 16]}>
        {GUIDE_ROLES.map((role) => (
          <Col xs={24} md={12} key={role}>
            <Card title={t(`app.kuaiai.guide.roles.${role}`)} size="small">
              <Typography.Paragraph type="secondary" style={{ fontSize: 12 }}>
                {t(`app.kuaiai.guide.roleHints.${role}`)}
              </Typography.Paragraph>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                {GUIDE_QUESTIONS[role].map((key) => {
                  const id = `${role}.${key}`;
                  return (
                    <Button
                      key={id}
                      block
                      icon={<SendOutlined />}
                      loading={sendingKey === id}
                      disabled={!kuaiaiEntryAvailable || !canSendChat}
                      style={{ textAlign: 'left', height: 'auto', whiteSpace: 'normal' }}
                      onClick={() => handleAsk(role, key)}
                    >
                      {t(`app.kuaiai.guide.questions.${role}.${key}`)}
                    </Button>
                  );
                })}
              </div>
            </Card>
          </Col>
        ))}
      </Row>
    </div>
  );
}

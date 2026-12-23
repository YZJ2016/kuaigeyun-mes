/**
 * 客户/供应商详情独立页签外壳（spec 390 + 383）。
 *
 * - 顶栏：返回 + 标题 + 操作（编辑等），与新建/编辑独立页同一 DocumentFormPageLayout。
 * - 主体：上半为主档分段（原抽屉内容），下半为「往来」页签（履历/交易往来/账款往来/
 *   发票往来/售后服务/质量往来），数据走后端 /relations 汇总，权限与金额脱敏已在后端完成。
 */

import React, { useMemo } from 'react';
import { Button, Result, Space, Spin, Tabs, Typography } from 'antd';
import type { TabsProps } from 'antd';
import { ArrowLeftOutlined } from '@ant-design/icons';
import { useTranslation } from 'react-i18next';
import { DocumentFormPageLayout } from '../../../../../components/layout-templates';
import { DOCUMENT_DETAIL_PAGE_TITLE_STYLE } from '../../../../../components/layout-templates/constants';
import {
  PartnerRelationsStatus,
  PartnerRelationsTabContent,
  partnerRelationTabLabelKey,
  usePartnerRelations,
  type PartnerKind,
} from './PartnerRelationsPanel';

export type PartnerDetailPageShellProps = {
  /** 页头标题（通常为主档名称，加载中回退 detailTitle） */
  title: string;
  onBack: () => void;
  loading?: boolean;
  error?: string | null;
  onRetry?: () => void;
  /** 页头右侧操作区（编辑、跟进等） */
  actions?: React.ReactNode;
  /** 主档分段内容（沿用原详情抽屉的 DetailDrawerSection 区块） */
  children?: React.ReactNode;
  /** 往来页签节点（PartnerRelationsTabs）；不传则不渲染 */
  relations?: React.ReactNode;
};

export const PartnerDetailPageShell: React.FC<PartnerDetailPageShellProps> = ({
  title,
  onBack,
  loading = false,
  error = null,
  onRetry,
  actions,
  children,
  relations,
}) => {
  const { t } = useTranslation();
  const contentReady = Boolean(children);
  const showError = Boolean(error) && !contentReady && !loading;
  const showLoading = loading || (!contentReady && !showError);

  return (
    <DocumentFormPageLayout
      header={
        <>
          <Space align="center" size={8}>
            <Button
              type="text"
              icon={<ArrowLeftOutlined />}
              aria-label={t('common.back')}
              onClick={onBack}
            />
            <Typography.Title level={4} style={DOCUMENT_DETAIL_PAGE_TITLE_STYLE}>
              {title}
            </Typography.Title>
          </Space>
          {actions ? <Space align="center">{actions}</Space> : null}
        </>
      }
    >
      {showError ? (
        <Result
          status="error"
          title={error ?? undefined}
          extra={
            onRetry ? (
              <Button type="primary" onClick={onRetry}>
                {t('common.retry', { defaultValue: '重试' })}
              </Button>
            ) : null
          }
        />
      ) : showLoading ? (
        <div style={{ display: 'flex', justifyContent: 'center', padding: 48 }}>
          <Spin />
        </div>
      ) : (
        <>
          {children}
          {relations}
        </>
      )}
    </DocumentFormPageLayout>
  );
};

/** 详情页「往来」页签区：按后端返回分组渲染 */
export const PartnerRelationsTabs: React.FC<{
  party: PartnerKind;
  partyUuid: string | null | undefined;
  /** 追加在往来页签后的只读扩展页签 */
  extraItems?: TabsProps['items'];
}> = ({ party, partyUuid, extraItems }) => {
  const { t } = useTranslation();
  const { data, loading, error, reload } = usePartnerRelations(party, partyUuid);

  const relationItems = useMemo<NonNullable<TabsProps['items']>>(
    () =>
      (data?.tabs ?? []).map((tab) => ({
        key: tab.key,
        label: t(partnerRelationTabLabelKey(tab.key)),
        children: <PartnerRelationsTabContent groups={tab.groups} />,
      })),
    [data, t],
  );
  const items = useMemo<NonNullable<TabsProps['items']>>(
    () => [...relationItems, ...(extraItems ?? [])],
    [extraItems, relationItems],
  );

  if (!partyUuid) return null;
  if (loading || error) {
    return (
      <>
        <PartnerRelationsStatus loading={loading} error={error} onRetry={reload} />
        {extraItems?.length ? <Tabs items={extraItems} destroyOnHidden={false} /> : null}
      </>
    );
  }
  if (!items.length) return null;
  return <Tabs items={items} destroyOnHidden={false} />;
};

export default PartnerDetailPageShell;

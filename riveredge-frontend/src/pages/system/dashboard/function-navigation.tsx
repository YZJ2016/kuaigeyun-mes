/**
 * 仪表板功能导航：四应用泳道，仅菜单目录，不含业务单据。
 */

import React, { useMemo, useRef, useState } from 'react';
import { Button, Drawer, Empty, Input, Select, Space, Typography, theme } from 'antd';
import {
  FullscreenExitOutlined,
  FullscreenOutlined,
  ZoomInOutlined,
  ZoomOutOutlined,
} from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { apiRequest } from '../../../services/api';
import { useConfigStore } from '../../../stores/configStore';
import { OnboardingWizardEntry } from '../../../components/onboarding-guide/OnboardingWizardEntry';
import { translateMenuName } from '../../../utils/menuTranslation';

const { Text, Title } = Typography;

type FunctionNavigationPage = {
  name: string;
  path: string;
  permission_code?: string | null;
  accessible: boolean;
};

type FunctionNavigationGroup = {
  name: string;
  path?: string | null;
  description: string;
  accessible: boolean;
  pages: FunctionNavigationPage[];
};

type FunctionNavigationCatalog = {
  apps: Array<{ code: string; name: string }>;
  lanes: Array<{
    code: string;
    apps: Record<string, FunctionNavigationGroup[]>;
  }>;
};

const APP_LABEL_KEY: Record<string, string> = {
  manufacturing: 'menu.dashboard.functionNavigation.app.manufacturing',
  quality: 'menu.dashboard.functionNavigation.app.quality',
  equipment: 'menu.dashboard.functionNavigation.app.equipment',
  'master-data': 'menu.dashboard.functionNavigation.app.masterData',
};

const LANE_LABEL_KEY: Record<string, string> = {
  prepare: 'menu.dashboard.functionNavigation.lane.prepare',
  sales: 'menu.dashboard.functionNavigation.lane.sales',
  plan: 'menu.dashboard.functionNavigation.lane.plan',
  purchase: 'menu.dashboard.functionNavigation.lane.purchase',
  production: 'menu.dashboard.functionNavigation.lane.production',
  warehouse: 'menu.dashboard.functionNavigation.lane.warehouse',
  other: 'menu.dashboard.functionNavigation.lane.other',
};

async function getFunctionNavigation(): Promise<FunctionNavigationCatalog> {
  return apiRequest<FunctionNavigationCatalog>('/core/menus/function-navigation');
}

export default function FunctionNavigationPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { token } = theme.useToken();
  const boardRef = useRef<HTMLDivElement>(null);
  const [keyword, setKeyword] = useState('');
  const [appFilter, setAppFilter] = useState<string>('all');
  const [zoom, setZoom] = useState(1);
  const [fullscreen, setFullscreen] = useState(false);
  const [activeGroup, setActiveGroup] = useState<FunctionNavigationGroup | null>(null);
  const launchWizardEnabled = useConfigStore((s) => s.configs.enable_launch_wizard !== false);

  const { data, isLoading } = useQuery({
    queryKey: ['dashboard-function-navigation'],
    queryFn: getFunctionNavigation,
  });

  const apps = data?.apps ?? [];
  const visibleApps = appFilter === 'all' ? apps : apps.filter((app) => app.code === appFilter);

  const filteredLanes = useMemo(() => {
    const q = keyword.trim().toLowerCase();
    return (data?.lanes ?? [])
      .map((lane) => {
        const nextApps: Record<string, FunctionNavigationGroup[]> = {};
        for (const app of visibleApps) {
          nextApps[app.code] = (lane.apps[app.code] ?? [])
            .map((group) => {
              const pages = group.pages.filter((page) => {
                if (!q) return true;
                const pageName = translateMenuName(page.name, t, page.path).toLowerCase();
                const groupName = translateMenuName(group.name, t, group.path || undefined).toLowerCase();
                return pageName.includes(q) || groupName.includes(q) || page.path.toLowerCase().includes(q);
              });
              return { ...group, pages };
            })
            .filter((group) => group.pages.length > 0);
        }
        return { ...lane, apps: nextApps };
      })
      .filter((lane) => visibleApps.some((app) => (lane.apps[app.code] ?? []).length > 0));
  }, [appFilter, data?.lanes, keyword, t, visibleApps]);

  const toggleFullscreen = async () => {
    const el = boardRef.current;
    if (!el) return;
    if (!document.fullscreenElement) {
      await el.requestFullscreen();
      setFullscreen(true);
      return;
    }
    await document.exitFullscreen();
    setFullscreen(false);
  };

  return (
    <div style={{ padding: 16 }}>
      <Space wrap style={{ marginBottom: 16, width: '100%', justifyContent: 'space-between' }}>
        <Title level={4} style={{ margin: 0 }}>
          {t('menu.dashboard.functionNavigation')}
        </Title>
        <Space wrap>
          {launchWizardEnabled ? <OnboardingWizardEntry /> : null}
          <Input.Search
            allowClear
            placeholder={t('menu.dashboard.functionNavigation.search')}
            onSearch={setKeyword}
            onChange={(e) => setKeyword(e.target.value)}
            style={{ width: 220 }}
          />
          <Select
            value={appFilter}
            onChange={setAppFilter}
            style={{ width: 180 }}
            options={[
              { value: 'all', label: t('menu.dashboard.functionNavigation.filterAll') },
              ...apps.map((app) => ({
                value: app.code,
                label: t(APP_LABEL_KEY[app.code] || app.code),
              })),
            ]}
          />
          <Button icon={<ZoomOutOutlined />} onClick={() => setZoom((z) => Math.max(0.6, Number((z - 0.1).toFixed(1))))} />
          <Button icon={<ZoomInOutlined />} onClick={() => setZoom((z) => Math.min(1.6, Number((z + 0.1).toFixed(1))))} />
          <Button
            icon={fullscreen ? <FullscreenExitOutlined /> : <FullscreenOutlined />}
            onClick={() => void toggleFullscreen()}
          />
        </Space>
      </Space>

      <div
        ref={boardRef}
        style={{
          background: token.colorBgContainer,
          borderRadius: token.borderRadiusLG,
          padding: 16,
          overflow: 'auto',
          minHeight: 480,
        }}
      >
        {isLoading ? (
          <Empty description={t('menu.dashboard.functionNavigation.loading')} />
        ) : filteredLanes.length === 0 ? (
          <Empty description={t('menu.dashboard.functionNavigation.empty')} />
        ) : (
          <div style={{ transform: `scale(${zoom})`, transformOrigin: 'top left', minWidth: 960 }}>
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: `140px repeat(${visibleApps.length}, minmax(180px, 1fr))`,
                gap: 8,
              }}
            >
              <div />
              {visibleApps.map((app) => (
                <Text key={app.code} strong>
                  {t(APP_LABEL_KEY[app.code] || app.code)}
                </Text>
              ))}
              {filteredLanes.map((lane) => (
                <React.Fragment key={lane.code}>
                  <Text strong>{t(LANE_LABEL_KEY[lane.code] || lane.code)}</Text>
                  {visibleApps.map((app) => (
                    <div
                      key={`${lane.code}-${app.code}`}
                      style={{
                        minHeight: 88,
                        border: `1px solid ${token.colorBorderSecondary}`,
                        borderRadius: token.borderRadius,
                        padding: 8,
                        display: 'flex',
                        flexDirection: 'column',
                        gap: 6,
                      }}
                    >
                      {(lane.apps[app.code] ?? []).map((group) => (
                        <Button
                          key={`${group.path || group.name}-${app.code}`}
                          size="small"
                          onClick={() => setActiveGroup(group)}
                          style={{
                            textAlign: 'left',
                            opacity: group.accessible ? 1 : 0.45,
                            filter: group.accessible ? undefined : 'grayscale(1)',
                          }}
                        >
                          {translateMenuName(group.name, t, group.path || undefined)}
                        </Button>
                      ))}
                    </div>
                  ))}
                </React.Fragment>
              ))}
            </div>
          </div>
        )}
      </div>

      <Drawer
        title={activeGroup ? translateMenuName(activeGroup.name, t, activeGroup.path || undefined) : ''}
        open={!!activeGroup}
        onClose={() => setActiveGroup(null)}
        width={420}
      >
        {activeGroup ? (
          <>
            <Text type="secondary" style={{ display: 'block', marginBottom: 12 }}>
              {translateMenuName(activeGroup.description, t, activeGroup.path || undefined)}
            </Text>
            <Space direction="vertical" style={{ width: '100%' }}>
              {activeGroup.pages.map((page) => (
                <Button
                  key={page.path}
                  block
                  disabled={!page.accessible}
                  onClick={() => {
                    if (!page.accessible) return;
                    navigate(page.path);
                  }}
                  style={{
                    textAlign: 'left',
                    opacity: page.accessible ? 1 : 0.45,
                  }}
                >
                  {translateMenuName(page.name, t, page.path)}
                </Button>
              ))}
            </Space>
          </>
        ) : null}
      </Drawer>
    </div>
  );
}

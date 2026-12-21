/**
 * 物料中心旧地址入口
 *
 * 线边备料与产线补料已拆为独立菜单（spec 368）。旧物料中心地址：
 * - ?tab 能区分时直接转到对应页面
 * - 已迁委外的旧 tab 转到委外页面
 * - 无法区分时打开选择页，由用户点进其中一页
 */

import React, { useMemo } from 'react';
import { Navigate, useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { Button, Card, Space } from 'antd';
import { CarryOutOutlined, PhoneOutlined } from '@ant-design/icons';
import {
  resolveMaterialCenterTabKey,
  resolveLegacyOutsourceMaterialCenterPath,
} from './materialCenterTabs';

const LINE_SIDE_PREP_PATH = '/apps/kuaizhizao/warehouse-management/line-side-prep';
const MATERIAL_CALLS_PATH = '/apps/kuaizhizao/warehouse-management/material-calls';

const MaterialCenterGateway: React.FC = () => {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const [searchParams] = useSearchParams();

  const redirectPath = useMemo(() => {
    const tab = searchParams.get('tab')?.trim();
    const outsourcePath = resolveLegacyOutsourceMaterialCenterPath(tab);
    if (outsourcePath) return outsourcePath;
    if (tab === 'material_call') return `${MATERIAL_CALLS_PATH}${location.search}`;
    const aliased = resolveMaterialCenterTabKey(tab);
    if (tab === 'line_side_prep' || aliased === 'line_side_prep') {
      return `${LINE_SIDE_PREP_PATH}${location.search}`;
    }
    // highlight 深链只打开叫料单详情，属于产线补料页
    if (!tab && searchParams.get('highlight')?.trim()) {
      return `${MATERIAL_CALLS_PATH}${location.search}`;
    }
    return null;
  }, [location.search, searchParams]);

  if (redirectPath) {
    return <Navigate to={redirectPath} replace />;
  }

  return (
    <div
      style={{
        height: '100%',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
      }}
    >
      <Card title={t('app.kuaizhizao.menu.warehouse-management.batching-center')}>
        <Space size={16}>
          <Button
            type="primary"
            icon={<CarryOutOutlined />}
            onClick={() => navigate(LINE_SIDE_PREP_PATH)}
          >
            {t('app.kuaizhizao.batchingCenter.tab.lineSidePrep')}
          </Button>
          <Button
            icon={<PhoneOutlined />}
            onClick={() => navigate(MATERIAL_CALLS_PATH)}
          >
            {t('app.kuaizhizao.batchingCenter.tab.materialCall')}
          </Button>
        </Space>
      </Card>
    </div>
  );
};

export default MaterialCenterGateway;

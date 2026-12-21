/**
 * 产线补料页面
 *
 * 自物料中心拆出的独立页（见 spec 368）。行上的详情、下推生产领料、
 * 开始备料、完成和取消沿用线边备料现有权限资源。
 */

import React, { useEffect, useRef } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useInvalidateMenuBadgeCounts } from '../../../../../hooks/useInvalidateMenuBadgeCounts';
import { useResourcePermissions } from '../../../../../hooks/useResourcePermissions';
import BatchingTaskQueue from '../batching-center/BatchingTaskQueue';
import { useMaterialCenterDetailDrawer } from '../batching-center/materialCenterDetail';

const MATERIAL_CENTER_RESOURCE = 'kuaizhizao:warehouse-management-batching-center';

const MaterialCallsPage: React.FC = () => {
  // 行操作沿用线边备料权限，不单独一套（spec 368 已决定）
  const perms = useResourcePermissions(MATERIAL_CENTER_RESOURCE);
  const invalidateMenuBadgeCounts = useInvalidateMenuBadgeCounts();
  const [searchParams] = useSearchParams();
  const { openDetail, drawer } = useMaterialCenterDetailDrawer();

  const deepLinkOpenedRef = useRef(false);
  useEffect(() => {
    const highlightRaw = searchParams.get('highlight')?.trim();
    if (!highlightRaw) {
      deepLinkOpenedRef.current = false;
      return;
    }
    if (deepLinkOpenedRef.current) {
      return;
    }
    deepLinkOpenedRef.current = true;
    const id = Number(highlightRaw);
    if (Number.isFinite(id) && id > 0) {
      openDetail({ kind: 'material_call', id });
    }
  }, [openDetail, searchParams]);

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
      <BatchingTaskQueue
        taskType="material_call"
        onOpenDetail={openDetail}
        canRead={perms.canRead}
        onRefreshBatchingList={invalidateMenuBadgeCounts}
      />
      {drawer}
    </div>
  );
};

export default MaterialCallsPage;

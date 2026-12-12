import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { App as AntdApp, Button, Card, Empty, Input, Segmented, Spin, Tag } from 'antd';
import {
  ApprovalInstance,
  getMyH5ApprovalApplications,
} from '../../../services/approvalInstance';
import { formatDateTimeBySiteSetting } from '../../../utils/format';
import './index.less';

const PAGE_SIZE = 30;

type StatusFilter = 'all' | 'pending' | 'approved' | 'rejected' | 'cancelled';

function statusColor(status?: string): string {
  if (status === 'approved') return 'green';
  if (status === 'rejected') return 'red';
  if (status === 'cancelled') return 'default';
  return 'processing';
}

const H5ApprovalMyPage: React.FC = () => {
  const { t } = useTranslation();
  const { message } = AntdApp.useApp();
  const navigate = useNavigate();
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all');
  const [keyword, setKeyword] = useState('');
  const [items, setItems] = useState<ApprovalInstance[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [hasMore, setHasMore] = useState(false);

  const statusLabel = useCallback(
    (status?: string) => {
      if (status === 'approved') return t('pages.system.approvalInstances.statusApproved');
      if (status === 'rejected') return t('pages.system.approvalInstances.statusRejected');
      if (status === 'cancelled') return t('pages.system.approvalInstances.statusCancelled');
      return t('pages.system.approvalInstances.statusPending');
    },
    [t],
  );

  const load = useCallback(
    async (reset: boolean, skip = 0) => {
      if (reset) {
        setLoading(true);
      } else {
        setLoadingMore(true);
      }
      try {
        const rows = await getMyH5ApprovalApplications({
          skip,
          limit: PAGE_SIZE,
          status: statusFilter === 'all' ? undefined : statusFilter,
          keyword: keyword.trim() || undefined,
        });
        setItems((prev) => (reset ? rows : [...prev, ...rows]));
        setHasMore(rows.length >= PAGE_SIZE);
      } catch {
        message.error(t('pages.h5Approval.loadFailed'));
      } finally {
        setLoading(false);
        setLoadingMore(false);
      }
    },
    [keyword, message, statusFilter, t],
  );

  useEffect(() => {
    void load(true, 0);
  }, [load]);

  return (
    <div className="h5-approval-page">
      <div className="h5-approval-container">
        <div className="h5-approval-header">
          <div>
            <h1 className="h5-approval-title">{t('pages.h5Approval.myTitle')}</h1>
          </div>
          <Button onClick={() => void load(true, 0)}>{t('common.refresh')}</Button>
        </div>

        <div className="h5-approval-toolbar">
          <Input.Search
            allowClear
            placeholder={t('pages.h5Approval.searchPlaceholder')}
            value={keyword}
            onChange={(event) => setKeyword(event.target.value)}
            onSearch={() => void load(true, 0)}
          />
          <Segmented<StatusFilter>
            value={statusFilter}
            onChange={(value) => setStatusFilter(value)}
            options={[
              { label: t('common.all'), value: 'all' },
              { label: t('pages.system.approvalInstances.statusPending'), value: 'pending' },
              { label: t('pages.system.approvalInstances.statusApproved'), value: 'approved' },
              { label: t('pages.system.approvalInstances.statusRejected'), value: 'rejected' },
              { label: t('pages.system.approvalInstances.statusCancelled'), value: 'cancelled' },
            ]}
          />
        </div>

        {loading ? (
          <div className="h5-approval-error"><Spin /></div>
        ) : items.length === 0 ? (
          <Empty description={t('pages.h5Approval.emptyApplications')} />
        ) : (
          <>
            <div className="h5-approval-list">
              {items.map((item) => (
                <Card
                  key={item.uuid}
                  className="h5-approval-card h5-approval-card-clickable"
                  styles={{ body: { padding: 14 } }}
                  onClick={() => navigate(`/h5/approval/detail?uuid=${encodeURIComponent(item.uuid)}`)}
                >
                  <div className="h5-approval-card-title-row">
                    <div className="h5-approval-card-title">{item.title}</div>
                    <Tag color={statusColor(item.status)}>{statusLabel(item.status)}</Tag>
                  </div>
                  <div className="h5-approval-meta">
                    <span>
                      {t('pages.h5Approval.submittedAt')}：{formatDateTimeBySiteSetting(item.submitted_at)}
                    </span>
                    {item.status === 'pending' && (item.current_node_label || item.current_node) ? (
                      <span>
                        {t('pages.h5Approval.currentNode')}：{item.current_node_label || item.current_node}
                      </span>
                    ) : null}
                    {item.completed_at ? (
                      <span>
                        {t('pages.h5Approval.completedAt')}：{formatDateTimeBySiteSetting(item.completed_at)}
                      </span>
                    ) : null}
                  </div>
                </Card>
              ))}
            </div>
            {hasMore ? (
              <div style={{ textAlign: 'center', marginTop: 16 }}>
                <Button loading={loadingMore} onClick={() => void load(false, items.length)}>
                  {t('common.loadMore')}
                </Button>
              </div>
            ) : null}
          </>
        )}
      </div>
    </div>
  );
};

export default H5ApprovalMyPage;

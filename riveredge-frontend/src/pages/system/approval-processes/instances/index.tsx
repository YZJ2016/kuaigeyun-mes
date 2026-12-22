/**
 * 组织审批记录列表页面（只读）
 *
 * 只查看组织中已经发生的审批；发起与办理在业务单据或我的任务（19-50）。
 */

import React, { useRef, useState, useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { ActionType, ProColumns, ProDescriptionsItemProps } from '@ant-design/pro-components';
import { App, Button, Space, Tag, Typography } from 'antd';
import { alignProColumns, GLOBAL_DOC_LIST_FIELD_RANK } from '../../../../apps/kuaizhizao/pages/sales-management/shared/documentFieldAlignment';
import { renderSystemStatusTag } from '../../utils/systemListPresentation';
import { EyeOutlined, BarChartOutlined } from '@ant-design/icons';
import { UniTable } from '../../../../components/uni-table';
import { ListPageTemplate } from '../../../../components/layout-templates';
import { SystemMasterDetailDrawer } from '../../shared/systemMasterDetailDrawer';
import { getApiErrorMessage } from '../../../../utils/errorHandler';
import { theme } from 'antd';
import {
  getApprovalInstanceList,
  getApprovalInstanceByUuid,
  ApprovalInstance,
  ApprovalInstanceListParams,
} from '../../../../services/approvalInstance';
import { rowActionKind } from '../../../../components/uni-action';
import { fetchAllListItems } from '../../../../utils/fetchAllListPages';
import { resolveApprovalInstanceListFilter } from '../../../../utils/systemUniTableListFilters';
import { downloadRecordsAsXlsx } from '../../../../utils/exportRecordsXlsx';
import { formatDateBySiteSetting, todaySiteDateString } from '../../../../utils/format';
import { buildListPageHelpViewConfig } from '../../../../components/page-help-wiki';

/**
 * 组织审批记录列表页面组件
 */
const ApprovalInstanceListPage: React.FC = () => {
  const { t } = useTranslation();
  const { message: messageApi } = App.useApp();
  const { token: themeToken } = theme.useToken();
  const actionRef = useRef<ActionType>(null);
  const [tableData, setTableData] = useState<ApprovalInstance[]>([]);

  // Drawer 相关状态（详情查看）
  const [drawerVisible, setDrawerVisible] = useState(false);
  const [detailData, setDetailData] = useState<ApprovalInstance | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const detailRetryUuidRef = useRef<string | null>(null);

  /**
   * 处理查看详情
   */
  const loadDetail = async (uuid: string) => {
    setDetailLoading(true);
    setDetailError(null);
    try {
      const detail = await getApprovalInstanceByUuid(uuid);
      setDetailData(detail);
    } catch (error) {
      setDetailData(null);
      setDetailError(getApiErrorMessage(error, t('pages.system.approvalInstances.getDetailFailed')));
    } finally {
      setDetailLoading(false);
    }
  };

  const handleView = async (record: ApprovalInstance) => {
    detailRetryUuidRef.current = record.uuid;
    setDrawerVisible(true);
    setDetailData(null);
    setDetailError(null);
    void loadDetail(record.uuid);
  };

  /**
   * 表格列定义
   */
  const renderApprovalStatusTag = (status: string) => {
    const statusMap = {
      pending: { color: 'processing', text: t('pages.system.approvalInstances.statusPending') },
      approved: { color: 'success', text: t('pages.system.approvalInstances.statusApproved') },
      rejected: { color: 'error', text: t('pages.system.approvalInstances.statusRejected') },
      cancelled: { color: 'default', text: t('pages.system.approvalInstances.statusCancelled') },
    };
    const statusInfo = statusMap[status as keyof typeof statusMap] || { color: 'default', text: status };
    return renderSystemStatusTag(statusInfo.text, statusInfo.color);
  };

  const columns = useMemo<ProColumns<ApprovalInstance>[]>(() => alignProColumns<ApprovalInstance>([
    {
      // 标题长短不一：唯一 RemainderFlex
      title: t('pages.system.approvalInstances.title'),
      dataIndex: 'title',
      minWidth: 180,
      uniTableRemainderFlex: true,
      resizable: false,
      ellipsis: true,
    },
    {
      title: t('pages.system.approvalInstances.relatedProcess'),
      dataIndex: 'process_uuid',
      width: 150,
      minWidth: 150,
      uniTableKeepWidth: true,
      resizable: false,
      ellipsis: true,
      hideInSearch: true,
    },
    {
      title: t('pages.system.approvalInstances.currentNode'),
      dataIndex: 'current_node',
      width: 140,
      minWidth: 140,
      uniTableKeepWidth: true,
      resizable: false,
      ellipsis: true,
      hideInSearch: true,
    },
    {
      title: t('pages.system.approvalInstances.submittedAt'),
      dataIndex: 'submitted_at',
      width: 180,
      minWidth: 180,
      uniTableKeepWidth: true,
      resizable: false,
      valueType: 'dateTime',
      hideInSearch: true,
    },
    {
      title: t('pages.system.approvalInstances.completedAt'),
      dataIndex: 'completed_at',
      width: 180,
      minWidth: 180,
      uniTableKeepWidth: true,
      resizable: false,
      valueType: 'dateTime',
      hideInSearch: true,
    },
    {
      title: t('pages.system.approvalInstances.status'),
      dataIndex: 'status',
      key: 'lifecycle',
      width: 100,
      minWidth: 100,
      uniTableKeepWidth: true,
      resizable: false,
      valueType: 'select',
      valueEnum: {
        pending: { text: t('pages.system.approvalInstances.statusPending'), status: 'Processing' },
        approved: { text: t('pages.system.approvalInstances.statusApproved'), status: 'Success' },
        rejected: { text: t('pages.system.approvalInstances.statusRejected'), status: 'Error' },
        cancelled: { text: t('pages.system.approvalInstances.statusCancelled'), status: 'Default' },
      },
      fixed: 'right',
      hideInSearch: true,
      render: (_, record) => renderApprovalStatusTag(record.status),
    },
    {
      title: t('common.actions'),
      key: 'action',
      fixed: 'right',
      hideInSearch: true,
      render: (_, record) => [
        <Button
          key="view"
          {...rowActionKind('read')}
          onClick={() => handleView(record)}
        />,
      ],
    },
  ], GLOBAL_DOC_LIST_FIELD_RANK), [t, handleView]);


  /**
   * 渲染看板卡片
   */
  const renderKanbanCard = (item: ApprovalInstance, _status: string) => {
    const statusMap = {
      pending: { color: 'processing', text: t('pages.system.approvalInstances.statusPending') },
      approved: { color: 'success', text: t('pages.system.approvalInstances.statusApproved') },
      rejected: { color: 'error', text: t('pages.system.approvalInstances.statusRejected') },
      cancelled: { color: 'default', text: t('pages.system.approvalInstances.statusCancelled') },
    };
    const statusInfo = statusMap[item.status as keyof typeof statusMap] || { color: 'default', text: item.status };

    return (
      <div
        style={{
          padding: '12px',
          marginBottom: '8px',
          background: '#fff',
          borderRadius: themeToken.borderRadius,
          border: `1px solid ${themeToken.colorBorder}`,
          cursor: 'pointer',
          transition: 'all 0.2s',
        }}
        onClick={() => handleView(item)}
        onMouseEnter={(e) => {
          e.currentTarget.style.boxShadow = `0 2px 8px ${themeToken.colorFillSecondary}`;
        }}
        onMouseLeave={(e) => {
          e.currentTarget.style.boxShadow = 'none';
        }}
      >
        <div style={{ marginBottom: 8 }}>
          <Typography.Text strong style={{ fontSize: 14 }}>
            {item.title}
          </Typography.Text>
        </div>
        {item.content && (
          <Typography.Paragraph
            ellipsis={{ rows: 2, expandable: false }}
            style={{ marginBottom: 8, fontSize: 12, color: themeToken.colorTextSecondary }}
          >
            {item.content}
          </Typography.Paragraph>
        )}
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
          <Space size="small">
            <Tag color={statusInfo.color}>{statusInfo.text}</Tag>
            {item.current_node && (
              <Tag color="blue" style={{ fontSize: 11 }}>
                {item.current_node}
              </Tag>
            )}
          </Space>
        </div>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {formatDateBySiteSetting(item.submitted_at)}
          </Typography.Text>
          <Button
            type="text"
            size="small"
            icon={<EyeOutlined />}
            onClick={(e) => {
              e.stopPropagation();
              handleView(item);
            }}
          >
            {t('common.view')}
          </Button>
        </div>
      </div>
    );
  };

  /**
   * 计算统计信息
   */
  const stats = useMemo(() => {
    if (!tableData || tableData.length === 0) {
      return null;
    }
    return {
      total: tableData.length,
      pending: tableData.filter((i) => i.status === 'pending').length,
      approved: tableData.filter((i) => i.status === 'approved').length,
      rejected: tableData.filter((i) => i.status === 'rejected').length,
      cancelled: tableData.filter((i) => i.status === 'cancelled').length,
    };
  }, [tableData]);

  /**
   * 详情列定义
   */
  const approvalInstanceDetailDescColumns = useMemo<ProDescriptionsItemProps<ApprovalInstance>[]>(
    () => [
      { title: t('pages.system.approvalInstances.title'), dataIndex: 'title' },
      { title: t('pages.system.approvalInstances.content'), dataIndex: 'content' },
      {
        title: t('pages.system.approvalInstances.status'),
        dataIndex: 'status',
        render: (_dom, entity: ApprovalInstance) => {
          const value = entity.status;
          const statusMap: Record<string, { color: string; text: string }> = {
            pending: { color: 'processing', text: t('pages.system.approvalInstances.statusPending') },
            approved: { color: 'success', text: t('pages.system.approvalInstances.statusApproved') },
            rejected: { color: 'error', text: t('pages.system.approvalInstances.statusRejected') },
            cancelled: { color: 'default', text: t('pages.system.approvalInstances.statusCancelled') },
          };
          const statusInfo = statusMap[value] || { color: 'default', text: value };
          return renderSystemStatusTag(statusInfo.text, statusInfo.color);
        },
      },
      { title: t('pages.system.approvalInstances.currentNode'), dataIndex: 'current_node' },
      { title: t('pages.system.approvalInstances.currentApproverId'), dataIndex: 'current_approver_id' },
      {
        title: t('pages.system.approvalInstances.approvalData'),
        dataIndex: 'data',
        render: (_dom, entity: ApprovalInstance) => (
          <pre style={{ maxHeight: '200px', overflow: 'auto', background: '#f5f5f5', padding: 12, borderRadius: 4 }}>
            {JSON.stringify(entity.data, null, 2)}
          </pre>
        ),
      },
      { title: t('pages.system.approvalInstances.submittedAt'), dataIndex: 'submitted_at', valueType: 'dateTime' },
      { title: t('pages.system.approvalInstances.completedAt'), dataIndex: 'completed_at', valueType: 'dateTime' },
    ],
    [t]
  );

  return (
    <>
      <ListPageTemplate
        statCards={
          stats
            ? [
                {
                  title: t('pages.system.approvalInstances.statTotal'),
                  value: stats.total,
                  valueStyle: { color: '#1890ff' },
                },
                {
                  title: t('pages.system.approvalInstances.statusPending'),
                  value: stats.pending,
                  valueStyle: { color: '#1890ff' },
                },
                {
                  title: t('pages.system.approvalInstances.statusApproved'),
                  value: stats.approved,
                  valueStyle: { color: '#52c41a' },
                },
                {
                  title: t('pages.system.approvalInstances.statusRejected'),
                  value: stats.rejected,
                  valueStyle: { color: '#ff4d4f' },
                },
              ]
            : undefined
        }
      >
        <UniTable<ApprovalInstance>
          columnPersistenceId="pages.system.approval-processes.instances.list-v4"
          headerTitle={t('pages.system.approvalInstances.headerTitle')}
          actionRef={actionRef}
          columns={columns}
          request={async (params, _sort, _filter, searchFormValues) => {
            const { current = 1, pageSize = 20 } = params;
            const skip = (current - 1) * pageSize;
            const limit = pageSize;
            
            // 组织审批记录不含个人任务（19-51）
            const filter = {
              ...resolveApprovalInstanceListFilter(searchFormValues),
              exclude_personal: true,
            };
            const listParams: ApprovalInstanceListParams = {
              skip,
              limit,
              ...filter,
            };
            
            const countTotal = async (): Promise<number> => {
              const chunkSize = 1000;
              let total = 0;
              let offset = 0;
              for (let i = 0; i < 100; i += 1) {
                const chunk = await getApprovalInstanceList({
                  skip: offset,
                  limit: chunkSize,
                  ...filter,
                });
                total += chunk.length;
                if (chunk.length < chunkSize) break;
                offset += chunkSize;
              }
              return total;
            };

            const [data, total] = await Promise.all([
              getApprovalInstanceList(listParams),
              // 接口无 total 字段，按后端上限分批统计总量
              countTotal(),
            ]);
            // 更新表格数据用于统计
            setTableData(data);
            return {
              data,
              success: true,
              total,
            };
          }}
          rowKey="uuid"
          showAdvancedSearch={true}
          toolBarRender={() => [
            <Button
              key="refresh"
              icon={<BarChartOutlined />}
              onClick={() => {
                actionRef.current?.reload();
              }}
            >
              {t('pages.system.approvalInstances.refreshStats')}
            </Button>,
          ]}
          showImportButton={false}
          showExportButton={true}
          onExport={async (type, keys, pageData) => {
            try {
              let toExport = (type === 'currentPage' ? (pageData ?? []) : await fetchAllListItems((p) => getApprovalInstanceList(p)));
              if (type === 'currentPage' && pageData?.length) {
                toExport = pageData;
              } else if (type === 'selected' && keys?.length) {
                toExport = toExport.filter((d) => keys.includes(d.uuid));
              }
              if (toExport.length === 0) {
                messageApi.warning(t('common.exportNoData'));
                return;
              }
              await downloadRecordsAsXlsx(
                toExport as Array<Record<string, unknown>>,
                `approval-instances-${todaySiteDateString()}.xlsx`,
              );
              messageApi.success(t('pages.system.approvalInstances.exportSuccessCount', { count: toExport.length }));
            } catch (error: any) {
              messageApi.error(error?.message || t('common.exportFailed'));
            }
          }}
          viewTypes={['table', 'help']}
          helpViewConfig={buildListPageHelpViewConfig('system.approvalInstances')}
          defaultViewType="table"
          kanbanViewConfig={{
            statusField: 'status',
            statusGroups: {
              pending: { title: t('pages.system.approvalInstances.statusPending'), color: '#1890ff' },
              approved: { title: t('pages.system.approvalInstances.statusApproved'), color: '#52c41a' },
              rejected: { title: t('pages.system.approvalInstances.statusRejected'), color: '#ff4d4f' },
              cancelled: { title: t('pages.system.approvalInstances.statusCancelled'), color: '#999' },
            },
            renderCard: renderKanbanCard,
          }}
        />
      </ListPageTemplate>

      {/* 详情 Drawer */}
      <SystemMasterDetailDrawer
        title={t('pages.system.approvalInstances.detailTitle')}
        open={drawerVisible}
        onClose={() => {
          setDrawerVisible(false);
          setDetailData(null);
          setDetailError(null);
        }}
        detail={detailData}
        detailColumns={approvalInstanceDetailDescColumns}
        loading={detailLoading}
        error={detailError}
        onRetry={() => {
          const uuid = detailRetryUuidRef.current;
          if (uuid) void loadDetail(uuid);
        }}
      />
    </>
  );
};

export default ApprovalInstanceListPage;


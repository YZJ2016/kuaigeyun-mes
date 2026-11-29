import React, { useEffect, useState } from 'react';
import {
  App,
  Button,
  Card,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Select,
  Space,
  Switch,
  Table,
  Tag,
} from 'antd';
import { getUserList, type User } from '../../../../services/user';
import { listReports, type ReportCenterRow } from '../reports/api';
import { listDashboards, type DashboardRow } from '../dashboards/api';
import {
  backfillDashboards,
  canView,
  createSubscription,
  deleteSubscription,
  grantShare,
  listDashboardVersions,
  listGrants,
  listReportVersions,
  listShareAccessLogs,
  listSubscriptions,
  restoreDashboardVersion,
  restoreReportVersion,
  runSubscription,
  updateSubscription,
  type GrantRow,
  type ResourceType,
  type ShareAccessLogRow,
  type SubscriptionRow,
} from './api';

const RESOURCE_TYPE_OPTIONS = [
  { value: 'report', label: '报表' },
  { value: 'dashboard', label: '大屏' },
];

const DENIED_DETAIL_MESSAGES: Record<string, string> = {
  ok: '成功',
  not_shared: '未开启分享',
  missing_password_hash: '未设口令',
  missing_expiry: '未设有效期',
  expired: '已过期',
  password_mismatch: '口令错误',
  password_required: '需要口令',
  ip_denied: 'IP 不在白名单',
  data_unavailable: '数据不可用',
  file_not_shared: '文件未分享',
  widget_not_shared: '组件未分享',
};

/**
 * 分发余项：角色授权、站内信订阅治理、版本回看与分享访问审计。
 * 不打开免登录分享，也不在这里发 Excel。授权用 role_id 数字 id
 *（/core/roles 列表只暴露 uuid，这里保留手填 id）。
 */
export default function DistributionPage() {
  const { message } = App.useApp();
  const [grantForm] = Form.useForm();
  const [checkForm] = Form.useForm();
  const [editForm] = Form.useForm();
  const [logForm] = Form.useForm();
  const [reportId, setReportId] = useState<number>();
  const [dashboardId, setDashboardId] = useState<number>();
  const [reportVersions, setReportVersions] = useState<any[]>([]);
  const [dashboardVersions, setDashboardVersions] = useState<any[]>([]);
  const [grants, setGrants] = useState<GrantRow[]>([]);
  const [reports, setReports] = useState<ReportCenterRow[]>([]);
  const [dashboards, setDashboards] = useState<DashboardRow[]>([]);
  const [users, setUsers] = useState<User[]>([]);
  const [subscriptions, setSubscriptions] = useState<SubscriptionRow[]>([]);
  const [editingSub, setEditingSub] = useState<SubscriptionRow | null>(null);
  const [logs, setLogs] = useState<ShareAccessLogRow[]>([]);
  const [logsTotal, setLogsTotal] = useState(0);
  const [logsPage, setLogsPage] = useState(1);

  const grantResourceType = (Form.useWatch('resource_type', grantForm) ||
    'report') as ResourceType;
  const checkResourceType = (Form.useWatch('resource_type', checkForm) ||
    'report') as ResourceType;

  useEffect(() => {
    listReports({})
      .then((list) => setReports(Array.isArray(list) ? list : []))
      .catch(() => undefined);
    listDashboards()
      .then((list) => setDashboards(Array.isArray(list) ? list : []))
      .catch(() => undefined);
    getUserList({ page: 1, page_size: 2000 })
      .then((res) => setUsers(res?.items || []))
      .catch(() => undefined);
    void reloadSubscriptions();
    void reloadLogs(1);
  }, []);

  const resourceOptions = (type: ResourceType) =>
    (type === 'report' ? reports : dashboards).map((row) => ({
      value: row.id,
      label: `${row.name}（${row.code}）`,
    }));

  const userOptions = users.map((user) => ({
    value: user.id,
    label: user.full_name ? `${user.full_name}（${user.username}）` : user.username,
  }));

  const run = async (work: () => Promise<void>) => {
    try {
      await work();
    } catch (error) {
      message.error(error instanceof Error ? error.message : '操作失败');
    }
  };

  const loadGrants = (resourceType: ResourceType, resourceId: number) =>
    run(async () => {
      setGrants((await listGrants(resourceType, resourceId)) || []);
    });

  const reloadSubscriptions = () =>
    run(async () => {
      setSubscriptions((await listSubscriptions()) || []);
    });

  const reloadLogs = (page: number, filters?: { resource_type?: ResourceType; resource_id?: number }) =>
    run(async () => {
      const limit = 20;
      const result = await listShareAccessLogs({
        ...(filters || {}),
        limit,
        offset: (page - 1) * limit,
      });
      setLogs(result?.items || []);
      setLogsTotal(result?.total || 0);
      setLogsPage(page);
    });

  const logFilters = () => {
    const values = logForm.getFieldsValue() as {
      resource_type?: ResourceType;
      resource_id?: number;
    };
    return {
      resource_type: values.resource_type || undefined,
      resource_id: values.resource_id || undefined,
    };
  };

  const parseFiltersJson = (raw?: string): Record<string, unknown> | undefined => {
    const text = (raw || '').trim();
    if (!text) return undefined;
    const parsed: unknown = JSON.parse(text);
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      throw new Error('not-object');
    }
    return parsed as Record<string, unknown>;
  };

  const onEditSubscription = (values: {
    name: string;
    recipient_user_ids: number[];
    cron?: string;
    attach_excel?: boolean;
    is_active?: boolean;
    filters?: string;
  }) => {
    if (!editingSub) return Promise.resolve();
    let filters: Record<string, unknown> | undefined;
    try {
      filters = parseFiltersJson(values.filters);
    } catch {
      message.error('筛选需是 JSON 对象，例如 {"status":"ok"}');
      return Promise.resolve();
    }
    return run(async () => {
      await updateSubscription(editingSub.id, {
        name: values.name,
        recipient_user_ids: values.recipient_user_ids,
        cron: values.cron || '0 8 * * 1-5',
        attach_excel: values.attach_excel ?? true,
        is_active: values.is_active ?? true,
        filters,
      });
      message.success('订阅已更新');
      setEditingSub(null);
      await reloadSubscriptions();
    });
  };

  const onGrant = (values: {
    resource_type: ResourceType;
    resource_id: number;
    role_id: number;
  }) =>
    run(async () => {
      await grantShare({ ...values, permission: 'view' });
      message.success('已写入角色授权');
      await loadGrants(values.resource_type, values.resource_id);
    });

  const onCheck = (values: { resource_type: ResourceType; resource_id: number }) =>
    run(async () => {
      const result = await canView(values.resource_type, values.resource_id);
      message.info(result?.allowed ? '当前用户的角色可以查看' : '当前用户的角色不能查看');
      await loadGrants(values.resource_type, values.resource_id);
    });

  const onSubscribe = (values: {
    report_id: number;
    name: string;
    recipient_user_ids: number[];
    cron?: string;
    attach_excel?: boolean;
    filters?: string;
  }) => {
    let filters: Record<string, unknown> | undefined;
    try {
      filters = parseFiltersJson(values.filters);
    } catch {
      message.error('筛选需是 JSON 对象，例如 {"status":"ok"}');
      return Promise.resolve();
    }
    return run(async () => {
      await createSubscription({
        report_id: values.report_id,
        name: values.name,
        recipient_user_ids: values.recipient_user_ids,
        cron: values.cron || '0 8 * * 1-5',
        channel: 'inbox',
        attach_excel: values.attach_excel ?? true,
        filters,
        is_active: true,
      });
      message.success('已登记站内信订阅');
      await reloadSubscriptions();
    });
  };

  return (
    <Space orientation="vertical" size={16} style={{ width: '100%' }}>
      <Card title="按角色授权">
        <Form form={grantForm} layout="inline" onFinish={onGrant}>
          <Form.Item
            name="resource_type"
            label="资源"
            rules={[{ required: true }]}
            initialValue="report"
          >
            <Select style={{ width: 120 }} options={RESOURCE_TYPE_OPTIONS} />
          </Form.Item>
          <Form.Item name="resource_id" label="资源" rules={[{ required: true }]}>
            <Select
              showSearch
              optionFilterProp="label"
              style={{ width: 240 }}
              options={resourceOptions(grantResourceType)}
            />
          </Form.Item>
          <Form.Item
            name="role_id"
            label="角色 ID"
            rules={[{ required: true }]}
            tooltip="授权走角色数字 id；角色管理列表只暴露 uuid"
          >
            <InputNumber min={1} />
          </Form.Item>
          <Button type="primary" htmlType="submit">
            授权查看
          </Button>
        </Form>
        <Form form={checkForm} layout="inline" onFinish={onCheck} style={{ marginTop: 12 }}>
          <Form.Item
            name="resource_type"
            label="资源"
            rules={[{ required: true }]}
            initialValue="report"
          >
            <Select style={{ width: 120 }} options={RESOURCE_TYPE_OPTIONS} />
          </Form.Item>
          <Form.Item name="resource_id" label="资源" rules={[{ required: true }]}>
            <Select
              showSearch
              optionFilterProp="label"
              style={{ width: 240 }}
              options={resourceOptions(checkResourceType)}
            />
          </Form.Item>
          <Button htmlType="submit">检查当前用户并列出授权</Button>
        </Form>
        <Table<GrantRow>
          style={{ marginTop: 12 }}
          rowKey="id"
          size="small"
          dataSource={grants}
          pagination={false}
          columns={[
            { title: '角色 ID', dataIndex: 'role_id' },
            { title: '资源类型', dataIndex: 'resource_type' },
            { title: '资源 ID', dataIndex: 'resource_id' },
            { title: '权限', dataIndex: 'permission' },
          ]}
        />
      </Card>

      <Card title="定时订阅（站内信）">
        <Form layout="vertical" onFinish={onSubscribe}>
          <Space wrap align="start">
            <Form.Item name="name" label="名称" rules={[{ required: true, max: 100 }]}>
              <Input maxLength={100} style={{ width: 180 }} />
            </Form.Item>
            <Form.Item name="report_id" label="报表" rules={[{ required: true }]}>
              <Select
                showSearch
                optionFilterProp="label"
                style={{ width: 240 }}
                options={reports.map((row) => ({
                  value: row.id,
                  label: `${row.name}（${row.code}）`,
                }))}
              />
            </Form.Item>
            <Form.Item
              name="recipient_user_ids"
              label="收件人（可多选）"
              rules={[{ required: true, message: '请选择至少一个收件人' }]}
            >
              <Select
                mode="multiple"
                showSearch
                optionFilterProp="label"
                style={{ minWidth: 240 }}
                options={userOptions}
              />
            </Form.Item>
            <Form.Item name="cron" label="Cron" initialValue="0 8 * * 1-5">
              <Input style={{ width: 160 }} />
            </Form.Item>
            <Form.Item
              name="attach_excel"
              label="附全量 Excel"
              valuePropName="checked"
              initialValue={true}
            >
              <Switch />
            </Form.Item>
          </Space>
          <Form.Item
            name="filters"
            label="筛选（JSON 对象，可选）"
            style={{ maxWidth: 560 }}
          >
            <Input.TextArea rows={2} placeholder='{"status":"ok"}' />
          </Form.Item>
          <Button type="primary" htmlType="submit">
            保存订阅
          </Button>
        </Form>
        <Table<SubscriptionRow>
          style={{ marginTop: 16 }}
          rowKey="id"
          size="small"
          dataSource={subscriptions}
          pagination={{ pageSize: 10, showTotal: (total) => `共 ${total} 条` }}
          columns={[
            { title: '名称', dataIndex: 'name' },
            {
              title: '报表',
              dataIndex: 'report_id',
              render: (id: number) => reports.find((row) => row.id === id)?.name || `#${id}`,
            },
            { title: 'Cron', dataIndex: 'cron' },
            {
              title: '启用',
              dataIndex: 'is_active',
              render: (v: boolean) =>
                v ? <Tag variant="filled" color="green">启用</Tag> : <Tag variant="filled">停用</Tag>,
            },
            {
              title: '最近试发',
              dataIndex: 'last_run_status',
              render: (v: string | null, row) =>
                v ? (
                  <span title={row.last_run_error || ''}>{v === 'success' ? '成功' : `失败 ${row.last_run_error || ''}`}</span>
                ) : (
                  '—'
                ),
            },
            {
              title: '操作',
              render: (_value, row) => (
                <Space size={0}>
                  <Button
                    type="link"
                    size="small"
                    onClick={() => {
                      setEditingSub(row);
                      editForm.setFieldsValue({
                        name: row.name,
                        recipient_user_ids: row.recipient_user_ids,
                        cron: row.cron,
                        attach_excel: row.attach_excel,
                        is_active: row.is_active,
                        filters: row.filters ? JSON.stringify(row.filters) : '',
                      });
                    }}
                  >
                    编辑
                  </Button>
                  <Button
                    type="link"
                    size="small"
                    onClick={() =>
                      run(async () => {
                        const result = await runSubscription(row.id);
                        if (result?.success) message.success('试发完成');
                        else message.error(result?.error || '试发失败');
                        await reloadSubscriptions();
                      })
                    }
                  >
                    试发
                  </Button>
                  <Popconfirm
                    title="删除该订阅？"
                    onConfirm={() =>
                      run(async () => {
                        await deleteSubscription(row.id);
                        message.success('订阅已删除');
                        await reloadSubscriptions();
                      })
                    }
                  >
                    <Button type="link" size="small" danger>
                      删除
                    </Button>
                  </Popconfirm>
                </Space>
              ),
            },
          ]}
        />
      </Card>

      <Card title="分享访问日志">
        <Form
          form={logForm}
          layout="inline"
          onFinish={() => void reloadLogs(1, logFilters())}
        >
          <Form.Item name="resource_type" label="资源类型">
            <Select
              allowClear
              style={{ width: 120 }}
              options={RESOURCE_TYPE_OPTIONS}
              placeholder="全部"
            />
          </Form.Item>
          <Form.Item name="resource_id" label="资源 ID">
            <InputNumber min={1} />
          </Form.Item>
          <Button htmlType="submit">查询</Button>
        </Form>
        <Table<ShareAccessLogRow>
          style={{ marginTop: 12 }}
          rowKey="id"
          size="small"
          dataSource={logs}
          pagination={{
            current: logsPage,
            pageSize: 20,
            total: logsTotal,
            onChange: (page) => void reloadLogs(page, logFilters()),
          }}
          columns={[
            { title: '资源', render: (_v, row) => `${row.resource_type} #${row.resource_id}` },
            { title: 'Token', dataIndex: 'share_token' },
            { title: 'IP', dataIndex: 'client_ip' },
            {
              title: '结果',
              dataIndex: 'success',
              render: (v: boolean, row) =>
                v ? (
                  <Tag variant="filled" color="green">成功</Tag>
                ) : (
                  <Tag variant="filled" color="red">
                    {DENIED_DETAIL_MESSAGES[row.detail || ''] || row.detail || '失败'}
                  </Tag>
                ),
            },
            { title: '时间', dataIndex: 'created_at' },
            {
              title: 'UA',
              dataIndex: 'user_agent',
              ellipsis: true,
            },
          ]}
        />
      </Card>

      <Card title="账表版本">
        <Form
          layout="inline"
          onFinish={(values: { report_id: number }) =>
            run(async () => {
              setReportId(values.report_id);
              setReportVersions((await listReportVersions(values.report_id)) || []);
            })
          }
        >
          <Form.Item name="report_id" label="报表 ID" rules={[{ required: true }]}>
            <InputNumber min={1} />
          </Form.Item>
          <Button htmlType="submit">列出版本</Button>
        </Form>
        <Table
          style={{ marginTop: 12 }}
          rowKey="version_no"
          dataSource={reportVersions}
          pagination={false}
          columns={[
            { title: '版本', dataIndex: 'version_no' },
            { title: '备注', dataIndex: 'note' },
            {
              title: '操作',
              render: (_value, row) => (
                <Button
                  type="link"
                  onClick={() =>
                    run(async () => {
                      if (!reportId) return;
                      await restoreReportVersion(reportId, row.version_no);
                      message.success(`已恢复版本 ${row.version_no}`);
                    })
                  }
                >
                  恢复
                </Button>
              ),
            },
          ]}
        />
      </Card>

      <Card
        title="大屏版本"
        extra={
          <Button
            onClick={() =>
              run(async () => {
                const result = await backfillDashboards();
                message.success(`已补写 ${result?.dashboard_ids?.length || 0} 块大屏`);
              })
            }
          >
            补写尚无快照的大屏
          </Button>
        }
      >
        <Form
          layout="inline"
          onFinish={(values: { dashboard_id: number }) =>
            run(async () => {
              setDashboardId(values.dashboard_id);
              setDashboardVersions((await listDashboardVersions(values.dashboard_id)) || []);
            })
          }
        >
          <Form.Item name="dashboard_id" label="大屏 ID" rules={[{ required: true }]}>
            <InputNumber min={1} />
          </Form.Item>
          <Button htmlType="submit">列出版本</Button>
        </Form>
        <Table
          style={{ marginTop: 12 }}
          rowKey="version_no"
          dataSource={dashboardVersions}
          pagination={false}
          columns={[
            { title: '版本', dataIndex: 'version_no' },
            { title: '备注', dataIndex: 'note' },
            {
              title: '操作',
              render: (_value, row) => (
                <Button
                  type="link"
                  onClick={() =>
                    run(async () => {
                      if (!dashboardId) return;
                      await restoreDashboardVersion(dashboardId, row.version_no);
                      message.success(`已恢复版本 ${row.version_no}`);
                    })
                  }
                >
                  恢复
                </Button>
              ),
            },
          ]}
        />
      </Card>
      <Modal
        open={Boolean(editingSub)}
        title={`编辑订阅${editingSub ? `：${editingSub.name}` : ''}`}
        okText="保存"
        onOk={() => editForm.submit()}
        onCancel={() => setEditingSub(null)}
        destroyOnHidden
      >
        <Form form={editForm} layout="vertical" onFinish={onEditSubscription}>
          <Form.Item name="name" label="名称" rules={[{ required: true, max: 100 }]}>
            <Input maxLength={100} />
          </Form.Item>
          <Form.Item
            name="recipient_user_ids"
            label="收件人（可多选）"
            rules={[{ required: true, message: '请选择至少一个收件人' }]}
          >
            <Select mode="multiple" showSearch optionFilterProp="label" options={userOptions} />
          </Form.Item>
          <Form.Item name="cron" label="Cron" rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="filters" label="筛选（JSON 对象，可选）">
            <Input.TextArea rows={2} placeholder='{"status":"ok"}' />
          </Form.Item>
          <Space size={24}>
            <Form.Item name="attach_excel" label="附全量 Excel" valuePropName="checked">
              <Switch />
            </Form.Item>
            <Form.Item name="is_active" label="启用" valuePropName="checked">
              <Switch />
            </Form.Item>
          </Space>
        </Form>
      </Modal>
    </Space>
  );
}

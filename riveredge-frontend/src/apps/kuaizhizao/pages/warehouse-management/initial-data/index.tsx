/**
 * 期初数据页（三个页签列表 + 顶部结算时点/计划上线日）
 *
 * 不再使用步骤向导：顶部统一设置库存结算时点，旁边可直接修改计划上线日（选完即保存）；
 * 下方「期初库存 / 期初在制品 / 期初应收应付」三个页签各为一张已导入单据列表，
 * 页签主按钮分别触发对应导入，导入后列表刷新。期初库存列表显示「已记入即时库存」，
 * 未记满的行标黄并提示用同一个结算时点重新导入补记。
 */

import React, { useState, Suspense, lazy, useCallback, useMemo, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import {
  App,
  Button,
  Card,
  DatePicker,
  Drawer,
  Space,
  Table,
  Tabs,
  Tooltip,
  Typography,
} from 'antd';
import type { ProColumns } from '@ant-design/pro-components';
import { ListPageTemplate } from '../../../../../components/layout-templates';
import { PAGE_SPACING } from '../../../../../components/layout-templates/constants';
import { UniTable } from '../../../../../components/uni-table';
import { MarkerTag } from '../../../../../constants/statusBadges';
import { pickListSearchKeyword } from '../../../../../utils/tableQueryKey';
import {
  DownloadOutlined,
  ImportOutlined,
  QuestionCircleOutlined,
} from '@ant-design/icons';

const LazyUniImport = lazy(() =>
  import('../../../../../components/uni-import').then((m) => ({ default: m.UniImport }))
);
import {
  importInitialInventory,
  importInitialWIP,
  importInitialReceivablesPayables,
  getCountdown,
  patchWizardCountdown,
  createOrUpdateCountdown,
  listInitialDocuments,
  repostInitialInventoryDocument,
  type InitialDocumentStage,
  type InitialDocumentItem,
  type InitialInventoryImportResponse,
} from '../../../services/initial-data';
import dayjs, { Dayjs } from 'dayjs';
import { formatDateTime } from '../../../../../utils/format';
import { importExcelMatrixInChunks } from '../../../../../utils/chunkedBulkImport';
/** 与后端 header_map 一致的默认列（CSV 模板同步） */
const INV_HEADER_KEYS = [
  'app.kuaizhizao.initialData.csvHeaders.material_code',
  'app.kuaizhizao.initialData.csvHeaders.warehouse_code',
  'app.kuaizhizao.initialData.csvHeaders.warehouse_name',
  'app.kuaizhizao.initialData.csvHeaders.quantity',
  'app.kuaizhizao.initialData.csvHeaders.amount',
  'app.kuaizhizao.initialData.csvHeaders.batch_number',
  'app.kuaizhizao.initialData.csvHeaders.location_code',
  'app.kuaizhizao.initialData.csvHeaders.serial_numbers',
  'app.kuaizhizao.initialData.csvHeaders.inbound_date',
  'app.kuaizhizao.initialData.csvHeaders.notes',
];
const INV_EXAMPLE = ['MAT001', 'WH001', '原料仓', '100', '1000.00', 'BATCH001', 'LOC001', '', '2026-01-20', ''];

const WIP_HEADER_KEYS = [
  'app.kuaizhizao.initialData.csvHeaders.work_order_code',
  'app.kuaizhizao.initialData.csvHeaders.product_code',
  'app.kuaizhizao.initialData.csvHeaders.current_operation',
  'app.kuaizhizao.initialData.csvHeaders.wip_quantity',
  'app.kuaizhizao.initialData.csvHeaders.input_quantity',
  'app.kuaizhizao.initialData.csvHeaders.estimated_completion_time',
  'app.kuaizhizao.initialData.csvHeaders.workshop_code',
];
const WIP_EXAMPLE = ['', 'PROD001', 'OP001', '50', '100', '2026-01-20 18:00:00', 'WS001'];

const AR_HEADER_KEYS = [
  'app.kuaizhizao.initialData.csvHeaders.type',
  'app.kuaizhizao.initialData.csvHeaders.customer_code',
  'app.kuaizhizao.initialData.csvHeaders.supplier_code',
  'app.kuaizhizao.initialData.csvHeaders.source_type',
  'app.kuaizhizao.initialData.csvHeaders.source_code',
  'app.kuaizhizao.initialData.csvHeaders.business_date',
  'app.kuaizhizao.initialData.csvHeaders.receivable_amount',
  'app.kuaizhizao.initialData.csvHeaders.payable_amount',
  'app.kuaizhizao.initialData.csvHeaders.received_amount',
  'app.kuaizhizao.initialData.csvHeaders.paid_amount',
  'app.kuaizhizao.initialData.csvHeaders.due_date',
  'app.kuaizhizao.initialData.csvHeaders.invoice_number',
];

function downloadCsvTemplate(headers: string[], filename: string) {
  const line = headers.map((h) => `"${String(h).replace(/"/g, '""')}"`).join(',');
  const blob = new Blob([`\uFEFF${line}\n`], { type: 'text/csv;charset=utf-8;' });

  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

type ImportErr = { row: number; error: string };

const InitialDataImportPage: React.FC = () => {
  const { t, i18n } = useTranslation();
  const { message: messageApi } = App.useApp();
  const { Text, Paragraph } = Typography;

  const [snapshotTime, setSnapshotTime] = useState<Dayjs | null>(null);
  const [launchDate, setLaunchDate] = useState<Dayjs | null>(null);
  const [activeTab, setActiveTab] = useState<InitialDocumentStage>('inventory');
  const [importVisible, setImportVisible] = useState(false);
  const [wipImportVisible, setWipImportVisible] = useState(false);
  const [receivablesPayablesImportVisible, setReceivablesPayablesImportVisible] = useState(false);
  const [errorDrawerOpen, setErrorDrawerOpen] = useState(false);
  const [lastErrors, setLastErrors] = useState<ImportErr[]>([]);
  const [lastImportLabel, setLastImportLabel] = useState('');
  const [repostingId, setRepostingId] = useState<number | null>(null);

  /** 期初库存「重新过账」：只补未记入即时库存的行，已记行不重复加量 */
  const handleRepostInventory = useCallback(
    async (receiptId: number) => {
      setRepostingId(receiptId);
      try {
        const res = await repostInitialInventoryDocument(receiptId);
        if ((res?.posted_count ?? 0) > 0) {
          messageApi.success(
            t('app.kuaizhizao.initialData.repostSuccess', { count: res.posted_count }),
          );
        } else {
          messageApi.info(t('app.kuaizhizao.initialData.repostNoop'));
        }
        invActionRef.current?.reload?.();
      } catch (error: unknown) {
        const err = error as { response?: { data?: { detail?: string } }; message?: string };
        messageApi.error(
          err?.response?.data?.detail || err?.message || t('app.kuaizhizao.initialData.repostFailed'),
        );
      } finally {
        setRepostingId(null);
      }
    },
    [messageApi, t],
  );

  const invActionRef = useRef<any>(null);
  const wipActionRef = useRef<any>(null);
  const arActionRef = useRef<any>(null);

  const invHeaders = useMemo(
    () => INV_HEADER_KEYS.map((k) => t(k)).filter(Boolean),
    [i18n.language, t],
  );

  const wipHeaders = useMemo(
    () => WIP_HEADER_KEYS.map((k) => t(k)).filter(Boolean),
    [i18n.language, t],
  );

  const arHeaders = useMemo(
    () => AR_HEADER_KEYS.map((k) => t(k)).filter(Boolean),
    [i18n.language, t],
  );

  const arExample = useMemo(
    () => [
      t('app.kuaizhizao.initialData.csvExample.ar.type'),
      'CUS001',
      '',
      t('app.kuaizhizao.initialData.csvExample.ar.source_type'),
      'SO001',
      '2026-01-10',
      '10000.00',
      '',
      '0',
      '',
      '2026-02-10',
      'INV001',
    ],
    [i18n.language, t],
  );

  /** 与后端 initial_data_service 类型校验一致：应收/应付（及 AR/AP 等同义） */
  const arImportColumnOptions = useMemo(
    () => [
      ['应收', '应付', 'AR', 'AP', 'RECEIVABLE', 'PAYABLE'],
      undefined,
      undefined,
      undefined,
      undefined,
      undefined,
      undefined,
      undefined,
      undefined,
      undefined,
      undefined,
      undefined,
    ],
    [],
  );

  const snapshotIso = useCallback(
    () => (snapshotTime ? snapshotTime.format('YYYY-MM-DD HH:mm:ss') : undefined),
    [snapshotTime]
  );

  const persistSnapshot = useCallback(async (d: Dayjs | null) => {
    if (!d) return;
    try {
      await patchWizardCountdown({ snapshot_time: d.format('YYYY-MM-DD HH:mm:ss') });
    } catch {
      /* 静默：无倒计时权限或网络问题时仍可本地继续 */
    }
  }, []);

  /** 计划上线日选择即保存；保存为所选日期当天 23:59 */
  const persistLaunchDate = useCallback(async (d: Dayjs | null) => {
    setLaunchDate(d);
    if (!d) return;
    try {
      await createOrUpdateCountdown(
        d.hour(23).minute(59).second(0).format('YYYY-MM-DD HH:mm:ss')
      );
      messageApi.success(t('app.kuaizhizao.initialData.launchDateSaved'));
    } catch (e: any) {
      messageApi.error(e?.message || t('app.kuaizhizao.initialData.launchDateSaveFailed'));
    }
  }, [messageApi, t]);

  const loadCountdown = useCallback(async () => {
    try {
      const data = await getCountdown();
      if (!data) {
        setSnapshotTime(dayjs().subtract(1, 'day').hour(23).minute(59).second(0));
        return;
      }
      if (data.launch_date) setLaunchDate(dayjs(data.launch_date));
      if (data.snapshot_time) {
        setSnapshotTime(dayjs(data.snapshot_time));
      } else {
        setSnapshotTime(dayjs().subtract(1, 'day').hour(23).minute(59).second(0));
      }
    } catch (e) {
      console.error(e);
    }
  }, []);

  React.useEffect(() => {
    loadCountdown();
  }, [loadCountdown]);

  React.useEffect(() => {
    if (!snapshotTime) return;
    const h = window.setTimeout(() => {
      persistSnapshot(snapshotTime);
    }, 600);
    return () => window.clearTimeout(h);
  }, [snapshotTime, persistSnapshot]);

  const showImportErrors = (label: string, result: InitialInventoryImportResponse) => {
    const errs = (result.errors || []) as ImportErr[];
    if (errs.length > 0) {
      setLastImportLabel(label);
      setLastErrors(errs);
      setErrorDrawerOpen(true);
    }
  };

  const runInitialMatrixImport = async (
    data: any[][],
    title: string,
    importChunk: (matrix: any[][]) => Promise<InitialInventoryImportResponse>,
  ): Promise<InitialInventoryImportResponse | null> => {
    try {
      const result = await importExcelMatrixInChunks({
        data,
        hasExampleRow: true,
        title,
        importChunk,
      });
      return {
        success_count: result.success_count,
        failure_count: result.failure_count,
        errors: result.errors,
        total: result.total,
      };
    } catch (error: any) {
      messageApi.error(error.message || t('app.kuaizhizao.initialData.importFailed'));
      return null;
    }
  };

  const reportImportResult = (
    label: string,
    okKey: string,
    result: InitialInventoryImportResponse,
  ): boolean => {
    showImportErrors(label, result);
    if (result.failure_count === 0 && result.success_count > 0) {
      messageApi.success(t(okKey, { n: result.success_count }));
      return true;
    }
    if (result.failure_count > 0) {
      messageApi.warning(
        t('app.kuaizhizao.initialData.importPartial', {
          ok: result.success_count,
          bad: result.failure_count,
        })
      );
    }
    return false;
  };

  const handleImportReceivablesPayables = async (data: any[][]) => {
    const snap = snapshotIso();
    const result = await runInitialMatrixImport(
      data,
      t('app.kuaizhizao.initialData.importArTitle'),
      (matrix) => importInitialReceivablesPayables(matrix, snap),
    );
    if (!result) return;
    const ok = reportImportResult(
      t('app.kuaizhizao.initialData.importArTitle'),
      'app.kuaizhizao.initialData.importArOk',
      result,
    );
    if (ok) {
      setReceivablesPayablesImportVisible(false);
      arActionRef.current?.reload();
      await patchWizardCountdown({ stage: 'receivables_payables', stage_status: 'completed' });
    }
  };

  const handleImportWIP = async (data: any[][]) => {
    const snap = snapshotIso();
    const result = await runInitialMatrixImport(
      data,
      t('app.kuaizhizao.initialData.importWipTitle'),
      (matrix) => importInitialWIP(matrix, snap),
    );
    if (!result) return;
    const ok = reportImportResult(
      t('app.kuaizhizao.initialData.importWipTitle'),
      'app.kuaizhizao.initialData.importWipOk',
      result,
    );
    if (ok) {
      setWipImportVisible(false);
      wipActionRef.current?.reload();
      await patchWizardCountdown({ stage: 'wip', stage_status: 'completed' });
    }
  };

  const handleImportInventory = async (data: any[][]) => {
    const snap = snapshotIso();
    const result = await runInitialMatrixImport(
      data,
      t('app.kuaizhizao.initialData.importInvTitle'),
      (matrix) => importInitialInventory(matrix, snap),
    );
    if (!result) return;
    const ok = reportImportResult(
      t('app.kuaizhizao.initialData.importInvTitle'),
      'app.kuaizhizao.initialData.importInvOk',
      result,
    );
    if (ok) {
      setImportVisible(false);
      invActionRef.current?.reload();
      await patchWizardCountdown({ stage: 'inventory', stage_status: 'completed' });
    }
  };

  const copyErrors = () => {
    const text = lastErrors.map((e) => `${e.row}\t${e.error}`).join('\n');
    navigator.clipboard.writeText(text).then(
      () => messageApi.success(t('common.copySuccess')),
      () => messageApi.error(t('common.copyFailed'))
    );
  };

  const downloadErrorsCsv = () => {
    const headers = [t('app.kuaizhizao.initialData.colRow'), t('app.kuaizhizao.initialData.colError')];
    const lines = [
      headers.join(','),
      ...lastErrors.map((e) => `${e.row},"${String(e.error).replace(/"/g, '""')}"`),
    ];
    const blob = new Blob([`\uFEFF${lines.join('\n')}`], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = t('app.kuaizhizao.initialData.errorCsvFileName', { ts: formatDateTime(dayjs(), 'YYYYMMDD-HHmm') });
    a.click();
    URL.revokeObjectURL(url);
  };

  const makeListRequest = useCallback(
    (stage: InitialDocumentStage) =>
      async (
        params: any,
        _sort: any,
        _filter: any,
        searchFormValues?: Record<string, any>,
      ) => {
        try {
          const res = await listInitialDocuments(
            stage,
            pickListSearchKeyword(searchFormValues),
            params.current || 1,
            params.pageSize || 20,
          );
          return { data: res.items || [], total: res.total || 0, success: true };
        } catch (error: any) {
          messageApi.error(error?.message || t('app.kuaizhizao.initialData.listLoadFailed'));
          return { data: [], total: 0, success: false };
        }
      },
    [messageApi, t],
  );

  const inventoryColumns = useMemo<ProColumns<InitialDocumentItem>[]>(
    () => [
      {
        title: t('app.kuaizhizao.initialData.colDocCode'),
        dataIndex: 'code',
        width: 200,
        search: false,
      },
      {
        title: t('app.kuaizhizao.initialData.colWarehouse'),
        dataIndex: 'warehouse_name',
        search: false,
      },
      {
        title: t('app.kuaizhizao.initialData.colQuantity'),
        dataIndex: 'total_quantity',
        width: 120,
        align: 'right',
        search: false,
      },
      {
        title: t('app.kuaizhizao.initialData.colAmount'),
        dataIndex: 'total_amount',
        width: 140,
        align: 'right',
        search: false,
      },
      {
        title: t('app.kuaizhizao.initialData.colReceiptTime'),
        dataIndex: 'receipt_time',
        width: 170,
        search: false,
      },
      {
        title: t('app.kuaizhizao.initialData.colStockPosted'),
        dataIndex: 'stock_posted',
        width: 150,
        search: false,
        render: (_, row) =>
          row.stock_posted ? (
            <MarkerTag color="success">
              {t('app.kuaizhizao.initialData.stockPosted')}
            </MarkerTag>
          ) : (
            <Space size={8}>
              <Tooltip title={t('app.kuaizhizao.initialData.stockPendingHint')}>
                <MarkerTag color="warning">
                  {t('app.kuaizhizao.initialData.stockPending', {
                    posted: row.posted_count ?? 0,
                    total: row.item_count ?? 0,
                  })}
                </MarkerTag>
              </Tooltip>
              <Button
                type="link"
                size="small"
                loading={repostingId === Number(row.id)}
                onClick={() => void handleRepostInventory(Number(row.id))}
              >
                {t('app.kuaizhizao.initialData.repostAction')}
              </Button>
            </Space>
          ),
      },
      {
        title: t('app.kuaizhizao.initialData.colStatus'),
        dataIndex: 'status',
        width: 90,
        search: false,
      },
    ],
    [handleRepostInventory, repostingId, t],
  );

  const wipColumns = useMemo<ProColumns<InitialDocumentItem>[]>(
    () => [
      {
        title: t('app.kuaizhizao.initialData.colDocCode'),
        dataIndex: 'code',
        width: 200,
        search: false,
      },
      {
        title: t('app.kuaizhizao.initialData.colDocName'),
        dataIndex: 'name',
        search: false,
      },
      {
        title: t('app.kuaizhizao.initialData.colQuantity'),
        dataIndex: 'quantity',
        width: 120,
        align: 'right',
        search: false,
      },
      {
        title: t('app.kuaizhizao.initialData.colWorkshop'),
        dataIndex: 'workshop_name',
        width: 140,
        search: false,
      },
      {
        title: t('app.kuaizhizao.initialData.colStartDate'),
        dataIndex: 'actual_start_date',
        width: 170,
        search: false,
      },
      {
        title: t('app.kuaizhizao.initialData.colStatus'),
        dataIndex: 'status',
        width: 90,
        search: false,
      },
    ],
    [t],
  );

  const arColumns = useMemo<ProColumns<InitialDocumentItem>[]>(
    () => [
      {
        title: t('app.kuaizhizao.initialData.colDocCode'),
        dataIndex: 'code',
        width: 200,
        search: false,
      },
      {
        title: t('app.kuaizhizao.initialData.colArType'),
        dataIndex: 'type',
        width: 90,
        search: false,
      },
      {
        title: t('app.kuaizhizao.initialData.colPartner'),
        dataIndex: 'partner_name',
        search: false,
      },
      {
        title: t('app.kuaizhizao.initialData.colAmount'),
        dataIndex: 'total_amount',
        width: 140,
        align: 'right',
        search: false,
      },
      {
        title: t('app.kuaizhizao.initialData.colRemaining'),
        dataIndex: 'remaining_amount',
        width: 140,
        align: 'right',
        search: false,
      },
      {
        title: t('app.kuaizhizao.initialData.colBusinessDate'),
        dataIndex: 'business_date',
        width: 130,
        search: false,
      },
      {
        title: t('app.kuaizhizao.initialData.colStatus'),
        dataIndex: 'status',
        width: 90,
        search: false,
      },
    ],
    [t],
  );

  const importButton = (
    labelKey: string,
    onClick: () => void,
    headers: string[],
    templateNameKey: string,
  ) => (
    <Space wrap>
      <Button type="primary" icon={<ImportOutlined />} onClick={onClick}>
        {t(labelKey)}
      </Button>
      <Button
        icon={<DownloadOutlined />}
        onClick={() => downloadCsvTemplate(headers, t(templateNameKey))}
      >
        {t('app.kuaizhizao.initialData.downloadTemplate')}
      </Button>
    </Space>
  );

  return (
    <ListPageTemplate>
      <style>{`
        .initial-data-row-stock-pending td.ant-table-cell {
          background: var(--ant-color-warning-bg) !important;
        }
      `}</style>
      <Card style={{ marginBottom: PAGE_SPACING.CONTENT_BOTTOM }} styles={{ body: { padding: 24 } }}>
        <Space orientation="vertical" size={12} style={{ width: '100%' }}>
          <Paragraph type="secondary" style={{ marginBottom: 0 }}>
            {t('app.kuaizhizao.initialData.listIntro')}
          </Paragraph>
          <Space wrap align="center" size={16}>
            <Space size={8} align="center">
              <Text strong>{t('app.kuaizhizao.initialData.snapshotTitle')}</Text>
              <Tooltip
                title={
                  <span style={{ whiteSpace: 'pre-wrap' }}>
                    {t('app.kuaizhizao.initialData.snapshotAdvancedBody')}
                  </span>
                }
              >
                <QuestionCircleOutlined style={{ color: 'var(--ant-color-text-tertiary)' }} />
              </Tooltip>
              <DatePicker
                showTime
                size="medium"
                format="YYYY-MM-DD HH:mm:ss"
                placeholder={t('app.kuaizhizao.initialData.snapshotPlaceholder')}
                value={snapshotTime}
                onChange={(d) => setSnapshotTime(d)}
                style={{ width: 220, maxWidth: '100%' }}
              />
            </Space>
            <Space size={8} align="center">
              <Text strong>{t('app.kuaizhizao.initialData.launchDateTitle')}</Text>
              <DatePicker
                size="medium"
                format="YYYY-MM-DD"
                placeholder={t('app.kuaizhizao.initialData.launchDatePlaceholder')}
                value={launchDate}
                onChange={persistLaunchDate}
                style={{ width: 160, maxWidth: '100%' }}
              />
            </Space>
          </Space>
        </Space>
      </Card>

      <Card styles={{ body: { padding: '0 24px 24px' } }}>
        <Tabs
          activeKey={activeTab}
          onChange={(k) => setActiveTab(k as InitialDocumentStage)}
          items={[
            {
              key: 'inventory',
              label: t('app.kuaizhizao.initialData.stepInventory'),
              children: (
                <UniTable<InitialDocumentItem>
                  size="small"
                  actionRef={invActionRef}
                  columns={inventoryColumns}
                  request={makeListRequest('inventory')}
                  rowKey="id"
                  rowClassName={(row) =>
                    row.stock_posted ? '' : 'initial-data-row-stock-pending'
                  }
                  columnPersistenceId="apps.kuaizhizao.pages.warehouse-management.initial-data-inv-v1"
                  fuzzySearchPlaceholder={t('app.kuaizhizao.initialData.searchPlaceholder')}
                  headerActions={importButton(
                    'app.kuaizhizao.initialData.importInvTitle',
                    () => setImportVisible(true),
                    invHeaders,
                    'app.kuaizhizao.initialData.inventoryTemplateFileName',
                  )}
                  pagination={{ defaultPageSize: 20, showSizeChanger: true }}
                  search={false}
                />
              ),
            },
            {
              key: 'wip',
              label: t('app.kuaizhizao.initialData.stepWip'),
              children: (
                <UniTable<InitialDocumentItem>
                  size="small"
                  actionRef={wipActionRef}
                  columns={wipColumns}
                  request={makeListRequest('wip')}
                  rowKey="id"
                  columnPersistenceId="apps.kuaizhizao.pages.warehouse-management.initial-data-wip-v1"
                  fuzzySearchPlaceholder={t('app.kuaizhizao.initialData.searchPlaceholder')}
                  headerActions={importButton(
                    'app.kuaizhizao.initialData.importWipTitle',
                    () => setWipImportVisible(true),
                    wipHeaders,
                    'app.kuaizhizao.initialData.wipTemplateFileName',
                  )}
                  pagination={{ defaultPageSize: 20, showSizeChanger: true }}
                  search={false}
                />
              ),
            },
            {
              key: 'receivables_payables',
              label: t('app.kuaizhizao.initialData.stepAr'),
              children: (
                <UniTable<InitialDocumentItem>
                  size="small"
                  actionRef={arActionRef}
                  columns={arColumns}
                  request={makeListRequest('receivables_payables')}
                  rowKey="id"
                  columnPersistenceId="apps.kuaizhizao.pages.warehouse-management.initial-data-ar-v1"
                  fuzzySearchPlaceholder={t('app.kuaizhizao.initialData.searchPlaceholder')}
                  headerActions={importButton(
                    'app.kuaizhizao.initialData.importArTitle',
                    () => setReceivablesPayablesImportVisible(true),
                    arHeaders,
                    'app.kuaizhizao.initialData.arapTemplateFileName',
                  )}
                  pagination={{ defaultPageSize: 20, showSizeChanger: true }}
                  search={false}
                />
              ),
            },
          ]}
        />
      </Card>

      {(importVisible || wipImportVisible || receivablesPayablesImportVisible) && (
        <Suspense fallback={null}>
          {importVisible && (
            <LazyUniImport
              visible={importVisible}
              onCancel={() => setImportVisible(false)}
              onConfirm={handleImportInventory}
              title={t('app.kuaizhizao.initialData.importInvTitle')}
              headers={invHeaders}
              exampleRow={INV_EXAMPLE}
            />
          )}
          {wipImportVisible && (
            <LazyUniImport
              visible={wipImportVisible}
              onCancel={() => setWipImportVisible(false)}
              onConfirm={handleImportWIP}
              title={t('app.kuaizhizao.initialData.importWipTitle')}
              headers={wipHeaders}
              exampleRow={WIP_EXAMPLE}
            />
          )}
          {receivablesPayablesImportVisible && (
            <LazyUniImport
              visible={receivablesPayablesImportVisible}
              onCancel={() => setReceivablesPayablesImportVisible(false)}
              onConfirm={handleImportReceivablesPayables}
              title={t('app.kuaizhizao.initialData.importArTitle')}
              headers={arHeaders}
              exampleRow={arExample}
              columnOptions={arImportColumnOptions}
            />
          )}
        </Suspense>
      )}

      <Drawer
        title={`${lastImportLabel} — ${t('app.kuaizhizao.initialData.errorDrawerTitle')}`}
        size={560}
        open={errorDrawerOpen}
        onClose={() => setErrorDrawerOpen(false)}
        extra={
          <Space>
            <Button onClick={copyErrors}>{t('app.kuaizhizao.initialData.copyErrors')}</Button>
            <Button type="primary" onClick={downloadErrorsCsv}>
              {t('app.kuaizhizao.initialData.downloadErrors')}
            </Button>
          </Space>
        }
      >
        <Table
          size="small"
          pagination={{ pageSize: 20 }}
          rowKey={(r) => `${r.row}-${r.error}`}
          dataSource={lastErrors}
          columns={[
            { title: t('app.kuaizhizao.initialData.colRow'), dataIndex: 'row', width: 72 },
            { title: t('app.kuaizhizao.initialData.colError'), dataIndex: 'error' },
          ]}
        />
      </Drawer>
    </ListPageTemplate>
  );
};

export default InitialDataImportPage;

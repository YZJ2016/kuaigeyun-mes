import React, { lazy, Suspense, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import {
  App,
  Button,
  Descriptions,
  Result,
  Space,
  Spin,
  Table,
  Tabs,
  Typography,
  type TableProps,
} from 'antd';
import { ArrowLeftOutlined } from '@ant-design/icons';
import { useLocation, useNavigate, useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useLinkedDocumentDetail } from '../../../../../components/linked-document-detail';
import {
  openDocumentDetail,
  SALES_ORDER_LIST_PATH,
} from '../../../../../components/linked-document-detail/documentDetailTab';
import {
  DetailDrawerInlineFullChain,
  DOCUMENT_DETAIL_PAGE_TITLE_STYLE,
  DocumentDetailPageLayout,
} from '../../../../../components/layout-templates';
import type { TraceBriefDocument } from '../../../../../components/layout-templates';
import { AmountDisplay } from '../../../../../components/permission';
import { DocumentTrackingTimelineBody } from '../../../../../components/document-tracking-panel';
import { ThemedSegmented } from '../../../../../components/themed-segmented';
import { useLeaveFormTab } from '../../../../../components/uni-tabs/navigateClosingTab';
import { useAuditRequired } from '../../../../../hooks/useAuditRequired';
import { useCustomFieldsForList } from '../../../../../hooks/useCustomFieldsForList';
import {
  salesOrderCapabilityReasonMessage,
  useSalesOrderCapabilities,
} from '../../../../../hooks/useDocumentCapabilities';
import { useResourcePermissions } from '../../../../../hooks/useResourcePermissions';
import { useToolbarSyncPushFlags } from '../../../../../hooks/useToolbarSyncPushFlags';
import { useDetailDrawerFeatures } from '../../../../../hooks/useDetailDrawerFeatures';
import { formatBusinessDateOnly, formatDateTimeBySiteSetting, formatQuantity } from '../../../../../utils/format';
import { getOrderChangeLifecycle } from '../../../utils/orderChangeLifecycle';
import { renderDocumentAmountDisplay } from '../../../utils/documentFieldDisplay';
import { KUAIZHIZAO_SALES_ORDER_FIELD_RESOURCE as SO } from '../../../constants/fieldPermissionResources';
import { resolveSalesOrderDisplayTotalAmount } from '../../../utils/documentLineAmounts';
import { resolveDocumentCurrencyInputPrefix } from '../../../utils/documentCurrencyDisplay';
import { getMaterialLineWarehouseStock } from '../../../services/material-line-stock';
import {
  deleteSalesOrder,
  getSalesOrder,
  getSalesOrderFundContext,
  getSalesOrderMaterialContext,
  patchSalesOrderAttachments,
  type SalesOrder,
  type SalesOrderFundContext,
  type SalesOrderMaterialContext,
} from '../../../services/sales-order';
import { translateWorkOrderLifecycleStatus } from '../../../utils/workOrderLifecycle';
import { listSalesOrderChangesByOrder, type SalesOrderChange } from '../../../services/sales-order-change';
import type { DocumentAttachmentFile } from '../../../utils/documentAttachments';
import { ListUniLifecycleCell } from '../shared/ListUniLifecycleCell';
import { formatSalesInvoiceTypeZh } from '../../../../kuaicaiwu/utils/salesInvoiceUi';
import {
  buildReceivableStatusEnum,
  buildUnifiedInvoiceStatusEnum,
  buildVoucherStatusEnum,
} from '../../../../kuaicaiwu/utils/financeSharedOptions';
import { SalesOrderDetailActions } from './components/SalesOrderDetailActions';
import { SalesOrderStaffComments } from './components/SalesOrderStaffComments';
import {
  SalesOrderDetailBasicPane,
  SalesOrderDetailCollaborationPane,
  SalesOrderDetailLinesPane,
  SalesOrderDetailPeoplePane,
  SalesOrderDetailProvider,
  useSalesOrderDetailContext,
} from './components/SalesOrderDetailBody';

const LazyDocumentAttachmentCenterPane = lazy(() =>
  import('../../../components/DocumentAttachmentCenterPane').then((m) => ({
    default: m.DocumentAttachmentCenterPane,
  })),
);

const CUSTOM_FIELD_TABLE = 'apps_kuaizhizao_sales_orders';
function fundEnumText(
  table: object,
  value: string | null | undefined,
): string {
  const key = (value || '').trim();
  if (!key) return '';
  const hit = (table as Record<string, { text?: string } | undefined>)[key];
  return hit?.text || key;
}

function receiptSettlementLabel(t: (key: string) => string, value: string | null | undefined): string {
  if (value === 'prepayment') return t('app.kuaicaiwu.receipt.settlementType.prepayment');
  if (value === 'refund') return t('app.kuaicaiwu.receipt.settlementType.refund');
  if (value === 'normal') return t('app.kuaicaiwu.receipt.settlementType.normal');
  return value || '';
}

function fundAmount(value: number | string | null | undefined): number {
  const amount = Number(value);
  return Number.isFinite(amount) ? amount : 0;
}

function errorText(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback;
}

/** 与基本信息明细表相同：表头相对当前标签页内容区吸顶。 */
function DetailLineStickyTable<RecordType extends object>(props: TableProps<RecordType>) {
  const anchorRef = useRef<HTMLDivElement>(null);
  const [scrollParent, setScrollParent] = useState<HTMLElement | null>(null);
  const [xFit, setXFit] = useState(false);

  useLayoutEffect(() => {
    const root = anchorRef.current;
    if (!root) return;
    const pane = root.closest('.ant-tabs-tabpane');
    setScrollParent(pane instanceof HTMLElement ? pane : null);

    const measure = () => {
      const port =
        root.querySelector<HTMLElement>('.ant-table-body') ??
        root.querySelector<HTMLElement>('.ant-table-content');
      if (!port) return;
      // rc-table 的 min-width:100% 会让未超宽的表比滚动口多 1px，从而画出横条。
      const fits = port.scrollWidth - port.clientWidth <= 1;
      setXFit((prev) => (prev === fits ? prev : fits));
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(root);
    return () => observer.disconnect();
  });

  return (
    <div
      className={xFit ? 'document-detail-line-scroll document-detail-line-x-fit' : 'document-detail-line-scroll'}
      ref={anchorRef}
    >
      <Table<RecordType>
        {...props}
        size="small"
        pagination={false}
        scroll={{ x: 'max-content' }}
        className="document-detail-line-table"
        sticky={
          scrollParent
            ? { offsetHeader: 0, getContainer: () => scrollParent }
            : false
        }
      />
    </div>
  );
}

function displayTotal(order: SalesOrder): number {
  return resolveSalesOrderDisplayTotalAmount({
    total_amount: order.total_amount,
    price_type: order.price_type,
    discount_amount: order.discount_amount,
    fee_details: order.fee_details,
    items: order.items as Array<Record<string, unknown>> | null | undefined,
  });
}

function syncAtOf(order: SalesOrder): unknown {
  const raw = order as unknown as Record<string, unknown>;
  return raw.external_sync_at ?? raw.externalSyncAt;
}

function SalesOrderTraceOpenButton({ doc }: { doc: TraceBriefDocument }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const linked = useLinkedDocumentDetail();
  return (
    <Button
      type="primary"
      size="small"
      onClick={() =>
        openDocumentDetail(
          navigate,
          linked.openLinkedDocumentDetail,
          doc.document_type,
          doc.document_id,
        )
      }
    >
      {t('app.kuaizhizao.salesOrder.detailPage.openRelated')}
    </Button>
  );
}

function SalesOrderDetailView({
  onOrderChange,
  onReload,
}: {
  onOrderChange: (order: SalesOrder) => void;
  onReload: () => void;
}) {
  const { t } = useTranslation();
  const { message: messageApi } = App.useApp();
  const navigate = useNavigate();
  const location = useLocation();
  const leaveToList = useLeaveFormTab(SALES_ORDER_LIST_PATH);
  const linked = useLinkedDocumentDetail();
  const { order, tracking, handlePrintSalesOrder } = useSalesOrderDetailContext();
  const { fullChainEnabled, fullChainShowCreatedAt, operationLogEnabled } = useDetailDrawerFeatures();
  const salesOrderPerms = useResourcePermissions('kuaizhizao:sales-order');
  const changePerms = useResourcePermissions('kuaizhizao:sales-order-change');
  const gates = useSalesOrderCapabilities(order, salesOrderPerms, t);
  const syncFlags = useToolbarSyncPushFlags('sales');
  const [activeTab, setActiveTab] = useState('basic');

  useEffect(() => {
    if (!fullChainEnabled && activeTab === 'chain') {
      setActiveTab('basic');
    }
  }, [activeTab, fullChainEnabled]);
  const [stockView, setStockView] = useState<'lines' | 'warehouses'>('lines');
  const [changes, setChanges] = useState<SalesOrderChange[]>([]);
  const [changesLoading, setChangesLoading] = useState(false);
  const [fundContext, setFundContext] = useState<SalesOrderFundContext | null>(null);
  const [fundLoading, setFundLoading] = useState(false);
  const [fundError, setFundError] = useState('');

  useEffect(() => {
    if (!changePerms.canRead || order.id == null) {
      setChanges([]);
      setChangesLoading(false);
      return;
    }
    let cancelled = false;
    setChangesLoading(true);
    void listSalesOrderChangesByOrder(order.id)
      .then((rows) => {
        if (!cancelled) setChanges(rows);
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setChanges([]);
          messageApi.error(errorText(error, t('app.kuaizhizao.salesOrder.detailPage.changeLoadFailed')));
        }
      })
      .finally(() => {
        if (!cancelled) setChangesLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [changePerms.canRead, messageApi, order.id, t]);

  useEffect(() => {
    if (!order.order_code) return;
    const tabKey = location.pathname + location.search;
    window.dispatchEvent(
      new CustomEvent('riveredge:update-tab-title', {
        detail: { key: tabKey, title: order.order_code },
      }),
    );
  }, [order.order_code, location.pathname, location.search]);

  const moneyPrefix = resolveDocumentCurrencyInputPrefix(order.currency_code);

  useEffect(() => {
    if (activeTab !== 'fund' || order.id == null) return;
    let cancelled = false;
    setFundLoading(true);
    setFundError('');
    void getSalesOrderFundContext(order.id)
      .then((data) => {
        if (!cancelled) setFundContext(data);
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setFundContext(null);
          setFundError(errorText(error, t('app.kuaizhizao.salesOrder.detailPage.fundContextFailed')));
        }
      })
      .finally(() => {
        if (!cancelled) setFundLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [activeTab, order.id, t]);

  const materialLines = useMemo(() => {
    return (order.items ?? []).map((item, index) => {
      const materialId = Number(item.material_id);
      return {
        key: String(item.id ?? item.uuid ?? index),
        lineNo: item.line_no,
        materialId: Number.isFinite(materialId) && materialId > 0 ? materialId : 0,
        code: item.material_code ?? '',
        name: item.material_name ?? '',
        spec: (item.material_spec ?? '').trim(),
        unit: (item.material_unit ?? '').trim(),
        quantity: item.required_quantity,
        delivered: item.delivered_quantity,
        remaining: item.remaining_quantity,
        deliveryDate: item.delivery_date,
        deliveryStatus: item.delivery_status,
        partnerCode: item.partner_material_code,
        partnerName: item.partner_material_name,
        customerOrderNo: item.customer_order_no,
      };
    });
  }, [order.items]);

  const materialIdsKey = useMemo(() => {
    const ids = new Set<number>();
    for (const row of materialLines) {
      if (row.materialId > 0) ids.add(row.materialId);
    }
    return [...ids].sort((a, b) => a - b).join(',');
  }, [materialLines]);

  const [stockByMaterial, setStockByMaterial] = useState<
    Record<number, Array<{ warehouse_name: string; quantity: number }>>
  >({});
  const [availableByMaterial, setAvailableByMaterial] = useState<Record<number, number>>({});
  const [stockLoading, setStockLoading] = useState(false);
  const [stockError, setStockError] = useState('');
  const [materialContext, setMaterialContext] = useState<SalesOrderMaterialContext | null>(null);
  const [contextLoading, setContextLoading] = useState(false);
  const [contextError, setContextError] = useState('');

  useEffect(() => {
    const ids = materialIdsKey
      .split(',')
      .filter(Boolean)
      .map((value) => Number(value))
      .filter((id) => Number.isFinite(id) && id > 0);
    if (!ids.length) {
      setStockByMaterial({});
      setAvailableByMaterial({});
      setStockError('');
      setStockLoading(false);
      return;
    }
    let cancelled = false;
    setStockLoading(true);
    setStockError('');
    void getMaterialLineWarehouseStock(ids)
      .then((res) => {
        if (cancelled) return;
        const next: Record<number, Array<{ warehouse_name: string; quantity: number }>> = {};
        for (const id of ids) {
          const raw = res.by_material?.[String(id)] ?? [];
          next[id] = raw.map((line) => ({
            warehouse_name: String(line.warehouse_name ?? '').trim(),
            quantity: Number(line.quantity) || 0,
          }));
        }
        const available: Record<number, number> = {};
        for (const id of ids) {
          const value = res.available_by_material?.[String(id)];
          if (typeof value === 'number' && Number.isFinite(value)) available[id] = value;
        }
        setStockByMaterial(next);
        setAvailableByMaterial(available);
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        setStockByMaterial({});
        setAvailableByMaterial({});
        setStockError(errorText(error, t('app.kuaizhizao.salesOrder.detailPage.warehouseLoadFailed')));
      })
      .finally(() => {
        if (!cancelled) setStockLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [materialIdsKey, t]);

  useEffect(() => {
    if (order.id == null) return;
    let cancelled = false;
    setContextLoading(true);
    setContextError('');
    void getSalesOrderMaterialContext(order.id)
      .then((res) => {
        if (!cancelled) setMaterialContext(res);
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        setMaterialContext(null);
        setContextError(errorText(error, t('app.kuaizhizao.salesOrder.detailPage.materialContextFailed')));
      })
      .finally(() => {
        if (!cancelled) setContextLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [order.id, t]);

  const warehouseRows = useMemo(() => {
    const identity = new Map<number, { code: string; name: string; spec: string }>();
    for (const row of materialLines) {
      if (row.materialId > 0 && !identity.has(row.materialId)) {
        identity.set(row.materialId, { code: row.code, name: row.name, spec: row.spec });
      }
    }
    const rows: Array<{
      key: string;
      code: string;
      name: string;
      spec: string;
      warehouse: string;
      quantity: number;
    }> = [];
    for (const [idText, lines] of Object.entries(stockByMaterial)) {
      const materialId = Number(idText);
      const ident = identity.get(materialId);
      lines.forEach((line, index) => {
        rows.push({
          key: `${materialId}-${index}`,
          code: ident?.code ?? '',
          name: ident?.name ?? '',
          spec: ident?.spec ?? '',
          warehouse: line.warehouse_name,
          quantity: line.quantity,
        });
      });
    }
    return rows;
  }, [materialLines, stockByMaterial]);

  const attachmentCap = order.capabilities?.update_attachments;
  const canUploadAttachments = salesOrderPerms.canUpdate && attachmentCap?.allowed === true;

  const openRelated = (row: { type: string; id: number }) => {
    openDocumentDetail(navigate, linked.openLinkedDocumentDetail, row.type, row.id);
  };

  const removeOrder = async () => {
    if (order.id == null) return;
    try {
      await deleteSalesOrder(order.id);
      messageApi.success(t('common.deleteSuccess'));
      leaveToList();
    } catch (error: unknown) {
      messageApi.error(errorText(error, t('common.deleteFailed')));
    }
  };

  const openFundDoc = (kind: 'receivable' | 'sales_invoice' | 'receipt', id: number) => {
    if (kind === 'receivable') {
      navigate(`/apps/kuaicaiwu/finance-management/receivables/${id}`);
      return;
    }
    if (kind === 'sales_invoice') {
      navigate(`/apps/kuaicaiwu/finance-management/sales-invoices/${id}`);
      return;
    }
    navigate('/apps/kuaicaiwu/finance-management/receipts', { state: { openReceiptId: id } });
  };

  const fundCodeLink = (kind: 'receivable' | 'sales_invoice' | 'receipt', id: number, code: string) => (
    <Button type="link" size="small" style={{ padding: 0 }} onClick={() => openFundDoc(kind, id)}>
      {code}
    </Button>
  );

  const moneyCell = (value: number | string) => (
    <AmountDisplay resource={SO} fieldName="amount" value={fundAmount(value)} prefix={moneyPrefix} />
  );

  const docCodeLink = (type: string, id: number, code: string) => (
    <Button
      type="link"
      size="small"
      style={{ padding: 0 }}
      onClick={() => openRelated({ type, id })}
    >
      {code}
    </Button>
  );

  const tabItems = [
    {
      key: 'basic',
      label: t('app.kuaizhizao.salesOrder.detailPage.tabBasic'),
      children: (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <SalesOrderDetailBasicPane />
          <div className="document-detail-line-scroll">
            <SalesOrderDetailLinesPane showTitle />
          </div>
        </div>
      ),
    },
    {
      key: 'lines',
      label: t('app.kuaizhizao.salesOrder.detailPage.tabLines'),
      children:
        activeTab === 'lines' ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <div>
              <ThemedSegmented
                size="medium"
                value={stockView}
                onChange={(value) => setStockView(value as 'lines' | 'warehouses')}
                options={[
                  { label: t('app.kuaizhizao.salesOrder.detailPage.stockSection'), value: 'lines' },
                  { label: t('app.kuaizhizao.salesOrder.detailPage.warehouseSection'), value: 'warehouses' },
                ]}
              />
              <div style={{ marginTop: 8 }}>
                {stockView === 'lines' ? (
                <DetailLineStickyTable
                  className="document-detail-line-table"
                  size="small"
                  pagination={false}
                  rowKey="key"
                  dataSource={materialLines}
                  locale={{ emptyText: t('app.kuaizhizao.salesOrder.detailPage.noMaterials') }}
                  scroll={{ x: 'max-content' }}
                  columns={[
                    {
                      title: t('app.kuaizhizao.salesOrder.materialCode'),
                      dataIndex: 'code',
                      width: 140,
                      ellipsis: true,
                    },
                    {
                      title: t('app.kuaizhizao.salesOrder.materialName'),
                      dataIndex: 'name',
                      width: 180,
                      ellipsis: true,
                    },
                    {
                      title: t('app.kuaizhizao.salesOrder.materialSpec'),
                      dataIndex: 'spec',
                      width: 140,
                      ellipsis: true,
                    },
                    {
                      title: t('common.quantity'),
                      dataIndex: 'quantity',
                      width: 100,
                      align: 'right' as const,
                      render: (value: number | undefined) => formatQuantity(value ?? 0),
                    },
                    {
                      title: t('common.unit'),
                      dataIndex: 'unit',
                      width: 72,
                    },
                    {
                      title: t('app.kuaizhizao.salesOrder.deliveryDate'),
                      dataIndex: 'deliveryDate',
                      width: 120,
                      render: (value: string | undefined) => formatBusinessDateOnly(value, ''),
                    },
                    {
                      title: t('app.kuaizhizao.salesOrder.detailPage.colDeliveryStatus'),
                      dataIndex: 'deliveryStatus',
                      width: 96,
                    },
                    {
                      title: t('app.kuaizhizao.salesOrder.deliveredQty'),
                      dataIndex: 'delivered',
                      width: 100,
                      align: 'right' as const,
                      render: (value: number | undefined) => formatQuantity(value ?? 0),
                    },
                    {
                      title: t('app.kuaizhizao.salesOrder.remainingQty'),
                      dataIndex: 'remaining',
                      width: 100,
                      align: 'right' as const,
                      render: (value: number | undefined) => formatQuantity(value ?? 0),
                    },
                    {
                      title: t('app.kuaizhizao.productionException.col.availableQty'),
                      key: 'available',
                      width: 110,
                      align: 'right' as const,
                      render: (_: unknown, row: { materialId: number }) => {
                        if (!row.materialId) return '';
                        if (stockLoading) return t('app.kuaizhizao.documentDetail.stockLoading');
                        if (stockError) return '';
                        const value = availableByMaterial[row.materialId];
                        if (value == null) return '';
                        return formatQuantity(value);
                      },
                    },
                    {
                      title: t('app.kuaizhizao.documentDetail.warehouseStock'),
                      key: 'stock',
                      width: 120,
                      align: 'right' as const,
                      render: (_: unknown, row: { materialId: number }) => {
                        if (!row.materialId) return '';
                        if (stockLoading) return t('app.kuaizhizao.documentDetail.stockLoading');
                        const lines = stockByMaterial[row.materialId];
                        if (!lines) return '';
                        if (!lines.length) return t('app.kuaizhizao.documentDetail.stockEmpty');
                        const total = lines.reduce((sum, line) => sum + (Number(line.quantity) || 0), 0);
                        return formatQuantity(total);
                      },
                    },
                    {
                      title: t('app.kuaizhizao.salesOrder.customerOrderNo'),
                      dataIndex: 'customerOrderNo',
                      width: 140,
                      ellipsis: true,
                    },
                    {
                      title: t('app.master-data.priceBook.customerMaterialCode'),
                      dataIndex: 'partnerCode',
                      width: 140,
                      ellipsis: true,
                    },
                    {
                      title: t('app.master-data.priceBook.customerMaterialName'),
                      dataIndex: 'partnerName',
                      width: 160,
                      ellipsis: true,
                    },
                  ]}
                />
                ) : (
                <DetailLineStickyTable
                  className="document-detail-line-table"
                  size="small"
                  pagination={false}
                  loading={stockLoading}
                  rowKey="key"
                  dataSource={warehouseRows}
                  locale={{
                    emptyText: stockError || t('app.kuaizhizao.documentDetail.stockEmpty'),
                  }}
                  scroll={{ x: 'max-content' }}
                  columns={[
                    {
                      title: t('app.kuaizhizao.salesOrder.materialCode'),
                      dataIndex: 'code',
                      width: 140,
                      ellipsis: true,
                    },
                    {
                      title: t('app.kuaizhizao.salesOrder.materialName'),
                      dataIndex: 'name',
                      ellipsis: true,
                    },
                    {
                      title: t('app.kuaizhizao.salesOrder.materialSpec'),
                      dataIndex: 'spec',
                      width: 140,
                      ellipsis: true,
                    },
                    {
                      title: t('app.kuaizhizao.salesOrder.detailPage.colWarehouse'),
                      dataIndex: 'warehouse',
                      width: 160,
                      ellipsis: true,
                    },
                    {
                      title: t('app.kuaizhizao.documentDetail.warehouseStock'),
                      dataIndex: 'quantity',
                      width: 120,
                      align: 'right' as const,
                      render: (value: number) => formatQuantity(value),
                    },
                  ]}
                />
                )}
              </div>
            </div>
            <div className="document-detail-section-table">
              <div className="document-detail-line-caption">{t('app.kuaizhizao.salesOrder.detailPage.shipSection')}</div>
                <DetailLineStickyTable
                  loading={contextLoading}
                  rowKey={(row) => `${row.document_type}-${row.document_id}-${row.sales_order_item_id ?? 0}-${row.material_id ?? 0}`}
                  dataSource={materialContext?.shipments ?? []}
                  locale={{ emptyText: contextError || t('app.kuaizhizao.salesOrder.detailPage.noShipments') }}
                  columns={[
                    {
                      title: t('app.kuaizhizao.salesOrder.materialCode'),
                      dataIndex: 'material_code',
                      width: 140,
                      ellipsis: true,
                    },
                    {
                      title: t('app.kuaizhizao.salesOrder.materialName'),
                      dataIndex: 'material_name',
                      width: 180,
                      ellipsis: true,
                    },
                    {
                      title: t('app.kuaizhizao.salesOrder.detailPage.colDocType'),
                      dataIndex: 'document_type',
                      width: 120,
                      render: (type: string) => t(`components.documentTrackingPanel.docType.${type}`, { defaultValue: type }),
                    },
                    {
                      title: t('app.kuaizhizao.salesOrder.detailPage.colDocCode'),
                      dataIndex: 'document_code',
                      width: 160,
                      render: (code: string, row: { document_type: string; document_id: number }) =>
                        docCodeLink(row.document_type, row.document_id, code),
                    },
                    {
                      title: t('common.status'),
                      dataIndex: 'status',
                      width: 96,
                    },
                    {
                      title: t('app.kuaizhizao.salesOrder.detailPage.colShipDate'),
                      key: 'when',
                      width: 168,
                      render: (_: unknown, row: { planned_ship_date?: string | null; delivery_time?: string | null }) => {
                        if (row.delivery_time) return formatDateTimeBySiteSetting(row.delivery_time);
                        if (row.planned_ship_date) return formatBusinessDateOnly(row.planned_ship_date, '');
                        return '';
                      },
                    },
                    {
                      title: t('common.quantity'),
                      dataIndex: 'quantity',
                      width: 100,
                      align: 'right' as const,
                      render: (value: number) => formatQuantity(value),
                    },
                  ]}
                />
            </div>
            <div className="document-detail-section-table">
              <div className="document-detail-line-caption">{t('app.kuaizhizao.salesOrder.detailPage.productionProgressSection')}</div>
                <DetailLineStickyTable
                  loading={contextLoading}
                  rowKey="work_order_id"
                  dataSource={materialContext?.work_orders ?? []}
                  locale={{ emptyText: contextError || t('app.kuaizhizao.salesOrder.detailPage.noWorkOrders') }}
                  columns={[
                    {
                      title: t('app.kuaizhizao.salesOrder.materialCode'),
                      dataIndex: 'product_code',
                      width: 140,
                      ellipsis: true,
                    },
                    {
                      title: t('app.kuaizhizao.salesOrder.materialName'),
                      dataIndex: 'product_name',
                      width: 180,
                      ellipsis: true,
                    },
                    {
                      title: t('app.kuaizhizao.salesOrder.detailPage.colWorkOrder'),
                      dataIndex: 'work_order_code',
                      width: 160,
                      render: (code: string, row: { work_order_id: number }) =>
                        docCodeLink('work_order', row.work_order_id, code),
                    },
                    {
                      title: t('app.kuaizhizao.productionExecutionReports.colWorkOrderStatus'),
                      dataIndex: 'status',
                      width: 96,
                      render: (status: string) =>
                        status ? translateWorkOrderLifecycleStatus(t, status.toLowerCase()) : '',
                    },
                    {
                      title: t('app.kuaizhizao.salesOrder.detailPage.colPlannedEnd'),
                      dataIndex: 'planned_end_date',
                      width: 168,
                      render: (value: string | null | undefined) => (value ? formatDateTimeBySiteSetting(value) : ''),
                    },
                    {
                      title: t('app.kuaizhizao.salesOrder.detailPage.colPlanQty'),
                      dataIndex: 'quantity',
                      width: 100,
                      align: 'right' as const,
                      render: (value: number) => formatQuantity(value),
                    },
                    {
                      title: t('app.kuaizhizao.salesOrder.detailPage.colCompletedQty'),
                      dataIndex: 'completed_quantity',
                      width: 100,
                      align: 'right' as const,
                      render: (value: number) => formatQuantity(value),
                    },
                  ]}
                />
            </div>
            <div className="document-detail-section-table">
              <div className="document-detail-line-caption">{t('app.kuaizhizao.salesOrder.detailPage.qualityGateSection')}</div>
                <DetailLineStickyTable
                  loading={contextLoading}
                  rowKey={(row) => `${row.document_type}-${row.document_id}`}
                  dataSource={materialContext?.inspections ?? []}
                  locale={{ emptyText: contextError || t('app.kuaizhizao.salesOrder.detailPage.noInspections') }}
                  columns={[
                    {
                      title: t('app.kuaizhizao.salesOrder.materialCode'),
                      dataIndex: 'material_code',
                      width: 140,
                      ellipsis: true,
                    },
                    {
                      title: t('app.kuaizhizao.salesOrder.materialName'),
                      dataIndex: 'material_name',
                      width: 180,
                      ellipsis: true,
                    },
                    {
                      title: t('app.kuaizhizao.salesOrder.detailPage.colDocType'),
                      dataIndex: 'document_type',
                      width: 120,
                      render: (type: string) => t(`components.documentTrackingPanel.docType.${type}`, { defaultValue: type }),
                    },
                    {
                      title: t('app.kuaizhizao.salesOrder.detailPage.colDocCode'),
                      dataIndex: 'document_code',
                      width: 160,
                      render: (code: string, row: { document_type: string; document_id: number }) =>
                        row.document_type === 'process_inspection'
                          ? code
                          : docCodeLink(row.document_type, row.document_id, code),
                    },
                    {
                      title: t('app.kuaizhizao.salesOrder.detailPage.colInspectionResult'),
                      dataIndex: 'inspection_result',
                      width: 100,
                    },
                    {
                      title: t('common.status'),
                      dataIndex: 'status',
                      width: 96,
                    },
                    {
                      title: t('app.kuaizhizao.salesOrder.detailPage.colInspectionQty'),
                      dataIndex: 'inspection_quantity',
                      width: 100,
                      align: 'right' as const,
                      render: (value: number) => formatQuantity(value),
                    },
                    {
                      title: t('app.kuaizhizao.salesOrder.detailPage.colQualifiedQty'),
                      dataIndex: 'qualified_quantity',
                      width: 100,
                      align: 'right' as const,
                      render: (value: number) => formatQuantity(value),
                    },
                  ]}
                />
            </div>
          </div>
        ) : (
          <div style={{ minHeight: 120 }} />
        ),
    },
    {
      key: 'fund',
      label: t('app.kuaizhizao.salesOrder.detailPage.tabFund'),
      children:
        activeTab === 'fund' ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <Descriptions
            column={3}
            size="small"
            items={[
              {
                key: 'currency',
                label: t('app.kuaizhizao.quotation.form.currency'),
                children: order.currency_code,
              },
              {
                key: 'priceType',
                label: t('app.kuaizhizao.salesOrder.priceType'),
                children:
                  order.price_type === 'tax_inclusive'
                    ? t('app.kuaizhizao.salesOrder.taxInclusive')
                    : t('app.kuaizhizao.salesOrder.taxExclusive'),
              },
              {
                key: 'discount',
                label: t('app.kuaizhizao.salesOrder.discountAmount'),
                children: moneyCell(order.discount_amount ?? 0),
              },
              {
                key: 'fee',
                label: t('app.kuaizhizao.salesOrder.totalFeeAmount'),
                children: moneyCell(order.total_fee_amount ?? 0),
              },
              {
                key: 'total',
                label: t('app.kuaizhizao.salesOrder.totalAmountLabel'),
                children: moneyCell(displayTotal(order)),
              },
              {
                key: 'receivableTotal',
                label: t('app.kuaizhizao.salesOrder.detailPage.fundReceivableTotal'),
                children: fundContext ? moneyCell(fundContext.receivable_total) : '',
              },
              {
                key: 'receivedTotal',
                label: t('app.kuaizhizao.salesOrder.detailPage.fundReceivedTotal'),
                children: fundContext ? moneyCell(fundContext.received_total) : '',
              },
              {
                key: 'remainingTotal',
                label: t('app.kuaizhizao.salesOrder.detailPage.fundRemainingTotal'),
                children: fundContext ? moneyCell(fundContext.remaining_total) : '',
              },
              {
                key: 'invoicedTotal',
                label: t('app.kuaizhizao.salesOrder.detailPage.fundInvoicedTotal'),
                children: fundContext ? moneyCell(fundContext.invoiced_total) : '',
              },
            ]}
          />
          <div className="document-detail-section-table">
            <div className="document-detail-line-caption">{t('app.kuaizhizao.salesOrder.paymentPlan')}</div>
              <DetailLineStickyTable
                rowKey={(row) => String(row.id ?? row.milestone_name)}
                dataSource={order.payment_milestones ?? []}
                locale={{ emptyText: t('app.kuaizhizao.salesOrder.detailPage.noPaymentPlan') }}
                columns={[
                  {
                    title: t('app.kuaizhizao.salesOrder.milestoneType'),
                    dataIndex: 'is_prepayment',
                    width: 100,
                    render: (value: boolean | undefined) =>
                      value
                        ? t('app.kuaizhizao.salesOrder.milestoneTypePrepayment')
                        : t('app.kuaizhizao.salesOrder.milestoneTypePlan'),
                  },
                  {
                    title: t('app.kuaizhizao.salesContract.milestoneName'),
                    dataIndex: 'milestone_name',
                    width: 160,
                    ellipsis: true,
                  },
                  {
                    title: t('app.kuaizhizao.salesContract.plannedDate'),
                    dataIndex: 'planned_date',
                    width: 120,
                    render: (value: string | undefined) => formatBusinessDateOnly(value, ''),
                  },
                  {
                    title: t('app.kuaizhizao.salesContract.plannedAmount'),
                    dataIndex: 'planned_amount',
                    width: 120,
                    align: 'right' as const,
                    render: (value: number | undefined) => moneyCell(value ?? 0),
                  },
                  {
                    title: t('app.kuaicaiwu.receipt.pullCol.receivableCode'),
                    key: 'receivable',
                    width: 160,
                    render: (_: unknown, row: { receivable_id?: number; receivable_code?: string }) =>
                      row.receivable_id
                        ? fundCodeLink('receivable', row.receivable_id, row.receivable_code || String(row.receivable_id))
                        : (row.receivable_code || ''),
                  },
                ]}
              />
          </div>
          <div className="document-detail-section-table">
            <div className="document-detail-line-caption">{t('app.kuaizhizao.salesOrder.detailPage.fundSectionReceivable')}</div>
              <DetailLineStickyTable
                loading={fundLoading}
                rowKey="receivable_id"
                dataSource={fundContext?.receivables ?? []}
                locale={{ emptyText: fundError || t('app.kuaizhizao.salesOrder.detailPage.noReceivables') }}
                columns={[
                  {
                    title: t('app.kuaicaiwu.receipt.pullCol.receivableCode'),
                    dataIndex: 'receivable_code',
                    width: 160,
                    render: (code: string, row: { receivable_id: number }) =>
                      fundCodeLink('receivable', row.receivable_id, code),
                  },
                  {
                    title: t('app.kuaicaiwu.receivable.col.sourceCode'),
                    dataIndex: 'source_code',
                    width: 160,
                    ellipsis: true,
                  },
                  {
                    title: t('app.kuaicaiwu.common.businessDate'),
                    dataIndex: 'business_date',
                    width: 120,
                    render: (value: string | null | undefined) => formatBusinessDateOnly(value, ''),
                  },
                  {
                    title: t('app.kuaicaiwu.common.dueDate'),
                    dataIndex: 'due_date',
                    width: 120,
                    render: (value: string | null | undefined) => formatBusinessDateOnly(value, ''),
                  },
                  {
                    title: t('app.kuaicaiwu.common.reviewStatus'),
                    dataIndex: 'review_status',
                    width: 96,
                  },
                  {
                    title: t('common.status'),
                    dataIndex: 'status',
                    width: 96,
                    render: (value: string) => fundEnumText(buildReceivableStatusEnum(t), value),
                  },
                  {
                    title: t('app.kuaicaiwu.receivable.col.amount'),
                    dataIndex: 'total_amount',
                    width: 120,
                    align: 'right' as const,
                    render: (value: number | string) => moneyCell(value),
                  },
                  {
                    title: t('app.kuaicaiwu.receivable.col.receivedAmount'),
                    dataIndex: 'received_amount',
                    width: 120,
                    align: 'right' as const,
                    render: (value: number | string) => moneyCell(value),
                  },
                  {
                    title: t('app.kuaicaiwu.receivable.col.remainingAmount'),
                    dataIndex: 'remaining_amount',
                    width: 120,
                    align: 'right' as const,
                    render: (value: number | string) => moneyCell(value),
                  },
                  {
                    title: t('app.kuaicaiwu.invoice.col.invoiceNumber'),
                    dataIndex: 'invoice_number',
                    width: 140,
                    ellipsis: true,
                  },
                ]}
              />
          </div>
          <div className="document-detail-section-table">
            <div className="document-detail-line-caption">{t('app.kuaizhizao.salesOrder.detailPage.fundSectionInvoice')}</div>
              <DetailLineStickyTable
                loading={fundLoading}
                rowKey="invoice_id"
                dataSource={fundContext?.invoices ?? []}
                locale={{ emptyText: fundError || t('app.kuaizhizao.salesOrder.detailPage.noInvoices') }}
                columns={[
                  {
                    title: t('app.kuaicaiwu.invoice.col.invoiceNumber'),
                    key: 'invoice_number',
                    width: 160,
                    render: (_: unknown, row: { invoice_id: number; invoice_number: string; invoice_code: string }) =>
                      fundCodeLink('sales_invoice', row.invoice_id, row.invoice_number || row.invoice_code),
                  },
                  {
                    title: t('app.kuaicaiwu.mergeFinance.invoiceDate'),
                    dataIndex: 'invoice_date',
                    width: 120,
                    render: (value: string | null | undefined) => formatBusinessDateOnly(value, ''),
                  },
                  {
                    title: t('app.kuaicaiwu.salesInvoice.col.invoiceType'),
                    dataIndex: 'invoice_type',
                    width: 140,
                    ellipsis: true,
                    render: (value: string) => (value ? formatSalesInvoiceTypeZh(value) : ''),
                  },
                  {
                    title: t('app.kuaicaiwu.salesInvoice.col.linkedReceivable'),
                    key: 'receivable',
                    width: 160,
                    render: (_: unknown, row: { receivable_id?: number | null; receivable_code: string }) =>
                      row.receivable_id
                        ? fundCodeLink('receivable', row.receivable_id, row.receivable_code || String(row.receivable_id))
                        : row.receivable_code,
                  },
                  {
                    title: t('common.status'),
                    key: 'status',
                    width: 96,
                    render: (_: unknown, row: { review_status: string; status: string }) =>
                      row.review_status || fundEnumText(buildUnifiedInvoiceStatusEnum(t), row.status),
                  },
                  {
                    title: t('app.kuaicaiwu.salesInvoice.col.exclTax'),
                    dataIndex: 'amount_excluding_tax',
                    width: 120,
                    align: 'right' as const,
                    render: (value: number | string) => moneyCell(value),
                  },
                  {
                    title: t('app.kuaicaiwu.salesInvoice.col.taxAmount'),
                    dataIndex: 'tax_amount',
                    width: 100,
                    align: 'right' as const,
                    render: (value: number | string) => moneyCell(value),
                  },
                  {
                    title: t('app.kuaicaiwu.invoice.col.totalAmount'),
                    dataIndex: 'total_amount',
                    width: 120,
                    align: 'right' as const,
                    render: (value: number | string) => moneyCell(value),
                  },
                ]}
              />
          </div>
          <div className="document-detail-section-table">
            <div className="document-detail-line-caption">{t('app.kuaizhizao.salesOrder.detailPage.fundSectionReceipt')}</div>
              <DetailLineStickyTable
                loading={fundLoading}
                rowKey="receipt_id"
                dataSource={fundContext?.receipts ?? []}
                locale={{ emptyText: fundError || t('app.kuaizhizao.salesOrder.detailPage.noReceipts') }}
                columns={[
                  {
                    title: t('app.kuaicaiwu.receipt.col.code'),
                    dataIndex: 'receipt_code',
                    width: 160,
                    render: (code: string, row: { receipt_id: number }) =>
                      fundCodeLink('receipt', row.receipt_id, code),
                  },
                  {
                    title: t('app.kuaicaiwu.receipt.col.receiptDate'),
                    dataIndex: 'receipt_date',
                    width: 120,
                    render: (value: string | null | undefined) => formatBusinessDateOnly(value, ''),
                  },
                  {
                    title: t('app.kuaicaiwu.receipt.settlementType.label'),
                    dataIndex: 'settlement_type',
                    width: 110,
                    render: (value: string) => receiptSettlementLabel(t, value),
                  },
                  {
                    title: t('app.kuaicaiwu.receipt.col.paymentMethod'),
                    dataIndex: 'payment_method',
                    width: 120,
                    ellipsis: true,
                  },
                  {
                    title: t('common.status'),
                    dataIndex: 'status',
                    width: 96,
                    render: (value: string) => fundEnumText(buildVoucherStatusEnum(t), value),
                  },
                  {
                    title: t('app.kuaicaiwu.receipt.col.amount'),
                    dataIndex: 'total_amount',
                    width: 120,
                    align: 'right' as const,
                    render: (value: number | string) => moneyCell(value),
                  },
                  {
                    title: t('app.kuaicaiwu.receipt.col.settledAmount'),
                    dataIndex: 'settled_amount',
                    width: 120,
                    align: 'right' as const,
                    render: (value: number | string) => moneyCell(value),
                  },
                  {
                    title: t('app.kuaicaiwu.receipt.col.unsettledAmount'),
                    dataIndex: 'unsettled_amount',
                    width: 120,
                    align: 'right' as const,
                    render: (value: number | string) => moneyCell(value),
                  },
                ]}
              />
          </div>
        </div>
        ) : (
          <div style={{ minHeight: 120 }} />
        ),
    },
    // 全链路页签随 detail_full_chain_mode 显隐（off 时不渲染也不预加载）
    ...(fullChainEnabled
      ? [
          {
            key: 'chain',
            label: t('app.kuaizhizao.salesOrder.detailPage.tabChain'),
            children:
              activeTab === 'chain' && order.id != null ? (
                <div style={{ height: '100%', minHeight: 0, display: 'flex', flexDirection: 'column', gap: 16 }}>
                  <div style={{ flexShrink: 0 }}>
                    <SalesOrderDetailCollaborationPane />
                  </div>
                  <DetailDrawerInlineFullChain
                    documentType="sales_order"
                    documentId={order.id}
                    selfDocumentId={order.id}
                    active
                    fill
                    showCreatedAt={fullChainShowCreatedAt}
                    renderBriefActions={(doc) => <SalesOrderTraceOpenButton doc={doc} />}
                  />
                </div>
              ) : (
                <div style={{ minHeight: 120 }} />
              ),
          },
        ]
      : []),
    {
      key: 'attachments',
      label: t('app.kuaizhizao.salesOrder.detailPage.tabAttachments'),
      children:
        activeTab === 'attachments' && order.id != null ? (
          <Suspense fallback={<Spin />}>
            <LazyDocumentAttachmentCenterPane
              documentType="sales_order"
              documentId={order.id}
              active
              hostUpload={{
                category: 'sales_order_attachments',
                allowed: canUploadAttachments,
                disabledReason: !salesOrderPerms.canUpdate
                  ? t('common.noPermission')
                  : salesOrderCapabilityReasonMessage(attachmentCap?.reason, t) || null,
                initialAttachments: (order.attachments || []) as DocumentAttachmentFile[],
                onSave: async (attachments) => {
                  const updated = await patchSalesOrderAttachments(order.id!, attachments);
                  onOrderChange(updated);
                },
              }}
            />
          </Suspense>
        ) : (
          <div style={{ minHeight: 120 }} />
        ),
    },
  ];

  if (syncFlags.hubVisible) {
    const syncAt = syncAtOf(order);
    tabItems.push({
      key: 'sync',
      label: t('app.kuaizhizao.salesOrder.detailPage.tabSync'),
      children: (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <Typography.Text>
            {syncAt
              ? t('app.kuaizhizao.salesOrder.detailPage.syncedAt', {
                  time: formatDateTimeBySiteSetting(String(syncAt)),
                })
              : t('app.kuaizhizao.salesOrder.detailPage.notSynced')}
          </Typography.Text>
          {syncFlags.pushEnabled ? (
            <Typography.Text type="secondary">
              {t('app.kuaizhizao.salesOrder.detailPage.pushEnabledHint')}
            </Typography.Text>
          ) : null}
        </div>
      ),
    });
  }

  if (changePerms.canRead) {
    tabItems.splice(Math.max(tabItems.length - 1, 1), 0, {
      key: 'changes',
      label: t('app.kuaizhizao.salesOrder.detailPage.tabChanges'),
      children: (
        <DetailLineStickyTable<SalesOrderChange>
          className="document-detail-line-table"
          size="small"
          loading={changesLoading}
          rowKey={(row) => String(row.id ?? row.change_code)}
          pagination={false}
          dataSource={changes}
          locale={{ emptyText: t('app.kuaizhizao.salesOrder.emptyChanges') }}
          scroll={{ x: 'max-content' }}
          columns={[
            {
              title: t('app.kuaizhizao.salesOrderChange.colChangeCode'),
              dataIndex: 'change_code',
              render: (_value, row) =>
                row.id != null ? (
                  <Button
                    type="link"
                    size="small"
                    style={{ padding: 0 }}
                    onClick={() => navigate(`/apps/kuaizhizao/sales-management/sales-order-changes/${row.id}/edit`)}
                  >
                    {row.change_code}
                  </Button>
                ) : (
                  row.change_code
                ),
            },
            {
              title: t('app.kuaizhizao.salesOrderChange.colVersion'),
              dataIndex: 'change_version',
              width: 72,
              render: (value: number | undefined) => (value != null ? `V${value}` : ''),
            },
            {
              title: t('app.kuaizhizao.salesOrderChange.colChangeReason'),
              dataIndex: 'change_reason',
            },
            {
              title: t('app.kuaizhizao.salesOrderChange.colDeltaAmount'),
              dataIndex: 'delta_amount',
              align: 'right',
              render: (value: number | undefined) =>
                renderDocumentAmountDisplay(value, 'kuaizhizao:sales-order-change', 'amount', order.currency_code),
            },
            {
              title: t('app.kuaizhizao.salesOrderChange.colLifecycle'),
              dataIndex: 'status',
              width: 100,
              render: (_value, row) => (
                <ListUniLifecycleCell lifecycle={getOrderChangeLifecycle(row as Record<string, unknown>, t)} />
              ),
            },
            {
              title: t('app.kuaizhizao.salesOrderChange.colAppliedAt'),
              dataIndex: 'applied_at',
              width: 168,
              render: (value: string | undefined) => (value ? formatDateTimeBySiteSetting(value) : ''),
            },
          ]}
        />
      ),
    });
  }

  return (
    <>
      <DocumentDetailPageLayout
        header={
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, width: '100%' }}>
            <Space size={8}>
              <Button
                type="text"
                icon={<ArrowLeftOutlined />}
                aria-label={t('common.back')}
                onClick={leaveToList}
              />
              <Typography.Title level={4} style={DOCUMENT_DETAIL_PAGE_TITLE_STYLE}>
                {t('app.kuaizhizao.salesOrder.detail')}
                {order.order_code ? ` ${order.order_code}` : ''}
              </Typography.Title>
            </Space>
            <SalesOrderDetailActions
              order={order}
              gates={gates}
              salesOrderPerms={salesOrderPerms}
              onReload={onReload}
              onDelete={() => void removeOrder()}
              onPrint={() => void handlePrintSalesOrder()}
            />
          </div>
        }
        main={
          <>
            <Tabs
              className="document-detail-page-tabs"
              activeKey={activeTab}
              onChange={setActiveTab}
              items={tabItems}
            />
            <div className="document-detail-page-people">
              <SalesOrderDetailPeoplePane />
            </div>
          </>
        }
        rail={
          <Tabs
            className="document-detail-page-tabs"
            items={[
              // 操作记录随 detail_operation_log_enabled 显隐；隐藏时 Provider 不再预加载跟踪数据
              ...(operationLogEnabled
                ? [
                    {
                      key: 'timeline',
                      label: t('app.uniDetail.sectionTimeline'),
                      children: tracking.data ? (
                        <DocumentTrackingTimelineBody data={tracking.data} />
                      ) : (
                        <Typography.Text type="secondary">{t('common.loading')}</Typography.Text>
                      ),
                    },
                  ]
                : []),
              {
                key: 'comments',
                label: t('app.kuaizhizao.salesOrder.detailPage.comments'),
                children: order.id != null ? <SalesOrderStaffComments salesOrderId={order.id} /> : null,
              },
            ]}
          />
        }
      />
    </>
  );
}

export default function SalesOrderDetailPage() {
  const { t } = useTranslation();
  const params = useParams<{ id: string }>();
  const orderId = Number(params.id);
  const idOk = Number.isFinite(orderId) && orderId > 0;
  const auditEnabled = useAuditRequired('sales_order', false);
  const [order, setOrder] = useState<SalesOrder | null>(null);
  const [loading, setLoading] = useState(idOk);
  const [error, setError] = useState<string | null>(null);
  const [trackingRefreshKey, setTrackingRefreshKey] = useState(0);
  const { customFields, customFieldValues, loadFieldValuesForDetail } = useCustomFieldsForList<SalesOrder>({
    tableName: CUSTOM_FIELD_TABLE,
    hostResource: SO,
  });

  const load = useCallback(async () => {
    if (!idOk) return;
    setLoading(true);
    setError(null);
    try {
      const [data] = await Promise.all([
        getSalesOrder(orderId, true, false),
        loadFieldValuesForDetail(orderId),
      ]);
      setOrder(data);
      setTrackingRefreshKey((key) => key + 1);
    } catch (err: unknown) {
      setError(errorText(err, t('app.kuaizhizao.salesOrder.detailFailed')));
    } finally {
      setLoading(false);
    }
  }, [idOk, loadFieldValuesForDetail, orderId, t]);

  useEffect(() => {
    void load();
  }, [load]);

  if (!idOk) {
    return <Result status="error" title={t('app.kuaizhizao.salesOrder.detailFailed')} />;
  }

  if (loading && !order) {
    return (
      <div style={{ display: 'flex', justifyContent: 'center', padding: 48 }}>
        <Spin />
      </div>
    );
  }

  if (error && !order) {
    return (
      <Result
        status="error"
        title={error}
        extra={
          <Button type="primary" onClick={() => void load()}>
            {t('common.retry')}
          </Button>
        }
      />
    );
  }

  if (!order) return null;

  return (
    <SalesOrderDetailProvider
      order={order}
      auditRequired={auditEnabled}
      trackingRefreshKey={trackingRefreshKey}
      customFields={customFields}
      customFieldValues={customFieldValues}
      showPaymentPlan={false}
      showBasicStamps
      onPrintCountChange={(count) => {
        setOrder((prev) => (prev ? { ...prev, print_count: count } : prev));
      }}
    >
      <SalesOrderDetailView onOrderChange={setOrder} onReload={() => void load()} />
    </SalesOrderDetailProvider>
  );
}

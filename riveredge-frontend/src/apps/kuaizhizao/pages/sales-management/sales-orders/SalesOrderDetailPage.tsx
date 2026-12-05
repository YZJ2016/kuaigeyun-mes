import React, { lazy, Suspense, useCallback, useEffect, useMemo, useState } from 'react';
import {
  App,
  Button,
  Descriptions,
  Empty,
  Result,
  Space,
  Spin,
  Table,
  Tabs,
  Typography,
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
import { useLeaveFormTab } from '../../../../../components/uni-tabs/navigateClosingTab';
import { useAuditRequired } from '../../../../../hooks/useAuditRequired';
import { useCustomFieldsForList } from '../../../../../hooks/useCustomFieldsForList';
import {
  salesOrderCapabilityReasonMessage,
  useSalesOrderCapabilities,
} from '../../../../../hooks/useDocumentCapabilities';
import { useResourcePermissions } from '../../../../../hooks/useResourcePermissions';
import { useToolbarSyncPushFlags } from '../../../../../hooks/useToolbarSyncPushFlags';
import { formatDateTimeBySiteSetting, formatQuantity } from '../../../../../utils/format';
import { getOrderChangeLifecycle } from '../../../utils/orderChangeLifecycle';
import { renderDocumentAmountDisplay } from '../../../utils/documentFieldDisplay';
import type { DocumentTrackingRelation } from '../../../../../services/documentTracking';
import { KUAIZHIZAO_SALES_ORDER_FIELD_RESOURCE as SO } from '../../../constants/fieldPermissionResources';
import { resolveSalesOrderDisplayTotalAmount } from '../../../utils/documentLineAmounts';
import { resolveDocumentCurrencyInputPrefix } from '../../../utils/documentCurrencyDisplay';
import {
  DocumentLineTotalStockCell,
  DocumentLineTotalStockProvider,
} from '../../../components/DocumentLineTotalStock';
import {
  deleteSalesOrder,
  getSalesOrder,
  patchSalesOrderAttachments,
  type SalesOrder,
} from '../../../services/sales-order';
import { listSalesOrderChangesByOrder, type SalesOrderChange } from '../../../services/sales-order-change';
import type { DocumentAttachmentFile } from '../../../utils/documentAttachments';
import { ListUniLifecycleCell } from '../shared/ListUniLifecycleCell';
import { OrderPaymentMilestonesReadOnly } from '../shared/orderPaymentMilestonesFields';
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
const FUND_RELATION_TYPES = new Set(['receivable', 'sales_invoice', 'receipt', 'payment']);

const MATERIAL_SALES_TYPES = new Set([
  'sales_order',
  'sales_forecast',
  'quotation',
  'sales_contract',
  'sales_review',
  'shipment_notice',
  'sales_delivery',
  'delivery_notice',
  'sales_return',
  'packing_binding',
  'freight_order',
]);

const MATERIAL_PURCHASE_TYPES = new Set([
  'purchase_requisition',
  'purchase_inquiry',
  'purchase_order',
  'purchase_order_change',
  'purchase_receipt',
  'purchase_return',
  'receipt_notice',
]);

const MATERIAL_PRODUCTION_TYPES = new Set([
  'demand',
  'demand_computation',
  'replenishment_suggestion',
  'production_plan',
  'work_order',
  'rework_order',
  'production_picking',
  'production_return',
  'material_return',
  'finished_goods_receipt',
  'semi_finished_goods_receipt',
  'reporting_record',
  'reporting_timeline',
  'outsource_order',
  'outsource_work_order',
  'outsource_material_receipt',
  'outsource_receipt',
  'outsource_material_issue',
  'outsource_material_return',
  'outsource_product_return',
  'batching_order',
  'material_call_request',
  'backflush_record',
  'scrap_record',
  'material_borrow',
]);

const MATERIAL_QUALITY_TYPES = new Set([
  'incoming_inspection',
  'process_inspection',
  'finished_goods_inspection',
]);

const MATERIAL_INVENTORY_DOC_TYPES = new Set([
  'other_outbound',
  'other_inbound',
  'stocktaking',
  'inventory_transfer',
]);

function errorText(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback;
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
  const salesOrderPerms = useResourcePermissions('kuaizhizao:sales-order');
  const changePerms = useResourcePermissions('kuaizhizao:sales-order-change');
  const gates = useSalesOrderCapabilities(order, salesOrderPerms, t);
  const syncFlags = useToolbarSyncPushFlags('sales');
  const [activeTab, setActiveTab] = useState('basic');
  const [changes, setChanges] = useState<SalesOrderChange[]>([]);
  const [changesLoading, setChangesLoading] = useState(false);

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
  const fundRelations = useMemo(() => {
    const down = tracking.data?.relations?.downstream ?? [];
    return down.filter((row) => FUND_RELATION_TYPES.has(row.type) && !row.is_deleted);
  }, [tracking.data]);

  const materialRows = useMemo(() => {
    const map = new Map<number, { materialId: number; code: string; name: string; quantity: number }>();
    for (const item of order.items ?? []) {
      const materialId = Number(item.material_id);
      if (!Number.isFinite(materialId) || materialId <= 0) continue;
      const qty = Number(item.required_quantity) || 0;
      const prev = map.get(materialId);
      if (!prev) {
        map.set(materialId, {
          materialId,
          code: item.material_code ?? '',
          name: item.material_name ?? '',
          quantity: qty,
        });
      } else {
        prev.quantity += qty;
      }
    }
    return [...map.values()];
  }, [order.items]);

  const materialRelations = useMemo(() => {
    const upstream = tracking.data?.relations?.upstream ?? [];
    const downstream = tracking.data?.relations?.downstream ?? [];
    const seen = new Set<string>();
    const rows: DocumentTrackingRelation[] = [];
    for (const row of [...upstream, ...downstream]) {
      if (row.is_deleted || FUND_RELATION_TYPES.has(row.type)) continue;
      if (row.type === 'sales_order' && row.id === order.id) continue;
      const key = `${row.type}-${row.id}`;
      if (seen.has(key)) continue;
      seen.add(key);
      rows.push(row);
    }
    const pick = (types: Set<string>) => rows.filter((row) => types.has(row.type));
    return {
      sales: pick(MATERIAL_SALES_TYPES),
      purchase: pick(MATERIAL_PURCHASE_TYPES),
      production: pick(MATERIAL_PRODUCTION_TYPES),
      quality: pick(MATERIAL_QUALITY_TYPES),
      inventoryDocs: pick(MATERIAL_INVENTORY_DOC_TYPES),
    };
  }, [tracking.data, order.id]);

  const attachmentCap = order.capabilities?.update_attachments;
  const canUploadAttachments = salesOrderPerms.canUpdate && attachmentCap?.allowed === true;

  const openRelated = (row: DocumentTrackingRelation) => {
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

  const fundTypeLabel = (type: string) => {
    if (type === 'receivable') return t('app.kuaizhizao.salesOrder.detailPage.fundReceivable');
    if (type === 'sales_invoice') return t('app.kuaizhizao.salesOrder.detailPage.fundInvoice');
    if (type === 'receipt') return t('app.kuaizhizao.salesOrder.detailPage.fundReceipt');
    if (type === 'payment') return t('app.kuaizhizao.salesOrder.detailPage.fundPayment');
    return type;
  };

  const relationLabel = (row: DocumentTrackingRelation) => {
    const typeName = t(`components.documentTrackingPanel.docType.${row.type}`, { defaultValue: row.type });
    return `${typeName} ${row.code || row.name || row.id}`;
  };

  const relationList = (rows: DocumentTrackingRelation[], emptyKey: string) => {
    if (rows.length === 0) {
      return (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={t(emptyKey)} />
      );
    }
    return (
      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start' }}>
        {rows.map((row) => (
          <Button key={`${row.type}-${row.id}`} type="link" onClick={() => openRelated(row)}>
            {relationLabel(row)}
          </Button>
        ))}
      </div>
    );
  };

  const tabItems = [
    {
      key: 'basic',
      label: t('app.kuaizhizao.salesOrder.detailPage.tabBasic'),
      children: (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <SalesOrderDetailBasicPane />
          <div className="document-detail-line-scroll">
            <SalesOrderDetailLinesPane />
          </div>
        </div>
      ),
    },
    ...(changePerms.canRead
      ? [{
          key: 'changes',
          label: t('app.kuaizhizao.salesOrder.detailPage.tabChanges'),
          children: (
            <Table<SalesOrderChange>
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
        }]
      : []),
    {
      key: 'lines',
      label: t('app.kuaizhizao.salesOrder.detailPage.tabLines'),
      children:
        activeTab === 'lines' ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <div>
              <Typography.Text strong>{t('app.kuaizhizao.salesOrder.detailPage.stockSection')}</Typography.Text>
              <div style={{ marginTop: 8 }}>
                {materialRows.length === 0 ? (
                  <Empty
                    image={Empty.PRESENTED_IMAGE_SIMPLE}
                    description={t('app.kuaizhizao.salesOrder.detailPage.noMaterials')}
                  />
                ) : (
                  <DocumentLineTotalStockProvider materialIds={materialRows.map((row) => row.materialId)}>
                    <Table
                      size="small"
                      pagination={false}
                      rowKey="materialId"
                      dataSource={materialRows}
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
                          title: t('common.quantity'),
                          dataIndex: 'quantity',
                          width: 120,
                          align: 'right' as const,
                          render: (value: number) => formatQuantity(value),
                        },
                        {
                          title: t('app.kuaizhizao.documentDetail.warehouseStock'),
                          key: 'stock',
                          width: 140,
                          render: (_: unknown, row: { materialId: number }) => (
                            <DocumentLineTotalStockCell materialId={row.materialId} />
                          ),
                        },
                      ]}
                    />
                  </DocumentLineTotalStockProvider>
                )}
              </div>
              {materialRelations.inventoryDocs.length > 0 ? (
                <div style={{ marginTop: 12 }}>
                  <Typography.Text type="secondary">
                    {t('app.kuaizhizao.salesOrder.detailPage.inventoryDocs')}
                  </Typography.Text>
                  {relationList(materialRelations.inventoryDocs, 'app.kuaizhizao.salesOrder.detailPage.noInventoryDocs')}
                </div>
              ) : null}
            </div>
            <div>
              <Typography.Text strong>{t('app.kuaizhizao.salesOrder.detailPage.salesSection')}</Typography.Text>
              <div style={{ marginTop: 8 }}>
                {relationList(materialRelations.sales, 'app.kuaizhizao.salesOrder.detailPage.noSalesDocs')}
              </div>
            </div>
            <div>
              <Typography.Text strong>{t('app.kuaizhizao.salesOrder.detailPage.purchaseSection')}</Typography.Text>
              <div style={{ marginTop: 8 }}>
                {relationList(materialRelations.purchase, 'app.kuaizhizao.salesOrder.detailPage.noPurchaseDocs')}
              </div>
            </div>
            <div>
              <Typography.Text strong>{t('app.kuaizhizao.salesOrder.detailPage.productionSection')}</Typography.Text>
              <div style={{ marginTop: 8 }}>
                {relationList(materialRelations.production, 'app.kuaizhizao.salesOrder.detailPage.noProductionDocs')}
              </div>
            </div>
            <div>
              <Typography.Text strong>{t('app.kuaizhizao.salesOrder.detailPage.qualitySection')}</Typography.Text>
              <div style={{ marginTop: 8 }}>
                {relationList(materialRelations.quality, 'app.kuaizhizao.salesOrder.detailPage.noQualityDocs')}
              </div>
            </div>
          </div>
        ) : (
          <div style={{ minHeight: 120 }} />
        ),
    },
    {
      key: 'fund',
      label: t('app.kuaizhizao.salesOrder.detailPage.tabFund'),
      children: (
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
                children: (
                  <AmountDisplay
                    resource={SO}
                    fieldName="amount"
                    value={order.discount_amount ?? 0}
                    prefix={moneyPrefix}
                  />
                ),
              },
              {
                key: 'fee',
                label: t('app.kuaizhizao.salesOrder.totalFeeAmount'),
                children: (
                  <AmountDisplay
                    resource={SO}
                    fieldName="amount"
                    value={order.total_fee_amount ?? 0}
                    prefix={moneyPrefix}
                  />
                ),
              },
              {
                key: 'total',
                label: t('app.kuaizhizao.salesOrder.totalAmountLabel'),
                children: (
                  <AmountDisplay
                    resource={SO}
                    fieldName="total_amount"
                    value={displayTotal(order)}
                    prefix={moneyPrefix}
                  />
                ),
              },
            ]}
          />
          <div>
            <Typography.Text strong>{t('app.kuaizhizao.salesOrder.paymentPlan')}</Typography.Text>
            {order.payment_milestones && order.payment_milestones.length > 0 ? (
              <div style={{ marginTop: 8 }}>
                <OrderPaymentMilestonesReadOnly
                  variant="sales"
                  milestones={order.payment_milestones}
                  t={t}
                />
              </div>
            ) : (
              <div style={{ marginTop: 8 }}>
                <Empty
                  image={Empty.PRESENTED_IMAGE_SIMPLE}
                  description={t('app.kuaizhizao.salesOrder.detailPage.noPaymentPlan')}
                />
              </div>
            )}
          </div>
          <div>
            <Typography.Text strong>{t('app.kuaizhizao.salesOrder.detailPage.fundDocs')}</Typography.Text>
            {fundRelations.length === 0 ? (
              <div style={{ marginTop: 8 }}>
                <Empty
                  image={Empty.PRESENTED_IMAGE_SIMPLE}
                  description={t('app.kuaizhizao.salesOrder.detailPage.noFundDocs')}
                />
              </div>
            ) : (
              <div style={{ marginTop: 8, display: 'flex', flexDirection: 'column', alignItems: 'flex-start' }}>
                {fundRelations.map((row) => (
                  <Button key={`${row.type}-${row.id}`} type="link" onClick={() => openRelated(row)}>
                    {fundTypeLabel(row.type)} {row.code || row.name || row.id}
                  </Button>
                ))}
              </div>
            )}
          </div>
        </div>
      ),
    },
    {
      key: 'chain',
      label: t('app.kuaizhizao.salesOrder.detailPage.tabChain'),
      children:
        activeTab === 'chain' && order.id != null ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <SalesOrderDetailCollaborationPane />
            <DetailDrawerInlineFullChain
              documentType="sales_order"
              documentId={order.id}
              selfDocumentId={order.id}
              active
              height={480}
              renderBriefActions={(doc) => <SalesOrderTraceOpenButton doc={doc} />}
            />
          </div>
        ) : (
          <div style={{ minHeight: 120 }} />
        ),
    },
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
              {
                key: 'timeline',
                label: t('app.uniDetail.sectionTimeline'),
                children: tracking.data ? (
                  <DocumentTrackingTimelineBody data={tracking.data} />
                ) : (
                  <Typography.Text type="secondary">{t('common.loading')}</Typography.Text>
                ),
              },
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

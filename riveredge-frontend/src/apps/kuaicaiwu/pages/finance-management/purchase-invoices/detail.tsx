import React, { useEffect, useMemo, useState } from 'react';
import { ProDescriptions } from '@ant-design/pro-components';
import { App, Button, Spin, Empty, Typography, Timeline, Space, Table, Tabs } from 'antd';
import { ArrowLeftOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { useParams, useNavigate, useLocation } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { purchaseInvoiceService } from '../../../services/finance/purchase-invoice';
import { PurchaseInvoice, PurchaseInvoiceLine } from '../../../types/finance/purchase-invoice';
import { UniWorkflowActions } from '../../../../../components/uni-workflow-actions';
import { UniLifecycle } from '../../../../../components/uni-lifecycle';
import {
  DetailDrawerSection,
  DOCUMENT_DETAIL_PAGE_TITLE_STYLE,
  DocumentDetailPageLayout,
} from '../../../../../components/layout-templates';
import { getChineseInvoiceLifecycle } from '../../../utils/financeLifecycle';
import { formatChineseInvoiceType } from '../../../utils/financeSharedOptions';
import {
  canDeletePurchaseInvoice,
  canEditPurchaseInvoice,
  canFillPurchaseInvoiceNumber,
} from '../../../utils/purchaseInvoiceUi';
import {
  InvoiceFaceEditModal,
  type InvoiceFaceEditSubmitMeta,
  type InvoiceFaceEditSubmitPayload,
} from '../shared/PurchaseInvoiceFaceEditModal';
import { useResourcePermissions } from '../../../../../hooks/useResourcePermissions';
import { useDetailDrawerFeatures } from '../../../../../hooks/useDetailDrawerFeatures';
import {
  isDetailOperationLogEnabledForDocument,
  isDetailTimeFieldHidden,
} from '../../../../kuaizhizao/constants/detailDrawerTimeFields';
import { useKuaizhizaoPrintModal } from '../../../../kuaizhizao/hooks/useKuaizhizaoPrintModal';
import { formatBusinessDateOnly, formatDateTimeBySiteSetting } from '../../../../../utils/format';
import { formatApiErrorDetail } from '../../../../../services/api';
import { publishCustomPageTitle } from '../../../../../utils/customPageTitle';
import { DetailDrawerInlineFullChain } from '../../../../../components/layout-templates/DetailDrawerInlineFullChain';
import { renderDocumentAmountDisplay } from '../../../../kuaizhizao/utils/documentFieldDisplay';
import { formatCurrency } from '../../../utils/financeUiLabels';
import { KUAICAIWU_PURCHASE_INVOICE_FIELD_RESOURCE } from '../../../../../constants/fieldPermissionResources';

const P = 'app.kuaicaiwu.purchaseInvoice';
const LINE = 'app.kuaicaiwu.salesInvoice';
const PURCHASE_INVOICE_RESOURCE = 'kuaicaiwu:purchase-invoice';

function formatPurchaseInvoiceLedgerPostingMode(
  mode: string | null | undefined,
  t: (key: string) => string,
): string {
  return mode === 'by_invoice'
    ? t('app.kuaicaiwu.purchaseInvoice.form.ledgerPostingMode.pending')
    : t('app.kuaicaiwu.purchaseInvoice.form.ledgerPostingMode.posted');
}

function formatInvoiceLineSourceTrace(row: PurchaseInvoiceLine): string {
  const docType = String(row.source_doc_type ?? '').trim();
  const docId = Number(row.source_doc_id ?? 0);
  const lineId = Number(row.source_line_id ?? 0);
  if (!docType || docId <= 0) {
    return '—';
  }
  return lineId > 0 ? `${docType} ${docId} / ${lineId}` : `${docType} ${docId}`;
}

const PurchaseInvoiceDetail: React.FC = () => {
  const { t } = useTranslation();
  const { message, modal } = App.useApp();
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const location = useLocation();
  const invoiceListBase = location.pathname.includes('/outsource-detail-invoices')
    ? '/apps/kuaicaiwu/finance-management/outsource-detail-invoices'
    : location.pathname.includes('/purchase-detail-invoices')
      ? '/apps/kuaicaiwu/finance-management/purchase-detail-invoices'
      : location.pathname.includes('/outsource-invoices')
        ? '/apps/kuaicaiwu/finance-management/outsource-invoices'
        : '/apps/kuaicaiwu/finance-management/purchase-invoices';
  const [data, setData] = useState<PurchaseInvoice>();
  const [loading, setLoading] = useState(false);
  const [editVisible, setEditVisible] = useState(false);
  const [editSubmitting, setEditSubmitting] = useState(false);
  const [activeTab, setActiveTab] = useState('basic');
  const purchaseInvoicePerms = useResourcePermissions(PURCHASE_INVOICE_RESOURCE);
  const { openPrint, PrintModal } = useKuaizhizaoPrintModal();
  const {
    operationLogEnabled,
    basicUpdatedAtEnabled,
    timeFieldHidden,
  } = useDetailDrawerFeatures();
  const showPurchaseInvoiceOperationLog = isDetailOperationLogEnabledForDocument(
    'purchase_invoice',
    timeFieldHidden,
    operationLogEnabled,
  );
  const hidePurchaseInvoiceTimeField = (fieldKey: string) =>
    isDetailTimeFieldHidden(fieldKey, 'purchase_invoice', timeFieldHidden, basicUpdatedAtEnabled);

  const documentCode = String(data?.invoice_code || data?.invoice_number || '').trim();
  const pageTitle = documentCode
    ? t('app.kuaicaiwu.invoice.documentTitle.detail', { code: documentCode })
    : t('app.kuaicaiwu.invoice.documentTitle.detailPlain');
  const tabTitle = documentCode
    ? t('app.kuaicaiwu.invoice.tabTitle.detail', { code: documentCode })
    : t('app.kuaicaiwu.invoice.tabTitle.detailPlain');

  useEffect(() => {
    if (!data) return;
    publishCustomPageTitle(location.pathname, location.search, tabTitle);
  }, [data, tabTitle, location.pathname, location.search]);

  const loadData = async () => {
    if (!id) return;
    setLoading(true);
    try {
      const res = await purchaseInvoiceService.get(Number(id));
      setData(res);
    } catch (error) {
      console.error(error);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [id]);

  const remove = () => {
    if (!id || !data) return;
    modal.confirm({
      title: t(`${P}.deleteTitle`),
      content: t(`${P}.deleteConfirm`),
      okType: 'danger',
      onOk: async () => {
        try {
          await purchaseInvoiceService.delete(Number(id));
          message.success(t('common.deleteSuccess'));
          navigate(invoiceListBase);
        } catch (e: unknown) {
          const err = e as { response?: { data?: { detail?: unknown } }; message?: string };
          message.error(
            formatApiErrorDetail(err?.response?.data?.detail)
              || err?.message
              || t('common.operationFailed'),
          );
          throw e;
        }
      },
    });
  };

  const handleEditSubmit = async (
    payload: InvoiceFaceEditSubmitPayload,
    meta: InvoiceFaceEditSubmitMeta,
  ) => {
    if (!id || !data) return false;
    setEditSubmitting(true);
    try {
      await purchaseInvoiceService.update(Number(id), payload);
      message.success(meta.fullEditable ? t('common.saveSuccess') : t(`${P}.editNumberSuccess`));
      setEditVisible(false);
      await loadData();
      return true;
    } catch (e: unknown) {
      const err = e as { response?: { data?: { detail?: unknown } }; message?: string };
      message.error(
        formatApiErrorDetail(err?.response?.data?.detail)
          || err?.message
          || t('common.saveFailed'),
      );
      return false;
    } finally {
      setEditSubmitting(false);
    }
  };

  const canFullEdit = Boolean(data && canEditPurchaseInvoice(data));

  const pageActions = data ? (
    <>
      {canFillPurchaseInvoiceNumber(data) && purchaseInvoicePerms.canUpdate ? (
        <Button type={canFullEdit ? 'primary' : 'default'} onClick={() => setEditVisible(true)}>
          {canFullEdit ? t('common.edit') : t(`${P}.editNumberTitle`)}
        </Button>
      ) : null}
      <UniWorkflowActions
        record={data}
        apiPrefix="/apps/kuaicaiwu/purchase-invoices"
        entityType="purchase_invoice"
        entityName={t(`${P}.entityName`)}
        statusField="status"
        reviewStatusField="review_status"
        draftStatuses={['草稿', 'draft']}
        pendingStatuses={['待审核']}
        approvedStatuses={['已审核']}
        rejectedStatuses={['已驳回', '驳回']}
        theme="default"
        onSuccess={loadData}
      />
      {canDeletePurchaseInvoice(data) && purchaseInvoicePerms.canDelete ? (
        <Button danger onClick={remove}>
          {t('common.delete')}
        </Button>
      ) : null}
      {purchaseInvoicePerms.canPrint ? (
        <Button onClick={() => openPrint({ documentType: 'purchase_invoice', documentId: data.id })}>
          {t('common.print')}
        </Button>
      ) : null}
    </>
  ) : null;

  const lineColumns: ColumnsType<PurchaseInvoiceLine> = useMemo(
    () => [
      { title: t('app.kuaicaiwu.invoice.line.itemName'), dataIndex: 'item_name', width: 200 },
      { title: t('app.kuaicaiwu.invoice.line.specModel'), dataIndex: 'spec_model', width: 120 },
      {
        title: t('app.kuaicaiwu.invoice.line.invoiceNumber'),
        dataIndex: 'invoice_number',
        width: 128,
        ellipsis: true,
        render: (v) => {
          const line = String(v ?? '').trim();
          if (line) return line;
          const header = String(data?.invoice_number ?? '').trim();
          return header || '—';
        },
      },
      { title: t('common.unit'), dataIndex: 'unit', width: 72 },
      {
        title: t('common.quantity'),
        dataIndex: 'quantity',
        width: 88,
        align: 'right',
        render: (v) => (v == null || v === '' ? '—' : String(v)),
      },
      {
        title: t(`${LINE}.line.unitPriceExcl`),
        dataIndex: 'unit_price',
        width: 110,
        align: 'right',
        render: (v) =>
          v == null || v === ''
            ? '—'
            : renderDocumentAmountDisplay(v, KUAICAIWU_PURCHASE_INVOICE_FIELD_RESOURCE, 'unit_price'),
      },
      {
        title: t('app.kuaicaiwu.invoice.line.taxRate'),
        dataIndex: 'tax_rate',
        width: 72,
        align: 'right',
        render: (_, r) => {
          const n = Number(r.tax_rate);
          const pct = !Number.isFinite(n) || n <= 0 ? 0 : n < 1 ? n * 100 : n;
          return `${pct.toFixed(2)}%`;
        },
      },
      {
        title: t(`${LINE}.line.amountExcl`),
        dataIndex: 'amount',
        width: 120,
        align: 'right',
        render: (_, r) =>
          renderDocumentAmountDisplay(r.amount, KUAICAIWU_PURCHASE_INVOICE_FIELD_RESOURCE, 'amount'),
      },
      {
        title: t('app.kuaicaiwu.invoice.line.taxAmount'),
        dataIndex: 'tax_amount',
        width: 100,
        align: 'right',
        render: (_, r) =>
          renderDocumentAmountDisplay(r.tax_amount, KUAICAIWU_PURCHASE_INVOICE_FIELD_RESOURCE, 'tax_amount'),
      },
      {
        title: t('app.kuaicaiwu.invoice.line.sourceTrace'),
        key: 'source_trace',
        width: 160,
        ellipsis: true,
        render: (_, r) => formatInvoiceLineSourceTrace(r),
      },
    ],
    [t, data?.invoice_number],
  );

  const renderShell = (main: React.ReactNode, rail: React.ReactNode = null) => (
    <>
      <DocumentDetailPageLayout
        header={(
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, width: '100%' }}>
            <Space size={8}>
              <Button
                type="text"
                icon={<ArrowLeftOutlined />}
                aria-label={t('common.back')}
                onClick={() => navigate(invoiceListBase)}
              />
              <Typography.Title level={4} style={DOCUMENT_DETAIL_PAGE_TITLE_STYLE}>
                {pageTitle}
              </Typography.Title>
            </Space>
            {pageActions ? <Space wrap size={8}>{pageActions}</Space> : null}
          </div>
        )}
        main={main}
        rail={rail}
      />
      {PrintModal}
    </>
  );

  if (!id) return null;

  if (loading && !data) {
    return renderShell(
      <div style={{ padding: '48px 0', textAlign: 'center' }}>
        <Spin size="large" />
      </div>,
    );
  }

  if (!data) {
    return renderShell(<Empty description={t(`${P}.detailNotFound`)} />);
  }

  const lc = getChineseInvoiceLifecycle(data as unknown as Record<string, unknown>, t);
  const timelineItems = !showPurchaseInvoiceOperationLog
    ? []
    : [
        ...(hidePurchaseInvoiceTimeField('created_at')
          ? []
          : [{ color: 'green', children: t(`${P}.activityCreated`, { time: formatDateTimeBySiteSetting(data.created_at) }) }]),
        ...(data.updated_at && data.updated_at !== data.created_at && !hidePurchaseInvoiceTimeField('updated_at')
          ? [{ color: 'blue', children: t(`${P}.activityUpdated`, { time: formatDateTimeBySiteSetting(data.updated_at) }) }]
          : []),
      ];

  return renderShell(
    <>
      <Tabs
        className="document-detail-page-tabs"
        activeKey={activeTab}
        onChange={setActiveTab}
        items={[
          {
            key: 'basic',
            label: t('app.uniDetail.sectionBasic'),
            children: (
              <>
      <DetailDrawerSection title={t('app.uniDetail.sectionBasic')}>
        <ProDescriptions column={3} dataSource={data as unknown as Record<string, unknown>} loading={loading}>
          <ProDescriptions.Item label={t(`${P}.col.purchaseOrder`)}>{data.purchase_order_code || '-'}</ProDescriptions.Item>
          <ProDescriptions.Item label={t('app.kuaicaiwu.common.supplier')}>{data.supplier_name}</ProDescriptions.Item>
          <ProDescriptions.Item label={t(`${P}.col.invoiceNumber`)}>{data.invoice_number || '-'}</ProDescriptions.Item>
          {hidePurchaseInvoiceTimeField('invoice_date') ? null : (
            <ProDescriptions.Item label={t('app.kuaicaiwu.common.invoiceDate')}>
              {formatBusinessDateOnly(data.invoice_date)}
            </ProDescriptions.Item>
          )}
          {hidePurchaseInvoiceTimeField('settlement_closing_date') ? null : (
            <ProDescriptions.Item label={t(`${P}.col.settlementClosingDate`)}>
              {data.settlement_closing_date ? formatBusinessDateOnly(data.settlement_closing_date) : '—'}
            </ProDescriptions.Item>
          )}
          <ProDescriptions.Item label={t('app.kuaizhizao.purchase.field.department')}>
            {data.department_name || '—'}
          </ProDescriptions.Item>
          <ProDescriptions.Item label={t('app.kuaicaiwu.partnerStatement.ledgerPostingMode')}>
            {formatPurchaseInvoiceLedgerPostingMode(data.ledger_posting_mode, t)}
          </ProDescriptions.Item>
          <ProDescriptions.Item label={t(`${P}.col.paymentTermsDays`)}>
            {data.payment_terms_days != null ? data.payment_terms_days : '—'}
          </ProDescriptions.Item>
          <ProDescriptions.Item label={t(`${P}.col.paymentDueDate`)}>
            {data.payment_due_date ? formatBusinessDateOnly(data.payment_due_date) : '—'}
          </ProDescriptions.Item>
          <ProDescriptions.Item label={t(`${P}.col.invoiceType`)}>{formatChineseInvoiceType(data.invoice_type, t)}</ProDescriptions.Item>
          <ProDescriptions.Item label={t('app.kuaizhizao.warehouseInbound.field.currency')}>{formatCurrency(data.currency, t)}</ProDescriptions.Item>
          <ProDescriptions.Item label={t(`${P}.col.invoiceAmount`)}>
            {renderDocumentAmountDisplay(data.invoice_amount, KUAICAIWU_PURCHASE_INVOICE_FIELD_RESOURCE, 'invoice_amount')}
          </ProDescriptions.Item>
          <ProDescriptions.Item label={t(`${P}.col.taxAmount`)}>
            {renderDocumentAmountDisplay(data.tax_amount, KUAICAIWU_PURCHASE_INVOICE_FIELD_RESOURCE, 'tax_amount')}
          </ProDescriptions.Item>
          <ProDescriptions.Item label={t(`${P}.col.totalAmount`)}>
            {renderDocumentAmountDisplay(data.total_amount, KUAICAIWU_PURCHASE_INVOICE_FIELD_RESOURCE, 'total_amount')}
          </ProDescriptions.Item>
          <ProDescriptions.Item label={t(`${P}.col.discountAmount`)}>
            {renderDocumentAmountDisplay(data.discount_amount ?? 0, KUAICAIWU_PURCHASE_INVOICE_FIELD_RESOURCE, 'discount_amount')}
          </ProDescriptions.Item>
          <ProDescriptions.Item label={t(`${P}.col.taxRate`)}>{data.tax_rate}%</ProDescriptions.Item>
          <ProDescriptions.Item label={t('app.kuaicaiwu.common.businessStatus')}>{data.status}</ProDescriptions.Item>
          <ProDescriptions.Item label={t('app.kuaicaiwu.common.reviewStatus')}>{data.review_status}</ProDescriptions.Item>
          <ProDescriptions.Item label={t(`${P}.col.linkedPayable`)}>{data.payable_code || '-'}</ProDescriptions.Item>
          <ProDescriptions.Item label={t('common.remark')} span={3}>
            {data.notes || '-'}
          </ProDescriptions.Item>
        </ProDescriptions>
      </DetailDrawerSection>

      <DetailDrawerSection title={t('app.uniDetail.sectionCollaboration')}>
        <UniLifecycle
          percent={lc.percent}
          stageName={lc.stageName}
          status={lc.status}
          subStages={lc.subStages}
          showLabel
          size="small"
          showCircleTooltip={false}
        />
        <Typography.Paragraph type="secondary" style={{ marginTop: 12, marginBottom: 0 }}>
          {t(`${P}.lifecycleHint`)}
        </Typography.Paragraph>
      </DetailDrawerSection>

      <DetailDrawerSection title={t('app.uniDetail.sectionLines')}>
        <Table<PurchaseInvoiceLine>
          size="small"
          rowKey="id"
          pagination={false}
          columns={lineColumns}
          dataSource={data.items || []}
          locale={{ emptyText: t(`${P}.noLines`) }}
          scroll={{ x: 1000 }}
        />
      </DetailDrawerSection>
              </>
            ),
          },
          {
            key: 'chain',
            label: t('app.kuaicaiwu.invoice.tab.chain'),
            children: activeTab === 'chain' ? (
              <DetailDrawerInlineFullChain
                documentType="purchase_invoice"
                documentId={data.id}
                selfDocumentId={data.id}
                active
                fill
              />
            ) : (
              <div style={{ minHeight: 120 }} />
            ),
          },
        ]}
      />
      <InvoiceFaceEditModal
        kind="purchase"
        purchaseDetailLines={
          location.pathname.includes('/purchase-detail-invoices')
          || location.pathname.includes('/outsource-detail-invoices')
        }
        record={data}
        open={editVisible}
        submitting={editSubmitting}
        onClose={() => setEditVisible(false)}
        onFinish={handleEditSubmit}
      />
    </>,
    <div style={{ padding: 16 }}>
      <Typography.Title level={5}>{t('app.uniDetail.sectionTimeline')}</Typography.Title>
      {timelineItems.length > 0 ? <Timeline items={timelineItems} /> : null}
    </div>,
  );
};

export default PurchaseInvoiceDetail;

import React, { useMemo } from 'react';
import { Descriptions, Result, Spin, Table, type TableColumnsType } from 'antd';
import { useTranslation } from 'react-i18next';
import {
  DetailDrawerSection,
  DetailDrawerTemplate,
  DRAWER_CONFIG,
  useDetailDrawerDescriptionItems,
} from '../../../../../../components/layout-templates';
import { LinkedDocumentCode } from '../../../../../../components/linked-document-code';
import { UniLifecycleStepper } from '../../../../../../components/uni-lifecycle';
import { formatBusinessDateOnly, formatQuantity } from '../../../../../../utils/format';
import { getProductionInboundNoticeLifecycle } from '../../../../utils/productionInboundNoticeLifecycle';
import {
  DocumentAttachmentsReadonly,
  documentAttachmentsFromRecord,
} from '../../../../components/DocumentAttachmentsReadonly';
import type {
  ProductionInboundNotice,
  ProductionInboundNoticeItem,
} from '../../../../services/production-inbound-notice';

export type ProductionInboundNoticeDetailRecord = ProductionInboundNotice & {
  items?: ProductionInboundNoticeItem[];
};

const dash = (value: unknown) =>
  value != null && String(value).trim() ? String(value) : '—';

export type ProductionInboundNoticeDetailDrawerProps = {
  open: boolean;
  onClose: () => void;
  notice: ProductionInboundNoticeDetailRecord | null;
  loading?: boolean;
  error?: string | null;
  onRetry?: () => void;
  extra?: React.ReactNode;
};

export function ProductionInboundNoticeDetailDrawer({
  open,
  onClose,
  notice,
  loading = false,
  error = null,
  onRetry,
  extra,
}: ProductionInboundNoticeDetailDrawerProps) {
  const { t } = useTranslation();
  const contentReady = Boolean(notice?.id);
  const showError = Boolean(error) && !contentReady && !loading;
  const showLoading = loading || (!contentReady && !showError);

  const lifecycle = useMemo(
    () =>
      notice
        ? getProductionInboundNoticeLifecycle(notice as unknown as Record<string, unknown>, t)
        : null,
    [notice, t],
  );

  const detailAttachments = useMemo(
    () => documentAttachmentsFromRecord(notice as { attachments?: unknown } | null),
    [notice],
  );

  const lineColumns = useMemo<TableColumnsType<ProductionInboundNoticeItem>>(
    () => [
      // 行号：通知仓库时沿用到入库明细行
      { title: t('app.kuaizhizao.salesOrder.lineNo'), dataIndex: 'line_no', width: 56, render: (v) => dash(v) },
      { title: t('app.kuaizhizao.salesOrder.materialCode'), dataIndex: 'material_code', width: 130, ellipsis: true },
      { title: t('app.kuaizhizao.salesOrder.materialName'), dataIndex: 'material_name', width: 160, ellipsis: true },
      { title: t('app.kuaizhizao.warehouseInbound.col.spec'), dataIndex: 'material_spec', width: 120, ellipsis: true, render: (v) => dash(v) },
      { title: t('app.kuaizhizao.warehouseInbound.col.model'), dataIndex: 'material_model', width: 110, ellipsis: true, render: (v) => dash(v) },
      { title: t('common.unit'), dataIndex: 'material_unit', width: 72 },
      {
        title: t('common.quantity'),
        dataIndex: 'notice_quantity',
        width: 100,
        align: 'right',
        render: (v: unknown) => formatQuantity(v as number | undefined),
      },
      // 副数量：物料启用双计量时随行带到入库明细
      {
        title: t('common.auxQuantity'),
        dataIndex: 'aux_quantity',
        width: 120,
        align: 'right',
        render: (_: unknown, row) => {
          const hasAux = Number(row.aux_quantity) > 0 || String(row.aux_unit ?? '').trim();
          return hasAux ? `${formatQuantity(Number(row.aux_quantity))} ${String(row.aux_unit ?? '').trim()}`.trim() : '—';
        },
      },
      {
        title: t('app.kuaizhizao.productionInboundNotice.form.receiptKind'),
        dataIndex: 'receipt_kind',
        width: 110,
        render: (v: string) =>
          v === 'semi_finished_goods'
            ? t('app.kuaizhizao.productionInboundNotice.form.receiptKindSemi')
            : t('app.kuaizhizao.productionInboundNotice.form.receiptKindFinished'),
      },
      // 行仓库 / 库位：通知仓库后原样带到入库明细行
      {
        title: t('app.kuaizhizao.productionInboundNotice.columns.warehouse'),
        dataIndex: 'warehouse_name',
        width: 130,
        ellipsis: true,
        render: (v) => dash(v),
      },
      {
        title: t('app.kuaizhizao.warehouseInbound.col.location'),
        dataIndex: 'location_code',
        width: 100,
        ellipsis: true,
        render: (v) => dash(v),
      },
      {
        title: t('app.kuaizhizao.warehouseInbound.col.batchNo'),
        dataIndex: 'batch_number',
        width: 120,
        ellipsis: true,
        render: (v) => dash(v),
      },
      {
        title: t('app.kuaizhizao.warehouseCommon.colProductionDate'),
        dataIndex: 'production_date',
        width: 110,
        render: (v) => (v ? String(v).slice(0, 10) : '—'),
      },
      {
        title: t('app.kuaizhizao.warehouseCommon.colExpiryDate'),
        dataIndex: 'expiry_date',
        width: 110,
        render: (v) => (v ? String(v).slice(0, 10) : '—'),
      },
      {
        // 已入库 / 待入库：按回链本行的已入库入库明细合计派生
        title: t('app.kuaizhizao.warehouseInbound.col.receivedQty'),
        dataIndex: 'received_quantity',
        width: 96,
        align: 'right',
        render: (v: unknown) => (v != null ? formatQuantity(Number(v)) : '—'),
      },
      {
        title: t('app.kuaizhizao.warehouseInbound.col.pendingQty'),
        dataIndex: 'remaining_quantity',
        width: 96,
        align: 'right',
        render: (v: unknown) => (v != null ? formatQuantity(Number(v)) : '—'),
      },
      { title: t('common.remark'), dataIndex: 'notes', width: 160, ellipsis: true, render: (v) => dash(v) },
    ],
    [t],
  );

  const basicItems = useDetailDrawerDescriptionItems(
    [
      { title: t('app.kuaizhizao.productionInboundNotice.columns.noticeCode'), dataIndex: 'notice_code' },
      {
        title: t('app.kuaizhizao.productionInboundNotice.columns.workOrder'),
        dataIndex: 'work_order_code',
        render: (_: unknown, record: ProductionInboundNoticeDetailRecord) => (
          <LinkedDocumentCode
            documentType="work_order"
            documentId={record.work_order_id}
            code={record.work_order_code}
          />
        ),
      },
      { title: t('app.kuaizhizao.productionInboundNotice.columns.product'), dataIndex: 'product_name' },
      // 工单所在车间、经办部门（名称快照）
      {
        title: t('app.kuaizhizao.warehouseInbound.field.workshop'),
        dataIndex: 'workshop_name',
        render: (_: unknown, record: ProductionInboundNoticeDetailRecord) => dash(record.workshop_name),
      },
      {
        title: t('field.document.department'),
        dataIndex: 'department_name',
        render: (_: unknown, record: ProductionInboundNoticeDetailRecord) => dash(record.department_name),
      },
      {
        title: t('app.kuaizhizao.productionInboundNotice.columns.warehouse'),
        dataIndex: 'warehouse_name',
        render: (_: unknown, record: ProductionInboundNoticeDetailRecord) => dash(record.warehouse_name),
      },
      {
        title: t('app.kuaizhizao.productionInboundNotice.columns.plannedInboundDate'),
        dataIndex: 'planned_inbound_date',
        render: (_: unknown, record: ProductionInboundNoticeDetailRecord) =>
          record.planned_inbound_date ? formatBusinessDateOnly(record.planned_inbound_date) : '-',
      },
      {
        // 通知仓库时间：系统在通知仓库时落
        title: t('app.kuaizhizao.productionInboundNotice.columns.notifiedAt'),
        dataIndex: 'notified_at',
        render: (_: unknown, record: ProductionInboundNoticeDetailRecord) => dash(record.notified_at),
      },
      {
        title: t('app.kuaizhizao.productionInboundNotice.columns.quantity'),
        dataIndex: 'total_quantity',
        render: (_: unknown, record: ProductionInboundNoticeDetailRecord) =>
          formatQuantity(record.total_quantity),
      },
      { title: t('common.remark'), dataIndex: 'notes' },
      ...(detailAttachments.length
        ? [
            {
              title: t('app.kuaizhizao.warehouseInbound.field.attachments'),
              dataIndex: 'attachments',
              span: 2,
              render: () => <DocumentAttachmentsReadonly attachments={detailAttachments} />,
            },
          ]
        : []),
    ],
    notice as unknown as Record<string, unknown> | null,
    'production_inbound_notice',
  );

  return (
    <DetailDrawerTemplate
      open={open}
      onClose={onClose}
      width={DRAWER_CONFIG.HALF_WIDTH}
      title={t('app.kuaizhizao.productionInboundNotice.detailTitle')}
      loading={showLoading}
      extra={extra}
      plainBody={
        showError ? (
          <Result
            status="error"
            title={t('common.loadFailed')}
            subTitle={error ?? undefined}
            extra={
              onRetry ? (
                <a onClick={() => onRetry()}>{t('common.retry')}</a>
              ) : undefined
            }
          />
        ) : undefined
      }
    >
      {contentReady && notice ? (
        <>
          <DetailDrawerSection title={t('app.uniDetail.sectionBasic')} titleAccent>
            <Descriptions column={2} items={basicItems} />
          </DetailDrawerSection>
          {lifecycle ? (
            <DetailDrawerSection title={t('app.kuaizhizao.salesOrder.lifecycle')} titleAccent>
              <UniLifecycleStepper lifecycle={lifecycle} />
            </DetailDrawerSection>
          ) : null}
          <DetailDrawerSection title={t('app.kuaizhizao.productionInboundNotice.form.linesSection')} titleAccent>
            <Table
              size="small"
              pagination={false}
              rowKey={(row, index) => String(row.id ?? index)}
              scroll={{ x: 1900 }}
              dataSource={notice.items ?? []}
              columns={lineColumns}
            />
          </DetailDrawerSection>
        </>
      ) : (
        <Spin />
      )}
    </DetailDrawerTemplate>
  );
}

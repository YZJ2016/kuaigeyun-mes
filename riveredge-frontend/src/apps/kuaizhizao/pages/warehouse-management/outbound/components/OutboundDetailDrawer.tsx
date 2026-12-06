/**
 * 出库单原版详情抽屉（列表 / 关联嵌套共用）。
 * 单一 DetailDrawerTemplate：加载中遮罩，失败 Result+重试。
 */

import React, { useMemo } from 'react';
import { Button, Descriptions, Empty, Result, Table, Typography } from 'antd';
import { useTranslation } from 'react-i18next';
import type { ProDescriptionsItemProps } from '@ant-design/pro-components';
import {
  DetailDrawerTemplate,
  DRAWER_CONFIG,
  WAREHOUSE_DETAIL_TABLE_STYLES,
  detailDrawerBasicColumn,
  useDetailDrawerDescriptionItems,
} from '../../../../../../components/layout-templates';
import { UniLifecycleStepper } from '../../../../../../components/uni-lifecycle';
import { DocumentTrackingTimelineBody, useDocumentTracking } from '../../../../../../components/document-tracking-panel';
import { alignDescriptionColumns } from '../../../sales-management/shared/documentFieldAlignment';
import { DictionaryLabel } from '../../../../../../components/dictionary-label';
import { formatDateTimeBySiteSetting } from '../../../../../../utils/format';
import {
  buildDocumentLineAttachmentsDrawerColumn,
  DOCUMENT_LINE_ATTACHMENT_UPLOAD_CATEGORY,
} from '../../../../components/documentLineAttachmentsColumns';
import { getOutboundLifecycle } from '../../../../utils/outboundLifecycle';
import { renderOutboundIssueTypeMarkerTag } from '../../shared/warehouseMarkerTags';
import {
  KUAIZHIZAO_OUTBOUND_FIELD_RESOURCE,
  renderWarehouseAmountDisplay,
  renderWarehousePartyNameDisplay,
  useWarehouseShowAmount,
} from '../../shared/warehouseAmountDisplay';
import {
  DocumentAttachmentsReadonly,
  documentAttachmentsFromRecord,
} from '../../../../components/DocumentAttachmentsReadonly';
import {
  outboundDocumentTrackingType,
  resolveOutboundHubDateRaw,
  resolveOutboundHubOperator,
  type OutboundHubOrder,
} from '../outboundHubTypes';

export type OutboundDetailRecord = OutboundHubOrder & {
  items?: unknown[];
};

const PLACEHOLDER: OutboundDetailRecord = { id: 0 };

export type OutboundDetailDrawerProps = {
  open: boolean;
  onClose: () => void;
  order: OutboundDetailRecord | null;
  loading?: boolean;
  error?: string | null;
  onRetry?: () => void;
  zIndex?: number;
  trackingRefreshKey?: number;
  extra?: React.ReactNode;
  supplementary?: React.ReactNode;
  lines?: React.ReactNode;
  linesTitle?: string;
  timeline?: React.ReactNode;
  notesEditor?: React.ReactNode;
  traceDocument?: React.ComponentProps<typeof DetailDrawerTemplate>['traceDocument'];
  showReadonlyActions?: boolean;
  editMode?: boolean;
};

export const OutboundDetailDrawer: React.FC<OutboundDetailDrawerProps> = ({
  open,
  onClose,
  order,
  loading = false,
  error = null,
  onRetry,
  zIndex,
  trackingRefreshKey = 0,
  extra,
  supplementary,
  lines,
  linesTitle,
  timeline,
  notesEditor,
  traceDocument,
  editMode = false,
}) => {
  const { t } = useTranslation();

  const contentReady = Boolean(order);
  const showError = Boolean(error) && !contentReady && !loading;
  const showLoading = loading || (!contentReady && !showError);
  const effective = order ?? PLACEHOLDER;
  const [showAmount] = useWarehouseShowAmount();
  const trackingType = outboundDocumentTrackingType(effective);
  const tracking = useDocumentTracking(
    open && contentReady ? trackingType : undefined,
    effective.id,
    trackingRefreshKey,
  );

  const lifecycle = useMemo(
    () => (contentReady ? getOutboundLifecycle(effective as Record<string, unknown>, t) : null),
    [contentReady, effective, t],
  );
  const nextSteps = lifecycle?.nextStepSuggestions;

  const code = String(effective.delivery_code || effective.picking_code || '').trim();
  const title = editMode
    ? `${t('common.edit')}${code ? ` - ${code}` : ''}`
    : `${t('app.kuaizhizao.warehouseOutbound.detail.title')}${code ? ` - ${code}` : ''}`;

  const showNotes = Boolean(notesEditor || effective.notes);
  const detailAttachments = useMemo(
    () => documentAttachmentsFromRecord(effective),
    [effective],
  );

  const basicColumns = useMemo(
    () =>
      alignDescriptionColumns([
        {
          title: t('app.kuaizhizao.warehouseOutbound.field.outboundCode'),
          dataIndex: 'delivery_code',
          render: (_, record) => {
            const display = String(record.delivery_code || record.picking_code || '').trim();
            return (
              <Typography.Text copyable={display ? { text: display } : undefined}>
                {display || '-'}
              </Typography.Text>
            );
          },
        },
        {
          title: t('app.kuaizhizao.warehouse.field.kingdeeBillNo'),
          key: 'kingdee_bill_no',
          dataIndex: 'kingdee_bill_no',
          render: (_, record) => {
            const display = String(record.kingdee_bill_no || '').trim();
            return display ? (
              <Typography.Text copyable={{ text: display }}>{display}</Typography.Text>
            ) : (
              '—'
            );
          },
        },
        {
          title: t('app.kuaizhizao.warehouseOutbound.field.outboundType'),
          dataIndex: 'outbound_type',
          render: (_, record) => renderOutboundIssueTypeMarkerTag(t, record.outbound_type),
        },
        ...(effective.customer_name
          ? [
              {
                title: t('app.kuaizhizao.warehouseOutbound.col.customer'),
                dataIndex: 'customer_name' as const,
                render: (_: unknown, record: OutboundDetailRecord) =>
                  renderWarehousePartyNameDisplay(
                    record.customer_name,
                    KUAIZHIZAO_OUTBOUND_FIELD_RESOURCE,
                    'customer_name',
                  ),
              },
            ]
          : []),
        ...(effective.outbound_type === 'sales_delivery' &&
        String((effective as { customer_order_no?: string }).customer_order_no ?? '').trim()
          ? [
              {
                title: t('app.kuaizhizao.salesOrder.customerOrderNo'),
                dataIndex: 'customer_order_no' as const,
              },
            ]
          : []),
        ...(effective.outbound_type === 'sales_delivery'
          ? [
              // 联系人 / 电话随订单带入；业务员 / 部门快照：建出库单时从来源订单带入
              { title: t('field.customer.contactPerson'), dataIndex: 'customer_contact' as const },
              { title: t('field.customer.phone'), dataIndex: 'customer_phone' as const },
              { title: t('app.kuaizhizao.salesOrder.salesman'), dataIndex: 'salesman_name' as const },
              { title: t('field.document.department'), dataIndex: 'department_name' as const },
            ]
          : []),
        ...(effective.supplier_name
          ? [
              {
                title: t('app.kuaizhizao.warehouseInbound.field.supplier'),
                dataIndex: 'supplier_name' as const,
                render: (_: unknown, record: OutboundDetailRecord) =>
                  renderWarehousePartyNameDisplay(
                    record.supplier_name,
                    KUAIZHIZAO_OUTBOUND_FIELD_RESOURCE,
                    'supplier_name',
                  ),
              },
            ]
          : []),
        ...(effective.work_order_code
          ? [
              {
                title: t('app.kuaizhizao.warehouseOutbound.col.workOrderCode'),
                dataIndex: 'work_order_code' as const,
                key: 'linked_work_order_code',
              },
            ]
          : []),
        {
          title: t('app.kuaizhizao.warehouseOutbound.field.warehouse'),
          dataIndex: 'warehouse_name',
        },
        {
          title: t('app.kuaizhizao.warehouseOutbound.col.outboundDate'),
          dataIndex: 'delivery_date',
          render: (_, record) => {
            const raw = resolveOutboundHubDateRaw(record);
            return raw ? formatDateTimeBySiteSetting(String(raw)) : '-';
          },
        },
        {
          title:
            effective.outbound_type === 'production_picking'
              ? t('app.kuaizhizao.warehouseOutbound.field.picker')
              : t('app.kuaizhizao.warehouseOutbound.col.operatorPerson'),
          dataIndex: 'operator_name',
          render: (_, record) => resolveOutboundHubOperator(record) || '-',
        },
        ...(effective.outbound_type === 'production_picking'
          ? [
              {
                // 领用部门（id + 名称快照）：退料单的经办部门从这里带
                title: t('field.document.department'),
                dataIndex: 'pick_department_name' as const,
                render: (_: unknown, record: OutboundDetailRecord) =>
                  String(record.pick_department_name ?? '').trim() || '—',
              },
            ]
          : []),
        {
          title: t('app.kuaizhizao.warehouseOutbound.col.totalQty'),
          dataIndex: 'total_quantity',
          render: (_, record) => {
            const fromApi = record.total_quantity;
            if (fromApi != null && fromApi !== '') return fromApi;
            const lines = Array.isArray(record.items) ? record.items : [];
            if (!lines.length) return '-';
            const sum = lines.reduce((acc, row) => {
              const r = row as Record<string, unknown>;
              const n = Number(
                r.required_quantity ?? r.delivery_quantity ?? r.picked_quantity ?? r.quantity ?? 0,
              );
              return acc + (Number.isFinite(n) ? n : 0);
            }, 0);
            return sum;
          },
        },
        ...(showAmount && effective.outbound_type === 'sales_delivery'
          ? [
              {
                title: t('app.kuaizhizao.warehouseCommon.colAmount'),
                dataIndex: 'total_amount' as const,
                render: (_: unknown, record: OutboundDetailRecord) =>
                  renderWarehouseAmountDisplay(
                    record.total_amount,
                    'amount',
                    KUAIZHIZAO_OUTBOUND_FIELD_RESOURCE,
                    'total_amount',
                  ),
              },
              // 未税金额 / 税额：出库行金额按行税率拆分汇总（后端派生）
              {
                title: t('field.document.untaxedAmount'),
                dataIndex: 'untaxed_amount' as const,
                render: (_: unknown, record: OutboundDetailRecord) =>
                  record.untaxed_amount == null
                    ? '—'
                    : renderWarehouseAmountDisplay(
                        record.untaxed_amount,
                        'amount',
                        KUAIZHIZAO_OUTBOUND_FIELD_RESOURCE,
                        'total_amount',
                      ),
              },
              {
                title: t('field.document.taxAmount'),
                dataIndex: 'tax_amount' as const,
                render: (_: unknown, record: OutboundDetailRecord) =>
                  record.tax_amount == null
                    ? '—'
                    : renderWarehouseAmountDisplay(
                        record.tax_amount,
                        'amount',
                        KUAIZHIZAO_OUTBOUND_FIELD_RESOURCE,
                        'total_amount',
                      ),
              },
            ]
          : []),
        ...(effective.outbound_type === 'sales_delivery'
          ? [
              // 物流组：发货方式随订单带入；承运商 / 物流单号出库时填，下推送货单带走
              {
                title: t('app.kuaizhizao.salesOrder.shippingMethod'),
                dataIndex: 'shipping_method' as const,
                render: (_: unknown, record: OutboundDetailRecord) => {
                  const val = record.shipping_method;
                  return val ? (
                    <DictionaryLabel
                      dictionaryCode="SHIPPING_METHOD"
                      value={val}
                      notFoundPlaceholder={val}
                    />
                  ) : (
                    '—'
                  );
                },
              },
              { title: t('app.kuaizhizao.deliveryNote.col.carrier'), dataIndex: 'carrier' as const },
              {
                title: t('app.kuaizhizao.deliveryNote.col.trackingNumber'),
                dataIndex: 'tracking_number' as const,
              },
              { title: t('app.kuaizhizao.salesOrder.shippingAddress'), dataIndex: 'shipping_address' as const, span: 3 },
            ]
          : []),
        {
          title: t('app.kuaizhizao.warehouseOutbound.col.totalSku'),
          dataIndex: 'total_items',
          render: (_, record) => {
            const fromApi = record.total_items;
            if (fromApi != null && fromApi !== '') return fromApi;
            const lines = Array.isArray(record.items) ? record.items : [];
            return lines.length || '-';
          },
        },
        ...(showNotes
          ? [
              {
                title: t('common.remark'),
                dataIndex: 'notes' as const,
                span: 3,
                render: (_: unknown, record: OutboundDetailRecord) =>
                  notesEditor ?? (
                    <Typography.Paragraph style={{ marginBottom: 0, whiteSpace: 'pre-wrap' }}>
                      {record.notes}
                    </Typography.Paragraph>
                  ),
              },
            ]
          : []),
        ...(detailAttachments.length
          ? [
              {
                title: t('app.kuaizhizao.warehouseInbound.field.attachments'),
                dataIndex: 'attachments' as const,
                span: 3,
                render: () => <DocumentAttachmentsReadonly attachments={detailAttachments} />,
              },
            ]
          : []),
      ] as ProDescriptionsItemProps<OutboundDetailRecord>[]),
    [
      detailAttachments,
      effective.customer_name,
      effective.supplier_name,
      effective.outbound_type,
      effective.work_order_code,
      notesEditor,
      showAmount,
      showNotes,
      t,
    ],
  );

  const items = (Array.isArray(effective.items) ? effective.items : []) as Array<Record<string, unknown>>;
  const showLineWorkOrder = items.some((row) => String(row.work_order_code || '').trim());

  const defaultLines = (
    <>
      <style>{WAREHOUSE_DETAIL_TABLE_STYLES}</style>
      {items.length > 0 ? (
        <Table
          className="warehouse-detail-table"
          size="small"
          rowKey={(r, idx) => String(r.id ?? r.material_id ?? idx)}
          pagination={false}
          scroll={{
            // 销售出库行多：行号 56 + 规格 / 型号 / 客户料号 / 客户品名 500 + 属性 140
            x:
              (showLineWorkOrder ? 1180 : 1040) +
              (effective.outbound_type === 'sales_delivery' ? 696 : 0),
          }}
          dataSource={items}
          columns={[
            ...(showLineWorkOrder
              ? [
                  {
                    title: t('app.kuaizhizao.warehouseOutbound.col.workOrderCode'),
                    dataIndex: 'work_order_code',
                    width: 140,
                    render: (v: unknown) => String(v || '').trim() || '-',
                  },
                ]
              : []),
            {
              title: t('app.kuaizhizao.warehouseOutbound.col.materialCode'),
              dataIndex: 'material_code',
              width: 120,
            },
            {
              title: t('app.kuaizhizao.warehouseOutbound.col.materialName'),
              dataIndex: 'material_name',
              width: 150,
            },
            {
              title: t('app.kuaizhizao.warehouseOutbound.col.deliveryQty'),
              dataIndex: 'delivery_quantity',
              width: 100,
              align: 'right' as const,
              render: (v: unknown, row: Record<string, unknown>) =>
                v ?? row.picked_quantity ?? row.quantity ?? '-',
            },
            {
              title: t('common.unit'),
              dataIndex: 'material_unit',
              width: 60,
              render: (v: unknown, row: Record<string, unknown>) => String(v ?? row.unit ?? '-'),
            },
            {
              title: t('app.kuaizhizao.warehouseOutbound.col.batchNo'),
              dataIndex: 'batch_number',
              width: 100,
            },
            { title: t('common.remark'), dataIndex: 'notes' },
            ...(effective.outbound_type === 'sales_delivery'
              ? [
                  buildDocumentLineAttachmentsDrawerColumn(
                    t,
                    DOCUMENT_LINE_ATTACHMENT_UPLOAD_CATEGORY.salesDelivery,
                  ),
                ]
              : []),
          ]}
        />
      ) : (
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description={t('app.kuaizhizao.warehouseOutbound.detail.noOperationLog')}
        />
      )}
    </>
  );

  const defaultTimeline =
    contentReady && effective.id != null ? (
      tracking.data && !tracking.loading ? (
        <DocumentTrackingTimelineBody data={tracking.data} />
      ) : tracking.error ? (
        <Typography.Text type="danger">{tracking.error}</Typography.Text>
      ) : null
    ) : null;

  const defaultTrace =
    contentReady && effective.id != null && trackingType
      ? {
          documentType: trackingType,
          documentId: Number(effective.id),
          selfDocumentId: Number(effective.id),
        }
      : undefined;

  const timeconfigBasicItems = useDetailDrawerDescriptionItems(
    basicColumns, effective,
    'outbound',
  );

  if (!open) return null;

  return (
    <DetailDrawerTemplate
      title={title}
      open={open}
      onClose={onClose}
      size={DRAWER_CONFIG.HALF_WIDTH}
      zIndex={zIndex}
      loading={showLoading}
      plainBody={
        showError ? (
          <Result
            status="error"
            title={error}
            extra={
              onRetry ? (
                <Button type="primary" onClick={onRetry}>
                  {t('common.retry', { defaultValue: '重试' })}
                </Button>
              ) : null
            }
          />
        ) : undefined
      }
      extra={contentReady ? extra ?? null : null}
      collaborationTitleSuffix={
        contentReady && nextSteps?.length ? (
          <Typography.Text type="secondary" style={{ fontSize: 13, fontWeight: 400 }}>
            {t('common.next')}：
            {nextSteps.join(t('components.uniLifecycle.nextStepSeparator'))}
          </Typography.Text>
        ) : undefined
      }
      collaborationAuditRecord={contentReady ? (effective as Record<string, unknown>) : null}
      basic={
        contentReady ? (
          <Descriptions
            column={detailDrawerBasicColumn(false)}
            size="small"
            items={timeconfigBasicItems}
          />
        ) : showError ? null : (
          <div style={{ minHeight: 80 }} />
        )
      }
      collaboration={
        contentReady && lifecycle && (lifecycle.mainStages ?? []).length > 0 ? (
          <UniLifecycleStepper
            steps={lifecycle.mainStages ?? []}
            status={lifecycle.status}
            showLabels
            nextStepSuggestions={lifecycle.nextStepSuggestions}
          />
        ) : null
      }
      supplementary={contentReady ? supplementary : undefined}
      linesTitle={linesTitle ?? t('app.kuaizhizao.warehouseOutbound.section.outboundDetails')}
      lines={contentReady ? (lines ?? defaultLines) : undefined}
      timeline={contentReady ? (timeline ?? defaultTimeline) : undefined}
      traceDocument={contentReady ? (traceDocument ?? defaultTrace) : undefined}
    />
  );
};

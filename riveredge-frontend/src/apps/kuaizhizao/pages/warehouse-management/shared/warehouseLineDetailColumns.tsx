/**
 * 出入库 Hub / 详情抽屉 — 明细行只读列（仓/位/批/序 + tracking 过滤）
 */

import type { ReactNode } from 'react';
import { Tag } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import type { TFunction } from 'i18next';
import { formatCurrencyAmount, formatCurrencyPrice, formatQuantity } from '../../../../../utils/format';
import { buildDocumentLineAuxQuantityDetailColumn } from '../../../../../components/quantity-with-unit';
import {
  formatVariantAttributesSummary,
  parseVariantAttributesValue,
} from '../../../../master-data/components/VariantAttributeFields';
import { purchaseReceiptDetailUnitPriceIncl } from '../../purchase-management/shared/purchaseOrderAmounts';
import {
  buildDocumentLineAttachmentsDrawerColumn,
  DOCUMENT_LINE_ATTACHMENT_UPLOAD_CATEGORY,
} from '../../../components/documentLineAttachmentsColumns';
import {
  appendWarehouseLineAmountColumns,
  KUAIZHIZAO_INBOUND_FIELD_RESOURCE,
  KUAIZHIZAO_OUTBOUND_FIELD_RESOURCE,
  renderWarehouseAmountDisplay,
} from './warehouseAmountDisplay';
import { filterWarehouseTrackingColumns, type WarehouseTrackingFlags } from './warehouseTrackingFlags';
import type { InboundReceiptType } from '../inbound/inboundHubTypes';
import { resolveInboundHubLineQuantity } from '../inbound/inboundHubNormalize';
import type { OutboundIssueType } from '../outbound/outboundHubTypes';

const dash = (v: unknown) => (v != null && String(v).trim() ? String(v) : '—');

const INBOUND_AUX_QUANTITY_TYPES = new Set<InboundReceiptType>([
  'purchase',
  'finished_goods',
  'sales_return',
  'other_inbound',
  'material_return',
  'production_return',
]);

const OUTBOUND_AUX_QUANTITY_TYPES = new Set<OutboundIssueType>([
  'production_picking',
  'sales_delivery',
  'other_outbound',
  'material_borrow',
  'purchase_return',
]);

function auxQuantityDetailColumn<T>(t: TFunction) {
  return buildDocumentLineAuxQuantityDetailColumn({ t, width: 120 }) as ColumnsType<T>[number];
}

function lineNoDetailColumn<T>(t: TFunction): ColumnsType<T>[number] {
  return {
    // 行号：下推 / 取单沿用来源行行号，手工建单按明细顺序
    title: t('app.kuaizhizao.salesOrder.lineNo'),
    dataIndex: 'line_no',
    width: 56,
    render: (v: unknown) => dash(v),
  };
}

/** 批次日期（所涉批号的生产日期 / 有效期快照）；租户没开批号管理时不展示 */
function batchDateDetailColumns<T>(
  t: TFunction,
  trackingFlags: WarehouseTrackingFlags,
): ColumnsType<T> {
  if (!trackingFlags.batchManagement) return [];
  return [
    {
      title: t('app.kuaizhizao.warehouseCommon.colProductionDate'),
      dataIndex: 'production_date',
      width: 110,
      render: (v: unknown) => (v ? String(v).slice(0, 10) : '—'),
    },
    {
      title: t('app.kuaizhizao.warehouseCommon.colExpiryDate'),
      dataIndex: 'expiry_date',
      width: 110,
      render: (v: unknown) => (v ? String(v).slice(0, 10) : '—'),
    },
  ];
}

export function renderInboundDetailSerialCell(
  t: TFunction,
  val: unknown,
): string {
  if (!Array.isArray(val) || val.length === 0) return '—';
  return t('app.kuaizhizao.warehouseInbound.detail.serialCount', { count: val.length });
}

export function parseOutboundLineSerialNumbers(raw: unknown): string[] {
  if (Array.isArray(raw)) return raw.map((x) => String(x).trim()).filter(Boolean);
  if (typeof raw === 'string' && raw.trim()) {
    try {
      const parsed = JSON.parse(raw) as unknown;
      if (Array.isArray(parsed)) {
        return parsed.map((x) => String(x).trim()).filter(Boolean);
      }
    } catch {
      /* ignore */
    }
  }
  return [];
}

export function buildInboundDetailMaterialCols(t: TFunction) {
  return [
    {
      title: t('app.kuaizhizao.warehouseInbound.col.materialCode'),
      dataIndex: 'material_code',
      width: 120,
      ellipsis: true,
    },
    {
      title: t('app.kuaizhizao.warehouseInbound.col.materialName'),
      dataIndex: 'material_name',
      width: 150,
      ellipsis: true,
    },
    {
      title: t('app.kuaizhizao.warehouseInbound.col.spec'),
      dataIndex: 'material_spec',
      width: 120,
      ellipsis: true,
      render: (v: unknown) => dash(v),
    },
    {
      title: t('app.kuaizhizao.warehouseInbound.col.model'),
      dataIndex: 'material_model',
      width: 100,
      ellipsis: true,
      render: (v: unknown) => dash(v),
    },
  ];
}

export type InboundHubDetailLineRow = Record<string, unknown> & {
  material_unit?: string;
  unit?: string;
  receipt_quantity?: number;
  return_quantity?: number;
};

export type BuildInboundHubDetailLineColumnsOptions = {
  t: TFunction;
  receiptType: InboundReceiptType | undefined;
  trackingFlags: WarehouseTrackingFlags;
  showAmount: boolean;
  /** 字段权限资源键；默认 kuaizhizao:inbound */
  fieldResource?: string;
  renderUnitCell: (row: InboundHubDetailLineRow) => ReactNode;
  renderLineQuantity?: (qty: unknown, unit?: string) => React.ReactNode;
};

function formatStoredLineMoney(raw: unknown): string {
  if (raw == null || raw === '') return '—';
  const amount = Number(raw);
  return Number.isFinite(amount) ? formatCurrencyAmount(amount) : '—';
}

export function buildPurchaseReceiptDetailFinanceColumns(
  t: TFunction,
): ColumnsType<InboundHubDetailLineRow> {
  return [
    {
      title: t('app.kuaizhizao.purchaseOrder.col.taxUnitPrice'),
      key: 'purchase_line_unit_incl',
      width: 104,
      align: 'right' as const,
      render: (_: unknown, row) => {
        const listUnit = purchaseReceiptDetailUnitPriceIncl(row);
        return listUnit != null ? formatCurrencyPrice(listUnit) : '—';
      },
    },
    {
      title: t('app.kuaizhizao.purchaseOrder.col.taxRate'),
      key: 'purchase_line_tax_rate',
      width: 72,
      align: 'right' as const,
      render: (_: unknown, row) => {
        if (row.tax_rate == null || row.tax_rate === '') return '—';
        const taxPct = Number(row.tax_rate);
        return Number.isFinite(taxPct) ? `${taxPct}%` : '—';
      },
    },
    {
      title: t('app.kuaizhizao.purchaseOrder.col.exclAmount'),
      key: 'purchase_line_excl',
      width: 112,
      align: 'right' as const,
      render: (_: unknown, row) => formatStoredLineMoney(row.total_amount),
    },
    {
      title: t('app.kuaizhizao.purchaseOrder.col.taxAmount'),
      key: 'purchase_line_tax',
      width: 104,
      align: 'right' as const,
      render: (_: unknown, row) => formatStoredLineMoney(row.tax_amount),
    },
    {
      title: t('app.kuaizhizao.purchaseOrder.col.inclTotal'),
      key: 'purchase_line_incl',
      width: 112,
      align: 'right' as const,
      render: (_: unknown, row) => formatStoredLineMoney(row.net_amount),
    },
  ];
}

function inboundTrackingTailCols(t: TFunction): ColumnsType<InboundHubDetailLineRow> {
  return [
    {
      title: t('app.kuaizhizao.warehouseInbound.col.warehouseName'),
      dataIndex: 'warehouse_name',
      width: 120,
      ellipsis: true,
      render: (v: unknown) => dash(v),
    },
    {
      title: t('app.kuaizhizao.warehouseInbound.col.locationCode'),
      dataIndex: 'location_code',
      width: 100,
      ellipsis: true,
      render: (v: unknown) => dash(v),
    },
    {
      title: t('app.kuaizhizao.warehouseInbound.col.batchNumber'),
      dataIndex: 'batch_number',
      width: 100,
      ellipsis: true,
      render: (v: unknown) => dash(v),
    },
    {
      title: t('app.kuaizhizao.warehouseInbound.col.serialNo'),
      dataIndex: 'serial_numbers',
      width: 88,
      render: (v: unknown) => renderInboundDetailSerialCell(t, v),
    },
  ];
}

export function buildInboundHubDetailLineColumns(
  options: BuildInboundHubDetailLineColumnsOptions,
): ColumnsType<InboundHubDetailLineRow> {
  const {
    t,
    receiptType,
    trackingFlags,
    showAmount,
    renderUnitCell,
    renderLineQuantity,
    fieldResource = KUAIZHIZAO_INBOUND_FIELD_RESOURCE,
  } = options;
  const materialCols = buildInboundDetailMaterialCols(t);
  const qtyRender =
    renderLineQuantity ??
    ((qty: unknown, unit?: string) => formatQuantity(qty as number | undefined) + (unit ? '' : ''));

  const withTracking = (cols: ColumnsType<InboundHubDetailLineRow>, amountOffset = 0) =>
    appendWarehouseLineAmountColumns(
      filterWarehouseTrackingColumns([...cols, ...inboundTrackingTailCols(t)], trackingFlags),
      t,
      showAmount,
      fieldResource,
      amountOffset,
    );

  if (receiptType === 'production_return') {
    return appendWarehouseLineAmountColumns(
      filterWarehouseTrackingColumns(
        [
          lineNoDetailColumn<InboundHubDetailLineRow>(t),
          ...materialCols,
          {
            title: t('common.unit'),
            dataIndex: 'material_unit',
            width: 72,
            render: (_: unknown, row) => renderUnitCell(row),
          },
          {
            title: t('app.kuaizhizao.warehouseInbound.col.returnQty'),
            dataIndex: 'return_quantity',
            width: 120,
            align: 'right' as const,
            render: (_: unknown, row) =>
              qtyRender(row.return_quantity, String(row.material_unit ?? row.unit ?? '')),
          },
          // 副数量：回链领料行时随领料行（按退料比例折算），也可在取单页手录
          auxQuantityDetailColumn<InboundHubDetailLineRow>(t),
          ...inboundTrackingTailCols(t),
          ...batchDateDetailColumns<InboundHubDetailLineRow>(t, trackingFlags),
          { title: t('common.remark'), dataIndex: 'notes', render: (v: unknown) => dash(v) },
        ],
        trackingFlags,
      ),
      t,
      showAmount,
      fieldResource,
    );
  }

  if (receiptType === 'purchase') {
    return withTracking(
      [
        {
          // 行号：下推 / 取单沿用来源行行号，手工建单按明细顺序
          title: t('app.kuaizhizao.salesOrder.lineNo'),
          dataIndex: 'line_no',
          width: 56,
          render: (v: unknown) => dash(v),
        },
        ...materialCols,
        {
          title: t('app.kuaizhizao.warehouseInbound.col.actualQty'),
          dataIndex: 'receipt_quantity',
          width: 112,
          align: 'right' as const,
          render: (_: unknown, row) => formatQuantity(row.receipt_quantity),
        },
        ...(receiptType && INBOUND_AUX_QUANTITY_TYPES.has(receiptType)
          ? [auxQuantityDetailColumn<InboundHubDetailLineRow>(t)]
          : []),
        {
          title: t('common.unit'),
          dataIndex: 'material_unit',
          width: 72,
          render: (_: unknown, row) => renderUnitCell(row),
        },
        ...buildPurchaseReceiptDetailFinanceColumns(t),
        {
          // 是否检验、质量要求承接收货通知行 / 订单行
          title: t('app.kuaizhizao.purchaseOrder.form.qualityRequirements'),
          dataIndex: 'quality_requirements',
          width: 140,
          ellipsis: true,
          render: (v: unknown) => dash(v),
        },
        {
          title: t('app.kuaizhizao.purchaseOrder.col.inspectionRequired'),
          dataIndex: 'inspection_required',
          width: 96,
          align: 'center' as const,
          render: (v: unknown) =>
            v == null ? dash(v) : v ? t('common.yes') : t('common.no'),
        },
        // 行附件列是按宽松行类型声明的共用构件，这里按入库明细行类型收窄
        buildDocumentLineAttachmentsDrawerColumn(
          t,
          DOCUMENT_LINE_ATTACHMENT_UPLOAD_CATEGORY.purchaseReceipt,
        ) as ColumnsType<InboundHubDetailLineRow>[number],
        // 批次日期：收货时录入或承接收货通知 / 订单行（模型字段 manufacturing_date 即生产日期）
        {
          title: t('app.kuaizhizao.warehouseCommon.colProductionDate'),
          dataIndex: 'manufacturing_date',
          width: 110,
          render: (v: unknown) => (v ? String(v).slice(0, 10) : '—'),
        },
        {
          title: t('app.kuaizhizao.warehouseCommon.colExpiryDate'),
          dataIndex: 'expiry_date',
          width: 110,
          render: (v: unknown) => (v ? String(v).slice(0, 10) : '—'),
        },
      ],
      -3,
    );
  }

  if (receiptType === 'outsource_receipt') {
    return appendWarehouseLineAmountColumns(
      filterWarehouseTrackingColumns(
        [
          ...materialCols,
          {
            title: t('app.kuaizhizao.warehouseInbound.col.thisReceiptOutsource'),
            dataIndex: 'receipt_quantity',
            width: 100,
            align: 'right' as const,
            render: (_: unknown, row) => formatQuantity(row.receipt_quantity),
          },
          {
            title: t('app.kuaizhizao.warehouseInbound.col.qualified'),
            dataIndex: 'qualified_quantity',
            width: 88,
            align: 'right' as const,
            render: (v: unknown) => formatQuantity(v),
          },
          {
            title: t('app.kuaizhizao.warehouseInbound.col.unqualified'),
            dataIndex: 'unqualified_quantity',
            width: 88,
            align: 'right' as const,
            render: (v: unknown) => formatQuantity(v),
          },
          {
            title: t('app.kuaizhizao.warehouseInbound.col.processWaste'),
            dataIndex: 'process_waste_qty',
            width: 72,
            align: 'right' as const,
            render: (v: unknown) => formatQuantity(v),
          },
          {
            title: t('app.kuaizhizao.warehouseInbound.col.materialWaste'),
            dataIndex: 'material_waste_qty',
            width: 72,
            align: 'right' as const,
            render: (v: unknown) => formatQuantity(v),
          },
          {
            title: t('common.unit'),
            dataIndex: 'material_unit',
            width: 72,
            render: (_: unknown, row) => renderUnitCell(row),
          },
          ...inboundTrackingTailCols(t),
        ],
        trackingFlags,
      ),
      t,
      showAmount,
      fieldResource,
    );
  }

  if (receiptType === 'finished_goods' || receiptType === 'semi_finished_goods') {
    return appendWarehouseLineAmountColumns(
      filterWarehouseTrackingColumns(
        [
          lineNoDetailColumn<InboundHubDetailLineRow>(t),
          {
            // 行工单：成品 / 半成品入库明细行各自的来源工单（一张入库单可合并多张工单）
            title: t('app.kuaizhizao.warehouseInbound.col.workOrderCode'),
            dataIndex: 'work_order_code',
            width: 132,
            ellipsis: true,
            render: (v: unknown) => dash(v),
          },
          ...materialCols,
          {
            title: t('common.quantity'),
            dataIndex: 'receipt_quantity',
            width: 100,
            align: 'right' as const,
            render: (_: unknown, row) => formatQuantity(row.receipt_quantity),
          },
          auxQuantityDetailColumn<InboundHubDetailLineRow>(t),
          {
            title: t('common.unit'),
            dataIndex: 'material_unit',
            width: 72,
            render: (_: unknown, row) => renderUnitCell(row),
          },
          {
            title: t('app.kuaizhizao.quality.common.columns.qualityStatus'),
            dataIndex: 'quality_status',
            width: 96,
            render: (v: unknown) => dash(v),
          },
          // 行仓库：确认入库 / 撤回冲减只认行上自己的仓库与库位
          ...inboundTrackingTailCols(t),
          ...batchDateDetailColumns<InboundHubDetailLineRow>(t, trackingFlags),
          { title: t('common.remark'), dataIndex: 'notes', render: (v: unknown) => dash(v) },
        ],
        trackingFlags,
      ),
      t,
      showAmount,
      fieldResource,
    );
  }

  return withTracking([
    ...materialCols,
    {
      title: t('common.quantity'),
      dataIndex: 'receipt_quantity',
      width: 100,
      align: 'right' as const,
      render: (_: unknown, row) =>
        formatQuantity(resolveInboundHubLineQuantity(row as Record<string, unknown>)),
    },
    ...(receiptType && INBOUND_AUX_QUANTITY_TYPES.has(receiptType)
      ? [auxQuantityDetailColumn<InboundHubDetailLineRow>(t)]
      : []),
    {
      title: t('common.unit'),
      dataIndex: 'material_unit',
      width: 72,
      render: (_: unknown, row) => renderUnitCell(row),
    },
  ]);
}

export type BuildOutboundHubDetailLineColumnsOptions = {
  t: TFunction;
  outboundType: OutboundIssueType | undefined;
  trackingFlags: WarehouseTrackingFlags;
  showAmount: boolean;
  /** 字段权限资源键；默认 kuaizhizao:outbound */
  fieldResource?: string;
  /** 销售出库表头价格类型；行已存单价的含税/未税口径由它决定 */
  priceType?: string | null;
};

function outboundTrackingTailCols(t: TFunction): ColumnsType<Record<string, unknown>> {
  return [
    {
      title: t('app.kuaizhizao.warehouseOutbound.col.warehouseName'),
      dataIndex: 'warehouse_name',
      width: 120,
      ellipsis: true,
      render: (v: unknown) => dash(v),
    },
    {
      title: t('app.kuaizhizao.warehouseOutbound.col.locationCode'),
      dataIndex: 'location_code',
      width: 100,
      ellipsis: true,
      render: (v: unknown, row) => dash(v ?? row.location_id),
    },
    {
      title: t('app.kuaizhizao.warehouseOutbound.col.batchNo'),
      dataIndex: 'batch_number',
      width: 100,
      render: (v: unknown) => dash(v),
    },
    {
      title: t('app.kuaizhizao.warehouseOutbound.col.serialNo'),
      dataIndex: 'serial_numbers',
      width: 120,
      render: (_: unknown, row) => {
        const serials = parseOutboundLineSerialNumbers(row.serial_numbers);
        return serials.length ? serials.join(', ') : '—';
      },
    },
  ];
}

function finiteStoredNumber(value: unknown): number | null {
  if (value == null || value === '') return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
}

/**
 * 销售出库行只存一个单价，口径随表头 price_type。另一列只按同一行已存税率拆算；
 * 税率缺失时留空，不把缺失当作零税率。
 */
function resolveSalesDeliveryDetailUnitPrices(
  row: Record<string, unknown>,
  priceType?: string | null,
): { incl: number | null; excl: number | null } {
  const stored = finiteStoredNumber(row.unit_price);
  const taxRate = finiteStoredNumber(row.tax_rate);
  if (stored == null) return { incl: null, excl: null };
  if (priceType === 'tax_exclusive') {
    return {
      excl: stored,
      incl: taxRate == null ? null : stored * (1 + taxRate / 100),
    };
  }
  return {
    incl: stored,
    excl: taxRate == null ? null : stored / (1 + taxRate / 100),
  };
}

function buildSalesDeliveryDualUnitPriceColumns(
  t: TFunction,
  fieldResource: string,
  priceType?: string | null,
): ColumnsType<Record<string, unknown>> {
  const renderPrice = (side: 'incl' | 'excl') => (_: unknown, row: Record<string, unknown>) => {
    const value = resolveSalesDeliveryDetailUnitPrices(row, priceType)[side];
    return renderWarehouseAmountDisplay(value, 'price', fieldResource, 'unit_price');
  };
  return [
    {
      title: t('app.kuaizhizao.warehouseCommon.colUnitPriceInclTax'),
      key: 'sales_delivery_unit_price_incl',
      width: 104,
      align: 'right' as const,
      render: renderPrice('incl'),
    },
    {
      title: t('app.kuaizhizao.warehouseCommon.colUnitPriceExclTax'),
      key: 'sales_delivery_unit_price_excl',
      width: 104,
      align: 'right' as const,
      render: renderPrice('excl'),
    },
  ];
}

export function buildOutboundHubDetailLineColumns(
  options: BuildOutboundHubDetailLineColumnsOptions,
): ColumnsType<Record<string, unknown>> {
  const {
    t,
    outboundType,
    trackingFlags,
    showAmount,
    fieldResource = KUAIZHIZAO_OUTBOUND_FIELD_RESOURCE,
    priceType,
  } = options;
  const tail = filterWarehouseTrackingColumns(outboundTrackingTailCols(t), trackingFlags);

  if (outboundType === 'production_picking') {
    return [
      lineNoDetailColumn<Record<string, unknown>>(t),
      { title: t('app.kuaizhizao.warehouseOutbound.col.materialCode'), dataIndex: 'material_code', width: 120 },
      { title: t('app.kuaizhizao.warehouseOutbound.col.materialName'), dataIndex: 'material_name', width: 150 },
      {
        title: t('app.kuaizhizao.warehouseCommon.colSpec'),
        dataIndex: 'material_spec',
        width: 120,
        ellipsis: true,
        render: (v: unknown) => dash(v),
      },
      {
        title: t('app.kuaizhizao.warehouseInbound.col.model'),
        dataIndex: 'material_model',
        width: 100,
        ellipsis: true,
        render: (v: unknown) => dash(v),
      },
      {
        title: t('app.kuaizhizao.warehouseOutbound.col.requiredQty'),
        dataIndex: 'required_quantity',
        width: 100,
        align: 'right' as const,
        render: (_: unknown, row) => formatQuantity(row.required_quantity as number | undefined),
      },
      ...(outboundType && OUTBOUND_AUX_QUANTITY_TYPES.has(outboundType)
        ? [auxQuantityDetailColumn<Record<string, unknown>>(t)]
        : []),
      {
        title: t('app.kuaizhizao.warehouseOutbound.col.pickedQty'),
        dataIndex: 'picked_quantity',
        width: 100,
        align: 'right' as const,
        render: (_: unknown, row) => formatQuantity(row.picked_quantity as number | undefined),
      },
      { title: t('common.unit'), dataIndex: 'material_unit', width: 60 },
      ...tail,
      // 批次日期：所发批号的生产日期 / 有效期快照（录了批号才取）
      ...batchDateDetailColumns<Record<string, unknown>>(t, trackingFlags),
      { title: t('common.remark'), dataIndex: 'notes', render: (v: unknown) => dash(v) },
    ];
  }

  if (outboundType === 'sales_delivery') {
    const withAmount = appendWarehouseLineAmountColumns(
      filterWarehouseTrackingColumns(
        [
          { title: t('app.kuaizhizao.salesOrder.lineNo'), dataIndex: 'line_no', width: 56 },
          { title: t('app.kuaizhizao.warehouseOutbound.col.materialCode'), dataIndex: 'material_code', width: 120 },
          {
            title: t('app.kuaizhizao.warehouseOutbound.col.materialName'),
            dataIndex: 'material_name',
            width: 150,
            // 赠品行（来源订单行 / 通知行是赠品）标出来，金额为 0
            render: (value: unknown, row: Record<string, unknown>) => (
              <span>
                {String(value ?? '')}
                {row.is_gift ? (
                  <Tag color="orange" style={{ marginLeft: 6 }}>{t('app.kuaizhizao.sales.isGift')}</Tag>
                ) : null}
              </span>
            ),
          },
          // 物料快照：规格 / 型号 / 客户料号 / 客户品名（沿用来源订单行、通知行的快照）
          {
            title: t('app.kuaizhizao.warehouseCommon.colSpec'),
            dataIndex: 'material_spec',
            width: 120,
            ellipsis: true,
            render: (v: unknown) => dash(v),
          },
          {
            title: t('app.kuaizhizao.warehouseInbound.col.model'),
            dataIndex: 'material_model',
            width: 100,
            ellipsis: true,
            render: (v: unknown) => dash(v),
          },
          {
            title: t('app.master-data.priceBook.customerMaterialCode', '客户料号'),
            dataIndex: 'partner_material_code',
            width: 120,
            ellipsis: true,
            render: (v: unknown) => dash(v),
          },
          {
            title: t('app.master-data.priceBook.customerMaterialName', '客户品名'),
            dataIndex: 'partner_material_name',
            width: 160,
            ellipsis: true,
            render: (v: unknown) => dash(v),
          },
          {
            title: t('app.kuaizhizao.salesOrder.customerOrderNo'),
            dataIndex: 'customer_order_no',
            width: 120,
            ellipsis: true,
            render: (v: unknown) => dash(v),
          },
          {
            // 属性（配置件）：随来源通知行 / 订单行带到出库行
            title: t('app.kuaizhizao.salesOrder.variantAttributes'),
            dataIndex: 'variant_attributes',
            width: 140,
            ellipsis: true,
            render: (v: unknown) =>
              dash(formatVariantAttributesSummary(parseVariantAttributesValue(v)) || null),
          },
          {
            title: t('app.kuaizhizao.warehouseOutbound.col.deliveryQty'),
            dataIndex: 'delivery_quantity',
            width: 100,
            align: 'right' as const,
            render: (_: unknown, row) => formatQuantity(row.delivery_quantity as number | undefined),
          },
          ...(outboundType && OUTBOUND_AUX_QUANTITY_TYPES.has(outboundType)
            ? [auxQuantityDetailColumn<Record<string, unknown>>(t)]
            : []),
          { title: t('common.unit'), dataIndex: 'material_unit', width: 60 },
          ...tail,
          { title: t('common.remark'), dataIndex: 'notes' },
          buildDocumentLineAttachmentsDrawerColumn(
            t,
            DOCUMENT_LINE_ATTACHMENT_UPLOAD_CATEGORY.salesDelivery,
          ),
        ],
        trackingFlags,
      ),
      t,
      showAmount,
      fieldResource,
      -2,
    );
    if (showAmount) {
      const priceIdx = withAmount.findIndex((col) => col.dataIndex === 'unit_price');
      const taxCol = {
        title: t('app.kuaizhizao.salesOrder.taxRate'),
        dataIndex: 'tax_rate',
        width: 80,
        align: 'right' as const,
      };
      const dualPriceCols = buildSalesDeliveryDualUnitPriceColumns(t, fieldResource, priceType);
      if (priceIdx >= 0) {
        withAmount.splice(priceIdx, 1, ...dualPriceCols);
        withAmount.splice(priceIdx, 0, taxCol);
      } else {
        withAmount.push(taxCol, ...dualPriceCols);
      }
    }
    return withAmount;
  }

  return filterWarehouseTrackingColumns(
    [
      { title: t('app.kuaizhizao.warehouseOutbound.col.materialCode'), dataIndex: 'material_code', width: 120 },
      { title: t('app.kuaizhizao.warehouseOutbound.col.materialName'), dataIndex: 'material_name', width: 150 },
      {
        title: t('app.kuaizhizao.warehouseOutbound.col.deliveryQty'),
        key: 'qty',
        width: 100,
        align: 'right' as const,
        render: (_: unknown, row) =>
          formatQuantity(
            (row.delivery_quantity ??
              row.picked_quantity ??
              row.outbound_quantity ??
              row.borrow_quantity ??
              row.quantity) as number | undefined,
          ),
      },
      ...(outboundType && OUTBOUND_AUX_QUANTITY_TYPES.has(outboundType)
        ? [auxQuantityDetailColumn<Record<string, unknown>>(t)]
        : []),
      { title: t('common.unit'), dataIndex: 'material_unit', width: 60 },
      ...tail,
    ],
    trackingFlags,
  );
}

export const INBOUND_DETAIL_ITEMS_MIN_WIDTH = 2080;

import React, { forwardRef, useCallback, useImperativeHandle, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useLocation, useNavigate } from 'react-router-dom';
import { App, Select } from 'antd';
import { ThemedSegmented } from '../../../../../components/themed-segmented';
import {
  UniPullQueryModal,
  PULL_SOURCE_REFERENCE,
  isPullOpenLineSelectable,
  isPullWorkOrderFgLineSelectable,
  isPullableScope,
  loadPullSourceReferenceOptions,
  readPullOpenLineHandoffAuxQty,
  renderPullCapabilityTag,
  toUniPullQueryHttpParams,
  useUniPullQuery,
  buildPullQueryCurrentStockColumn,
  buildPullQueryMaterialIdentityColumn,
  buildPullQueryPartnerDocumentColumn,
  buildDefaultPullOpenLineQtyColumns,
} from '../../../../../components/uni-pull-query';
import { formatBusinessDateOnly, formatQuantity } from '../../../../../utils/format';
import {
  warehouseApi,
  type OutsourceInboundPullLine,
  type ProductionReturnPullLine,
  type PurchaseReceiptNoticePullLine,
  type ProductionInboundNoticePullLine,
  type PurchaseReceiptOrderPullLine,
  type SalesReturnOrderPullLine,
  type WorkOrderFinishedGoodsPullLine,
} from '../../../services/warehouse-execution';
import type { InboundReceiptType } from './inboundHubTypes';
import { qualityApi } from '../../../services/quality-execution';
import { type InboundOutsourcePullType } from './inboundCreateConfig';
import type { PurchaseReceiptPoComposePayload } from './inboundPullEntryTypes';
import {
  inboundOutsourceEntryPath,
  inboundOutsourceListPathForPullType,
  inboundProductionReturnEntryPath,
  inboundReceiptNoticeEntryPath,
  inboundWorkOrderEntryPath,
  productionReceiptCreatePath,
  purchaseReceiptCreatePath,
  resolveInboundListPath,
} from './inboundPaths';
import { resolveKuaizhizaoDocumentAction } from '../../../constants/documentActionRegistry';
import { getApiErrorMessage } from '../../../../../utils/errorHandler';
import { qualityInspectionCapabilityReasonMessage } from '../../../../../hooks/useDocumentCapabilities';

const INBOUND_HOST_RESOURCE = 'kuaizhizao:inbound';

export type { InboundPullDirectConfirmTarget, PurchaseReceiptEntryHandoff } from './inboundPullEntryTypes';
export type { PurchaseReceiptPoComposePayload } from './inboundPullEntryTypes';

export type InboundQuickPullKey =
  | 'purchase_order'
  | 'receipt_notice'
  | 'production_inbound_notice'
  | 'work_order'
  | 'production_return'
  | 'sales_return'
  | 'outsource'
  | 'finished_goods_inspection'
  | 'incoming_inspection';

export type InboundQuickPullModalsRef = {
  open: (key: InboundQuickPullKey) => void;
};

export type InboundQuickPullSuccess = {
  /** 取单已建草稿后直接打开采购入库编辑弹窗（收货通知等仍走此路径） */
  editPurchaseReceiptId?: number;
  /** 采购订单取单：先打开编辑弹窗，保存时再建单 */
  purchaseReceiptPoCompose?: PurchaseReceiptPoComposePayload;
  inboundOpenDetail?: { id: number; receipt_type: 'finished_goods' };
};

type PullReceiptNoticeCandidate = PurchaseReceiptNoticePullLine;
type PullProductionInboundNoticeCandidate = ProductionInboundNoticePullLine;

/** 独立录入页按一张来源单打开；跨来源多选时沿用“仅首条生效”的既有取单提示口径。 */
function rowsBelongingToFirstSource<T>(
  rows: T[],
  sourceId: (row: T) => number | undefined,
): { rows: T[]; omitted: boolean; sourceId?: number } {
  const firstId = rows.map((row) => Number(sourceId(row))).find((id) => Number.isFinite(id) && id > 0);
  if (firstId == null || !(firstId > 0)) return { rows: [], omitted: rows.length > 0 };
  const kept = rows.filter((row) => Number(sourceId(row)) === firstId);
  return { rows: kept, omitted: kept.length !== rows.length, sourceId: firstId };
}

function mapProductionInboundNoticePullLine(
  row: ProductionInboundNoticePullLine,
): PullProductionInboundNoticeCandidate {
  const qty = Number(row.max_push_quantity ?? row.notice_quantity ?? 0);
  return {
    ...row,
    suggested_quantity: qty,
    pushed_quantity: Number(row.pushed_quantity ?? 0),
    remaining_quantity: qty,
  };
}

function resolveProductionInboundNoticeReceiptKindFilter(
  scoped?: readonly InboundReceiptType[],
): string | undefined {
  if (!scoped?.length) return undefined;
  const hasFg = scoped.includes('finished_goods');
  const hasSf = scoped.includes('semi_finished_goods');
  if (hasFg && !hasSf) return 'finished_goods';
  if (hasSf && !hasFg) return 'semi_finished_goods';
  return undefined;
}
type PullSalesOrderCandidate = SalesReturnOrderPullLine;
type PullPurchaseOrderCandidate = PurchaseReceiptOrderPullLine;

type PullWorkOrderCandidate = WorkOrderFinishedGoodsPullLine;
type PullProductionReturnCandidate = ProductionReturnPullLine;
type PullOutsourceWoCandidate = OutsourceInboundPullLine;

type PullFinishedGoodsInspectionCandidate = {
  id: number;
  inspection_code?: string;
  work_order_code?: string;
  material_code?: string;
  material_name?: string;
  material_spec?: string;
  qualified_quantity?: number;
  status?: string;
  quality_status?: string;
  capabilities?: {
    push_inbound?: { allowed?: boolean; reason?: string | null };
  };
};

type PullIncomingInspectionCandidate = {
  id: number;
  inspection_code?: string;
  purchase_order_id?: number;
  purchase_order_code?: string;
  purchase_receipt_code?: string;
  supplier_name?: string;
  material_code?: string;
  material_name?: string;
  material_spec?: string;
  qualified_quantity?: number;
  source_type?: string;
  status?: string;
  quality_status?: string;
  capabilities?: {
    push_inbound?: { allowed?: boolean; reason?: string | null };
  };
};

type InboundQuickPullModalsProps = {
  onSuccess: (result?: InboundQuickPullSuccess) => void;
  hubScopedReceiptTypes?: readonly InboundReceiptType[];
};

const InboundQuickPullModals = forwardRef<InboundQuickPullModalsRef, InboundQuickPullModalsProps>(
  ({ onSuccess, hubScopedReceiptTypes }, ref) => {
    const { t } = useTranslation();
    const { message: messageApi } = App.useApp();
    const navigate = useNavigate();
    const location = useLocation();
    const inboundFormListPath = useMemo(() => resolveInboundListPath(location.pathname), [location.pathname]);
    const pullFromPurchaseOrderAction = resolveKuaizhizaoDocumentAction(t, 'purchase_receipt.pull_from_purchase_order');
    const pullFromReceiptNoticeAction = resolveKuaizhizaoDocumentAction(t, 'purchase_receipt.pull_from_receipt_notice');
    const pullFromProductionInboundNoticeAction = resolveKuaizhizaoDocumentAction(
      t,
      'finished_goods_receipt.pull_from_production_inbound_notice',
    );
    const pullFromWorkOrderAction = resolveKuaizhizaoDocumentAction(t, 'inbound.pull_from_work_order');
    const productionInboundNoticeReceiptKindFilter = useMemo(
      () => resolveProductionInboundNoticeReceiptKindFilter(hubScopedReceiptTypes),
      [hubScopedReceiptTypes],
    );
    const pullFromProductionReturnAction = resolveKuaizhizaoDocumentAction(t, 'inbound.pull_from_work_order_for_production_return');
    const pullFromSalesOrderAction = resolveKuaizhizaoDocumentAction(t, 'inbound.pull_from_sales_order');
    const pullFromOutsourceWorkOrderAction = resolveKuaizhizaoDocumentAction(t, 'inbound.pull_from_outsource_work_order');
    const pullFromFinishedGoodsInspectionAction = resolveKuaizhizaoDocumentAction(
      t,
      'inbound.pull_from_finished_goods_inspection',
    );
    const pullFromIncomingInspectionAction = resolveKuaizhizaoDocumentAction(
      t,
      'inbound.pull_from_incoming_inspection',
    );

    const [outsourcePullType, setOutsourcePullType] = useState<InboundOutsourcePullType>('outsource_receipt');
    const outsourcePullTypeRef = useRef<InboundOutsourcePullType>('outsource_receipt');
    const pullSourceOrderIdRef = useRef<number | undefined>(undefined);
    const pullSourceNoticeIdRef = useRef<number | undefined>(undefined);
    const pullSourceProductionInboundNoticeIdRef = useRef<number | undefined>(undefined);
    const pullSourceSalesOrderIdRef = useRef<number | undefined>(undefined);
    const pullSourceWorkOrderIdRef = useRef<number | undefined>(undefined);
    const pullSourceReturnWorkOrderIdRef = useRef<number | undefined>(undefined);
    const pullSourceOutsourceIdRef = useRef<number | undefined>(undefined);
    const [pullSourceOrderId, setPullSourceOrderId] = useState<number | undefined>();
    const [pullSourceNoticeId, setPullSourceNoticeId] = useState<number | undefined>();
    const [pullSourceProductionInboundNoticeId, setPullSourceProductionInboundNoticeId] = useState<
      number | undefined
    >();
    const [pullSourceSalesOrderId, setPullSourceSalesOrderId] = useState<number | undefined>();
    const [pullSourceOrderOptions, setPullSourceOrderOptions] = useState<Array<{ value: number; label: string }>>([]);
    const [pullSourceNoticeOptions, setPullSourceNoticeOptions] = useState<Array<{ value: number; label: string }>>([]);
    const [pullSourceProductionInboundNoticeOptions, setPullSourceProductionInboundNoticeOptions] = useState<
      Array<{ value: number; label: string }>
    >([]);
    const [pullSourceSalesOrderOptions, setPullSourceSalesOrderOptions] = useState<Array<{ value: number; label: string }>>([]);
    const [pullSourceWorkOrderId, setPullSourceWorkOrderId] = useState<number | undefined>();
    const [pullSourceReturnWorkOrderId, setPullSourceReturnWorkOrderId] = useState<number | undefined>();
    const [pullSourceOutsourceId, setPullSourceOutsourceId] = useState<number | undefined>();
    const [pullSourceWorkOrderOptions, setPullSourceWorkOrderOptions] = useState<Array<{ value: number; label: string }>>([]);
    const [pullSourceOutsourceOptions, setPullSourceOutsourceOptions] = useState<Array<{ value: number; label: string }>>([]);

    const pullDocumentScopeOptions = useMemo(
      () => [
        { label: t('components.uniPullQuery.scopePullable'), value: 'pullable' },
        { label: t('components.uniPullQuery.scopeAll'), value: 'all' },
      ],
      [t],
    );

    const pullFromPurchaseOrderQuery = useUniPullQuery<PullPurchaseOrderCandidate>({
      rowKey: 'id',
      selectionType: 'checkbox',
      scopeOptions: pullDocumentScopeOptions,
      defaultScope: 'pullable',
      onOpen: () => {
        pullSourceOrderIdRef.current = undefined;
        setPullSourceOrderId(undefined);
        void loadPullSourceReferenceOptions({
          resource: PULL_SOURCE_REFERENCE.purchaseOrder,
          hostResource: INBOUND_HOST_RESOURCE,
        })
          .then(setPullSourceOrderOptions)
          .catch((error: unknown) => {
            messageApi.error(getApiErrorMessage(error, t('app.kuaizhizao.warehouseInbound.pull.po.loadSourceFailed')));
            setPullSourceOrderOptions([]);
          });
      },
      loadData: async (params) => {
        const { scope } = params;
        try {
          const listRes = await warehouseApi.purchaseReceipt.listPurchaseOrderPullLines({
            ...toUniPullQueryHttpParams(params),
            order_id: pullSourceOrderIdRef.current,
            pullable_only: isPullableScope(scope),
          });
          return { data: listRes?.data ?? [], total: listRes?.total ?? 0 };
        } catch (error: unknown) {
          messageApi.error(getApiErrorMessage(error, t('app.kuaizhizao.warehouseInbound.pull.po.loadFailed')));
          return { data: [], total: 0 };
        }
      },
      isRowDisabled: (record) => !isPullOpenLineSelectable(record),
      onConfirm: async (_keys, rows) => {
        const selectedRows = rows.filter((row) => isPullOpenLineSelectable(row));
        if (!selectedRows.length) {
          messageApi.warning(t('app.kuaizhizao.warehouseInbound.pull.po.selectLinesFirst'));
          return;
        }
        const supplierKeys = new Set(
          selectedRows
            .map((row) => {
              const sid = Number(row.supplier_id);
              if (Number.isFinite(sid) && sid > 0) return `id:${sid}`;
              const name = String(row.supplier_name ?? '').trim();
              return name ? `name:${name}` : '';
            })
            .filter(Boolean),
        );
        if (supplierKeys.size !== 1) {
          messageApi.warning(t('app.kuaizhizao.warehouseInbound.pull.po.sameSupplierRequired'));
          return;
        }
        const purchaseOrderIds = [
          ...new Set(selectedRows.map((row) => Number(row.order_id)).filter((id) => id > 0)),
        ].sort((a, b) => a - b);
        const purchaseOrderId = purchaseOrderIds[0] ?? Number(selectedRows[0].order_id);
        const quantities: Record<number, number> = {};
        const auxQuantities: Record<number, number> = {};
        for (const row of selectedRows) {
          const lineId = Number(row.id);
          if (!(lineId > 0)) continue;
          const qty = Number(row.remaining_quantity ?? row.suggested_quantity ?? 0);
          if (qty > 0) quantities[lineId] = qty;
          const handoffAux = readPullOpenLineHandoffAuxQty(row);
          if (handoffAux != null) auxQuantities[lineId] = handoffAux;
        }
        if (!Object.keys(quantities).length) {
          messageApi.warning(t('app.kuaizhizao.warehouseInbound.pull.po.selectLinesFirst'));
          return;
        }
        pullFromPurchaseOrderQuery.closeModal();
        onSuccess({
          purchaseReceiptPoCompose: {
            purchaseOrderId,
            purchaseOrderIds,
            quantities,
            auxQuantities,
            batchNumbers: {},
            lineWh: {},
            lineLoc: {},
            lineLocCode: {},
            lineSerials: {},
          },
        });
      },
    });

    const pullFromReceiptNoticeQuery = useUniPullQuery<PullReceiptNoticeCandidate>({
      rowKey: 'id',
      selectionType: 'checkbox',
      scopeOptions: pullDocumentScopeOptions,
      defaultScope: 'pullable',
      onOpen: () => {
        pullSourceNoticeIdRef.current = undefined;
        setPullSourceNoticeId(undefined);
        void loadPullSourceReferenceOptions({
          resource: PULL_SOURCE_REFERENCE.receiptNotice,
          hostResource: INBOUND_HOST_RESOURCE,
        })
          .then(setPullSourceNoticeOptions)
          .catch((error: unknown) => {
            messageApi.error(getApiErrorMessage(error, t('app.kuaizhizao.warehouseInbound.pull.receiptNotice.loadSourceFailed')));
            setPullSourceNoticeOptions([]);
          });
      },
      loadData: async (params) => {
        const { scope } = params;
        try {
          const listRes = await warehouseApi.purchaseReceipt.listReceiptNoticePullLines({
            ...toUniPullQueryHttpParams(params),
            notice_id: pullSourceNoticeIdRef.current,
            pullable_only: isPullableScope(scope),
          });
          return { data: listRes?.data ?? [], total: listRes?.total ?? 0 };
        } catch (error: unknown) {
          messageApi.error(getApiErrorMessage(error, t('app.kuaizhizao.warehouseInbound.pull.receiptNotice.loadFailed')));
          return { data: [], total: 0 };
        }
      },
      isRowDisabled: (record) => !isPullOpenLineSelectable(record),
      onConfirm: async (_keys, rows) => {
        const selectable = rows.filter((row) => isPullOpenLineSelectable(row));
        if (!selectable.length) {
          messageApi.warning(t('app.kuaizhizao.warehouseInbound.pull.receiptNotice.selectLinesFirst'));
          return;
        }
        const source = rowsBelongingToFirstSource(selectable, (row) => row.notice_id);
        if (!source.sourceId || !source.rows.length) {
          messageApi.warning(t('app.kuaizhizao.warehouseInbound.pull.receiptNotice.selectLinesFirst'));
          return;
        }
        if (source.omitted) {
          messageApi.info(t('components.uniPullQuery.multiSelectedFirstOnly'));
        }
        const selectedItemIds = source.rows.map((row) => Number(row.id)).filter((id) => id > 0);
        pullFromReceiptNoticeQuery.closeModal();
        navigate(inboundReceiptNoticeEntryPath(source.sourceId), {
          state: { selectedItemIds },
        });
      },
    });

    const pullFromProductionInboundNoticeQuery = useUniPullQuery<PullProductionInboundNoticeCandidate>({
      rowKey: 'id',
      selectionType: 'checkbox',
      scopeOptions: pullDocumentScopeOptions,
      defaultScope: 'pullable',
      onOpen: () => {
        pullSourceProductionInboundNoticeIdRef.current = undefined;
        setPullSourceProductionInboundNoticeId(undefined);
        void loadPullSourceReferenceOptions({
          resource: PULL_SOURCE_REFERENCE.productionInboundNotice,
          hostResource: INBOUND_HOST_RESOURCE,
        })
          .then(setPullSourceProductionInboundNoticeOptions)
          .catch((error: unknown) => {
            messageApi.error(
              getApiErrorMessage(
                error,
                t('app.kuaizhizao.warehouseInbound.pull.productionInboundNotice.loadSourceFailed'),
              ),
            );
            setPullSourceProductionInboundNoticeOptions([]);
          });
      },
      loadData: async (params) => {
        const { scope } = params;
        try {
          const listRes = await warehouseApi.finishedGoodsReceipt.listProductionInboundNoticePullLines({
            ...toUniPullQueryHttpParams(params),
            notice_id: pullSourceProductionInboundNoticeIdRef.current,
            pullable_only: isPullableScope(scope),
            ...(productionInboundNoticeReceiptKindFilter
              ? { receipt_kind: productionInboundNoticeReceiptKindFilter }
              : {}),
          });
          const rows = (listRes?.data ?? []).map(mapProductionInboundNoticePullLine);
          return { data: rows, total: listRes?.total ?? 0 };
        } catch (error: unknown) {
          messageApi.error(
            getApiErrorMessage(error, t('app.kuaizhizao.warehouseInbound.pull.productionInboundNotice.loadFailed')),
          );
          return { data: [], total: 0 };
        }
      },
      isRowDisabled: (record) => !isPullOpenLineSelectable(record),
      onConfirm: async (_keys, rows) => {
        const selectable = rows.filter((row) => isPullOpenLineSelectable(row));
        if (!selectable.length) {
          messageApi.warning(t('app.kuaizhizao.warehouseInbound.pull.productionInboundNotice.selectLinesFirst'));
          return;
        }
        const firstKind =
          String(selectable[0]?.receipt_kind ?? '').trim() === 'semi_finished_goods'
            ? 'semi_finished_goods'
            : 'finished_goods';
        const kindRows = selectable.filter((row) => {
          const rowKind =
            String(row.receipt_kind ?? '').trim() === 'semi_finished_goods'
              ? 'semi_finished_goods'
              : 'finished_goods';
          return rowKind === firstKind;
        });
        if (kindRows.length !== selectable.length) {
          messageApi.info(t('components.uniPullQuery.multiSelectedFirstOnly'));
        }
        const items = kindRows
          .map((row) => ({
            production_inbound_notice_item_id: Number(row.id),
            work_order_id: row.work_order_id != null && Number(row.work_order_id) > 0 ? Number(row.work_order_id) : undefined,
            work_order_code: row.work_order_code ? String(row.work_order_code) : undefined,
            material_id: row.material_id != null && Number(row.material_id) > 0 ? Number(row.material_id) : undefined,
            material_code: row.material_code ? String(row.material_code) : '',
            material_name: row.material_name ? String(row.material_name) : '',
            material_spec: row.material_spec != null ? String(row.material_spec) : undefined,
            material_unit: row.unit ? String(row.unit) : '',
            receipt_quantity: Number(row.remaining_quantity ?? row.max_push_quantity ?? row.notice_quantity ?? 0),
            warehouse_id: row.warehouse_id != null && Number(row.warehouse_id) > 0 ? Number(row.warehouse_id) : undefined,
            warehouse_name: row.warehouse_name ? String(row.warehouse_name) : undefined,
            location_id: row.location_id != null && Number(row.location_id) > 0 ? Number(row.location_id) : undefined,
            location_code: row.location_code ? String(row.location_code) : undefined,
            batch_number: row.batch_number ? String(row.batch_number) : undefined,
            production_date: row.production_date ?? undefined,
            expiry_date: row.expiry_date ?? undefined,
            aux_quantity:
              row.remaining_aux_quantity != null
                ? Number(row.remaining_aux_quantity)
                : row.aux_quantity != null
                  ? Number(row.aux_quantity)
                  : undefined,
            aux_unit: row.aux_unit ? String(row.aux_unit) : undefined,
            unit_conversion_rate:
              row.unit_conversion_rate != null ? Number(row.unit_conversion_rate) : undefined,
            notes: row.notes ? String(row.notes) : undefined,
          }))
          .filter((row) => row.production_inbound_notice_item_id > 0 && row.material_id != null && row.receipt_quantity > 0);
        if (!items.length) {
          messageApi.warning(t('app.kuaizhizao.warehouseInbound.pull.productionInboundNotice.selectLinesFirst'));
          return;
        }
        pullFromProductionInboundNoticeQuery.closeModal();
        navigate(productionReceiptCreatePath(firstKind, inboundFormListPath), {
          state: {
            productionInboundNoticeCompose: {
              items,
            },
          },
        });
      },
    });

    const pullFromWorkOrderQuery = useUniPullQuery<PullWorkOrderCandidate>({
      rowKey: 'id',
      selectionType: 'checkbox',
      scopeOptions: pullDocumentScopeOptions,
      defaultScope: 'pullable',
      onOpen: () => {
        pullSourceWorkOrderIdRef.current = undefined;
        setPullSourceWorkOrderId(undefined);
        void loadPullSourceReferenceOptions({
          resource: PULL_SOURCE_REFERENCE.workOrder,
          hostResource: INBOUND_HOST_RESOURCE,
        })
          .then(setPullSourceWorkOrderOptions)
          .catch((error: unknown) => {
            messageApi.error(getApiErrorMessage(error, t('app.kuaizhizao.warehouseInbound.pull.workOrder.loadSourceFailed')));
            setPullSourceWorkOrderOptions([]);
          });
      },
      loadData: async (params) => {
        const { scope } = params;
        try {
          const listRes = await warehouseApi.finishedGoodsReceipt.listWorkOrderPullLines({
            ...toUniPullQueryHttpParams(params),
            work_order_id: pullSourceWorkOrderIdRef.current,
            pullable_only: isPullableScope(scope),
          });
          return { data: listRes?.data ?? [], total: listRes?.total ?? 0 };
        } catch (error: unknown) {
          messageApi.error(getApiErrorMessage(error, t('app.kuaizhizao.warehouseInbound.pull.workOrder.loadFailed')));
          return { data: [], total: 0 };
        }
      },
      isRowDisabled: (record) => !isPullWorkOrderFgLineSelectable(record),
      onConfirm: async (_keys, rows) => {
        const selectable = rows.filter((row) => isPullWorkOrderFgLineSelectable(row));
        if (!selectable.length) {
          messageApi.warning(t('app.kuaizhizao.warehouseInbound.pull.workOrder.selectLinesFirst'));
          return;
        }
        const source = rowsBelongingToFirstSource(selectable, (row) => row.work_order_id);
        if (!source.sourceId || !source.rows.length) {
          messageApi.warning(t('app.kuaizhizao.warehouseInbound.pull.workOrder.selectLinesFirst'));
          return;
        }
        if (source.omitted) {
          messageApi.info(t('components.uniPullQuery.multiSelectedFirstOnly'));
        }
        const selectedMaterialIds = source.rows
          .map((row) => Number(row.material_id))
          .filter((id) => id > 0);
        pullFromWorkOrderQuery.closeModal();
        navigate(inboundWorkOrderEntryPath(source.sourceId), {
          state: { selectedMaterialIds },
        });
      },
    });

    const pullFromProductionReturnQuery = useUniPullQuery<PullProductionReturnCandidate>({
      rowKey: 'id',
      selectionType: 'checkbox',
      scopeOptions: pullDocumentScopeOptions,
      defaultScope: 'pullable',
      onOpen: () => {
        pullSourceReturnWorkOrderIdRef.current = undefined;
        setPullSourceReturnWorkOrderId(undefined);
        void loadPullSourceReferenceOptions({
          resource: PULL_SOURCE_REFERENCE.workOrder,
          hostResource: INBOUND_HOST_RESOURCE,
        })
          .then(setPullSourceWorkOrderOptions)
          .catch((error: unknown) => {
            messageApi.error(getApiErrorMessage(error, t('app.kuaizhizao.warehouseInbound.pull.productionReturn.loadSourceFailed')));
            setPullSourceWorkOrderOptions([]);
          });
      },
      loadData: async (params) => {
        const { scope } = params;
        try {
          const listRes = await warehouseApi.productionReturn.listPickingItemPullLines({
            ...toUniPullQueryHttpParams(params),
            work_order_id: pullSourceReturnWorkOrderIdRef.current,
            pullable_only: isPullableScope(scope),
          });
          return { data: listRes?.data ?? [], total: listRes?.total ?? 0 };
        } catch (error: unknown) {
          messageApi.error(getApiErrorMessage(error, t('app.kuaizhizao.warehouseInbound.pull.productionReturn.loadFailed')));
          return { data: [], total: 0 };
        }
      },
      isRowDisabled: (record) => !isPullOpenLineSelectable(record),
      onConfirm: async (_keys, rows) => {
        const selectable = rows.filter((row) => isPullOpenLineSelectable(row));
        if (!selectable.length) {
          messageApi.warning(t('app.kuaizhizao.warehouseInbound.pull.productionReturn.selectLinesFirst'));
          return;
        }
        const source = rowsBelongingToFirstSource(selectable, (row) => row.picking_id);
        if (!source.sourceId || !source.rows.length) {
          messageApi.warning(t('app.kuaizhizao.warehouseInbound.pull.productionReturn.selectLinesFirst'));
          return;
        }
        if (source.omitted) {
          messageApi.info(t('components.uniPullQuery.multiSelectedFirstOnly'));
        }
        const selectedPickingItemIds = source.rows.map((row) => Number(row.id)).filter((id) => id > 0);
        const workOrderId = Number(source.rows[0]?.work_order_id);
        pullFromProductionReturnQuery.closeModal();
        navigate(inboundProductionReturnEntryPath(workOrderId, inboundFormListPath), {
          state: { selectedPickingItemIds },
        });
      },
    });

    const pullFromSalesOrderQuery = useUniPullQuery<PullSalesOrderCandidate>({
      rowKey: 'id',
      selectionType: 'checkbox',
      scopeOptions: pullDocumentScopeOptions,
      defaultScope: 'pullable',
      onOpen: () => {
        pullSourceSalesOrderIdRef.current = undefined;
        setPullSourceSalesOrderId(undefined);
        void loadPullSourceReferenceOptions({
          resource: PULL_SOURCE_REFERENCE.salesOrder,
          hostResource: INBOUND_HOST_RESOURCE,
        })
          .then(setPullSourceSalesOrderOptions)
          .catch((error: unknown) => {
            messageApi.error(getApiErrorMessage(error, t('app.kuaizhizao.warehouseInbound.pull.salesReturn.loadSourceFailed')));
            setPullSourceSalesOrderOptions([]);
          });
      },
      loadData: async (params) => {
        const { scope } = params;
        try {
          const listRes = await warehouseApi.salesReturn.listSalesOrderPullLines({
            ...toUniPullQueryHttpParams(params),
            sales_order_id: pullSourceSalesOrderIdRef.current,
            pullable_only: isPullableScope(scope),
          });
          return { data: listRes?.data ?? [], total: listRes?.total ?? 0 };
        } catch (error: unknown) {
          messageApi.error(getApiErrorMessage(error, t('app.kuaizhizao.warehouseInbound.pull.salesReturn.loadFailed')));
          return { data: [], total: 0 };
        }
      },
      isRowDisabled: (record) => !isPullOpenLineSelectable(record),
      onConfirm: async (_keys, rows) => {
        const selectedIds = rows
          .filter((row) => isPullOpenLineSelectable(row))
          .map((row) => Number(row.id))
          .filter((id) => id > 0);
        if (!selectedIds.length) {
          messageApi.warning(t('app.kuaizhizao.warehouseInbound.pull.salesReturn.selectLinesFirst'));
          return;
        }
        try {
          const res = await warehouseApi.salesReturn.pullFromSalesOrderItems(selectedIds);
          messageApi.success(
            res.message ||
              t('app.kuaizhizao.shipmentNotice.createFromSourceSuccess', {
                source: pullFromSalesOrderAction.sourceLabel,
                target: pullFromSalesOrderAction.targetLabel,
              }),
          );
          pullFromSalesOrderQuery.closeModal();
          onSuccess();
        } catch (error: unknown) {
          messageApi.error(
            getApiErrorMessage(
              error,
              t('app.kuaizhizao.shipmentNotice.createFromSourceFailed', {
                source: pullFromSalesOrderAction.sourceLabel,
                target: pullFromSalesOrderAction.targetLabel,
              }),
            ),
          );
        }
      },
    });

    const pullFromOutsourceWorkOrderQuery = useUniPullQuery<PullOutsourceWoCandidate>({
      rowKey: 'id',
      selectionType: 'checkbox',
      scopeOptions: pullDocumentScopeOptions,
      defaultScope: 'pullable',
      onOpen: () => {
        pullSourceOutsourceIdRef.current = undefined;
        setPullSourceOutsourceId(undefined);
        void loadPullSourceReferenceOptions({
          resource: PULL_SOURCE_REFERENCE.outsourceWorkOrder,
          hostResource: INBOUND_HOST_RESOURCE,
        })
          .then(setPullSourceOutsourceOptions)
          .catch((error: unknown) => {
            messageApi.error(getApiErrorMessage(error, t('app.kuaizhizao.warehouseInbound.pull.outsource.loadSourceFailed')));
            setPullSourceOutsourceOptions([]);
          });
      },
      onClose: () => {
        setOutsourcePullType('outsource_receipt');
      },
      loadData: async (params) => {
        const { scope } = params;
        try {
          const listRes = await warehouseApi.outsourceInbound.listPullLines({
            pull_type: outsourcePullTypeRef.current,
            ...toUniPullQueryHttpParams(params),
            outsource_work_order_id: pullSourceOutsourceIdRef.current,
            pullable_only: isPullableScope(scope),
          });
          return { data: listRes?.data ?? [], total: listRes?.total ?? 0 };
        } catch (error: unknown) {
          messageApi.error(getApiErrorMessage(error, t('app.kuaizhizao.warehouseInbound.pull.outsource.loadFailed')));
          return { data: [], total: 0 };
        }
      },
      isRowDisabled: (record) => !isPullOpenLineSelectable(record),
      onConfirm: async (_keys, rows) => {
        const selectable = rows.filter((row) => isPullOpenLineSelectable(row));
        if (!selectable.length) {
          messageApi.warning(t('app.kuaizhizao.warehouseInbound.pull.outsource.selectLinesFirst'));
          return;
        }
        const source = rowsBelongingToFirstSource(selectable, (row) => row.outsource_work_order_id);
        if (!source.sourceId || !source.rows.length) {
          messageApi.warning(t('app.kuaizhizao.warehouseInbound.pull.outsource.selectLinesFirst'));
          return;
        }
        if (source.omitted) {
          messageApi.info(t('components.uniPullQuery.multiSelectedFirstOnly'));
        }
        const pullType = outsourcePullTypeRef.current;
        const selectedLineKeys = source.rows
          .map((row) => {
            if (pullType === 'outsource_material_return') {
              const issueId = Number(row.issue_id ?? 0);
              const materialId = Number(row.material_id ?? 0);
              return issueId > 0 && materialId > 0 ? `issue-${issueId}-mat-${materialId}` : '';
            }
            if (pullType === 'outsource_product_return') {
              const receiptId = Number(row.receipt_id ?? row.id ?? 0);
              return receiptId > 0 ? `receipt-${receiptId}` : '';
            }
            return '';
          })
          .filter(Boolean);
        pullFromOutsourceWorkOrderQuery.closeModal();
        navigate(
          inboundOutsourceEntryPath(
            source.sourceId,
            pullType,
            inboundOutsourceListPathForPullType(pullType),
          ),
          { state: { selectedLineKeys } },
        );
      },
    });
    outsourcePullTypeRef.current = outsourcePullType;

    const isPullFqcInboundSelectable = useCallback(
      (record: PullFinishedGoodsInspectionCandidate) =>
        record.capabilities?.push_inbound?.allowed === true,
      [],
    );

    const pullFromFinishedGoodsInspectionQuery = useUniPullQuery<PullFinishedGoodsInspectionCandidate>({
      rowKey: 'id',
      selectionType: 'checkbox',
      scopeOptions: pullDocumentScopeOptions,
      defaultScope: 'pullable',
      loadData: async (params) => {
        const { scope } = params;
        try {
          const response = await qualityApi.finishedGoodsInspection.list({
            ...toUniPullQueryHttpParams(params),
          });
          const list = Array.isArray(response)
            ? response
            : (response as { data?: unknown[]; items?: unknown[] })?.data
              ?? (response as { items?: unknown[] })?.items
              ?? [];
          const rows = (Array.isArray(list) ? list : []) as PullFinishedGoodsInspectionCandidate[];
          const filtered = isPullableScope(scope)
            ? rows.filter((row) => isPullFqcInboundSelectable(row))
            : rows;
          return {
            data: filtered,
            total: Number((response as { total?: number })?.total ?? filtered.length),
          };
        } catch (error: unknown) {
          messageApi.error(
            getApiErrorMessage(error, t('app.kuaizhizao.warehouseInbound.pull.fqc.loadFailed')),
          );
          return { data: [], total: 0 };
        }
      },
      isRowDisabled: (record) => !isPullFqcInboundSelectable(record),
      onConfirm: async (_keys, rows) => {
        const selectable = rows.filter((row) => isPullFqcInboundSelectable(row));
        if (!selectable.length) {
          messageApi.warning(t('app.kuaizhizao.warehouseInbound.pull.fqc.selectFirst'));
          return;
        }
        const row = selectable[0];
        const inspectionId = Number(row.id);
        if (!(inspectionId > 0)) {
          messageApi.warning(t('app.kuaizhizao.warehouseInbound.pull.fqc.selectFirst'));
          return;
        }
        if (selectable.length > 1) {
          messageApi.info(t('components.uniPullQuery.multiSelectedFirstOnly'));
        }
        try {
          const [preview, detailRaw] = await Promise.all([
            qualityApi.finishedGoodsInspection.previewPushToInbound(String(inspectionId)),
            qualityApi.finishedGoodsInspection.get(String(inspectionId)),
          ]);
          const previewData = preview as {
            has_blocking_issues?: boolean;
            blocking_reason?: string;
            receipt_kind?: string;
            items?: Array<Record<string, unknown>>;
          };
          const line = previewData.items?.[0];
          const qty = Number(line?.max_push_quantity ?? 0);
          if (previewData.has_blocking_issues || !line || !(qty > 0)) {
            messageApi.warning(
              qualityInspectionCapabilityReasonMessage(previewData.blocking_reason, t) ||
                t('app.kuaizhizao.warehouseInbound.pull.fqc.noInboundLines'),
            );
            return;
          }
          const detail = detailRaw as Record<string, unknown>;
          const receiptKind =
            String(previewData.receipt_kind ?? '').trim() === 'semi_finished_goods'
              ? 'semi_finished_goods'
              : 'finished_goods';
          const inspectionCode = String(detail.inspection_code ?? row.inspection_code ?? '').trim();
          pullFromFinishedGoodsInspectionQuery.closeModal();
          navigate(productionReceiptCreatePath(receiptKind, inboundFormListPath), {
            state: {
              productionInboundNoticeCompose: {
                notes: inspectionCode
                  ? t('app.kuaizhizao.warehouseInbound.fqcCompose.defaultNotes', {
                      code: inspectionCode,
                    })
                  : undefined,
                items: [
                  {
                    quality_inspection_id: inspectionId,
                    work_order_id:
                      detail.work_order_id != null && Number(detail.work_order_id) > 0
                        ? Number(detail.work_order_id)
                        : undefined,
                    work_order_code:
                      detail.work_order_code != null ? String(detail.work_order_code) : undefined,
                    material_id: Number(line.material_id ?? detail.material_id ?? 0) || undefined,
                    material_code: String(line.material_code ?? detail.material_code ?? ''),
                    material_name: String(line.material_name ?? detail.material_name ?? ''),
                    material_spec:
                      line.material_spec != null
                        ? String(line.material_spec)
                        : detail.material_spec != null
                          ? String(detail.material_spec)
                          : undefined,
                    material_model:
                      detail.material_model != null ? String(detail.material_model) : undefined,
                    material_unit: String(detail.material_unit ?? line.unit ?? '个'),
                    receipt_quantity: qty,
                    warehouse_id:
                      line.warehouse_id != null && Number(line.warehouse_id) > 0
                        ? Number(line.warehouse_id)
                        : undefined,
                    warehouse_name:
                      line.warehouse_name != null ? String(line.warehouse_name) : undefined,
                    batch_number:
                      detail.batch_number != null && String(detail.batch_number).trim()
                        ? String(detail.batch_number).trim()
                        : undefined,
                  },
                ],
              },
            },
          });
        } catch (error: unknown) {
          messageApi.error(
            getApiErrorMessage(
              error,
              t('app.kuaizhizao.shipmentNotice.createFromSourceFailed', {
                source: pullFromFinishedGoodsInspectionAction.sourceLabel,
                target: pullFromFinishedGoodsInspectionAction.targetLabel,
              }),
            ),
          );
        }
      },
    });

    const isPullIqcInboundSelectable = useCallback(
      (record: PullIncomingInspectionCandidate) =>
        record.capabilities?.push_inbound?.allowed === true,
      [],
    );

    const pullFromIncomingInspectionQuery = useUniPullQuery<PullIncomingInspectionCandidate>({
      rowKey: 'id',
      selectionType: 'checkbox',
      scopeOptions: pullDocumentScopeOptions,
      defaultScope: 'pullable',
      loadData: async (params) => {
        const { scope } = params;
        try {
          const response = await qualityApi.incomingInspection.list({
            ...toUniPullQueryHttpParams(params),
          });
          const list = Array.isArray(response)
            ? response
            : (response as { data?: unknown[]; items?: unknown[] })?.data
              ?? (response as { items?: unknown[] })?.items
              ?? [];
          const rows = (Array.isArray(list) ? list : []) as PullIncomingInspectionCandidate[];
          const filtered = isPullableScope(scope)
            ? rows.filter((row) => isPullIqcInboundSelectable(row))
            : rows;
          return {
            data: filtered,
            total: Number((response as { total?: number })?.total ?? filtered.length),
          };
        } catch (error: unknown) {
          messageApi.error(
            getApiErrorMessage(error, t('app.kuaizhizao.warehouseInbound.pull.iqc.loadFailed')),
          );
          return { data: [], total: 0 };
        }
      },
      isRowDisabled: (record) => !isPullIqcInboundSelectable(record),
      onConfirm: async (_keys, rows) => {
        const selectable = rows.filter((row) => isPullIqcInboundSelectable(row));
        if (!selectable.length) {
          messageApi.warning(t('app.kuaizhizao.warehouseInbound.pull.iqc.selectFirst'));
          return;
        }
        const row = selectable[0];
        const inspectionId = Number(row.id);
        if (!(inspectionId > 0)) {
          messageApi.warning(t('app.kuaizhizao.warehouseInbound.pull.iqc.selectFirst'));
          return;
        }
        if (selectable.length > 1) {
          messageApi.info(t('components.uniPullQuery.multiSelectedFirstOnly'));
        }
        try {
          const preview = (await qualityApi.incomingInspection.previewPushToPurchaseReceipt(
            String(inspectionId),
          )) as {
            has_blocking_issues?: boolean;
            blocking_reason?: string;
            purchase_order_id?: number;
            purchase_order_code?: string;
            inspection_code?: string;
            order_code?: string;
            po_allocations?: Array<{ purchase_order_item_id?: number; quantity?: number }>;
          };
          const allocations = Array.isArray(preview.po_allocations) ? preview.po_allocations : [];
          if (preview.has_blocking_issues || !allocations.length) {
            messageApi.warning(
              qualityInspectionCapabilityReasonMessage(preview.blocking_reason, t) ||
                t('app.kuaizhizao.warehouseInbound.pull.iqc.noInboundLines'),
            );
            return;
          }
          const quantities: Record<number, number> = {};
          const incomingInspectionByPoItem: Record<number, number> = {};
          for (const alloc of allocations) {
            const poItemId = Number(alloc.purchase_order_item_id);
            const qty = Number(alloc.quantity);
            if (!(poItemId > 0) || !(qty > 0)) continue;
            quantities[poItemId] = qty;
            incomingInspectionByPoItem[poItemId] = inspectionId;
          }
          const purchaseOrderId = Number(preview.purchase_order_id ?? row.purchase_order_id ?? 0);
          if (!(purchaseOrderId > 0) || !Object.keys(quantities).length) {
            messageApi.warning(t('app.kuaizhizao.warehouseInbound.pull.iqc.noInboundLines'));
            return;
          }
          const inspectionCode = String(row.inspection_code ?? preview.order_code ?? '').trim();
          pullFromIncomingInspectionQuery.closeModal();
          navigate(purchaseReceiptCreatePath(inboundFormListPath), {
            state: {
              purchaseReceiptPoCompose: {
                purchaseOrderId,
                purchaseOrderIds: [purchaseOrderId],
                quantities,
                incomingInspectionByPoItem,
                batchNumbers: {},
                lineWh: {},
                lineLoc: {},
                lineLocCode: {},
                lineSerials: {},
                notes: inspectionCode
                  ? t('app.kuaizhizao.warehouseInbound.iqcCompose.defaultNotes', {
                      code: inspectionCode,
                    })
                  : undefined,
              } satisfies PurchaseReceiptPoComposePayload,
            },
          });
        } catch (error: unknown) {
          messageApi.error(
            getApiErrorMessage(
              error,
              t('app.kuaizhizao.shipmentNotice.createFromSourceFailed', {
                source: pullFromIncomingInspectionAction.sourceLabel,
                target: pullFromIncomingInspectionAction.targetLabel,
              }),
            ),
          );
        }
      },
    });

    const outsourcePullTypeOptions = useMemo(
      (): { label: string; value: InboundOutsourcePullType }[] => [
        { label: t('app.kuaizhizao.warehouseInbound.pull.outsourceType.receipt'), value: 'outsource_receipt' },
        { label: t('app.kuaizhizao.warehouseInbound.pull.outsourceType.materialReturn'), value: 'outsource_material_return' },
        { label: t('app.kuaizhizao.warehouseInbound.pull.outsourceType.productReturn'), value: 'outsource_product_return' },
      ],
      [t],
    );

    useImperativeHandle(ref, () => ({
      open: (key: InboundQuickPullKey) => {
        if (key === 'purchase_order') {
          pullFromPurchaseOrderQuery.openModal();
          return;
        }
        if (key === 'receipt_notice') {
          pullFromReceiptNoticeQuery.openModal();
          return;
        }
        if (key === 'production_inbound_notice') {
          pullFromProductionInboundNoticeQuery.openModal();
          return;
        }
        if (key === 'work_order') {
          pullFromWorkOrderQuery.openModal();
          return;
        }
        if (key === 'production_return') {
          pullFromProductionReturnQuery.openModal();
          return;
        }
        if (key === 'sales_return') {
          pullFromSalesOrderQuery.openModal();
          return;
        }
        if (key === 'finished_goods_inspection') {
          pullFromFinishedGoodsInspectionQuery.openModal();
          return;
        }
        if (key === 'incoming_inspection') {
          pullFromIncomingInspectionQuery.openModal();
          return;
        }
        if (key === 'outsource') {
          setOutsourcePullType('outsource_receipt');
          pullFromOutsourceWorkOrderQuery.openModal();
          return;
        }
        setOutsourcePullType('outsource_receipt');
        pullFromOutsourceWorkOrderQuery.openModal();
      },
    }));

    const pullOpenQtyPairColumns = useMemo(
      () =>
        buildDefaultPullOpenLineQtyColumns(t, {
          keys: {
            suggested: 'app.kuaizhizao.purchaseOrder.col.orderedQty',
            pushed: 'app.kuaizhizao.purchaseOrder.pull.col.convertedQty',
          },
          includeRemaining: false,
          widths: { suggested: 100, pushed: 112 },
        }),
      [t],
    );

    const pullOpenQtyTripleColumns = useMemo(
      () =>
        buildDefaultPullOpenLineQtyColumns(t, {
          includeRemaining: true,
          widths: { suggested: 100, pushed: 100, remaining: 100 },
        }),
      [t],
    );

    const poPullColumns = useMemo(
      () => [
        {
          title: t('components.uniPullQuery.documentDateColumn'),
          dataIndex: 'document_date',
          width: 112,
          sorter: (a: PullPurchaseOrderCandidate, b: PullPurchaseOrderCandidate) => {
            const dateCmp = String(a.document_date || a.order_date || '').localeCompare(
              String(b.document_date || b.order_date || ''),
            );
            if (dateCmp !== 0) return dateCmp;
            return String(a.order_code || '').localeCompare(String(b.order_code || ''));
          },
          defaultSortOrder: 'descend' as const,
          render: (_: unknown, record: PullPurchaseOrderCandidate) => {
            const raw = record.document_date || record.order_date;
            return raw ? formatBusinessDateOnly(String(raw)) : '-';
          },
        },
        buildPullQueryPartnerDocumentColumn<PullPurchaseOrderCandidate>(t, {
          titleKey: 'app.kuaizhizao.warehouseInbound.col.poCode',
          codeDataIndex: 'order_code',
          partnerField: 'supplier_name',
        }),
        buildPullQueryMaterialIdentityColumn<PullPurchaseOrderCandidate>(t),
        buildPullQueryCurrentStockColumn<PullPurchaseOrderCandidate>(t),
        ...pullOpenQtyPairColumns,
        {
          title: t('app.kuaizhizao.purchaseOrder.form.lineNotes'),
          dataIndex: 'line_notes',
          width: 160,
          ellipsis: true,
          render: (v: string | null | undefined) => (v && String(v).trim() ? String(v) : '-'),
        },
        {
          title: t('app.kuaizhizao.purchaseOrder.col.buyer'),
          dataIndex: 'buyer_name',
          width: 100,
          ellipsis: true,
          render: (v: string | null | undefined) => (v && String(v).trim() ? String(v) : '-'),
        },
      ],
      [t, pullOpenQtyPairColumns],
    );

    const receiptNoticePullColumns = useMemo(
      () => [
        buildPullQueryPartnerDocumentColumn<PullReceiptNoticeCandidate>(t, {
          titleKey: 'app.kuaizhizao.warehouseInbound.col.noticeCode',
          codeDataIndex: 'notice_code',
          partnerField: 'supplier_name',
        }),
        buildPullQueryMaterialIdentityColumn<PullReceiptNoticeCandidate>(t),
        {
          title: t('components.uniPullQuery.documentDateColumn'),
          dataIndex: 'document_date',
          width: 112,
          sorter: (a: PullReceiptNoticeCandidate, b: PullReceiptNoticeCandidate) =>
            String(a.document_date || a.planned_receipt_date || '').localeCompare(
              String(b.document_date || b.planned_receipt_date || ''),
            ),
          defaultSortOrder: 'descend' as const,
          render: (_: unknown, record: PullReceiptNoticeCandidate) => {
            const raw = record.document_date || record.planned_receipt_date;
            return raw ? formatBusinessDateOnly(String(raw)) : '-';
          },
        },
        ...pullOpenQtyTripleColumns,
        {
          title: t('app.kuaizhizao.warehouseInbound.pull.gateStatus'),
          key: 'convert_status',
          width: 100,
          align: 'center' as const,
          render: (_: unknown, record: PullReceiptNoticeCandidate) =>
            renderPullCapabilityTag(
              Number(record.remaining_quantity ?? 0) > 0,
              t('app.kuaizhizao.warehouseInbound.pull.canCreate'),
              t('app.kuaizhizao.purchaseRequisition.pull.cannotCreate'),
            ),
        },
      ],
      [t],
    );

    const productionInboundNoticePullColumns = useMemo(
      () => [
        buildPullQueryPartnerDocumentColumn<PullProductionInboundNoticeCandidate>(t, {
          titleKey: 'app.kuaizhizao.warehouseInbound.col.productionInboundNoticeCode',
          codeDataIndex: 'notice_code',
          partnerField: 'work_order_code',
        }),
        buildPullQueryMaterialIdentityColumn<PullProductionInboundNoticeCandidate>(t),
        {
          title: t('app.kuaizhizao.productionInboundNotice.columns.warehouse'),
          dataIndex: 'warehouse_name',
          width: 120,
          ellipsis: true,
        },
        ...pullOpenQtyTripleColumns,
        {
          title: t('app.kuaizhizao.warehouseInbound.pull.gateStatus'),
          key: 'convert_status',
          width: 100,
          align: 'center' as const,
          render: (_: unknown, record: PullProductionInboundNoticeCandidate) =>
            renderPullCapabilityTag(
              Number(record.remaining_quantity ?? 0) > 0,
              t('app.kuaizhizao.warehouseInbound.pull.canCreate'),
              t('app.kuaizhizao.purchaseRequisition.pull.cannotCreate'),
            ),
        },
      ],
      [pullOpenQtyTripleColumns, t],
    );

    const workOrderPullColumns = useMemo(
      () => [
        { title: t('app.kuaizhizao.warehouseInbound.col.workOrderCode'), dataIndex: 'work_order_code', width: 168, ellipsis: true },
        buildPullQueryMaterialIdentityColumn<PullWorkOrderCandidate>(t),
        ...pullOpenQtyTripleColumns,
        {
          title: t('app.kuaizhizao.warehouseInbound.pull.gateStatus'),
          key: 'convert_status',
          width: 100,
          align: 'center' as const,
          render: (_: unknown, record: PullWorkOrderCandidate) =>
            renderPullCapabilityTag(
              isPullWorkOrderFgLineSelectable(record),
              t('app.kuaizhizao.warehouseInbound.pull.canCreate'),
              t('app.kuaizhizao.purchaseRequisition.pull.cannotCreate'),
            ),
        },
      ],
      [t],
    );

    const productionReturnPullColumns = useMemo(
      () => [
        { title: t('app.kuaizhizao.warehouseInbound.col.workOrderCode'), dataIndex: 'work_order_code', width: 168, ellipsis: true },
        { title: t('app.kuaizhizao.warehouseInbound.pull.productionReturn.pickingLabel'), dataIndex: 'picking_code', width: 168, ellipsis: true },
        buildPullQueryMaterialIdentityColumn<PullProductionReturnCandidate>(t),
        ...pullOpenQtyTripleColumns,
        {
          title: t('app.kuaizhizao.warehouseInbound.pull.gateStatus'),
          key: 'convert_status',
          width: 100,
          align: 'center' as const,
          render: (_: unknown, record: PullProductionReturnCandidate) =>
            renderPullCapabilityTag(
              Number(record.remaining_quantity ?? 0) > 0,
              t('app.kuaizhizao.warehouseInbound.pull.canCreate'),
              t('app.kuaizhizao.purchaseRequisition.pull.cannotCreate'),
            ),
        },
      ],
      [t],
    );

    const salesReturnPullColumns = useMemo(
      () => [
        buildPullQueryPartnerDocumentColumn<PullSalesOrderCandidate>(t, {
          titleKey: 'app.kuaizhizao.warehouseInbound.col.salesOrderCode',
          codeDataIndex: 'order_code',
          partnerField: 'customer_name',
        }),
        buildPullQueryMaterialIdentityColumn<PullSalesOrderCandidate>(t),
        ...pullOpenQtyTripleColumns,
        { title: t('app.kuaizhizao.warehouseInbound.col.customer'), dataIndex: 'customer_name', width: 140, ellipsis: true },
        {
          title: t('app.kuaizhizao.warehouseInbound.pull.gateStatus'),
          key: 'convert_status',
          width: 100,
          align: 'center' as const,
          render: (_: unknown, record: PullSalesOrderCandidate) =>
            renderPullCapabilityTag(
              Number(record.remaining_quantity ?? 0) > 0,
              t('app.kuaizhizao.warehouseInbound.pull.canCreate'),
              t('app.kuaizhizao.purchaseRequisition.pull.cannotCreate'),
            ),
        },
      ],
      [t],
    );

    const outsourcePullColumns = useMemo(
      () => [
        { title: t('app.kuaizhizao.warehouseInbound.col.outsourceWoCode'), dataIndex: 'outsource_work_order_code', width: 168, ellipsis: true },
        buildPullQueryMaterialIdentityColumn<PullOutsourceWoCandidate>(t),
        ...pullOpenQtyTripleColumns,
        { title: t('app.kuaizhizao.warehouseInbound.col.outsourceSupplier'), dataIndex: 'supplier_name', width: 140, ellipsis: true },
        {
          title: t('app.kuaizhizao.warehouseInbound.pull.gateStatus'),
          key: 'convert_status',
          width: 100,
          align: 'center' as const,
          render: (_: unknown, record: PullOutsourceWoCandidate) =>
            renderPullCapabilityTag(
              Number(record.remaining_quantity ?? 0) > 0,
              t('app.kuaizhizao.warehouseInbound.pull.canCreate'),
              t('app.kuaizhizao.purchaseRequisition.pull.cannotCreate'),
            ),
        },
      ],
      [t],
    );

    const fqcPullColumns = useMemo(
      () => [
        {
          title: t('app.kuaizhizao.warehouseInbound.pull.fqc.colCode'),
          dataIndex: 'inspection_code',
          width: 150,
          ellipsis: true,
        },
        {
          title: t('app.kuaizhizao.warehouseInbound.pull.fqc.colWorkOrder'),
          dataIndex: 'work_order_code',
          width: 140,
          ellipsis: true,
        },
        buildPullQueryMaterialIdentityColumn<PullFinishedGoodsInspectionCandidate>(t),
        {
          title: t('app.kuaizhizao.warehouseInbound.pull.fqc.colQualifiedQty'),
          dataIndex: 'qualified_quantity',
          width: 100,
          align: 'right' as const,
          render: (v: unknown) => formatQuantity(v),
        },
        {
          title: t('app.kuaizhizao.warehouseInbound.pull.gateStatus'),
          key: 'convert_status',
          width: 120,
          align: 'center' as const,
          render: (_: unknown, record: PullFinishedGoodsInspectionCandidate) => {
            const allowed = record.capabilities?.push_inbound?.allowed === true;
            return renderPullCapabilityTag(
              allowed,
              t('app.kuaizhizao.warehouseInbound.pull.canCreate'),
              qualityInspectionCapabilityReasonMessage(
                t,
                record.capabilities?.push_inbound?.reason,
              ) || t('app.kuaizhizao.purchaseRequisition.pull.cannotCreate'),
            );
          },
        },
      ],
      [t],
    );

    const iqcPullColumns = useMemo(
      () => [
        {
          title: t('app.kuaizhizao.warehouseInbound.pull.iqc.colCode'),
          dataIndex: 'inspection_code',
          width: 150,
          ellipsis: true,
        },
        {
          title: t('app.kuaizhizao.warehouseInbound.pull.iqc.colPurchaseOrder'),
          dataIndex: 'purchase_order_code',
          width: 140,
          ellipsis: true,
        },
        buildPullQueryMaterialIdentityColumn<PullIncomingInspectionCandidate>(t),
        {
          title: t('app.kuaizhizao.warehouseInbound.col.supplier'),
          dataIndex: 'supplier_name',
          width: 120,
          ellipsis: true,
        },
        {
          title: t('app.kuaizhizao.warehouseInbound.pull.iqc.colQualifiedQty'),
          dataIndex: 'qualified_quantity',
          width: 100,
          align: 'right' as const,
          render: (v: unknown) => formatQuantity(v),
        },
        {
          title: t('app.kuaizhizao.warehouseInbound.pull.gateStatus'),
          key: 'convert_status',
          width: 120,
          align: 'center' as const,
          render: (_: unknown, record: PullIncomingInspectionCandidate) => {
            const allowed = record.capabilities?.push_inbound?.allowed === true;
            return renderPullCapabilityTag(
              allowed,
              t('app.kuaizhizao.warehouseInbound.pull.canCreate'),
              qualityInspectionCapabilityReasonMessage(
                t,
                record.capabilities?.push_inbound?.reason,
              ) || t('app.kuaizhizao.purchaseRequisition.pull.cannotCreate'),
            );
          },
        },
      ],
      [t],
    );

    return (
      <>
        <UniPullQueryModal<PullPurchaseOrderCandidate>
          title={pullFromPurchaseOrderAction.label}
          pullQuery={pullFromPurchaseOrderQuery.pullQuery}
          open={pullFromPurchaseOrderQuery.open}
          onCancel={pullFromPurchaseOrderQuery.closeModal}
          onOk={pullFromPurchaseOrderQuery.handleConfirm}
          rowKey="id"
          columns={poPullColumns}
          dataSource={pullFromPurchaseOrderQuery.dataSource}
          loading={pullFromPurchaseOrderQuery.loading}
          confirmLoading={pullFromPurchaseOrderQuery.confirmLoading}
          selectionType={pullFromPurchaseOrderQuery.selectionType}
          selectedRowKeys={pullFromPurchaseOrderQuery.selectedRowKeys}
          selectedRows={pullFromPurchaseOrderQuery.selectedRows}
          onSelectedRowKeysChange={pullFromPurchaseOrderQuery.handleSelectedRowKeysChange}
          isRowDisabled={pullFromPurchaseOrderQuery.isRowDisabled}
          searchDraft={pullFromPurchaseOrderQuery.searchDraft}
          onSearchDraftChange={pullFromPurchaseOrderQuery.setSearchDraft}
          onSearchApply={pullFromPurchaseOrderQuery.handleSearchApply}
          onSearchClear={pullFromPurchaseOrderQuery.handleSearchClear}
          appliedKeyword={pullFromPurchaseOrderQuery.appliedKeyword}
          searchPlaceholder={t('app.kuaizhizao.warehouseInbound.pull.po.searchPlaceholder')}
          filterExtra={(
            <Select
              allowClear
              showSearch
              optionFilterProp="label"
              placeholder={t('app.kuaizhizao.warehouseInbound.pull.po.sourceDocPlaceholder')}
              style={{ width: 200, flexShrink: 0 }}
              value={pullSourceOrderId}
              options={pullSourceOrderOptions}
              onChange={(value) => {
                const nextId = Number(value);
                const next = Number.isFinite(nextId) && nextId > 0 ? nextId : undefined;
                pullSourceOrderIdRef.current = next;
                setPullSourceOrderId(next);
                pullFromPurchaseOrderQuery.handleSearchApply(
                  pullFromPurchaseOrderQuery.appliedKeyword,
                );
              }}
            />
          )}
          getRowLabel={(row) => [row.order_code, row.material_code].filter(Boolean).join(' ')}
          page={pullFromPurchaseOrderQuery.page}
          pageSize={pullFromPurchaseOrderQuery.pageSize}
          total={pullFromPurchaseOrderQuery.total}
          onPageChange={pullFromPurchaseOrderQuery.handlePageChange}
          scopeOptions={pullFromPurchaseOrderQuery.scopeOptions}
          scope={pullFromPurchaseOrderQuery.scope}
          onScopeChange={pullFromPurchaseOrderQuery.handleScopeChange}
          okText={t('app.kuaizhizao.warehouseInbound.pull.po.continueToEdit')}
          footerHint={t('app.kuaizhizao.warehouseInbound.pull.po.composeHint')}
        />


        <UniPullQueryModal<PullReceiptNoticeCandidate>
          title={pullFromReceiptNoticeAction.label}
          pullQuery={pullFromReceiptNoticeQuery.pullQuery}
          open={pullFromReceiptNoticeQuery.open}
          onCancel={() => {
            if (pullFromReceiptNoticeQuery.confirmLoading) return;
            pullFromReceiptNoticeQuery.closeModal();
          }}
          onOk={pullFromReceiptNoticeQuery.handleConfirm}
          rowKey="id"
          columns={receiptNoticePullColumns}
          dataSource={pullFromReceiptNoticeQuery.dataSource}
          loading={pullFromReceiptNoticeQuery.loading}
          confirmLoading={pullFromReceiptNoticeQuery.confirmLoading}
          selectionType={pullFromReceiptNoticeQuery.selectionType}
          selectedRowKeys={pullFromReceiptNoticeQuery.selectedRowKeys}
          selectedRows={pullFromReceiptNoticeQuery.selectedRows}
          onSelectedRowKeysChange={pullFromReceiptNoticeQuery.handleSelectedRowKeysChange}
          isRowDisabled={pullFromReceiptNoticeQuery.isRowDisabled}
          searchDraft={pullFromReceiptNoticeQuery.searchDraft}
          onSearchDraftChange={pullFromReceiptNoticeQuery.setSearchDraft}
          onSearchApply={pullFromReceiptNoticeQuery.handleSearchApply}
          onSearchClear={pullFromReceiptNoticeQuery.handleSearchClear}
          appliedKeyword={pullFromReceiptNoticeQuery.appliedKeyword}
          searchPlaceholder={t('app.kuaizhizao.warehouseInbound.pull.receiptNotice.searchPlaceholder')}
          filterExtra={(
            <Select
              allowClear
              showSearch
              optionFilterProp="label"
              placeholder={t('app.kuaizhizao.warehouseInbound.pull.receiptNotice.sourceDocPlaceholder')}
              style={{ width: 220, flexShrink: 0 }}
              value={pullSourceNoticeId}
              options={pullSourceNoticeOptions}
              onChange={(value) => {
                const nextId = Number(value);
                const next = Number.isFinite(nextId) && nextId > 0 ? nextId : undefined;
                pullSourceNoticeIdRef.current = next;
                setPullSourceNoticeId(next);
                pullFromReceiptNoticeQuery.handleSearchApply(
                  pullFromReceiptNoticeQuery.appliedKeyword,
                );
              }}
            />
          )}
          getRowLabel={(row) => [row.notice_code, row.material_code].filter(Boolean).join(' ')}
          page={pullFromReceiptNoticeQuery.page}
          pageSize={pullFromReceiptNoticeQuery.pageSize}
          total={pullFromReceiptNoticeQuery.total}
          onPageChange={pullFromReceiptNoticeQuery.handlePageChange}
          scopeOptions={pullFromReceiptNoticeQuery.scopeOptions}
          scope={pullFromReceiptNoticeQuery.scope}
          onScopeChange={pullFromReceiptNoticeQuery.handleScopeChange}
          okText={t('app.kuaizhizao.warehouseInbound.pull.receiptNotice.ok')}
        />

        <UniPullQueryModal<PullProductionInboundNoticeCandidate>
          title={pullFromProductionInboundNoticeAction.label}
          pullQuery={pullFromProductionInboundNoticeQuery.pullQuery}
          open={pullFromProductionInboundNoticeQuery.open}
          onCancel={() => {
            if (pullFromProductionInboundNoticeQuery.confirmLoading) return;
            pullFromProductionInboundNoticeQuery.closeModal();
          }}
          onOk={pullFromProductionInboundNoticeQuery.handleConfirm}
          rowKey="id"
          columns={productionInboundNoticePullColumns}
          dataSource={pullFromProductionInboundNoticeQuery.dataSource}
          loading={pullFromProductionInboundNoticeQuery.loading}
          confirmLoading={pullFromProductionInboundNoticeQuery.confirmLoading}
          selectionType={pullFromProductionInboundNoticeQuery.selectionType}
          selectedRowKeys={pullFromProductionInboundNoticeQuery.selectedRowKeys}
          selectedRows={pullFromProductionInboundNoticeQuery.selectedRows}
          onSelectedRowKeysChange={pullFromProductionInboundNoticeQuery.handleSelectedRowKeysChange}
          isRowDisabled={pullFromProductionInboundNoticeQuery.isRowDisabled}
          searchDraft={pullFromProductionInboundNoticeQuery.searchDraft}
          onSearchDraftChange={pullFromProductionInboundNoticeQuery.setSearchDraft}
          onSearchApply={pullFromProductionInboundNoticeQuery.handleSearchApply}
          onSearchClear={pullFromProductionInboundNoticeQuery.handleSearchClear}
          appliedKeyword={pullFromProductionInboundNoticeQuery.appliedKeyword}
          searchPlaceholder={t('app.kuaizhizao.warehouseInbound.pull.productionInboundNotice.searchPlaceholder')}
          filterExtra={(
            <Select
              allowClear
              showSearch
              optionFilterProp="label"
              placeholder={t('app.kuaizhizao.warehouseInbound.pull.productionInboundNotice.sourceDocPlaceholder')}
              style={{ width: 220, flexShrink: 0 }}
              value={pullSourceProductionInboundNoticeId}
              options={pullSourceProductionInboundNoticeOptions}
              onChange={(value) => {
                const nextId = Number(value);
                const next = Number.isFinite(nextId) && nextId > 0 ? nextId : undefined;
                pullSourceProductionInboundNoticeIdRef.current = next;
                setPullSourceProductionInboundNoticeId(next);
                pullFromProductionInboundNoticeQuery.handleSearchApply(
                  pullFromProductionInboundNoticeQuery.appliedKeyword,
                );
              }}
            />
          )}
          getRowLabel={(row) => [row.notice_code, row.material_code].filter(Boolean).join(' ')}
          page={pullFromProductionInboundNoticeQuery.page}
          pageSize={pullFromProductionInboundNoticeQuery.pageSize}
          total={pullFromProductionInboundNoticeQuery.total}
          onPageChange={pullFromProductionInboundNoticeQuery.handlePageChange}
          scopeOptions={pullFromProductionInboundNoticeQuery.scopeOptions}
          scope={pullFromProductionInboundNoticeQuery.scope}
          onScopeChange={pullFromProductionInboundNoticeQuery.handleScopeChange}
          okText={t('app.kuaizhizao.warehouseInbound.pull.productionInboundNotice.ok')}
        />

        <UniPullQueryModal<PullWorkOrderCandidate>
          title={pullFromWorkOrderAction.label}
          pullQuery={pullFromWorkOrderQuery.pullQuery}
          open={pullFromWorkOrderQuery.open}
          onCancel={pullFromWorkOrderQuery.closeModal}
          onOk={pullFromWorkOrderQuery.handleConfirm}
          rowKey="id"
          columns={workOrderPullColumns}
          dataSource={pullFromWorkOrderQuery.dataSource}
          loading={pullFromWorkOrderQuery.loading}
          confirmLoading={pullFromWorkOrderQuery.confirmLoading}
          selectionType={pullFromWorkOrderQuery.selectionType}
          selectedRowKeys={pullFromWorkOrderQuery.selectedRowKeys}
          selectedRows={pullFromWorkOrderQuery.selectedRows}
          onSelectedRowKeysChange={pullFromWorkOrderQuery.handleSelectedRowKeysChange}
          isRowDisabled={pullFromWorkOrderQuery.isRowDisabled}
          searchDraft={pullFromWorkOrderQuery.searchDraft}
          onSearchDraftChange={pullFromWorkOrderQuery.setSearchDraft}
          onSearchApply={pullFromWorkOrderQuery.handleSearchApply}
          onSearchClear={pullFromWorkOrderQuery.handleSearchClear}
          appliedKeyword={pullFromWorkOrderQuery.appliedKeyword}
          searchPlaceholder={t('app.kuaizhizao.warehouseInbound.pull.workOrder.searchPlaceholder')}
          filterExtra={(
            <Select
              allowClear
              showSearch
              optionFilterProp="label"
              placeholder={t('app.kuaizhizao.warehouseInbound.pull.workOrder.sourceDocPlaceholder')}
              style={{ width: 220, flexShrink: 0 }}
              value={pullSourceWorkOrderId}
              options={pullSourceWorkOrderOptions}
              onChange={(value) => {
                const nextId = Number(value);
                const next = Number.isFinite(nextId) && nextId > 0 ? nextId : undefined;
                pullSourceWorkOrderIdRef.current = next;
                setPullSourceWorkOrderId(next);
                pullFromWorkOrderQuery.handleSearchApply(
                  pullFromWorkOrderQuery.appliedKeyword,
                );
              }}
            />
          )}
          getRowLabel={(row) => [row.work_order_code, row.material_code].filter(Boolean).join(' ')}
          page={pullFromWorkOrderQuery.page}
          pageSize={pullFromWorkOrderQuery.pageSize}
          total={pullFromWorkOrderQuery.total}
          onPageChange={pullFromWorkOrderQuery.handlePageChange}
          scopeOptions={pullFromWorkOrderQuery.scopeOptions}
          scope={pullFromWorkOrderQuery.scope}
          onScopeChange={pullFromWorkOrderQuery.handleScopeChange}
          okText={t('app.kuaizhizao.warehouseInbound.pull.workOrder.ok')}
        />

        <UniPullQueryModal<PullProductionReturnCandidate>
          title={pullFromProductionReturnAction.label}
          pullQuery={pullFromProductionReturnQuery.pullQuery}
          open={pullFromProductionReturnQuery.open}
          onCancel={pullFromProductionReturnQuery.closeModal}
          onOk={pullFromProductionReturnQuery.handleConfirm}
          rowKey="id"
          columns={productionReturnPullColumns}
          dataSource={pullFromProductionReturnQuery.dataSource}
          loading={pullFromProductionReturnQuery.loading}
          confirmLoading={pullFromProductionReturnQuery.confirmLoading}
          selectionType={pullFromProductionReturnQuery.selectionType}
          selectedRowKeys={pullFromProductionReturnQuery.selectedRowKeys}
          selectedRows={pullFromProductionReturnQuery.selectedRows}
          onSelectedRowKeysChange={pullFromProductionReturnQuery.handleSelectedRowKeysChange}
          isRowDisabled={pullFromProductionReturnQuery.isRowDisabled}
          searchDraft={pullFromProductionReturnQuery.searchDraft}
          onSearchDraftChange={pullFromProductionReturnQuery.setSearchDraft}
          onSearchApply={pullFromProductionReturnQuery.handleSearchApply}
          onSearchClear={pullFromProductionReturnQuery.handleSearchClear}
          appliedKeyword={pullFromProductionReturnQuery.appliedKeyword}
          searchPlaceholder={t('app.kuaizhizao.warehouseInbound.pull.productionReturn.searchPlaceholder')}
          filterExtra={(
            <Select
              allowClear
              showSearch
              optionFilterProp="label"
              placeholder={t('app.kuaizhizao.warehouseInbound.pull.productionReturn.sourceDocPlaceholder')}
              style={{ width: 220, flexShrink: 0 }}
              value={pullSourceReturnWorkOrderId}
              options={pullSourceWorkOrderOptions}
              onChange={(value) => {
                const nextId = Number(value);
                const next = Number.isFinite(nextId) && nextId > 0 ? nextId : undefined;
                pullSourceReturnWorkOrderIdRef.current = next;
                setPullSourceReturnWorkOrderId(next);
                pullFromProductionReturnQuery.handleSearchApply(
                  pullFromProductionReturnQuery.appliedKeyword,
                );
              }}
            />
          )}
          getRowLabel={(row) => [row.work_order_code, row.picking_code, row.material_code].filter(Boolean).join(' ')}
          page={pullFromProductionReturnQuery.page}
          pageSize={pullFromProductionReturnQuery.pageSize}
          total={pullFromProductionReturnQuery.total}
          onPageChange={pullFromProductionReturnQuery.handlePageChange}
          scopeOptions={pullFromProductionReturnQuery.scopeOptions}
          scope={pullFromProductionReturnQuery.scope}
          onScopeChange={pullFromProductionReturnQuery.handleScopeChange}
          okText={t('app.kuaizhizao.warehouseInbound.pull.productionReturn.ok')}
        />

        <UniPullQueryModal<PullSalesOrderCandidate>
          title={pullFromSalesOrderAction.label}
          pullQuery={pullFromSalesOrderQuery.pullQuery}
          open={pullFromSalesOrderQuery.open}
          onCancel={pullFromSalesOrderQuery.closeModal}
          onOk={pullFromSalesOrderQuery.handleConfirm}
          rowKey="id"
          columns={salesReturnPullColumns}
          dataSource={pullFromSalesOrderQuery.dataSource}
          loading={pullFromSalesOrderQuery.loading}
          confirmLoading={pullFromSalesOrderQuery.confirmLoading}
          selectionType={pullFromSalesOrderQuery.selectionType}
          selectedRowKeys={pullFromSalesOrderQuery.selectedRowKeys}
          selectedRows={pullFromSalesOrderQuery.selectedRows}
          onSelectedRowKeysChange={pullFromSalesOrderQuery.handleSelectedRowKeysChange}
          isRowDisabled={pullFromSalesOrderQuery.isRowDisabled}
          searchDraft={pullFromSalesOrderQuery.searchDraft}
          onSearchDraftChange={pullFromSalesOrderQuery.setSearchDraft}
          onSearchApply={pullFromSalesOrderQuery.handleSearchApply}
          onSearchClear={pullFromSalesOrderQuery.handleSearchClear}
          appliedKeyword={pullFromSalesOrderQuery.appliedKeyword}
          searchPlaceholder={t('app.kuaizhizao.warehouseInbound.pull.salesReturn.searchPlaceholder')}
          filterExtra={(
            <Select
              allowClear
              showSearch
              optionFilterProp="label"
              placeholder={t('app.kuaizhizao.warehouseInbound.pull.salesReturn.sourceDocPlaceholder')}
              style={{ width: 220, flexShrink: 0 }}
              value={pullSourceSalesOrderId}
              options={pullSourceSalesOrderOptions}
              onChange={(value) => {
                const nextId = Number(value);
                const next = Number.isFinite(nextId) && nextId > 0 ? nextId : undefined;
                pullSourceSalesOrderIdRef.current = next;
                setPullSourceSalesOrderId(next);
                pullFromSalesOrderQuery.handleSearchApply(
                  pullFromSalesOrderQuery.appliedKeyword,
                );
              }}
            />
          )}
          getRowLabel={(row) => [row.order_code, row.material_code].filter(Boolean).join(' ')}
          page={pullFromSalesOrderQuery.page}
          pageSize={pullFromSalesOrderQuery.pageSize}
          total={pullFromSalesOrderQuery.total}
          onPageChange={pullFromSalesOrderQuery.handlePageChange}
          scopeOptions={pullFromSalesOrderQuery.scopeOptions}
          scope={pullFromSalesOrderQuery.scope}
          onScopeChange={pullFromSalesOrderQuery.handleScopeChange}
          okText={t('app.kuaizhizao.warehouseInbound.pull.salesReturn.ok')}
        />

        <UniPullQueryModal<PullOutsourceWoCandidate>
          title={pullFromOutsourceWorkOrderAction.label}
          pullQuery={pullFromOutsourceWorkOrderQuery.pullQuery}
          open={pullFromOutsourceWorkOrderQuery.open}
          onCancel={pullFromOutsourceWorkOrderQuery.closeModal}
          onOk={pullFromOutsourceWorkOrderQuery.handleConfirm}
          rowKey="id"
          columns={outsourcePullColumns}
          dataSource={pullFromOutsourceWorkOrderQuery.dataSource}
          loading={pullFromOutsourceWorkOrderQuery.loading}
          confirmLoading={pullFromOutsourceWorkOrderQuery.confirmLoading}
          selectionType={pullFromOutsourceWorkOrderQuery.selectionType}
          selectedRowKeys={pullFromOutsourceWorkOrderQuery.selectedRowKeys}
          selectedRows={pullFromOutsourceWorkOrderQuery.selectedRows}
          onSelectedRowKeysChange={pullFromOutsourceWorkOrderQuery.handleSelectedRowKeysChange}
          isRowDisabled={pullFromOutsourceWorkOrderQuery.isRowDisabled}
          searchDraft={pullFromOutsourceWorkOrderQuery.searchDraft}
          onSearchDraftChange={pullFromOutsourceWorkOrderQuery.setSearchDraft}
          onSearchApply={pullFromOutsourceWorkOrderQuery.handleSearchApply}
          onSearchClear={pullFromOutsourceWorkOrderQuery.handleSearchClear}
          appliedKeyword={pullFromOutsourceWorkOrderQuery.appliedKeyword}
          searchPlaceholder={t('app.kuaizhizao.warehouseInbound.pull.outsource.searchPlaceholder')}
          filterExtra={(
            <>
              <ThemedSegmented
                value={outsourcePullType}
                options={outsourcePullTypeOptions}
                onChange={(v) => {
                  const nextType = v as InboundOutsourcePullType;
                  setOutsourcePullType(nextType);
                  outsourcePullTypeRef.current = nextType;
                  pullFromOutsourceWorkOrderQuery.reloadCurrent();
                }}
              />
              <Select
                allowClear
                showSearch
                optionFilterProp="label"
                placeholder={t('app.kuaizhizao.warehouseInbound.pull.outsource.sourceDocPlaceholder')}
                style={{ width: 220, flexShrink: 0 }}
                value={pullSourceOutsourceId}
                options={pullSourceOutsourceOptions}
                onChange={(value) => {
                  const nextId = Number(value);
                  const next = Number.isFinite(nextId) && nextId > 0 ? nextId : undefined;
                  pullSourceOutsourceIdRef.current = next;
                  setPullSourceOutsourceId(next);
                  pullFromOutsourceWorkOrderQuery.handleSearchApply(
                    pullFromOutsourceWorkOrderQuery.appliedKeyword,
                  );
                }}
              />
            </>
          )}
          getRowLabel={(row) => [row.outsource_work_order_code, row.material_code].filter(Boolean).join(' ')}
          page={pullFromOutsourceWorkOrderQuery.page}
          pageSize={pullFromOutsourceWorkOrderQuery.pageSize}
          total={pullFromOutsourceWorkOrderQuery.total}
          onPageChange={pullFromOutsourceWorkOrderQuery.handlePageChange}
          scopeOptions={pullFromOutsourceWorkOrderQuery.scopeOptions}
          scope={pullFromOutsourceWorkOrderQuery.scope}
          onScopeChange={pullFromOutsourceWorkOrderQuery.handleScopeChange}
          okText={t('app.kuaizhizao.warehouseInbound.pull.outsource.ok')}
        />

        <UniPullQueryModal<PullFinishedGoodsInspectionCandidate>
          title={pullFromFinishedGoodsInspectionAction.label}
          pullQuery={pullFromFinishedGoodsInspectionQuery.pullQuery}
          open={pullFromFinishedGoodsInspectionQuery.open}
          onCancel={pullFromFinishedGoodsInspectionQuery.closeModal}
          onOk={pullFromFinishedGoodsInspectionQuery.handleConfirm}
          rowKey="id"
          columns={fqcPullColumns}
          dataSource={pullFromFinishedGoodsInspectionQuery.dataSource}
          loading={pullFromFinishedGoodsInspectionQuery.loading}
          confirmLoading={pullFromFinishedGoodsInspectionQuery.confirmLoading}
          selectionType={pullFromFinishedGoodsInspectionQuery.selectionType}
          selectedRowKeys={pullFromFinishedGoodsInspectionQuery.selectedRowKeys}
          selectedRows={pullFromFinishedGoodsInspectionQuery.selectedRows}
          onSelectedRowKeysChange={pullFromFinishedGoodsInspectionQuery.handleSelectedRowKeysChange}
          isRowDisabled={pullFromFinishedGoodsInspectionQuery.isRowDisabled}
          searchDraft={pullFromFinishedGoodsInspectionQuery.searchDraft}
          onSearchDraftChange={pullFromFinishedGoodsInspectionQuery.setSearchDraft}
          onSearchApply={pullFromFinishedGoodsInspectionQuery.handleSearchApply}
          onSearchClear={pullFromFinishedGoodsInspectionQuery.handleSearchClear}
          appliedKeyword={pullFromFinishedGoodsInspectionQuery.appliedKeyword}
          searchPlaceholder={t('app.kuaizhizao.warehouseInbound.pull.fqc.searchPlaceholder')}
          getRowLabel={(row) => [row.inspection_code, row.material_code].filter(Boolean).join(' ')}
          page={pullFromFinishedGoodsInspectionQuery.page}
          pageSize={pullFromFinishedGoodsInspectionQuery.pageSize}
          total={pullFromFinishedGoodsInspectionQuery.total}
          onPageChange={pullFromFinishedGoodsInspectionQuery.handlePageChange}
          scopeOptions={pullFromFinishedGoodsInspectionQuery.scopeOptions}
          scope={pullFromFinishedGoodsInspectionQuery.scope}
          onScopeChange={pullFromFinishedGoodsInspectionQuery.handleScopeChange}
          okText={t('app.kuaizhizao.warehouseInbound.pull.fqc.ok')}
        />

        <UniPullQueryModal<PullIncomingInspectionCandidate>
          title={pullFromIncomingInspectionAction.label}
          pullQuery={pullFromIncomingInspectionQuery.pullQuery}
          open={pullFromIncomingInspectionQuery.open}
          onCancel={pullFromIncomingInspectionQuery.closeModal}
          onOk={pullFromIncomingInspectionQuery.handleConfirm}
          rowKey="id"
          columns={iqcPullColumns}
          dataSource={pullFromIncomingInspectionQuery.dataSource}
          loading={pullFromIncomingInspectionQuery.loading}
          confirmLoading={pullFromIncomingInspectionQuery.confirmLoading}
          selectionType={pullFromIncomingInspectionQuery.selectionType}
          selectedRowKeys={pullFromIncomingInspectionQuery.selectedRowKeys}
          selectedRows={pullFromIncomingInspectionQuery.selectedRows}
          onSelectedRowKeysChange={pullFromIncomingInspectionQuery.handleSelectedRowKeysChange}
          isRowDisabled={pullFromIncomingInspectionQuery.isRowDisabled}
          searchDraft={pullFromIncomingInspectionQuery.searchDraft}
          onSearchDraftChange={pullFromIncomingInspectionQuery.setSearchDraft}
          onSearchApply={pullFromIncomingInspectionQuery.handleSearchApply}
          onSearchClear={pullFromIncomingInspectionQuery.handleSearchClear}
          appliedKeyword={pullFromIncomingInspectionQuery.appliedKeyword}
          searchPlaceholder={t('app.kuaizhizao.warehouseInbound.pull.iqc.searchPlaceholder')}
          getRowLabel={(row) => [row.inspection_code, row.material_code].filter(Boolean).join(' ')}
          page={pullFromIncomingInspectionQuery.page}
          pageSize={pullFromIncomingInspectionQuery.pageSize}
          total={pullFromIncomingInspectionQuery.total}
          onPageChange={pullFromIncomingInspectionQuery.handlePageChange}
          scopeOptions={pullFromIncomingInspectionQuery.scopeOptions}
          scope={pullFromIncomingInspectionQuery.scope}
          onScopeChange={pullFromIncomingInspectionQuery.handleScopeChange}
          okText={t('app.kuaizhizao.warehouseInbound.pull.iqc.ok')}
        />
      </>
    );
  },
);

InboundQuickPullModals.displayName = 'InboundQuickPullModals';

export default InboundQuickPullModals;

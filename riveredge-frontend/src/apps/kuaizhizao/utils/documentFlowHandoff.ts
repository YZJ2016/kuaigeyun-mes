/**
 * 系统内上拉/下推：选源或校验后写入草稿，打开下游新建 FormModal 或 UniTab 录入页；保存时才 create。
 */
import type { NavigateFunction } from 'react-router-dom';
import dayjs from '../../../config/dayjs';
import type { KuaizhizaoDocumentActionKey } from '../constants/documentActionRegistry';
import {
  buildDocumentCreateDraftKey,
  setDocumentFormDraft,
} from '../../../utils/documentFormDraftCache';
import { resolveUniTableListReturnIdentity } from '../../../components/uni-table/listReturnStateStorage';
import { coerceFormDate } from '../../../utils/formDate';
import {
  draftSalesOrderFromQuotation,
  draftSalesReviewFromQuotation,
  type QuotationToSalesOrderDraftResponse,
  type QuotationToSalesReviewDraftResponse,
} from '../services/quotation';
import {
  salesContractApi,
  type ConvertToOrderPayload,
  type SalesContractToSalesOrderDraftResponse,
} from '../services/sales-contract';
import { salesReviewApi } from '../services/sales-review';
import {
  draftPurchaseOrdersFromRequisitionItems,
  draftPurchaseRequisitionFromDemandComputationItems,
  type RequisitionConvertToPurchaseOrderPayload,
} from '../services/purchase-requisition';
import {
  draftPurchaseInquiryFromRequisitionItems,
  draftPurchaseOrdersFromInquiryItems,
  type RequisitionToPurchaseInquiryDraftPayload,
} from '../services/purchase-inquiry';
import { draftPurchaseOrdersFromDemandComputationItems } from '../services/purchase';
import { warehouseApi } from '../services/production';
import {
  warehouseApi as warehouseExecutionApi,
  type SalesDeliveryOrderPullLine,
} from '../services/warehouse-execution';
import {
  SALES_OUTBOUND_LIST_PATH,
  salesDeliveryCreatePath,
} from '../pages/warehouse-management/outbound/outboundPaths';
import type { SalesDeliveryCreateDraft } from '../pages/warehouse-management/outbound/SalesDeliveryCreateModal';
import {
  draftSalesOrderToPurchaseOrders,
  draftSalesOrderToPurchaseRequisition,
  type PushSalesOrderToPurchaseRequest,
} from '../services/sales-order';

export type DocumentFlowShell = 'formModal' | 'uniTabEntry';

export type DocumentFlowHandoffConfig = {
  actionKey: KuaizhizaoDocumentActionKey;
  shell: DocumentFlowShell;
  /** 下游列表 path（UniTab 新建/录入） */
  targetListPath: string;
  /** 新建页 path 或带 :id 的 entry 前缀 */
  createPath: string;
  draftResourceKey: string;
};

const SALES_ORDER_LIST = '/apps/kuaizhizao/sales-management/sales-orders';
const SALES_ORDER_CREATE = `${SALES_ORDER_LIST}/new`;
const SALES_REVIEW_LIST = '/apps/kuaizhizao/sales-management/sales-reviews';
const SALES_REVIEW_CREATE = `${SALES_REVIEW_LIST}/new`;
const WORK_ORDERS_LIST = '/apps/kuaizhizao/production-execution/work-orders';
const PURCHASE_ORDER_LIST = '/apps/kuaizhizao/purchase-management/purchase-orders';
const PURCHASE_ORDER_CREATE = `${PURCHASE_ORDER_LIST}/new`;
const PURCHASE_INQUIRY_LIST = '/apps/kuaizhizao/purchase-management/purchase-inquiries';
const PURCHASE_INQUIRY_CREATE = `${PURCHASE_INQUIRY_LIST}/new`;
const PURCHASE_REQUISITION_LIST = '/apps/kuaizhizao/purchase-management/purchase-requisitions';
const PURCHASE_REQUISITION_CREATE = `${PURCHASE_REQUISITION_LIST}/new`;

const PO_HANDOFF_QUEUE_KEY = 'kuaizhizao:document-flow-po-handoff-queue';

function poHandoffQueueStorageKey(): string | null {
  try {
    const identity = resolveUniTableListReturnIdentity('purchase-order-document-flow');
    return [
      PO_HANDOFF_QUEUE_KEY,
      encodeURIComponent(identity.tenantScope),
      encodeURIComponent(identity.organizationScope),
      encodeURIComponent(identity.userScope),
    ].join(':');
  } catch (err) {
    console.warn('[documentFlowHandoff] 无法解析当前用户/租户身份，无法读写转单草稿队列', err);
    return null;
  }
}

type PoHandoffQueueEntryStatus = 'active' | 'pending' | 'failed';

type PoHandoffQueuedDraft = {
  actionKey: KuaizhizaoDocumentActionKey;
  createPath: string;
  search: string;
  createPayload: Record<string, unknown>;
  documentFlow: Record<string, unknown>;
  batch?: string;
  seq?: number;
  total?: number;
  status?: PoHandoffQueueEntryStatus;
};

export type PoHandoffQueueSummary = {
  total: number;
  remaining: number;
  activeSeq: number | null;
  pendingCount: number;
  failedCount: number;
};

export type PoHandoffStartResult = 'started' | 'resumed_existing' | 'empty';

type PoHandoffFlowKind =
  | 'purchase_requisition'
  | 'purchase_inquiry'
  | 'demand_computation'
  | 'replenishment_suggestion'
  | 'sales_order';

/** 已落地 handoff 的 action；其余链路在 `.cursor/memory/features/document-flow-handoff.md` 标注待迁。 */
export const DOCUMENT_FLOW_HANDOFF_REGISTRY: Partial<
  Record<KuaizhizaoDocumentActionKey, DocumentFlowHandoffConfig>
> = {
  'sales_order.pull_from_quotation': {
    actionKey: 'sales_order.pull_from_quotation',
    shell: 'uniTabEntry',
    targetListPath: SALES_ORDER_LIST,
    createPath: SALES_ORDER_CREATE,
    draftResourceKey: 'kuaizhizao:sales-order',
  },
  'sales_review.pull_from_quotation': {
    actionKey: 'sales_review.pull_from_quotation',
    shell: 'uniTabEntry',
    targetListPath: SALES_REVIEW_LIST,
    createPath: SALES_REVIEW_CREATE,
    draftResourceKey: 'kuaizhizao:sales-review',
  },
  'sales_order.pull_from_sales_contract': {
    actionKey: 'sales_order.pull_from_sales_contract',
    shell: 'uniTabEntry',
    targetListPath: SALES_ORDER_LIST,
    createPath: SALES_ORDER_CREATE,
    draftResourceKey: 'kuaizhizao:sales-order',
  },
  'sales_order.pull_from_sales_review': {
    actionKey: 'sales_order.pull_from_sales_review',
    shell: 'uniTabEntry',
    targetListPath: SALES_ORDER_LIST,
    createPath: SALES_ORDER_CREATE,
    draftResourceKey: 'kuaizhizao:sales-order',
  },
  'purchase_order.pull_from_requisition': {
    actionKey: 'purchase_order.pull_from_requisition',
    shell: 'uniTabEntry',
    targetListPath: PURCHASE_ORDER_LIST,
    createPath: PURCHASE_ORDER_CREATE,
    draftResourceKey: 'kuaizhizao:purchase-order',
  },
  'purchase_inquiry.pull_from_requisition': {
    actionKey: 'purchase_inquiry.pull_from_requisition',
    shell: 'uniTabEntry',
    targetListPath: PURCHASE_INQUIRY_LIST,
    createPath: PURCHASE_INQUIRY_CREATE,
    draftResourceKey: 'kuaizhizao:purchase-inquiry',
  },
  'purchase_order.pull_from_inquiry': {
    actionKey: 'purchase_order.pull_from_inquiry',
    shell: 'uniTabEntry',
    targetListPath: PURCHASE_ORDER_LIST,
    createPath: PURCHASE_ORDER_CREATE,
    draftResourceKey: 'kuaizhizao:purchase-order',
  },
  'purchase_requisition.pull_from_demand_computation': {
    actionKey: 'purchase_requisition.pull_from_demand_computation',
    shell: 'uniTabEntry',
    targetListPath: PURCHASE_REQUISITION_LIST,
    createPath: PURCHASE_REQUISITION_CREATE,
    draftResourceKey: 'kuaizhizao:purchase-requisition',
  },
  'purchase_order.pull_from_demand_computation': {
    actionKey: 'purchase_order.pull_from_demand_computation',
    shell: 'uniTabEntry',
    targetListPath: PURCHASE_ORDER_LIST,
    createPath: PURCHASE_ORDER_CREATE,
    draftResourceKey: 'kuaizhizao:purchase-order',
  },
  'purchase_requisition.pull_from_replenishment_suggestion': {
    actionKey: 'purchase_requisition.pull_from_replenishment_suggestion',
    shell: 'uniTabEntry',
    targetListPath: PURCHASE_REQUISITION_LIST,
    createPath: PURCHASE_REQUISITION_CREATE,
    draftResourceKey: 'kuaizhizao:purchase-requisition',
  },
  'purchase_order.pull_from_replenishment_suggestion': {
    actionKey: 'purchase_order.pull_from_replenishment_suggestion',
    shell: 'uniTabEntry',
    targetListPath: PURCHASE_ORDER_LIST,
    createPath: PURCHASE_ORDER_CREATE,
    draftResourceKey: 'kuaizhizao:purchase-order',
  },
  'purchase_requisition.pull_from_sales_order': {
    actionKey: 'purchase_requisition.pull_from_sales_order',
    shell: 'uniTabEntry',
    targetListPath: PURCHASE_REQUISITION_LIST,
    createPath: PURCHASE_REQUISITION_CREATE,
    draftResourceKey: 'kuaizhizao:purchase-requisition',
  },
  'purchase_order.pull_from_sales_order': {
    actionKey: 'purchase_order.pull_from_sales_order',
    shell: 'uniTabEntry',
    targetListPath: PURCHASE_ORDER_LIST,
    createPath: PURCHASE_ORDER_CREATE,
    draftResourceKey: 'kuaizhizao:purchase-order',
  },
  'sales_order.pull_from_sales_forecast': {
    actionKey: 'sales_order.pull_from_sales_forecast',
    shell: 'uniTabEntry',
    targetListPath: SALES_ORDER_LIST,
    createPath: SALES_ORDER_CREATE,
    draftResourceKey: 'kuaizhizao:sales-order',
  },
  'purchase_requisition.pull_from_sales_forecast': {
    actionKey: 'purchase_requisition.pull_from_sales_forecast',
    shell: 'uniTabEntry',
    targetListPath: PURCHASE_REQUISITION_LIST,
    createPath: PURCHASE_REQUISITION_CREATE,
    draftResourceKey: 'kuaizhizao:purchase-requisition',
  },
  'purchase_order.pull_from_sales_forecast': {
    actionKey: 'purchase_order.pull_from_sales_forecast',
    shell: 'uniTabEntry',
    targetListPath: PURCHASE_ORDER_LIST,
    createPath: PURCHASE_ORDER_CREATE,
    draftResourceKey: 'kuaizhizao:purchase-order',
  },
  // 采购/计划/财务等下一阶段：补 BE draft 后在此登记 shell（formModal | uniTabEntry）
};

export function resolveDocumentFlowHandoff(
  actionKey: KuaizhizaoDocumentActionKey,
): DocumentFlowHandoffConfig | undefined {
  return DOCUMENT_FLOW_HANDOFF_REGISTRY[actionKey];
}

export type DocumentFlowDraftEnvelope = {
  createPayload: Record<string, unknown>;
  documentFlow?: Record<string, unknown>;
  sourceType?: string;
  sourceId?: number;
  sourceCode?: string;
};

/** 下游新建页 setFieldsValue 前须规范化日期（与 writeDocumentFlowCreateDraft 一致）。 */
export function hydrateDocumentFlowCreateFormValues(
  raw: Record<string, unknown>,
): Record<string, unknown> {
  return hydrateDocumentFlowDraftPayload(raw);
}

function hydrateDocumentFlowDraftPayload(raw: Record<string, unknown>): Record<string, unknown> {
  const next = { ...raw };
  for (const key of [
    'order_date',
    'delivery_date',
    'review_date',
    'inquiry_date',
    'quote_deadline',
    'requisition_date',
    'required_date',
  ] as const) {
    if (next[key] != null) {
      next[key] = coerceFormDate(next[key]) ?? dayjs();
    }
  }
  const items = next.items;
  if (Array.isArray(items)) {
    next.items = items.map((row) => {
      const line = { ...(row as Record<string, unknown>) };
      if (line.delivery_date != null) {
        line.delivery_date = coerceFormDate(line.delivery_date) ?? undefined;
      }
      if (line.required_date != null) {
        line.required_date = coerceFormDate(line.required_date) ?? undefined;
      }
      return line;
    });
  }
  const milestones = next.payment_milestones;
  if (Array.isArray(milestones)) {
    next.payment_milestones = milestones.map((row) => {
      const milestone = { ...(row as Record<string, unknown>) };
      if (milestone.planned_date != null) {
        milestone.planned_date = coerceFormDate(milestone.planned_date) ?? undefined;
      }
      return milestone;
    });
  }
  return next;
}

export function writeDocumentFlowCreateDraft(
  config: DocumentFlowHandoffConfig,
  createPath: string,
  search: string,
  envelope: DocumentFlowDraftEnvelope,
): string {
  const payload = hydrateDocumentFlowDraftPayload(envelope.createPayload);
  const draftKey = buildDocumentCreateDraftKey(config.draftResourceKey, createPath, search);
  setDocumentFormDraft(draftKey, {
    ...payload,
    ...(envelope.documentFlow ?? {}),
    _documentFlowMeta: {
      actionKey: config.actionKey,
      sourceType: envelope.sourceType,
      sourceId: envelope.sourceId,
      sourceCode: envelope.sourceCode,
    },
  });
  return draftKey;
}

export async function handoffQuotationToSalesOrderCreate(
  navigate: NavigateFunction,
  quotationId: number,
  options?: { selectedItemIds?: number[] },
): Promise<void> {
  await handoffQuotationsToSalesOrderCreate(navigate, [
    { quotationId, selectedItemIds: options?.selectedItemIds },
  ]);
}

/** 跨多张报价单取行：先汇总 draft 再开队列，禁止循环 navigate 冲掉前一张。 */
export async function handoffQuotationsToSalesOrderCreate(
  navigate: NavigateFunction,
  selections: Array<{ quotationId: number; selectedItemIds?: number[] }>,
): Promise<void> {
  const config = resolveDocumentFlowHandoff('sales_order.pull_from_quotation');
  if (!config || !selections.length) return;
  const drafts: Array<{
    search: string;
    createPayload: Record<string, unknown>;
    documentFlow: Record<string, unknown>;
  }> = [];
  let sourceType = 'quotation';
  for (const sel of selections) {
    const draftRes: QuotationToSalesOrderDraftResponse = await draftSalesOrderFromQuotation(
      sel.quotationId,
      sel.selectedItemIds,
    );
    sourceType = draftRes.source_type || sourceType;
    drafts.push({
      search: `?flow=quotation&sourceId=${sel.quotationId}`,
      createPayload: draftRes.create_payload,
      documentFlow: draftRes.document_flow,
    });
  }
  startUniTabHandoffDraftQueue(navigate, config, drafts, sourceType);
}

function stashPoHandoffDraftQueue(entries: PoHandoffQueuedDraft[]): void {
  if (typeof sessionStorage === 'undefined') return;
  const key = poHandoffQueueStorageKey();
  if (!key) return;
  if (!entries.length) {
    sessionStorage.removeItem(key);
    return;
  }
  sessionStorage.setItem(key, JSON.stringify(entries));
}

function readPoHandoffDraftQueue(): PoHandoffQueuedDraft[] {
  if (typeof sessionStorage === 'undefined') return [];
  const key = poHandoffQueueStorageKey();
  if (!key) return [];
  const raw = sessionStorage.getItem(key);
  if (!raw) return [];
  try {
    const list = JSON.parse(raw) as PoHandoffQueuedDraft[];
    if (!Array.isArray(list)) {
      console.warn('采购订单 handoff 队列内容不是数组，已清理损坏草稿队列', { storageKey: key });
      sessionStorage.removeItem(key);
      return [];
    }
    return list
      .filter((entry) => entry && typeof entry === 'object' && typeof entry.search === 'string')
      .map((entry) => ({ ...entry, status: entry.status ?? 'pending' }));
  } catch (error) {
    console.warn('采购订单 handoff 队列解析失败，已清理损坏草稿队列', { storageKey: key, error });
    sessionStorage.removeItem(key);
    return [];
  }
}

function samePoHandoffSearch(left: string, right: string): boolean {
  if (left === right) return true;
  const lp = new URLSearchParams(left.startsWith('?') ? left.slice(1) : left);
  const rp = new URLSearchParams(right.startsWith('?') ? right.slice(1) : right);
  const leftBatch = lp.get('batch');
  const rightBatch = rp.get('batch');
  if (!leftBatch || !rightBatch) return false;
  return (
    leftBatch === rightBatch &&
    (lp.get('seq') || '') === (rp.get('seq') || '') &&
    (lp.get('flow') || '') === (rp.get('flow') || '')
  );
}

function findPoHandoffEntryIndex(
  entries: PoHandoffQueuedDraft[],
  currentSearch?: string,
): number {
  if (currentSearch) {
    return entries.findIndex((entry) => samePoHandoffSearch(entry.search, currentSearch));
  }
  const activeIndex = entries.findIndex(
    (entry) => entry.status === 'active' || entry.status === 'failed',
  );
  return activeIndex >= 0 ? activeIndex : -1;
}

function poHandoffSourceTypeFromFlow(flow: string | null): string {
  return flow === 'purchase_inquiry'
    ? 'purchase_inquiry'
    : flow === 'demand_computation'
      ? 'demand_computation'
      : flow === 'replenishment_suggestion'
        ? 'replenishment_suggestion'
        : flow === 'sales_order'
          ? 'sales_order'
          : flow === 'quotation'
            ? 'quotation'
            : flow === 'sales_contract'
              ? 'sales_contract'
              : flow === 'sales_review'
                ? 'sales_review'
                : 'purchase_requisition';
}

function positiveIdList(value: unknown): number[] {
  if (!Array.isArray(value)) return [];
  return value
    .map((item) => Number(item))
    .filter((item) => Number.isFinite(item) && item > 0)
    .map((item) => Math.trunc(item));
}

function selectedIdsFromPayload(payload: Record<string, unknown>): number[] {
  return positiveIdList(payload.selected_item_ids).length
    ? positiveIdList(payload.selected_item_ids)
    : positiveIdList(payload.item_ids);
}

function queuedEntrySourceIds(
  entry: PoHandoffQueuedDraft,
  documentFlowIdsKey: 'documentFlowRequisitionItemIds' | 'documentFlowInquiryItemIds',
): number[] {
  const ids = new Set<number>(positiveIdList(entry.documentFlow?.[documentFlowIdsKey]));
  const rows = Array.isArray(entry.createPayload?.items)
    ? (entry.createPayload.items as Record<string, unknown>[])
    : [];
  for (const row of rows) {
    for (const id of positiveIdList([row.source_id])) ids.add(id);
  }
  return Array.from(ids);
}

function hasQueuedSameSourceDraft(
  actionKey: KuaizhizaoDocumentActionKey,
  documentFlowIdsKey: 'documentFlowRequisitionItemIds' | 'documentFlowInquiryItemIds',
  selectedIds: number[],
): boolean {
  if (!selectedIds.length) return false;
  const wanted = new Set(selectedIds);
  return readPoHandoffDraftQueue().some((entry) => {
    if (entry.actionKey !== actionKey) return false;
    return queuedEntrySourceIds(entry, documentFlowIdsKey).some((id) => wanted.has(id));
  });
}

export function getPoHandoffQueueSummary(): PoHandoffQueueSummary | null {
  const entries = readPoHandoffDraftQueue();
  if (!entries.length) return null;
  const resumableIndex = entries.findIndex(
    (entry) => entry.status === 'active' || entry.status === 'failed',
  );
  const first = entries[resumableIndex >= 0 ? resumableIndex : 0];
  return {
    total: first.total ?? Math.max(entries.length, first.seq ?? entries.length),
    remaining: entries.length,
    activeSeq: first.seq ?? null,
    pendingCount: entries.filter((entry) => entry.status === 'pending').length,
    failedCount: entries.filter((entry) => entry.status === 'failed').length,
  };
}

export function clearPoHandoffDraftQueue(): void {
  stashPoHandoffDraftQueue([]);
}

/**
 * 切换组织时清掉所有组织名下的转单草稿队列。
 * 队列键含组织身份，而切组织时调用方已完成换票，按当前身份清不到上一家的键；
 * 这里按前缀清，保证上一组织的待下推草稿不再残留。
 */
export function clearAllPoHandoffDraftQueues(): void {
  if (typeof sessionStorage === 'undefined') return;
  const prefix = `${PO_HANDOFF_QUEUE_KEY}:`;
  const keys: string[] = [];
  for (let i = 0; i < sessionStorage.length; i += 1) {
    const key = sessionStorage.key(i);
    if (key && key.startsWith(prefix)) keys.push(key);
  }
  keys.forEach((key) => sessionStorage.removeItem(key));
}

export function markPoHandoffDraftFailed(currentSearch?: string): void {
  const entries = readPoHandoffDraftQueue();
  const index = findPoHandoffEntryIndex(entries, currentSearch);
  if (index < 0) return;
  entries[index] = { ...entries[index]!, status: 'failed' };
  stashPoHandoffDraftQueue(entries);
}

function openSinglePoHandoffDraft(
  navigate: NavigateFunction,
  config: DocumentFlowHandoffConfig,
  search: string,
  createPayload: Record<string, unknown>,
  documentFlow: Record<string, unknown>,
  sourceType?: string,
): void {
  writeDocumentFlowCreateDraft(config, config.createPath, search, {
    createPayload,
    documentFlow,
    sourceType,
  });
  // 与报价→销售订单一致：navigate state 供 UniTab 新建页 initialValues 即时灌入，
  // 避免仅靠 draft + setTimeout(setFieldsValue) 在 Strict Mode / 表单未挂载时丢明细。
  navigate(`${config.createPath}${search}`, {
    state: {
      documentFlowCreate: {
        ...createPayload,
        ...documentFlow,
      },
    },
  });
}

function openPoHandoffQueuedDraft(
  navigate: NavigateFunction,
  entry: PoHandoffQueuedDraft,
): boolean {
  const config = resolveDocumentFlowHandoff(entry.actionKey);
  if (!config) return false;
  const flow = new URLSearchParams(entry.search).get('flow');
  openSinglePoHandoffDraft(
    navigate,
    config,
    entry.search,
    entry.createPayload,
    entry.documentFlow,
    poHandoffSourceTypeFromFlow(flow),
  );
  return true;
}

/** 多草稿 UniTab/FormModal handoff：显式 search（含 sourceId）写入队列，禁止循环 navigate 冲掉前一张。 */
function startUniTabHandoffDraftQueue(
  navigate: NavigateFunction,
  config: DocumentFlowHandoffConfig,
  drafts: Array<{
    search: string;
    createPayload: Record<string, unknown>;
    documentFlow: Record<string, unknown>;
    batch?: string;
    seq?: number;
    total?: number;
  }>,
  sourceType: string,
): void {
  if (!drafts.length) return;
  const queued = drafts.map((entry, index) => ({
    actionKey: config.actionKey,
    createPath: config.createPath,
    search: entry.search,
    createPayload: entry.createPayload,
    documentFlow: entry.documentFlow,
    batch: entry.batch,
    seq: entry.seq ?? index + 1,
    total: entry.total ?? drafts.length,
    status: (index === 0 ? 'active' : 'pending') as PoHandoffQueueEntryStatus,
  }));
  // 不覆盖上一批未完成草稿；新批追加在原队列后，取消/失败仍可回到列表续办。
  stashPoHandoffDraftQueue([...readPoHandoffDraftQueue(), ...queued]);
  const first = queued[0]!;
  openSinglePoHandoffDraft(
    navigate,
    config,
    first.search,
    first.createPayload,
    first.documentFlow,
    sourceType,
  );
}

function startPoHandoffDraftQueue(
  navigate: NavigateFunction,
  config: DocumentFlowHandoffConfig,
  flow: PoHandoffFlowKind,
  drafts: Array<{ create_payload: Record<string, unknown>; document_flow: Record<string, unknown> }>,
  sourceType: string,
): void {
  if (!drafts.length) return;
  const batch = Date.now();
  startUniTabHandoffDraftQueue(
    navigate,
    config,
    drafts.map((entry, index) => ({
      search: `?flow=${flow}&batch=${batch}&seq=${index + 1}`,
      createPayload: entry.create_payload,
      documentFlow: entry.document_flow,
      batch: String(batch),
      seq: index + 1,
      total: drafts.length,
    })),
    sourceType,
  );
}

function mergeSalesOrderPurchaseRequisitionDrafts(
  drafts: Array<{
    create_payload: Record<string, unknown>;
    document_flow: Record<string, unknown>;
    source_code?: string;
    source_id?: number;
  }>,
): { create_payload: Record<string, unknown>; document_flow: Record<string, unknown> } | null {
  if (!drafts.length) return null;
  if (drafts.length === 1) {
    return {
      create_payload: drafts[0]!.create_payload,
      document_flow: drafts[0]!.document_flow,
    };
  }

  const items: Record<string, unknown>[] = [];
  const salesOrderIds: number[] = [];
  const orderCodes: string[] = [];
  let requiredDate: string | undefined;
  let requisitionDate: string | undefined;

  for (const draft of drafts) {
    const payload = draft.create_payload;
    const rowItems = Array.isArray(payload.items)
      ? (payload.items as Record<string, unknown>[])
      : [];
    items.push(...rowItems);

    const soId = Number(
      draft.document_flow.documentFlowSalesOrderId ?? draft.source_id ?? payload.source_id ?? 0,
    );
    if (Number.isFinite(soId) && soId > 0 && !salesOrderIds.includes(soId)) {
      salesOrderIds.push(soId);
    }

    const code = String(draft.source_code ?? payload.source_code ?? '').trim();
    if (code && !orderCodes.includes(code)) {
      orderCodes.push(code);
    }

    const headReq = payload.required_date != null ? String(payload.required_date) : undefined;
    if (headReq && (!requiredDate || headReq < requiredDate)) {
      requiredDate = headReq;
    }
    for (const row of rowItems) {
      const lineReq = row.required_date != null ? String(row.required_date) : undefined;
      if (lineReq && (!requiredDate || lineReq < requiredDate)) {
        requiredDate = lineReq;
      }
    }

    const reqDate = payload.requisition_date != null ? String(payload.requisition_date) : undefined;
    if (reqDate && (!requisitionDate || reqDate < requisitionDate)) {
      requisitionDate = reqDate;
    }
  }

  const first = drafts[0]!;
  const codesLabel =
    orderCodes.length > 0 ? orderCodes.join('、') : salesOrderIds.map(String).join('、');

  return {
    create_payload: {
      ...first.create_payload,
      requisition_name:
        orderCodes.length === 1
          ? first.create_payload.requisition_name
          : `销售订单${codesLabel}请购`,
      requisition_date: requisitionDate ?? first.create_payload.requisition_date,
      required_date: requiredDate ?? first.create_payload.required_date,
      source_type: 'sales_order',
      source_id: salesOrderIds[0] ?? first.create_payload.source_id,
      source_code: orderCodes[0] ?? first.create_payload.source_code,
      notes: `由销售订单 ${codesLabel} 直推生成（按单外购，未做库存抵扣）`,
      items,
    },
    document_flow: {
      documentFlowSourceType: 'sales_order_buy_push',
      documentFlowSalesOrderId: salesOrderIds[0],
      documentFlowSalesOrderIds: salesOrderIds,
    },
  };
}

/** 多张销售订单取行：合并一张采购申请草稿再打开新建页。 */
export async function handoffSalesOrdersToPurchaseRequisitionCreate(
  navigate: NavigateFunction,
  selections: Array<{ salesOrderId: number; payload: PushSalesOrderToPurchaseRequest }>,
): Promise<void> {
  const config = resolveDocumentFlowHandoff('purchase_requisition.pull_from_sales_order');
  if (!config || !selections.length) return;

  const draftPieces: Array<{
    create_payload: Record<string, unknown>;
    document_flow: Record<string, unknown>;
    source_code?: string;
    source_id?: number;
  }> = [];
  for (const sel of selections) {
    const draftRes = await draftSalesOrderToPurchaseRequisition(sel.salesOrderId, sel.payload);
    draftPieces.push({
      create_payload: draftRes.create_payload,
      document_flow: draftRes.document_flow,
      source_code: draftRes.source_code,
      source_id: draftRes.source_id,
    });
  }

  const merged = mergeSalesOrderPurchaseRequisitionDrafts(draftPieces);
  if (!merged) return;

  const primaryId = selections[0]!.salesOrderId;
  const search = `?flow=sales_order&sourceId=${primaryId}`;
  writeDocumentFlowCreateDraft(config, config.createPath, search, {
    createPayload: merged.create_payload,
    documentFlow: merged.document_flow,
    sourceType: 'sales_order',
    sourceId: Number(merged.create_payload.source_id ?? primaryId),
    sourceCode:
      merged.create_payload.source_code != null
        ? String(merged.create_payload.source_code)
        : undefined,
  });
  openSinglePoHandoffDraft(
    navigate,
    config,
    search,
    merged.create_payload,
    merged.document_flow,
    'sales_order',
  );
}

export async function handoffSalesOrderToPurchaseRequisitionCreate(
  navigate: NavigateFunction,
  salesOrderId: number,
  payload: PushSalesOrderToPurchaseRequest,
): Promise<void> {
  await handoffSalesOrdersToPurchaseRequisitionCreate(navigate, [{ salesOrderId, payload }]);
}

export async function handoffSalesOrderToPurchaseOrderCreate(
  navigate: NavigateFunction,
  salesOrderId: number,
  payload: PushSalesOrderToPurchaseRequest,
): Promise<void> {
  await handoffSalesOrdersToPurchaseOrderCreate(navigate, [{ salesOrderId, payload }]);
}

/**
 * 跨多张销售订单取行：合并为一张采购订单草稿（明细按行保留，同物料也不合并）。
 * 禁止再按 SO 入队导致新建页只见首张一行。
 */
function mergeSalesOrderPurchaseOrderDrafts(
  drafts: Array<{ create_payload: Record<string, unknown>; document_flow: Record<string, unknown> }>,
): Array<{ create_payload: Record<string, unknown>; document_flow: Record<string, unknown> }> {
  if (drafts.length <= 1) return drafts;

  const items: Record<string, unknown>[] = [];
  const supplierIds = new Set<number>();
  const salesOrderIds: number[] = [];
  const orderCodes: string[] = [];
  let deliveryDate: string | undefined;
  let currency: unknown;
  let exchangeRate: unknown;
  let priceType: unknown;

  for (const draft of drafts) {
    const payload = draft.create_payload;
    const rowItems = Array.isArray(payload.items)
      ? (payload.items as Record<string, unknown>[])
      : [];
    items.push(...rowItems);

    const supplierId = Number(payload.supplier_id ?? 0);
    if (Number.isFinite(supplierId) && supplierId > 0) {
      supplierIds.add(supplierId);
    }

    const soId = Number(
      draft.document_flow.documentFlowSalesOrderId ?? payload.source_id ?? 0,
    );
    if (Number.isFinite(soId) && soId > 0 && !salesOrderIds.includes(soId)) {
      salesOrderIds.push(soId);
    }

    const notes = String(payload.notes || '');
    const codeMatch = notes.match(/销售订单\s+([^\s（(]+)/);
    if (codeMatch?.[1] && !orderCodes.includes(codeMatch[1])) {
      orderCodes.push(codeMatch[1]);
    }

    const nextDelivery =
      payload.delivery_date != null ? String(payload.delivery_date) : undefined;
    if (nextDelivery && (!deliveryDate || nextDelivery < deliveryDate)) {
      deliveryDate = nextDelivery;
    }
    currency = currency ?? payload.currency;
    exchangeRate = exchangeRate ?? payload.exchange_rate;
    priceType = priceType ?? payload.price_type;
  }

  const singleSupplierId = supplierIds.size === 1 ? [...supplierIds][0]! : 0;
  const supplierDraft =
    singleSupplierId > 0
      ? drafts.find((d) => Number(d.create_payload.supplier_id ?? 0) === singleSupplierId)
      : undefined;
  const supplierName =
    singleSupplierId > 0
      ? String(
          supplierDraft?.create_payload.supplier_name ||
            drafts[0]?.create_payload.supplier_name ||
            `供应商(${singleSupplierId})`,
        )
      : '待定供应商';

  const first = drafts[0]!;
  const codesLabel =
    orderCodes.length > 0 ? orderCodes.join('、') : salesOrderIds.map(String).join('、');

  return [
    {
      create_payload: {
        ...first.create_payload,
        supplier_id: singleSupplierId,
        supplier_name: supplierName,
        delivery_date: deliveryDate ?? first.create_payload.delivery_date,
        currency: currency ?? first.create_payload.currency,
        exchange_rate: exchangeRate ?? first.create_payload.exchange_rate,
        price_type: priceType ?? first.create_payload.price_type,
        source_type: 'sales_order',
        source_id: salesOrderIds[0] ?? first.create_payload.source_id,
        notes: `由销售订单 ${codesLabel} 直推生成（按单外购，未做库存抵扣）`,
        items,
      },
      document_flow: {
        documentFlowSourceType: 'sales_order_buy_push',
        documentFlowSalesOrderId: salesOrderIds[0],
        documentFlowSalesOrderIds: salesOrderIds,
      },
    },
  ];
}

/** 多张销售订单取行确认：所选行合并一张草稿再打开新建页。 */
export async function handoffSalesOrdersToPurchaseOrderCreate(
  navigate: NavigateFunction,
  selections: Array<{ salesOrderId: number; payload: PushSalesOrderToPurchaseRequest }>,
): Promise<void> {
  const config = resolveDocumentFlowHandoff('purchase_order.pull_from_sales_order');
  if (!config || !selections.length) return;
  const allDrafts: Array<{
    create_payload: Record<string, unknown>;
    document_flow: Record<string, unknown>;
  }> = [];
  let sourceType = 'sales_order';
  for (const sel of selections) {
    const draftRes = await draftSalesOrderToPurchaseOrders(sel.salesOrderId, sel.payload);
    sourceType = draftRes.source_type || sourceType;
    allDrafts.push(...(draftRes.drafts ?? []));
  }
  if (!allDrafts.length) return;
  startPoHandoffDraftQueue(
    navigate,
    config,
    'sales_order',
    mergeSalesOrderPurchaseOrderDrafts(allDrafts),
    sourceType,
  );
}

export async function handoffReplenishmentToPurchaseRequisitionCreate(
  navigate: NavigateFunction,
  suggestionIds: number[],
): Promise<void> {
  const config = resolveDocumentFlowHandoff('purchase_requisition.pull_from_replenishment_suggestion');
  if (!config) return;
  const draftRes = await warehouseApi.replenishmentSuggestion.draftPurchaseRequisition(suggestionIds);
  const search = '?flow=replenishment_suggestion';
  writeDocumentFlowCreateDraft(config, config.createPath, search, {
    createPayload: draftRes.create_payload,
    documentFlow: draftRes.document_flow,
    sourceType: draftRes.source_type,
  });
  openSinglePoHandoffDraft(
    navigate,
    config,
    search,
    draftRes.create_payload,
    draftRes.document_flow,
    draftRes.source_type,
  );
}

export async function handoffReplenishmentToPurchaseOrderCreate(
  navigate: NavigateFunction,
  suggestionIds: number[],
): Promise<void> {
  const config = resolveDocumentFlowHandoff('purchase_order.pull_from_replenishment_suggestion');
  if (!config) return;
  const draftRes = await warehouseApi.replenishmentSuggestion.draftPurchaseOrders(suggestionIds);
  const drafts = draftRes.drafts ?? [];
  if (!drafts.length) return;
  startPoHandoffDraftQueue(navigate, config, 'replenishment_suggestion', drafts, draftRes.source_type);
}

export async function handoffDemandComputationToPurchaseOrderCreate(
  navigate: NavigateFunction,
  selectedItemIds: number[],
  options?: { includeSalesOrderAttachments?: boolean },
): Promise<void> {
  const config = resolveDocumentFlowHandoff('purchase_order.pull_from_demand_computation');
  if (!config) return;
  const draftRes = await draftPurchaseOrdersFromDemandComputationItems(selectedItemIds, options);
  const drafts = draftRes.drafts ?? [];
  if (!drafts.length) return;
  startPoHandoffDraftQueue(navigate, config, 'demand_computation', drafts, draftRes.source_type);
}

export async function handoffDemandComputationToPurchaseRequisitionCreate(
  navigate: NavigateFunction,
  selectedItemIds: number[],
  itemRequiredDates?: Array<{ item_id: number; required_date: string }>,
  options?: { includeSalesOrderAttachments?: boolean },
): Promise<void> {
  const config = resolveDocumentFlowHandoff('purchase_requisition.pull_from_demand_computation');
  if (!config) return;
  const draftRes = await draftPurchaseRequisitionFromDemandComputationItems(
    selectedItemIds,
    itemRequiredDates,
    options,
  );
  const search = '?flow=demand_computation';
  writeDocumentFlowCreateDraft(config, config.createPath, search, {
    createPayload: draftRes.create_payload,
    documentFlow: draftRes.document_flow,
    sourceType: draftRes.source_type,
  });
  openSinglePoHandoffDraft(
    navigate,
    config,
    search,
    draftRes.create_payload,
    draftRes.document_flow,
    draftRes.source_type,
  );
}

export async function handoffRequisitionToPurchaseInquiryCreate(
  navigate: NavigateFunction,
  payload: RequisitionToPurchaseInquiryDraftPayload,
): Promise<void> {
  const config = resolveDocumentFlowHandoff('purchase_inquiry.pull_from_requisition');
  if (!config) return;
  const draftRes = await draftPurchaseInquiryFromRequisitionItems(payload);
  const search = '?flow=purchase_requisition';
  writeDocumentFlowCreateDraft(config, config.createPath, search, {
    createPayload: draftRes.create_payload,
    documentFlow: draftRes.document_flow,
    sourceType: draftRes.source_type,
  });
  navigate(`${config.createPath}${search}`);
}

export async function handoffRequisitionToPurchaseOrderCreate(
  navigate: NavigateFunction,
  payload: RequisitionConvertToPurchaseOrderPayload | { selected_item_ids: number[] },
): Promise<PoHandoffStartResult> {
  const config = resolveDocumentFlowHandoff('purchase_order.pull_from_requisition');
  if (!config) return 'empty';
  const selectedIds = selectedIdsFromPayload(payload as Record<string, unknown>);
  if (
    hasQueuedSameSourceDraft(
      config.actionKey,
      'documentFlowRequisitionItemIds',
      selectedIds,
    )
  ) {
    resumePoHandoffQueue(navigate);
    return 'resumed_existing';
  }
  const draftRes = await draftPurchaseOrdersFromRequisitionItems(payload);
  const drafts = draftRes.drafts ?? [];
  if (!drafts.length) return 'empty';
  startPoHandoffDraftQueue(navigate, config, 'purchase_requisition', drafts, draftRes.source_type);
  return 'started';
}

export async function handoffInquiryToPurchaseOrderCreate(
  navigate: NavigateFunction,
  payload: { selected_item_ids: number[] } | { item_ids: number[] },
): Promise<PoHandoffStartResult> {
  const config = resolveDocumentFlowHandoff('purchase_order.pull_from_inquiry');
  if (!config) return 'empty';
  const selectedIds = selectedIdsFromPayload(payload as Record<string, unknown>);
  if (
    hasQueuedSameSourceDraft(
      config.actionKey,
      'documentFlowInquiryItemIds',
      selectedIds,
    )
  ) {
    resumePoHandoffQueue(navigate);
    return 'resumed_existing';
  }
  const draftRes = await draftPurchaseOrdersFromInquiryItems(payload);
  const drafts = draftRes.drafts ?? [];
  if (!drafts.length) return 'empty';
  startPoHandoffDraftQueue(navigate, config, 'purchase_inquiry', drafts, draftRes.source_type);
  return 'started';
}

/** 保存当前采购单后若队列中还有后续 handoff 草稿，打开下一张新建页。 */
export function continuePoHandoffQueueIfAny(
  navigate: NavigateFunction,
  currentSearch?: string,
): boolean {
  const entries = readPoHandoffDraftQueue();
  if (!entries.length) return false;
  const currentIndex = findPoHandoffEntryIndex(entries, currentSearch);
  let completedBatch: string | undefined;
  if (currentIndex >= 0) {
    completedBatch = entries[currentIndex]?.batch;
    entries.splice(currentIndex, 1);
  } else if (currentSearch) {
    // 重复触发或已经续队：不得把刚打开的下一张误认为已保存而跳过。
    return false;
  }
  if (!entries.length) {
    stashPoHandoffDraftQueue([]);
    return false;
  }
  // 优先续开同一批次的下一张草稿；该批完成后再回到队列中其他未处理批次。
  let nextIndex = completedBatch
    ? entries.findIndex((entry) => entry.batch === completedBatch)
    : -1;
  if (nextIndex < 0) {
    const resumableIndex = entries.findIndex(
      (entry) => entry.status === 'active' || entry.status === 'failed',
    );
    nextIndex = resumableIndex >= 0 ? resumableIndex : 0;
  }
  const next = { ...entries[nextIndex]!, status: 'active' as PoHandoffQueueEntryStatus };
  entries[nextIndex] = next;
  stashPoHandoffDraftQueue(entries);
  return openPoHandoffQueuedDraft(navigate, next);
}

/** 从采购订单列表恢复取消或失败后仍未处理的 handoff 草稿。 */
export function resumePoHandoffQueue(navigate: NavigateFunction): boolean {
  const entries = readPoHandoffDraftQueue();
  if (!entries.length) return false;
  const resumableIndex = entries.findIndex(
    (entry) => entry.status === 'active' || entry.status === 'failed',
  );
  const targetIndex = resumableIndex >= 0 ? resumableIndex : 0;
  const next = { ...entries[targetIndex]!, status: 'active' as PoHandoffQueueEntryStatus };
  entries[targetIndex] = next;
  stashPoHandoffDraftQueue(entries);
  return openPoHandoffQueuedDraft(navigate, next);
}

export async function handoffSalesReviewToSalesOrderCreate(
  navigate: NavigateFunction,
  reviewId: number,
): Promise<void> {
  const config = resolveDocumentFlowHandoff('sales_order.pull_from_sales_review');
  if (!config) return;
  const draftRes = await salesReviewApi.draftSalesOrderFromSalesReview(reviewId);
  const search = `?flow=sales_review&sourceId=${reviewId}`;
  writeDocumentFlowCreateDraft(config, config.createPath, search, {
    createPayload: draftRes.create_payload,
    documentFlow: draftRes.document_flow,
    sourceType: draftRes.source_type,
    sourceId: draftRes.source_id,
    sourceCode: draftRes.source_code,
  });
  navigate(`${config.createPath}${search}`);
}

export async function handoffSalesContractToSalesOrderCreate(
  navigate: NavigateFunction,
  contractId: number,
  options?: { convertPayload?: ConvertToOrderPayload | null },
): Promise<void> {
  await handoffSalesContractsToSalesOrderCreate(navigate, [
    { contractId, convertPayload: options?.convertPayload },
  ]);
}

/** 跨多张销售合同取行：先汇总 draft 再开队列。 */
export async function handoffSalesContractsToSalesOrderCreate(
  navigate: NavigateFunction,
  selections: Array<{ contractId: number; convertPayload?: ConvertToOrderPayload | null }>,
): Promise<void> {
  const config = resolveDocumentFlowHandoff('sales_order.pull_from_sales_contract');
  if (!config || !selections.length) return;
  const drafts: Array<{
    search: string;
    createPayload: Record<string, unknown>;
    documentFlow: Record<string, unknown>;
  }> = [];
  let sourceType = 'sales_contract';
  for (const sel of selections) {
    const draftRes: SalesContractToSalesOrderDraftResponse =
      await salesContractApi.draftSalesOrderFromSalesContract(
        sel.contractId,
        sel.convertPayload ?? {},
      );
    sourceType = draftRes.source_type || sourceType;
    drafts.push({
      search: `?flow=sales_contract&sourceId=${sel.contractId}`,
      createPayload: draftRes.create_payload,
      documentFlow: draftRes.document_flow,
    });
  }
  startUniTabHandoffDraftQueue(navigate, config, drafts, sourceType);
}

export async function handoffQuotationToSalesReviewCreate(
  navigate: NavigateFunction,
  quotationId: number,
  options?: { selectedItemIds?: number[] },
): Promise<void> {
  await handoffQuotationsToSalesReviewCreate(navigate, [
    { quotationId, selectedItemIds: options?.selectedItemIds },
  ]);
}

/** 跨多张报价单取行建评审：先汇总 draft 再开队列。 */
export async function handoffQuotationsToSalesReviewCreate(
  navigate: NavigateFunction,
  selections: Array<{ quotationId: number; selectedItemIds?: number[] }>,
): Promise<void> {
  const config = resolveDocumentFlowHandoff('sales_review.pull_from_quotation');
  if (!config || !selections.length) return;
  const drafts: Array<{
    search: string;
    createPayload: Record<string, unknown>;
    documentFlow: Record<string, unknown>;
  }> = [];
  let sourceType = 'quotation';
  for (const sel of selections) {
    const draftRes: QuotationToSalesReviewDraftResponse = await draftSalesReviewFromQuotation(
      sel.quotationId,
      sel.selectedItemIds,
    );
    sourceType = draftRes.source_type || sourceType;
    drafts.push({
      search: `?flow=quotation&sourceId=${sel.quotationId}`,
      createPayload: draftRes.create_payload,
      documentFlow: draftRes.document_flow,
    });
  }
  startUniTabHandoffDraftQueue(navigate, config, drafts, sourceType);
}

const DC_TO_WO_HANDOFF_KEY = 'kuaizhizao:dc-to-wo-handoff';

export type DemandComputationToWorkOrderHandoffPayload = {
  computationId: number;
  selectedItemIds?: number[];
  pushMode?: 'draft' | 'confirm';
  workOrderGranularity?: 'grouped' | 'individual';
};

/** 工单页深链打开预览时读取并清除（须与 computationId 一致）。 */
export function consumeDemandComputationToWorkOrderHandoff(
  computationId: number,
): Omit<DemandComputationToWorkOrderHandoffPayload, 'computationId'> | null {
  if (!(computationId > 0)) return null;
  try {
    const raw = sessionStorage.getItem(DC_TO_WO_HANDOFF_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as DemandComputationToWorkOrderHandoffPayload;
    if (Number(parsed.computationId) !== computationId) return null;
    sessionStorage.removeItem(DC_TO_WO_HANDOFF_KEY);
    return {
      selectedItemIds: parsed.selectedItemIds,
      pushMode: parsed.pushMode,
      workOrderGranularity: parsed.workOrderGranularity,
    };
  } catch {
    sessionStorage.removeItem(DC_TO_WO_HANDOFF_KEY);
    return null;
  }
}

/** 切换组织时清掉未消费的需求计算→工单交接（键不含组织身份）。 */
export function clearDemandComputationToWorkOrderHandoff(): void {
  try {
    sessionStorage.removeItem(DC_TO_WO_HANDOFF_KEY);
  } catch {
    // ignore
  }
}

/** 需求计算下推工单：在工单列表打开「从需求计算创建」预览（复杂录入，UniTab + 下游 Modal）。 */
export function handoffDemandComputationToWorkOrderPull(
  navigate: NavigateFunction,
  computationId: number,
  options?: Omit<DemandComputationToWorkOrderHandoffPayload, 'computationId'>,
): void {
  if (!(computationId > 0)) return;
  const payload: DemandComputationToWorkOrderHandoffPayload = {
    computationId,
    ...options,
  };
  sessionStorage.setItem(DC_TO_WO_HANDOFF_KEY, JSON.stringify(payload));
  navigate(`${WORK_ORDERS_LIST}?pullFromDemandComputationId=${computationId}`);
}

export type SalesForecastPushDraftResponse = {
  source_type: string;
  source_id: number;
  source_code?: string;
  document_flow: Record<string, unknown>;
  create_payload: Record<string, unknown>;
};

function openSalesForecastDraft(
  navigate: NavigateFunction,
  actionKey: KuaizhizaoDocumentActionKey,
  draft: SalesForecastPushDraftResponse,
): void {
  const config = resolveDocumentFlowHandoff(actionKey);
  if (!config) return;
  const sourceId = Number(draft.source_id);
  const search = `?flow=sales_forecast&sourceId=${sourceId}`;
  openSinglePoHandoffDraft(
    navigate,
    config,
    search,
    draft.create_payload,
    draft.document_flow,
    'sales_forecast',
  );
}

export async function handoffSalesForecastToSalesOrderCreate(
  navigate: NavigateFunction,
  body: { forecast_id?: number; item_ids?: number[] },
): Promise<void> {
  const { draftSalesOrderFromSalesForecast } = await import('../services/sales-forecast');
  openSalesForecastDraft(
    navigate,
    'sales_order.pull_from_sales_forecast',
    await draftSalesOrderFromSalesForecast(body),
  );
}

export async function handoffSalesForecastToPurchaseRequisitionCreate(
  navigate: NavigateFunction,
  body: { forecast_id?: number; item_ids?: number[] },
): Promise<void> {
  const { draftPurchaseRequisitionFromSalesForecast } = await import('../services/sales-forecast');
  openSalesForecastDraft(
    navigate,
    'purchase_requisition.pull_from_sales_forecast',
    await draftPurchaseRequisitionFromSalesForecast(body),
  );
}

export async function handoffSalesForecastToPurchaseOrderCreate(
  navigate: NavigateFunction,
  body: { forecast_id?: number; item_ids?: number[] },
): Promise<void> {
  const { draftPurchaseOrderFromSalesForecast } = await import('../services/sales-forecast');
  openSalesForecastDraft(
    navigate,
    'purchase_order.pull_from_sales_forecast',
    await draftPurchaseOrderFromSalesForecast(body),
  );
}

export function handoffSalesForecastToWorkOrderPull(
  navigate: NavigateFunction,
  forecastId: number,
): void {
  if (!(forecastId > 0)) return;
  navigate(`${WORK_ORDERS_LIST}?pullFromSalesForecastId=${forecastId}`);
}

/** 销售订单下推工单：在工单列表打开「从销售订单创建」预览（复杂录入，UniTab + 下游 Modal）。 */
export function handoffSalesOrderToWorkOrderPull(
  navigate: NavigateFunction,
  salesOrderId: number,
): void {
  if (!(salesOrderId > 0)) return;
  navigate(`${WORK_ORDERS_LIST}?pullFromSalesOrderId=${salesOrderId}`);
}

/** 销售订单可出库明细接口单次上限（与后端 le=200 一致）。 */
const SALES_ORDER_DELIVERY_PULL_PAGE_SIZE = 200;

/**
 * 销售订单→销售出库：确认后把勾选明细灌入销售出库新建草稿并打开；
 * 仓库、数量、备注在草稿里填写，保存才生成出库单。
 * 可出库明细超过 200 行时分页取全，单次请求仍不超过 200。
 */
export async function handoffSalesOrderToSalesDeliveryCreate(
  navigate: NavigateFunction,
  salesOrderId: number,
  selectedItemIds: number[],
): Promise<boolean> {
  const wanted = new Set(
    selectedItemIds.map((id) => Number(id)).filter((id) => Number.isFinite(id) && id > 0),
  );
  if (!wanted.size || !(salesOrderId > 0)) return false;
  const rows: SalesDeliveryOrderPullLine[] = [];
  const seen = new Set<number>();
  let skip = 0;
  for (;;) {
    const res = await warehouseExecutionApi.salesDelivery.listSalesOrderPullLines({
      skip,
      limit: SALES_ORDER_DELIVERY_PULL_PAGE_SIZE,
      sales_order_id: salesOrderId,
      pullable_only: true,
    });
    const page = Array.isArray(res?.data) ? res.data : [];
    for (const row of page) {
      const id = Number(row.id);
      if (wanted.has(id) && !seen.has(id)) {
        seen.add(id);
        rows.push(row);
      }
    }
    if (seen.size >= wanted.size) break;
    const total = Number(res?.total ?? 0);
    skip += page.length;
    if (!page.length || skip >= total) break;
  }
  if (!rows.length) return false;
  const headerRow = rows[0]!;
  const headerCustomerOrderNo = rows.reduce<string>((acc, row) => {
    if (acc) return acc;
    const lineNo = row.customer_order_no != null ? String(row.customer_order_no).trim() : '';
    return lineNo || acc;
  }, '');
  const items: Array<Record<string, unknown>> = [];
  for (const row of rows) {
    const id = Number(row.id);
    const qty = Number(row.remaining_quantity ?? 0);
    if (!Number.isFinite(id) || id <= 0 || !(qty > 0)) continue;
    items.push({
      sales_order_item_id: id,
      material_id: row.material_id,
      material_code: row.material_code,
      material_name: row.material_name,
      material_spec: row.material_spec,
      material_model:
        row.material_model != null ? String(row.material_model).trim() || undefined : undefined,
      partner_material_code:
        row.partner_material_code != null ? String(row.partner_material_code).trim() || '' : '',
      partner_material_name:
        row.partner_material_name != null ? String(row.partner_material_name).trim() || '' : '',
      material_unit: row.unit,
      delivery_quantity: qty,
      unit_price: Number(row.unit_price ?? 0),
      tax_rate: Number(row.tax_rate ?? 0),
      is_gift: row.is_gift ?? undefined,
      gift_ref_unit_price: row.gift_ref_unit_price ?? undefined,
      variant_attributes: row.variant_attributes ?? undefined,
      warehouse_id:
        row.warehouse_id != null && Number(row.warehouse_id) > 0
          ? Number(row.warehouse_id)
          : undefined,
      warehouse_name: row.warehouse_name ?? undefined,
      notes: row.line_notes ?? undefined,
      customer_order_no:
        (row.customer_order_no != null && String(row.customer_order_no).trim()) ||
        headerCustomerOrderNo ||
        undefined,
    });
  }
  if (!items.length) return false;
  const orderIds = [...new Set(rows.map((row) => Number(row.sales_order_id)).filter((id) => id > 0))];
  const orderCodes = [
    ...new Set(rows.map((row) => String(row.order_code ?? '').trim()).filter(Boolean)),
  ];
  const draft: SalesDeliveryCreateDraft = {
    salesOrderId: orderIds.length === 1 ? orderIds[0] : null,
    salesOrderCode: orderCodes.length === 1 ? orderCodes[0] : '',
    customerOrderNo: headerCustomerOrderNo || undefined,
    customerId: headerRow?.customer_id,
    customerName: headerRow?.customer_name,
    customerContact:
      headerRow?.customer_contact != null ? String(headerRow.customer_contact) : undefined,
    customerPhone:
      headerRow?.customer_phone != null ? String(headerRow.customer_phone) : undefined,
    revenueRecognition:
      headerRow?.revenue_recognition != null ? String(headerRow.revenue_recognition) : undefined,
    currencyCode: headerRow?.currency_code != null ? String(headerRow.currency_code) : undefined,
    exchangeRate:
      headerRow?.exchange_rate != null ? Number(headerRow.exchange_rate) : undefined,
    shippingAddress:
      headerRow?.shipping_address != null ? String(headerRow.shipping_address) : undefined,
    shippingMethod:
      headerRow?.shipping_method != null ? String(headerRow.shipping_method) : undefined,
    paymentMethodCode:
      (headerRow as Record<string, unknown> | undefined)?.payment_method_code != null
        ? String((headerRow as Record<string, unknown>).payment_method_code)
        : undefined,
    paymentWirePercent:
      (headerRow as Record<string, unknown> | undefined)?.payment_wire_percent != null
        ? Number((headerRow as Record<string, unknown>).payment_wire_percent)
        : undefined,
    paymentAcceptancePercent:
      (headerRow as Record<string, unknown> | undefined)?.payment_acceptance_percent != null
        ? Number((headerRow as Record<string, unknown>).payment_acceptance_percent)
        : undefined,
    priceType: headerRow?.price_type,
    items,
  };
  navigate(salesDeliveryCreatePath(SALES_OUTBOUND_LIST_PATH), {
    state: { salesDeliveryCreateDraft: draft },
  });
  return true;
}

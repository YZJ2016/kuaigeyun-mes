/**
 * 物料中心任务队列（线边备料执行 / 产线补料 / 备料建议 / 倒冲异常）
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNumericPrecisionPlaces } from '../../../../../hooks/useNumericPrecision';
import { Link, useNavigate } from 'react-router-dom';
import { ActionType, ProColumns } from '@ant-design/pro-components';
import {
  App,
  Button,
  Space,
  Modal,
  Typography,
  Table,
  Form,
  Switch,
  InputNumber,
  Alert,
  Select,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { PlayCircleOutlined } from '@ant-design/icons';
import { rowActionKind } from '../../../../../components/uni-action';
import { ActionConfirmPopconfirm } from '../../../../../components/action-confirm';
import {
  UniPushToolbarButton,
  buildUniPushMenuItem,
  buildUniPushToolbarDisabledReason,
} from '../../../../../components/uni-push';
import { UniTable, type UniTableRequestMeta } from '../../../../../components/uni-table';
import {
  MaterialStackedCell,
  UniTableStackedPrimaryCell,
} from '../../../../../components/uni-table/stackedPrimaryColumn';
import { MarkerTag, StatusTag } from '../../../../../constants/statusBadges';
import { UNI_TABLE_MARKER_BADGE_COLUMN_DEFAULTS } from '../../../../../utils/uniTableLayoutColumns';
import {
  DOCUMENT_LINE_MATERIALS_COLUMN_WIDTH_FLAGS,
  renderDocumentLineMaterialsPreview,
} from '../../sales-management/shared/documentLineMaterialsPreview';
import { apiRequest } from '../../../../../services/api';
import {
  loadBatchOptionsByMaterialId,
  sumInventoryPickOptionQty,
  type InventoryPickOption,
} from '../outbound/outboundConfirmInventoryOptions';
import OutboundBatchAllocationField from '../outbound/OutboundBatchAllocationField';
import {
  isValidOutboundBatchAllocations,
  type OutboundBatchAllocation,
} from '../outbound/outboundBatchAllocation';
import { warehouseApi } from '../../../services/warehouse-execution';
import { warehouseApi as masterWarehouseApi } from '../../../../master-data/services/warehouse';
import { batchingOrderApi } from '../../../services/batching-order';
import { getBatchingOrderStageName } from '../../../utils/batchingOrderLifecycle';
import { useInvalidateMenuBadgeCounts } from '../../../../../hooks/useInvalidateMenuBadgeCounts';
import { useResourcePermissions } from '../../../../../hooks/useResourcePermissions';
import { getBatchingTaskTypeLabel, type BatchingTaskTabKey } from './materialCenterTabs';
import type { MaterialCenterDetailRequest } from './materialCenterDetail';
import { resolveKuaizhizaoDocumentAction } from '../../../constants/documentActionRegistry';
import { useMaterialCallWarehousePreview } from '../../production-execution/work-orders/components/MaterialCallWarehouseFields';
import {
  normalizeWarehouseListResponse,
  resolveBatchingCenterTaskListParams,
  resolveBatchingTaskProductMaterialCell,
} from '../../../utils/warehouseListCore';
import { getApiErrorMessage } from '../../../../../utils/errorHandler';
import { outboundWorkOrderEntryPath } from '../outbound/outboundPaths';
import {
  buildDocumentCreateDraftKey,
  setDocumentFormDraft,
} from '../../../../../utils/documentFormDraftCache';
import { workOrderCapabilityReasonMessage } from '../../../../../hooks/useDocumentCapabilities';
import {
  resolveBatchingPullWarehousePickKind,
  useBatchingPullFromWorkOrder,
  type BatchingPullWarehousePickKind,
} from './useBatchingPullFromWorkOrder';
import { buildDocumentAuditColumns } from '../../shared/documentAuditColumns';
import { formatDateTime, formatQuantity } from '../../../../../utils/format';
import {
  DocumentPushProgressBar,
  DOCUMENT_PROGRESS_COLUMN_DEFAULTS,
  ratioToPushProgressPercent,
} from '../../sales-management/shared/DocumentPushProgressBar';
import { alignProColumns } from '../../sales-management/shared/documentFieldAlignment';
import { WAREHOUSE_DOC_LIST_FIELD_RANK } from '../shared/warehouseDocListFieldRank';
import { getAntdModal } from '../../../../../utils/antdAppApis';
import { buildListPageHelpViewConfig } from '../../../../../components/page-help-wiki';
import { useCustomFieldsForList } from '../../../../../hooks/useCustomFieldsForList';
import { MODAL_CONFIG } from '../../../../../components/layout-templates';

const BATCHING_ORDER_CUSTOM_FIELD_TABLE = 'apps_kuaizhizao_batching_orders';

export type BatchingTaskRow = {
  task_type: string;
  task_id: number;
  doc_code?: string;
  work_order_id?: number;
  work_order_code?: string;
  product_name?: string;
  product_code?: string;
  picking_score?: number;
  picking_rank_band?: string;
  kitting_rate?: number;
  shortage_summary?: string;
  priority?: string;
  sla_overdue?: boolean;
  status?: string;
  material_name?: string;
  material_code?: string;
  requested_quantity?: number;
  total_items?: number;
  delivered_quantity?: number;
  material_unit?: string;
  caller_name?: string;
  created_by_name?: string;
  updated_by_name?: string;
  created_at?: string;
  updated_at?: string;
  needed_at?: string;
  target_warehouse_name?: string;
  /** 叫料单的来源仓库（备料从这里拣选；没定下来时为空） */
  source_warehouse_id?: number | null;
  score_breakdown?: Record<string, unknown>;
  suggested_warehouse_id?: number;
  suggested_warehouse_name?: string;
  items?: Record<string, unknown>[];
  error_message?: string;
};

export type { BatchingTaskTabKey } from './materialCenterTabs';

function formatTaskStatusLabel(r: BatchingTaskRow, t: (key: string) => string): string {
  const st = String(r.status ?? '').trim();
  if (!st) return '-';
  switch (r.task_type) {
    case 'proactive_prep':
      if (st === 'ready_to_prep') {
        return t('app.kuaizhizao.warehouseCommon.statusReadyToPrep');
      }
      if (st === 'pending_prep') {
        return t('app.kuaizhizao.warehouseCommon.statusPendingPrep');
      }
      return st;
    case 'material_call': {
      const map: Record<string, string> = {
        pending: t('app.kuaizhizao.warehouseCommon.statusPending'),
        processing: t('app.kuaizhizao.warehouseCommon.statusPicking'),
        partial: t('app.kuaizhizao.warehouseCommon.statusPartial'),
        completed: t('app.kuaizhizao.warehouseCommon.statusCompleted'),
        cancelled: t('app.kuaizhizao.warehouseCommon.statusCancelled'),
        picking: t('app.kuaizhizao.warehouseCommon.statusPicking'),
      };
      return map[st] ?? st;
    }
    case 'batching_draft':
      return getBatchingOrderStageName(st);
    case 'backflush_alert': {
      const map: Record<string, string> = {
        failed: t('app.kuaizhizao.warehouseCommon.statusBackflushFailed'),
        success: t('app.kuaizhizao.warehouseCommon.statusBackflushSuccess'),
      };
      return map[st] ?? st;
    }
    default:
      return st;
  }
}

function resolveTaskPriorityTagColor(priority?: string): string {
  const normalized = String(priority ?? '').trim().toLowerCase();
  if (normalized === 'urgent') return 'red';
  if (normalized === 'high') return 'orange';
  if (normalized === 'low') return 'default';
  return 'blue';
}

function normalizeMaterialCallActionStatus(status?: string): string {
  return status === 'picking' ? 'processing' : String(status ?? '').trim();
}

function resolveTaskStatusTagColor(taskType: string, status?: string): string {
  const normalized = String(status ?? '').trim().toLowerCase();
  if (taskType === 'backflush_alert') {
    if (normalized === 'failed') return 'error';
    if (normalized === 'success') return 'success';
    return 'default';
  }
  if (normalized === 'completed' || normalized === '已完成') return 'success';
  if (normalized === 'processing' || normalized === 'partial' || normalized === 'picking') return 'processing';
  if (
    normalized === 'pending' ||
    normalized === 'draft' ||
    normalized === 'pending_prep' ||
    normalized === 'ready_to_prep'
  ) {
    return 'warning';
  }
  if (normalized === 'cancelled' || normalized === '已取消') return 'default';
  return 'default';
}

type Props = {
  taskType: BatchingTaskTabKey;
  onCreate?: () => void;
  /** 主动备料「生成」：预览后开新建窗口预填，保存才生成（spec 488）；未提供时沿用即时创建 */
  onGenerateFromWorkOrder?: (workOrderId: number) => void | Promise<void>;
  onOpenDetail?: (request: MaterialCenterDetailRequest) => void;
  canRead?: boolean;
  onRefreshBatchingList?: () => void;
  /** 分栏场景：外部变更后递增以触发本表 reload */
  listReloadKey?: number;
  /** 本表任务变更后通知（如左栏生成备料单后刷新右栏） */
  onTasksChanged?: () => void;
  /** 仅展示指定工单的备料单（右栏主从联动） */
  workOrderCodeFilter?: string;
};

const BatchingTaskQueue: React.FC<Props> = ({
  taskType,
  onCreate,
  onGenerateFromWorkOrder,
  onOpenDetail,
  canRead = true,
  onRefreshBatchingList,
  listReloadKey,
  onTasksChanged,
  workOrderCodeFilter,
}) => {
  const { t } = useTranslation();
  const quantityDecimals = useNumericPrecisionPlaces('quantity');
  const pullFromWorkOrderAction = resolveKuaizhizaoDocumentAction(t, 'batching_order.pull_from_work_order');
  const { message: messageApi } = App.useApp();
  const navigate = useNavigate();
  const outboundPerms = useResourcePermissions('kuaizhizao:outbound');
  const batchingPerms = useResourcePermissions('kuaizhizao:warehouse-management-batching-center');
  const canExecuteBatching = batchingPerms.canAction?.('execute') ?? false;
  const canDeleteBatching = Boolean(batchingPerms.canDelete);
  const taskTypeLabel = useMemo(() => getBatchingTaskTypeLabel(t), [t]);
  const taskTypeMap = useMemo(
    () => ({
      batching_draft: { text: taskTypeLabel.batching_draft, color: 'green' },
      material_call: { text: taskTypeLabel.material_call, color: 'orange' },
      proactive_prep: { text: taskTypeLabel.proactive_prep, color: 'blue' },
      backflush_alert: { text: taskTypeLabel.backflush_alert, color: 'red' },
      line_side_prep: {
        text: t('app.kuaizhizao.batchingCenter.tab.lineSidePrep'),
        color: 'green',
      },
    }),
    [taskTypeLabel, t],
  );

  const {
    generateCustomFieldColumns: generateBatchingCustomFieldColumns,
    enrichRecordsWithCustomFields: enrichBatchingRecordsWithCustomFields,
  } = useCustomFieldsForList<BatchingTaskRow & { id?: number }>({
    tableName: BATCHING_ORDER_CUSTOM_FIELD_TABLE,
  });
  const batchingCustomFieldColumns =
    taskType === 'batching_draft' ? generateBatchingCustomFieldColumns() : [];
  const actionRef = useRef<ActionType>(null);
  const tableRowsRef = useRef<BatchingTaskRow[]>([]);
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([]);
  const invalidateMenuBadgeCounts = useInvalidateMenuBadgeCounts();

  const [completeOpen, setCompleteOpen] = useState(false);
  const [completeMode, setCompleteMode] = useState<'material_call' | 'batching'>('material_call');
  const [completingRecord, setCompletingRecord] = useState<BatchingTaskRow | null>(null);
  const [batchingItems, setBatchingItems] = useState<any[]>([]);
  const [completeSubmitting, setCompleteSubmitting] = useState(false);
  const [completeForm] = Form.useForm();
  const [pendingCompleteFormValues, setPendingCompleteFormValues] = useState<Record<string, unknown> | null>(null);
  // 批号选项按「仓库 + 物料」取：配料行的拣选仓库在行上（确认备料时从那里扣减）；
  // 叫料的来源仓 = 叫料单表头记的 → 按工单解析（与后端完成备料同一规则）→ 解析不出时用户在弹窗里选
  const [batchOptionsByWarehouseMaterial, setBatchOptionsByWarehouseMaterial] = useState<
    Record<string, InventoryPickOption[]>
  >({});
  /** 叫料单表头没记来源仓、按工单也解析不出时，用户在完成弹窗里选的来源仓（随完成一起记到叫料单上） */
  const [pickedCallSourceWarehouseId, setPickedCallSourceWarehouseId] = useState<number>();
  const [callSourceOptions, setCallSourceOptions] = useState<{ label: string; value: number }[]>([]);
  const [callSourceOptionsLoading, setCallSourceOptionsLoading] = useState(false);
  const callHeaderSourceWarehouseRaw = Number(completingRecord?.source_warehouse_id);
  const callHeaderSourceWarehouseId = callHeaderSourceWarehouseRaw > 0 ? callHeaderSourceWarehouseRaw : null;
  const callNeedsSourceResolve =
    completeOpen && completeMode === 'material_call' && callHeaderSourceWarehouseId == null;
  const callWarehousePreview = useMaterialCallWarehousePreview(
    Number(completingRecord?.work_order_id) || 0,
    callNeedsSourceResolve,
  );
  const callPreviewSource = callWarehousePreview.data?.source_warehouse;
  const callResolvedSourceWarehouseId =
    callHeaderSourceWarehouseId ??
    (callPreviewSource?.resolved && Number(callPreviewSource.warehouse_id) > 0
      ? Number(callPreviewSource.warehouse_id)
      : null);
  /** 按工单解析来源仓的第一轮请求还没回来 */
  const callSourceResolving =
    callNeedsSourceResolve && callWarehousePreview.isFetching && !callWarehousePreview.data;
  /** 每行取批号时用的仓库：配料行用行上的拣选仓库；叫料行用来源仓（还没定下来返回 null） */
  const resolveLineWarehouseId = useCallback(
    (it: { warehouse_id?: number | string | null }): number | null => {
      if (completeMode === 'material_call') {
        return callResolvedSourceWarehouseId ?? pickedCallSourceWarehouseId ?? null;
      }
      const wid = Number(it.warehouse_id);
      return Number.isFinite(wid) && wid > 0 ? wid : null;
    },
    [callResolvedSourceWarehouseId, completeMode, pickedCallSourceWarehouseId],
  );
  const getLineBatchOptions = useCallback(
    (it: { warehouse_id?: number | string | null; material_id?: number | string | null }): InventoryPickOption[] => {
      const wid = resolveLineWarehouseId(it);
      const mid = Number(it.material_id);
      if (wid == null || !Number.isFinite(mid) || mid <= 0) return [];
      return batchOptionsByWarehouseMaterial[`${wid}:${mid}`] ?? [];
    },
    [batchOptionsByWarehouseMaterial, resolveLineWarehouseId],
  );
  const [batchOptionsLoading, setBatchOptionsLoading] = useState(false);
  const [batchAllocsByItemId, setBatchAllocsByItemId] = useState<
    Record<number, OutboundBatchAllocation[]>
  >({});
  /** 完成备料时来源仓 / 线边仓定不了：用户先选仓写回叫料单，再接着完成 */
  const [warehouseFix, setWarehouseFix] = useState<{
    callId: number;
    kind: BatchingPullWarehousePickKind;
    message: string;
    completion_batches?: { item_id: number; batch_no: string; quantity?: number }[];
  } | null>(null);
  const [warehouseFixOptions, setWarehouseFixOptions] = useState<{ label: string; value: number }[]>([]);
  const [warehouseFixId, setWarehouseFixId] = useState<number>();
  const [warehouseFixLoading, setWarehouseFixLoading] = useState(false);
  const [warehouseFixSubmitting, setWarehouseFixSubmitting] = useState(false);
  /** 租户还没建线边仓时列出全部启用仓让用户挑一个当目标仓 */
  const [warehouseFixListsAll, setWarehouseFixListsAll] = useState(false);

  const loadWarehouseFixOptions = async (kind: BatchingPullWarehousePickKind) => {
    setWarehouseFixLoading(true);
    setWarehouseFixListsAll(false);
    try {
      let items = (
        await masterWarehouseApi.list({
          warehouse_type: kind === 'source' ? 'normal' : 'line_side',
          is_active: true,
          limit: 200,
        })
      ).items;
      if (kind === 'target' && !items?.length) {
        items = (await masterWarehouseApi.list({ is_active: true, limit: 200 })).items;
        setWarehouseFixListsAll(true);
      }
      setWarehouseFixOptions(
        (items ?? []).map((wh) => ({
          value: Number(wh.id),
          label: `${wh.code ?? ''} ${wh.name ?? ''}`.trim() || String(wh.id),
        })),
      );
    } catch {
      setWarehouseFixOptions([]);
    } finally {
      setWarehouseFixLoading(false);
    }
  };

  const reload = () => {
    actionRef.current?.reload();
    invalidateMenuBadgeCounts();
    onRefreshBatchingList?.();
    onTasksChanged?.();
  };

  const { pullFromWorkOrder, lineSideWarehouseModal } = useBatchingPullFromWorkOrder({
    onSuccess: reload,
  });

  useEffect(() => {
    if (listReloadKey == null || listReloadKey <= 0) return;
    actionRef.current?.reload();
  }, [listReloadKey]);

  const handleMaterialCallUpdate = async (
    id: number,
    status: 'processing' | 'completed' | 'cancelled',
    completion_batches?: { item_id: number; batch_no: string; quantity?: number }[],
    sourceWarehouseId?: number,
  ) => {
    const payload: Record<string, unknown> = { status };
    if (status === 'completed' && completion_batches?.length) {
      payload.completion_batches = completion_batches;
    }
    // 完成弹窗里定下的来源仓随完成一起提交：后端先把它记到叫料单表头，再按它过账（批号就是从这个仓取的）
    if (status === 'completed' && sourceWarehouseId != null) {
      payload.source_warehouse_id = sourceWarehouseId;
    }
    try {
      await warehouseApi.materialCall.update(id, payload);
    } catch (error) {
      // 完成备料时来源仓 / 线边仓定不了（叫料单上没记，按工单也解析不出唯一一个）：
      // 先让用户选、写回叫料单，再接着完成；改单接口现在收这两个仓
      const kind = status === 'completed' ? resolveBatchingPullWarehousePickKind(error) : null;
      if (!kind) throw error;
      setWarehouseFix({
        callId: id,
        kind,
        message: getApiErrorMessage(error, ''),
        completion_batches,
      });
      setWarehouseFixId(undefined);
      void loadWarehouseFixOptions(kind);
      return;
    }
    const statusMap: Record<string, string> = {
      processing: t('app.kuaizhizao.batchingCenter.msg.pickingStarted'),
      completed: t('app.kuaizhizao.batchingCenter.msg.callCompleted'),
      cancelled: t('app.kuaizhizao.batchingCenter.msg.callCancelled'),
    };
    messageApi.success(statusMap[status] || t('app.kuaizhizao.warehouseCommon.operationSuccess'));
    reload();
  };

  const confirmWarehouseFix = async () => {
    if (!warehouseFix) return;
    if (!warehouseFixId) {
      messageApi.warning(
        t(
          warehouseFix.kind === 'source'
            ? 'app.kuaizhizao.batchingCenter.selectPickingWarehouse'
            : 'app.kuaizhizao.batchingCenter.selectTargetLineSideWarehouse',
        ),
      );
      return;
    }
    setWarehouseFixSubmitting(true);
    try {
      await warehouseApi.materialCall.update(
        warehouseFix.callId,
        warehouseFix.kind === 'source'
          ? { source_warehouse_id: warehouseFixId }
          : { target_warehouse_id: warehouseFixId },
      );
      const pending = warehouseFix;
      setWarehouseFix(null);
      // 仓已写回叫料单，接着完成备料（另一类仓也定不了时会再弹一次）
      await handleMaterialCallUpdate(pending.callId, 'completed', pending.completion_batches);
    } catch (error) {
      messageApi.error(getApiErrorMessage(error, t('common.operationFailed')));
    } finally {
      setWarehouseFixSubmitting(false);
    }
  };

  const handlePushMaterialCallToPicking = (record: BatchingTaskRow) => {
    const callId = Number(record.task_id);
    const woId = Number(record.work_order_id);
    if (!(callId > 0) || !(woId > 0)) return;
    if (!outboundPerms.canCreate) {
      messageApi.warning(t('app.kuaizhizao.workOrder.readinessConfirmPickingNoPerm'));
      return;
    }
    void (async () => {
      try {
        const res = (await warehouseApi.materialCall.previewPushProductionPicking(callId)) as {
          has_blocking_issues?: boolean;
          blocking_reason?: string;
          items?: Array<{ item_id?: number; max_push_quantity?: number }>;
        };
        if (
          res.has_blocking_issues ||
          !(res.items || []).some((row) => Number(row.max_push_quantity ?? 0) > 0)
        ) {
          messageApi.warning(
            workOrderCapabilityReasonMessage(res.blocking_reason, t) ||
              res.blocking_reason ||
              t('app.kuaizhizao.workOrder.pushMaterialCallToPickingBlocked'),
          );
          return;
        }
        const issueQuantities: Record<number, number> = {};
        const maxQuantities: Record<number, number> = {};
        ;(res.items || []).forEach((row) => {
          const materialId = Number(row.item_id);
          maxQuantities[materialId] = Number(row.max_push_quantity ?? 0);
          issueQuantities[materialId] = 0;
        });
        const entryPath = outboundWorkOrderEntryPath(woId, callId);
        const draftKey = buildDocumentCreateDraftKey('kuaizhizao:outbound-work-order-pull', entryPath, '');
        setDocumentFormDraft(draftKey, { issueQuantities, maxQuantities });
        navigate(entryPath);
      } catch (e: unknown) {
        messageApi.error(
          getApiErrorMessage(e) || t('app.kuaizhizao.workOrder.pushMaterialCallToPickingFailed'),
        );
      }
    })();
  };

  const selectedMaterialCallRows = useMemo(() => {
    if (taskType !== 'material_call') return [];
    const rowByKey = new Map(
      tableRowsRef.current.map((row) => [`${row.task_type}-${row.task_id}`, row] as const),
    );
    return selectedRowKeys
      .map((key) => rowByKey.get(String(key)))
      .filter((row): row is BatchingTaskRow => row?.task_type === 'material_call');
  }, [selectedRowKeys, taskType]);

  const selectedPushMaterialCall =
    selectedMaterialCallRows.length === 1 ? selectedMaterialCallRows[0] : undefined;
  const selectedPushStatus = normalizeMaterialCallActionStatus(selectedPushMaterialCall?.status);
  const canPushSelectedMaterialCall = Boolean(
    selectedPushMaterialCall && ['pending', 'processing', 'partial'].includes(selectedPushStatus),
  );
  const pushSelectedDisabledReason = buildUniPushToolbarDisabledReason(t, {
    selectedCount: selectedRowKeys.length,
    hasSelectedRecord: Boolean(selectedPushMaterialCall),
    extraReason: !outboundPerms.canCreate
      ? t('app.kuaizhizao.workOrder.readinessConfirmPickingNoPerm')
      : selectedPushMaterialCall && !canPushSelectedMaterialCall
        ? t('app.kuaizhizao.workOrder.pushMaterialCallToPickingBlocked')
        : undefined,
  });
  const canStartSelectedMaterialCalls =
    selectedMaterialCallRows.length > 0 &&
    selectedMaterialCallRows.every(
      (row) => normalizeMaterialCallActionStatus(row.status) === 'pending',
    );

  const handleStartSelectedMaterialCalls = async () => {
    if (!canStartSelectedMaterialCalls) return;
    try {
      for (const row of selectedMaterialCallRows) {
        await warehouseApi.materialCall.update(row.task_id, { status: 'processing' });
      }
      messageApi.success(t('app.kuaizhizao.batchingCenter.msg.pickingStarted'));
      setSelectedRowKeys([]);
      reload();
    } catch (error: unknown) {
      messageApi.error(getApiErrorMessage(error, t('common.operationFailed')));
    }
  };

  const materialCallToolbarActions =
    taskType === 'material_call' && canExecuteBatching
      ? [
          <UniPushToolbarButton
            key="material-call-create-picking"
            buttonText={t('app.kuaizhizao.workOrder.actionPushMaterialCallToPicking')}
            disabled={!canPushSelectedMaterialCall || !outboundPerms.canCreate}
            disabledReason={pushSelectedDisabledReason}
            menuItems={[
              buildUniPushMenuItem({
                key: 'create-production-picking',
                label: t('app.kuaizhizao.workOrder.actionPushMaterialCallToPicking'),
                onClick: () => {
                  if (selectedPushMaterialCall) {
                    handlePushMaterialCallToPicking(selectedPushMaterialCall);
                  }
                },
              }),
            ]}
          />,
          <Button
            key="material-call-start-picking"
            icon={<PlayCircleOutlined />}
            size="medium"
            disabled={!canStartSelectedMaterialCalls}
            onClick={() => void handleStartSelectedMaterialCalls()}
          >
            {t('app.kuaizhizao.batchingCenter.startPicking')}
          </Button>,
        ]
      : [];

  const openMaterialCallComplete = (record: BatchingTaskRow) => {
    const items = Array.isArray(record?.items) ? record.items : [];
    if (items.length === 0) {
      getAntdModal().confirm({
        title: t('app.kuaizhizao.batchingCenter.confirmCompleteTitle'),
        content: t('app.kuaizhizao.batchingCenter.confirmCompleteNoItems'),
        onOk: async () => handleMaterialCallUpdate(record.task_id, 'completed'),
      });
      return;
    }
    setCompleteMode('material_call');
    setCompletingRecord(record);
    completeForm.resetFields();
    setCompleteOpen(true);
  };

  const openBatchingConfirm = async (record: BatchingTaskRow) => {
    try {
      // 手工单无工单：不可 sync 缺料，直接取详情明细
      const hasWorkOrder = Number(record.work_order_id) > 0;
      const detail = hasWorkOrder
        ? await batchingOrderApi.syncFromWorkOrder(record.task_id)
        : await batchingOrderApi.get(String(record.task_id));
      const allItems = detail?.items ?? [];
      const pendingItems = allItems.filter((it: { status?: string }) => it.status !== 'picked');
      if (!pendingItems.length) {
        messageApi.info(t('app.kuaizhizao.batchingCenter.allItemsPicked'));
        reload();
        return;
      }
      setCompleteMode('batching');
      setCompletingRecord(record);
      setBatchingItems(pendingItems);
      completeForm.resetFields();
      const initial: Record<string, unknown> = {};
      for (const it of pendingItems) {
        const required = Number(it.required_quantity ?? 0);
        const picked = Number(it.picked_quantity ?? 0);
        const remaining = Math.max(required - picked, 0);
        initial[`pick_${it.id}`] = true;
        initial[`qty_${it.id}`] = remaining > 0 ? remaining : required;
      }
      setPendingCompleteFormValues(initial);
      setCompleteOpen(true);
      reload();
    } catch (e: any) {
      messageApi.error(e.message || t('app.kuaizhizao.batchingCenter.loadBatchingFailed'));
    }
  };

  const handleSyncBatchingDraft = async (record: BatchingTaskRow) => {
    if (!(Number(record.work_order_id) > 0)) {
      messageApi.info(t('app.kuaizhizao.batchingCenter.syncShortageManualOnly'));
      return;
    }
    try {
      const detail = await batchingOrderApi.syncFromWorkOrder(record.task_id);
      const count = detail?.items?.length ?? 0;
      messageApi.success(count > 0 ? t('app.kuaizhizao.batchingCenter.syncShortageSuccess', { count }) : t('app.kuaizhizao.batchingCenter.syncShortageEmpty'));
      reload();
    } catch (e: any) {
      messageApi.error(e.message || t('app.kuaizhizao.batchingCenter.syncShortageFailed'));
    }
  };

  const handleBatchDeleteBatchingDrafts = async (keys: React.Key[]) => {
    const rows = keys
      .map((key) => tableRowsRef.current.find((row) => `${row.task_type}-${row.task_id}` === String(key)))
      .filter(
        (row): row is BatchingTaskRow =>
          row != null && row.task_type === 'batching_draft' && row.status === 'draft',
      );
    if (rows.length === 0) {
      messageApi.warning(t('app.kuaizhizao.warehouseCommon.batchDeleteNoneDeletable'));
      return;
    }
    try {
      for (const row of rows) {
        await batchingOrderApi.delete(String(row.task_id));
      }
      messageApi.success(t('app.kuaizhizao.warehouseCommon.deleteSuccess', { count: rows.length }));
      setSelectedRowKeys([]);
      reload();
    } catch (e: unknown) {
      messageApi.error(getApiErrorMessage(e, t('common.deleteFailed')));
    }
  };

  const submitComplete = async () => {
    if (!completingRecord) return;
    try {
      const vals = await completeForm.validateFields();
      setCompleteSubmitting(true);
      if (completeMode === 'material_call') {
        const items: any[] = Array.isArray(completingRecord.items) ? completingRecord.items : [];
        const completion_batches: { item_id: number; batch_no: string; quantity?: number }[] = [];
        // 来源仓没定下来就取不到该仓的批号：表头没记、按工单也解析不出时必须在弹窗里选
        const sourceWarehouseId = resolveLineWarehouseId(items[0]);
        if (sourceWarehouseId == null) {
          messageApi.warning(t('app.kuaizhizao.batchingCenter.selectPickingWarehouse'));
          return;
        }
        for (const it of items) {
          const opts = getLineBatchOptions(it);
          const qty = Number(it.requested_quantity ?? it.required_quantity ?? 0);
          const allocs = batchAllocsByItemId[it.id] ?? [];
          if (!isValidOutboundBatchAllocations(allocs, opts, qty)) {
            messageApi.warning(t('app.kuaizhizao.batchingCenter.fillAllBatchNos'));
            return;
          }
          for (const a of allocs) {
            completion_batches.push({
              item_id: it.id,
              batch_no: a.batchNo,
              quantity: a.quantity,
            });
          }
        }
        // 叫料单表头没记来源仓时把它随完成带上（按工单解析出的、或用户选的），过账用的仓与取批号的仓是同一个
        await handleMaterialCallUpdate(
          completingRecord.task_id,
          'completed',
          completion_batches,
          callHeaderSourceWarehouseId == null ? sourceWarehouseId : undefined,
        );
      } else {
        const item_batches: {
          item_id: number;
          batch_no?: string;
          pick_quantity?: number;
          skip: boolean;
        }[] = [];
        for (const it of batchingItems) {
          const pick = vals[`pick_${it.id}`] !== false;
          if (!pick) {
            item_batches.push({ item_id: it.id, skip: true });
            continue;
          }
          const qty = Number(vals[`qty_${it.id}`] ?? it.required_quantity ?? 0);
          if (!Number.isFinite(qty) || qty <= 0) {
            item_batches.push({ item_id: it.id, skip: true });
            continue;
          }
          const opts = getLineBatchOptions(it);
          const allocs = batchAllocsByItemId[it.id] ?? [];
          if (!isValidOutboundBatchAllocations(allocs, opts, qty)) {
            messageApi.warning(
              t('app.kuaizhizao.batchingCenter.fillBatchOrSkip', {
                name: it.material_name ?? it.material_code,
              }),
            );
            return;
          }
          for (const a of allocs) {
            item_batches.push({
              item_id: it.id,
              batch_no: a.batchNo,
              pick_quantity: a.quantity,
              skip: false,
            });
          }
        }
        if (!item_batches.some((b) => !b.skip)) {
          messageApi.warning(t('app.kuaizhizao.batchingCenter.selectAtLeastOnePick'));
          return;
        }
        const result = await batchingOrderApi.confirm(String(completingRecord.task_id), { item_batches });
        const st = (result as { status?: string })?.status;
        messageApi.success(st === 'completed' ? t('app.kuaizhizao.batchingCenter.confirmPickSuccess') : t('app.kuaizhizao.batchingCenter.confirmPickPartial'));
        reload();
      }
      setCompleteOpen(false);
      setCompletingRecord(null);
      setBatchAllocsByItemId({});
    } catch {
      /* validation or api */
    } finally {
      setCompleteSubmitting(false);
    }
  };

  const handleProactivePrep = async (record: BatchingTaskRow) => {
    if (onGenerateFromWorkOrder && record.work_order_id) {
      await onGenerateFromWorkOrder(Number(record.work_order_id));
      return;
    }
    try {
      await pullFromWorkOrder({
        work_order_id: record.work_order_id,
        allow_existing_draft: true,
      });
    } catch (e: unknown) {
      messageApi.error(
        getApiErrorMessage(e, t('app.kuaizhizao.batchingCenter.generateBatchingFailed')),
      );
    }
  };

  const handleBackflushRetry = async (record: BatchingTaskRow) => {
    try {
      await warehouseApi.backflushRecords.retry(String(record.task_id));
      messageApi.success(t('app.kuaizhizao.batchingCenter.backflushRetrySubmitted'));
      reload();
    } catch (e: any) {
      messageApi.error(e.message || t('app.kuaizhizao.batchingCenter.backflushRetryFailed'));
    }
  };

  useEffect(() => {
    if (!completeOpen) {
      setBatchOptionsByWarehouseMaterial({});
      setBatchAllocsByItemId({});
      setPickedCallSourceWarehouseId(undefined);
      return;
    }
    const items =
      completeMode === 'material_call'
        ? (completingRecord?.items ?? [])
        : batchingItems;
    if (!items.length) return;

    // 按仓库分组取批号：与其它出库确认同一个加载器（指定仓库、仅自购、按 FIFO 排序），
    // 多仓配料时各行看到的是自己拣选仓库里的批次
    const materialIdsByWarehouse = new Map<number, Set<number>>();
    for (const it of items) {
      const wid = resolveLineWarehouseId(it);
      const mid = Number(it.material_id);
      if (wid == null || !Number.isFinite(mid) || mid <= 0) continue;
      if (!materialIdsByWarehouse.has(wid)) materialIdsByWarehouse.set(wid, new Set());
      materialIdsByWarehouse.get(wid)!.add(mid);
    }
    if (!materialIdsByWarehouse.size) {
      setBatchOptionsByWarehouseMaterial({});
      return;
    }

    let cancelled = false;
    (async () => {
      setBatchOptionsLoading(true);
      try {
        const labelBatch = (batchNo: string, qty: number) =>
          t('app.kuaizhizao.batchingCenter.batchAvailable', { batchNo, qty });
        const loaded = await Promise.all(
          [...materialIdsByWarehouse.entries()].map(async ([wid, mids]) => ({
            wid,
            byMaterial: await loadBatchOptionsByMaterialId([...mids], wid, labelBatch),
          })),
        );
        const map: Record<string, InventoryPickOption[]> = {};
        for (const { wid, byMaterial } of loaded) {
          for (const [mid, opts] of Object.entries(byMaterial)) {
            map[`${wid}:${Number(mid)}`] = opts;
          }
        }
        if (!cancelled) setBatchOptionsByWarehouseMaterial(map);
      } catch {
        if (!cancelled) setBatchOptionsByWarehouseMaterial({});
      } finally {
        if (!cancelled) setBatchOptionsLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [completeOpen, completeMode, completingRecord?.items, batchingItems, resolveLineWarehouseId, t]);

  /** 表头没记、按工单也没解析出唯一来源仓（或预览请求失败）：让用户在弹窗里选 */
  const callNeedsSourcePick =
    callNeedsSourceResolve && !callSourceResolving && callResolvedSourceWarehouseId == null;
  useEffect(() => {
    if (!callNeedsSourcePick) return;
    let cancelled = false;
    setCallSourceOptionsLoading(true);
    (async () => {
      try {
        // 来源仓只列启用的普通仓（与发起叫料表单同一口径）
        const res = await masterWarehouseApi.list({ warehouse_type: 'normal', is_active: true, limit: 200 });
        if (cancelled) return;
        setCallSourceOptions(
          (res.items ?? []).map((wh) => ({
            value: Number(wh.id),
            label: `${wh.code ?? ''} ${wh.name ?? ''}`.trim() || String(wh.id),
          })),
        );
      } catch {
        if (!cancelled) setCallSourceOptions([]);
      } finally {
        if (!cancelled) setCallSourceOptionsLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [callNeedsSourcePick]);
  // 预览请求本身失败时不把接口细节透给用户，只说明没解析成、请直接选
  const callSourceUnresolvedMessage = callWarehousePreview.isError
    ? t('app.kuaizhizao.batchingCenter.sourceWarehousePreviewFailed')
    : (callPreviewSource?.message ?? '');

  const columns: ProColumns<BatchingTaskRow>[] = useMemo(
    () =>
      alignProColumns<BatchingTaskRow>(
        [
    {
      title: t('app.kuaizhizao.warehouseCommon.colTaskType'),
      dataIndex: 'task_type',
      ...UNI_TABLE_MARKER_BADGE_COLUMN_DEFAULTS,
      // 合并「线边备料」列表含建议+备料单，需展示行来源
      hideInTable: taskType !== 'line_side_prep',
      hideInSearch: true,
      valueType: 'select',
      valueEnum: {
        batching_draft: { text: taskTypeLabel.batching_draft },
        material_call: { text: taskTypeLabel.material_call },
        proactive_prep: { text: taskTypeLabel.proactive_prep },
        backflush_alert: { text: taskTypeLabel.backflush_alert },
      },
      render: (_, r) => {
        const m = taskTypeMap[r.task_type as keyof typeof taskTypeMap] ?? { text: r.task_type, color: 'default' };
        return <MarkerTag color={m.color}>{m.text}</MarkerTag>;
      },
    },
    {
      title: t('app.kuaizhizao.warehouseCommon.colDocCode'),
      dataIndex: 'doc_code',
      width: 160,
      minWidth: 160,
      uniTableKeepWidth: true,
      resizable: false,
      ellipsis: false,
      fixed: 'left',
      render: (_, r) => (
        <UniTableStackedPrimaryCell
          primary={String(r.doc_code ?? '').trim() || '-'}
          secondary={
            r.work_order_code && r.task_type !== 'proactive_prep'
              ? String(r.work_order_code)
              : '-'
          }
          secondaryCopyable={Boolean(r.work_order_code && r.task_type !== 'proactive_prep')}
        />
      ),
    },
    {
      title: t('app.kuaizhizao.warehouseCommon.colProductOrMaterial'),
      key: 'material',
      dataIndex: 'shortage_summary',
      width: 200,
      minWidth: 200,
      uniTableKeepWidth: true,
      resizable: false,
      ellipsis: false,
      hideInSearch: true,
      render: (_, r) => {
        const { primary, secondary } = resolveBatchingTaskProductMaterialCell(r);
        if (r.task_type === 'material_call' || r.task_type === 'backflush_alert') {
          // 叫料的物料取明细行：多行叫料时首行物料后标出项数（明细见「行物料」列与展开行）
          const moreItems =
            r.task_type === 'material_call' && (r.total_items ?? 0) > 1 ? (r.total_items ?? 0) : 0;
          return (
            <MaterialStackedCell
              material_name={r.material_name ?? r.shortage_summary ?? '-'}
              material_code={r.material_code}
              primaryExtra={
                moreItems > 0 ? (
                  <Typography.Text type="secondary" style={{ fontSize: 12, marginLeft: 4 }}>
                    {t('app.kuaizhizao.warehouseCommon.materialCallMoreItems', { count: moreItems })}
                  </Typography.Text>
                ) : null
              }
            />
          );
        }
        return (
          <UniTableStackedPrimaryCell
            primary={primary}
            secondary={secondary}
            secondaryCopyable={false}
          />
        );
      },
    },
    {
      title: t('app.kuaizhizao.common.colLineMaterials'),
      ...DOCUMENT_LINE_MATERIALS_COLUMN_WIDTH_FLAGS,
      render: (_, r) =>
        renderDocumentLineMaterialsPreview(
          (Array.isArray(r.items) ? r.items : []) as { material_name?: string }[],
          t,
        ),
    },
    {
      title: t('app.kuaizhizao.warehouseCommon.colKittingRate'),
      dataIndex: 'kitting_rate',
      ...UNI_TABLE_MARKER_BADGE_COLUMN_DEFAULTS,
      hideInSearch: true,
      // 齐套率仅对线边备料（建议+执行）有意义；产线补料是局部需求，后端不计算齐套率
      hideInTable: taskType === 'material_call' || taskType === 'backflush_alert',
      render: (_, r) =>
        r.kitting_rate != null ? (
          <MarkerTag color="success">{Math.round(r.kitting_rate)}%</MarkerTag>
        ) : (
          '-'
        ),
    },
    {
      title: t('common.quantity'),
      dataIndex: 'requested_quantity',
      width: 96,
      minWidth: 96,
      uniTableKeepWidth: true,
      resizable: false,
      hideInSearch: true,
      align: 'right',
      // 数量：工单计划产量（线边备料）或补料需求量
      render: (_, r) =>
        r.requested_quantity != null
          ? `${r.requested_quantity}${r.material_unit ? ` ${r.material_unit}` : ''}`
          : '-',
    },
    {
      title: t('app.kuaizhizao.warehouseCommon.colDeliveryFulfillment'),
      key: 'fulfillment_progress',
      dataIndex: 'fulfillment_progress',
      ...DOCUMENT_PROGRESS_COLUMN_DEFAULTS,
      // 送达进度仅产线补料有「已送/需求」语义；线边备料执行是仓内拣料，不展示以免整列全为 -
      hideInTable: taskType !== 'material_call',
      render: (_, r) => {
        if (r.task_type !== 'material_call') return '-';
        const requested = Number(r.requested_quantity ?? 0);
        const delivered = Number(r.delivered_quantity ?? 0);
        if (!(requested > 0) && !(delivered > 0)) return '-';
        const percent = ratioToPushProgressPercent(delivered, requested);
        return (
          <DocumentPushProgressBar
            percent={percent}
            tooltip={t('app.kuaizhizao.warehouseCommon.colDeliveryFulfillmentTip', {
              delivered: formatQuantity(delivered),
              requested: formatQuantity(requested),
              percent,
            })}
          />
        );
      },
    },
    {
      title: t('app.kuaizhizao.warehouseCommon.colPriority'),
      dataIndex: 'priority',
      ...UNI_TABLE_MARKER_BADGE_COLUMN_DEFAULTS,
      valueType: 'select',
      valueEnum: {
        low: { text: t('app.kuaizhizao.warehouseCommon.priorityLow') },
        normal: { text: t('app.kuaizhizao.warehouseCommon.priorityNormal') },
        high: { text: t('app.kuaizhizao.warehouseCommon.priorityHigh') },
        urgent: { text: t('app.kuaizhizao.warehouseCommon.priorityUrgent') },
      },
      render: (_, r) => (
        <MarkerTag color={resolveTaskPriorityTagColor(r.priority)}>
          {r.priority
            ? t(
                r.priority === 'low'
                  ? 'app.kuaizhizao.warehouseCommon.priorityLow'
                  : r.priority === 'high'
                    ? 'app.kuaizhizao.warehouseCommon.priorityHigh'
                    : r.priority === 'urgent'
                      ? 'app.kuaizhizao.warehouseCommon.priorityUrgent'
                      : 'app.kuaizhizao.warehouseCommon.priorityNormal',
              )
            : t('app.kuaizhizao.warehouseCommon.priorityNormal')}
        </MarkerTag>
      ),
    },
    {
      // 产线补料：目标仓 + 需求时间叠列，少开一列；其它任务类型仅仓名
      title: t('app.kuaizhizao.warehouseCommon.colTargetLineSideWarehouse'),
      dataIndex: 'target_warehouse_name',
      width: 148,
      minWidth: 148,
      uniTableKeepWidth: true,
      resizable: false,
      ellipsis: false,
      hideInSearch: true,
      hideInTable: taskType === 'backflush_alert',
      render: (_, r) => {
        const warehouse = r.target_warehouse_name || r.suggested_warehouse_name || '-';
        if (taskType !== 'material_call') return warehouse;
        return (
          <UniTableStackedPrimaryCell
            primary={warehouse}
            secondary={r.needed_at ? formatDateTime(r.needed_at) : '-'}
            secondaryCopyable={false}
            primaryBold={false}
          />
        );
      },
    },
    {
      title: t('app.kuaizhizao.warehouseCommon.colNeededAt'),
      dataIndex: 'needed_at',
      hideInTable: true,
      hideInSearch: true,
    },
    {
      title: t('common.status'),
      key: 'lifecycle',
      dataIndex: 'status',
      fixed: 'right',
      hideInSearch: true,
      render: (_, r) => {
        const label = formatTaskStatusLabel(r, t);
        const statusTag = (
          <StatusTag color={resolveTaskStatusTagColor(r.task_type, r.status)}>{label}</StatusTag>
        );
        if (r.sla_overdue) {
          return (
            <Space size={4}>
              <MarkerTag color="error">{t('app.kuaizhizao.warehouseCommon.slaOverdue')}</MarkerTag>
              {statusTag}
            </Space>
          );
        }
        return statusTag;
      },
    },
    ...buildDocumentAuditColumns<BatchingTaskRow>(t),
    ...batchingCustomFieldColumns,
    {
      title: t('common.actions'),
      key: 'option',
      fixed: 'right',
      hideInSearch: true,
      render: (_, record) => {
        const actions: React.ReactNode[] = [];
        const st = record.status === 'picking' ? 'processing' : record.status;
        if (record.task_type === 'proactive_prep') {
          if ((record.kitting_rate ?? 0) > 0) {
            actions.push(
              <Button
                key="create-batching"
                {...rowActionKind('execute')}
                size="small"
                onClick={() => handleProactivePrep(record)}
              >
                {pullFromWorkOrderAction.label}
              </Button>,
            );
          }
          return actions;
        }
        if (record.task_type === 'material_call') {
          if (canRead) {
            actions.push(
              <Button
                key="material-call-detail"
                {...rowActionKind('read')}
                size="small"
                onClick={() => onOpenDetail?.({ kind: 'material_call', id: record.task_id })}
              >
                {t('common.detail')}
              </Button>,
            );
          }
          // 创建领料、开始备料在勾选功能区；行上保留详情、完成、取消
          if ((st === 'processing' || st === 'partial') && canExecuteBatching) {
            actions.push(
              <Button
                key="complete-call"
                {...rowActionKind('complete')}
                size="small"
                onClick={() => openMaterialCallComplete(record)}
              >
                {t('app.kuaizhizao.warehouseCommon.complete')}
              </Button>,
            );
          }
          if (canExecuteBatching && ['pending', 'processing', 'partial', 'picking'].includes(record.status ?? '')) {
            actions.push(
              <ActionConfirmPopconfirm
                title={t('app.kuaizhizao.batchingCenter.confirmCancelTitle')}
                description={t('app.kuaizhizao.batchingCenter.confirmCancelCall')}
                onConfirm={() => handleMaterialCallUpdate(record.task_id, 'cancelled')}
              >
                <Button
                  key="cancel-call"
                  {...rowActionKind('revoke')}
                  size="small"
                  onClick={(e) => e.stopPropagation()}
                >
                  {t('common.cancel')}
                </Button>
              </ActionConfirmPopconfirm>,
            );
          }
          return actions.length ? actions : null;
        }
        if (record.task_type === 'batching_draft') {
          const hasWorkOrder = Number(record.work_order_id) > 0;
          if (canRead) {
            actions.push(
              <Button
                key="batching-detail"
                {...rowActionKind('read')}
                size="small"
                onClick={() => onOpenDetail?.({ kind: 'batching_order', id: record.task_id })}
              >
                {t('common.detail')}
              </Button>,
            );
          }
          if (['draft', 'picking'].includes(record.status ?? '')) {
            if (hasWorkOrder) {
              actions.push(
                <Button
                  key="refresh-shortage"
                  {...rowActionKind('recycle')}
                  size="small"
                  onClick={() => handleSyncBatchingDraft(record)}
                >
                  {t('app.kuaizhizao.batchingCenter.refreshShortage')}
                </Button>,
              );
            }
            if (canExecuteBatching) {
              actions.push(
                <Button
                  key="confirm-batching"
                  {...rowActionKind('execute')}
                  size="small"
                  onClick={() => openBatchingConfirm(record)}
                >
                  {record.status === 'picking' ? t('app.kuaizhizao.batchingCenter.continuePickingAction') : t('app.kuaizhizao.batchingCenter.confirmPickingAction')}
                </Button>,
              );
            }
          }
          return actions;
        }
        if (record.task_type === 'backflush_alert') {
          if (canRead) {
            actions.push(
              <Button
                key="backflush-detail"
                {...rowActionKind('read')}
                size="small"
                onClick={() => onOpenDetail?.({ kind: 'backflush_record', id: record.task_id })}
              >
                {t('common.detail')}
              </Button>,
            );
          }
          actions.push(
            <Button
              key="retry-backflush"
              {...rowActionKind('execute')}
              size="small"
              onClick={() => handleBackflushRetry(record)}
            >
              {t('app.kuaizhizao.batchingCenter.retryBackflush')}
            </Button>,
          );
          return actions;
        }
        return null;
      },
    },
        ],
        WAREHOUSE_DOC_LIST_FIELD_RANK,
      ),
    [
      t,
      batchingCustomFieldColumns,
      taskType,
      taskTypeLabel,
      taskTypeMap,
      onOpenDetail,
      canRead,
      canExecuteBatching,
      pullFromWorkOrderAction.label,
    ],
  );

  const completeItems: any[] =
    completeMode === 'material_call'
      ? Array.isArray(completingRecord?.items)
        ? completingRecord!.items!
        : []
      : batchingItems;

  const completeBatchColumns: ColumnsType<any> = useMemo(
    () =>
      completeMode === 'batching'
        ? [
            { title: t('app.kuaizhizao.warehouseCommon.colMaterial'), key: 'mat', width: 220, render: (_, it) => `${it.material_code ?? ''} ${it.material_name ?? ''}`.trim() },
            {
              // 拣选仓库 / 库位在明细行上，确认备料时从这里扣减
              title: t('app.kuaizhizao.warehouseCommon.colWarehouse'),
              key: 'line_warehouse',
              width: 150,
              render: (_, it) =>
                [it.warehouse_name, it.location_code].filter(Boolean).join(' / ') || '—',
            },
            {
              title: t('app.kuaizhizao.batchingCenter.thisPick'),
              key: 'pick',
              width: 88,
              align: 'center',
              render: (_, it) => (
                <Form.Item name={`pick_${it.id}`} valuePropName="checked" initialValue style={{ marginBottom: 0 }}>
                  <Switch size="small" checkedChildren={t('common.yes')} unCheckedChildren={t('common.no')} />
                </Form.Item>
              ),
            },
            {
              title: t('common.quantity'),
              key: 'qty',
              width: 120,
              align: 'right',
              render: (_, it) => (
                <Form.Item noStyle shouldUpdate={(prev, cur) => prev[`pick_${it.id}`] !== cur[`pick_${it.id}`]}>
                  {({ getFieldValue }) => {
                    const enabled = getFieldValue(`pick_${it.id}`) !== false;
                    const maxQty = Number(it.required_quantity ?? 0);
                    return (
                      <Form.Item name={`qty_${it.id}`} style={{ marginBottom: 0 }}>
                        <InputNumber
                          size="small"
                          min={0}
                          max={maxQty > 0 ? maxQty : undefined}
                          precision={quantityDecimals}
                          disabled={!enabled}
                          style={{ width: '100%' }}
                        />
                      </Form.Item>
                    );
                  }}
                </Form.Item>
              ),
            },
            {
              title: t('app.kuaizhizao.warehouseOutbound.col.stockQty'),
              key: 'stockQty',
              width: 100,
              align: 'right',
              render: (_, it) => {
                const mid = Number(it.material_id);
                if (!Number.isFinite(mid) || mid <= 0) return '—';
                if (batchOptionsLoading || callSourceResolving) return '…';
                const stock = sumInventoryPickOptionQty(getLineBatchOptions(it));
                const need = Number(it.required_quantity ?? 0);
                const insufficient = need > 0 && stock < need;
                return (
                  <Typography.Text type={insufficient ? 'danger' : undefined} strong={insufficient}>
                    {formatQuantity(stock)}
                  </Typography.Text>
                );
              },
            },
            {
              title: t('app.kuaizhizao.warehouseCommon.colBatchNo'),
              key: 'batch',
              width: 280,
              render: (_, it: any) => (
                <Form.Item
                  noStyle
                  shouldUpdate={(prev, cur) =>
                    prev[`pick_${it.id}`] !== cur[`pick_${it.id}`] ||
                    prev[`qty_${it.id}`] !== cur[`qty_${it.id}`]
                  }
                >
                  {({ getFieldValue }) => {
                    const enabled = getFieldValue(`pick_${it.id}`) !== false;
                    if (!enabled) {
                      return (
                        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                          {t('app.kuaizhizao.batchingCenter.skipThisPick')}
                        </Typography.Text>
                      );
                    }
                    const opts = getLineBatchOptions(it);
                    const qty = Number(
                      getFieldValue(`qty_${it.id}`) ?? it.required_quantity ?? 0,
                    );
                    const materialLabel = [it.material_code, it.material_name]
                      .filter(Boolean)
                      .join(' - ');
                    return (
                      <OutboundBatchAllocationField
                        value={batchAllocsByItemId[it.id] ?? []}
                        onChange={(next) =>
                          setBatchAllocsByItemId((prev) => ({ ...prev, [it.id]: next }))
                        }
                        options={opts}
                        totalQuantity={qty}
                        loading={batchOptionsLoading || callSourceResolving}
                        materialLabel={materialLabel}
                      />
                    );
                  }}
                </Form.Item>
              ),
            },
            {
              title: t('app.kuaizhizao.warehouseCommon.colSerialNo'),
              key: 'serial_numbers',
              width: 100,
              render: () => '—',
            },
          ]
        : [
            { title: t('app.kuaizhizao.warehouseCommon.colMaterial'), key: 'mat', width: 220, render: (_, it) => `${it.material_code ?? ''} ${it.material_name ?? ''}`.trim() },
            {
              title: t('common.quantity'),
              key: 'qty',
              width: 100,
              align: 'right',
              render: (_, it) => it.requested_quantity ?? it.required_quantity ?? '-',
            },
            {
              title: t('app.kuaizhizao.warehouseOutbound.col.stockQty'),
              key: 'stockQty',
              width: 100,
              align: 'right',
              render: (_, it) => {
                const mid = Number(it.material_id);
                if (!Number.isFinite(mid) || mid <= 0) return '—';
                if (batchOptionsLoading || callSourceResolving) return '…';
                const stock = sumInventoryPickOptionQty(getLineBatchOptions(it));
                const need = Number(it.requested_quantity ?? it.required_quantity ?? 0);
                const insufficient = need > 0 && stock < need;
                return (
                  <Typography.Text type={insufficient ? 'danger' : undefined} strong={insufficient}>
                    {formatQuantity(stock)}
                  </Typography.Text>
                );
              },
            },
            {
              title: t('app.kuaizhizao.warehouseCommon.colBatchNo'),
              key: 'batch',
              width: 280,
              render: (_, it: any) => {
                const opts = getLineBatchOptions(it);
                const qty = Number(it.requested_quantity ?? it.required_quantity ?? 0);
                const materialLabel = [it.material_code, it.material_name]
                  .filter(Boolean)
                  .join(' - ');
                return (
                  <OutboundBatchAllocationField
                    value={batchAllocsByItemId[it.id] ?? []}
                    onChange={(next) =>
                      setBatchAllocsByItemId((prev) => ({ ...prev, [it.id]: next }))
                    }
                    options={opts}
                    totalQuantity={qty}
                    loading={batchOptionsLoading || callSourceResolving}
                    materialLabel={materialLabel}
                  />
                );
              },
            },
            {
              title: t('app.kuaizhizao.warehouseCommon.colSerialNo'),
              key: 'serial_numbers',
              width: 100,
              render: () => '—',
            },
          ],
    [batchAllocsByItemId, batchOptionsLoading, callSourceResolving, completeMode, getLineBatchOptions, t],
  );

  return (
    <>
      <Modal
        title={
          completeMode === 'material_call'
            ? t('app.kuaizhizao.batchingCenter.confirmCompleteCall')
            : completingRecord?.status === 'picking'
              ? t('app.kuaizhizao.batchingCenter.continuePicking')
              : t('app.kuaizhizao.batchingCenter.confirmPicking')
        }
        open={completeOpen}
        okText={t('common.confirm')}
        cancelText={t('common.cancel')}
        confirmLoading={completeSubmitting}
        destroyOnHidden
        width={MODAL_CONFIG.L}
        onCancel={() => {
          setCompleteOpen(false);
          setCompletingRecord(null);
          setPendingCompleteFormValues(null);
        }}
        afterOpenChange={(open) => {
          if (open) {
            if (pendingCompleteFormValues) {
              completeForm.setFieldsValue(pendingCompleteFormValues);
            }
            return;
          }
          completeForm.resetFields();
          setPendingCompleteFormValues(null);
        }}
        onOk={submitComplete}
      >
        <Typography.Paragraph type="secondary" style={{ marginBottom: 8 }}>
          {completeMode === 'batching'
            ? t('app.kuaizhizao.batchingCenter.batchingHint')
            : t('app.kuaizhizao.batchingCenter.callHint')}
        </Typography.Paragraph>
        {/* 叫料单表头没记来源仓：按工单解析得出的直接用并标出来；解析不出让用户在这里选 */}
        {completeMode === 'material_call' &&
        completeItems.length > 0 &&
        callHeaderSourceWarehouseId == null ? (
          callResolvedSourceWarehouseId != null ? (
            <Typography.Paragraph type="secondary" style={{ marginBottom: 8 }}>
              {t('app.kuaizhizao.batchingCenter.sourceWarehouseResolved', {
                name: callPreviewSource?.warehouse_name || String(callResolvedSourceWarehouseId),
              })}
            </Typography.Paragraph>
          ) : callSourceResolving ? (
            <Typography.Paragraph type="secondary" style={{ marginBottom: 8 }}>
              {t('app.kuaizhizao.batchingCenter.sourceWarehouseResolving')}
            </Typography.Paragraph>
          ) : (
            <Space orientation="vertical" size={8} style={{ width: '100%', marginBottom: 8 }}>
              {pickedCallSourceWarehouseId == null ? (
                <Alert
                  type="warning"
                  showIcon
                  title={
                    callSourceUnresolvedMessage
                      ? t('app.kuaizhizao.batchingCenter.sourceWarehouseMissingWithReason', {
                          reason: callSourceUnresolvedMessage,
                        })
                      : t('app.kuaizhizao.batchingCenter.sourceWarehouseMissing')
                  }
                />
              ) : null}
              <Select
                showSearch
                allowClear
                style={{ width: '100%' }}
                loading={callSourceOptionsLoading}
                options={callSourceOptions}
                value={pickedCallSourceWarehouseId}
                optionFilterProp="label"
                placeholder={t('app.kuaizhizao.batchingCenter.selectPickingWarehouse')}
                onChange={(value) => {
                  // 换了仓，之前按别的仓选的批号分摊就不能用了
                  setBatchAllocsByItemId({});
                  setPickedCallSourceWarehouseId(value != null ? Number(value) : undefined);
                }}
              />
            </Space>
          )
        ) : null}
        <Typography.Paragraph type="secondary" style={{ fontSize: 12 }}>
          {t('app.kuaizhizao.batchingCenter.configCenterHint')}{' '}
          <Link to="/system/config-center">{t('app.kuaizhizao.batchingCenter.configCenter')}</Link>
        </Typography.Paragraph>
        <Form form={completeForm} component={false}>
          <Table
            size="small"
            rowKey={(it) => String(it.id ?? it.material_id)}
            columns={completeBatchColumns}
            dataSource={completeItems}
            pagination={false}
            // 各列固定宽度，合计超出弹窗时横向滚动，不把仓库名和物料挤成竖排
            scroll={{ x: completeMode === 'batching' ? 1058 : 800, y: 320 }}
          />
        </Form>
      </Modal>

      <Modal
        title={t(
          warehouseFix?.kind === 'source'
            ? 'app.kuaizhizao.batchingCenter.sourceWarehousePickModalTitle'
            : 'app.kuaizhizao.batchingCenter.lineSideWarehousePickModalTitle',
        )}
        open={Boolean(warehouseFix)}
        onCancel={() => setWarehouseFix(null)}
        onOk={() => void confirmWarehouseFix()}
        okText={t('common.confirm')}
        cancelText={t('common.cancel')}
        confirmLoading={warehouseFixSubmitting}
        destroyOnHidden
        width={MODAL_CONFIG.S}
      >
        <Alert
          type="info"
          showIcon
          title={t('app.kuaizhizao.batchingCenter.callWarehouseFixHint', {
            kind:
              warehouseFix?.kind === 'source'
                ? t('app.kuaizhizao.workOrder.formCallSourceWarehouse')
                : t('app.kuaizhizao.workOrder.formCallTargetWarehouse'),
            message: warehouseFix?.message ?? '',
          })}
          style={{ marginBottom: 16 }}
        />
        {warehouseFixListsAll ? (
          <Alert
            type="warning"
            showIcon
            title={t('app.kuaizhizao.batchingCenter.lineSideWarehousePickModalFallbackHint')}
            style={{ marginBottom: 16 }}
          />
        ) : null}
        <Select
          showSearch
          allowClear
          style={{ width: '100%' }}
          loading={warehouseFixLoading}
          options={warehouseFixOptions}
          value={warehouseFixId}
          optionFilterProp="label"
          placeholder={t(
            warehouseFix?.kind === 'source'
              ? 'app.kuaizhizao.batchingCenter.selectPickingWarehouse'
              : 'app.kuaizhizao.batchingCenter.selectTargetLineSideWarehouse',
          )}
          onChange={(value) => setWarehouseFixId(value != null ? Number(value) : undefined)}
        />
      </Modal>

      <UniTable<BatchingTaskRow>
        fillViewportBody
        viewTypes={['table', 'help']}
        helpViewConfig={buildListPageHelpViewConfig('kuaizhizao.batchingCenter')}
        actionRef={actionRef}
        rowKey={(r) => `${r.task_type}-${r.task_id}`}
        columns={columns}
        columnPersistenceId={`apps.kuaizhizao.pages.warehouse-management.batching-center.tasks.${taskType}-width-v6`}
        showAdvancedSearch
        polling={false}
        showCreateButton={Boolean(onCreate)}
        onCreate={onCreate}
        createButtonText={t('app.kuaizhizao.batchingCenter.createBatchingOrder')}
        enableRowSelection={
          (taskType === 'batching_draft' && canDeleteBatching) ||
          (taskType === 'material_call' && canExecuteBatching)
        }
        selectedRowKeys={selectedRowKeys}
        onRowSelectionChange={setSelectedRowKeys}
        onTableDataChange={(rows) => {
          tableRowsRef.current = rows;
        }}
        showDeleteButton={taskType === 'batching_draft' && canDeleteBatching}
        deleteButtonText={t('common.delete')}
        onDelete={handleBatchDeleteBatchingDrafts}
        deleteConfirmTitle={(count) =>
          t('app.kuaizhizao.warehouseCommon.batchDeleteConfirm', {
            count,
            noun: taskTypeLabel.batching_draft,
          })
        }
        rowSelectionGetCheckboxProps={(record) => {
          if (record.task_type === 'batching_draft') {
            return { disabled: record.status !== 'draft' };
          }
          if (record.task_type === 'material_call') {
            return {
              disabled: !['pending', 'processing', 'partial'].includes(
                normalizeMaterialCallActionStatus(record.status),
              ),
            };
          }
          return { disabled: true };
        }}
        toolBarActionsAfterCreate={materialCallToolbarActions}
        expandable={{
          columnWidth: 48,
          rowExpandable: (r) => r.task_type === 'material_call' && Array.isArray(r.items) && r.items.length > 0,
          expandedRowRender: (r) => (
            <Table
              size="small"
              pagination={false}
              rowKey={(it: any) => String(it.id ?? it.material_id)}
              dataSource={r.items ?? []}
              columns={[
                { title: t('app.kuaizhizao.warehouseCommon.colLineNo'), dataIndex: 'line_no', width: 56 },
                {
                  title: t('app.kuaizhizao.warehouseCommon.colMaterialCode'),
                  dataIndex: 'material_code',
                  width: 140,
                  render: (value: unknown, it: any) =>
                    String(value ?? '').trim() || String(it.material_id ?? '-'),
                },
                {
                  title: t('app.kuaizhizao.warehouseCommon.colMaterialName'),
                  dataIndex: 'material_name',
                  width: 180,
                  render: (value: unknown) => String(value ?? '').trim() || '-',
                },
                {
                  title: t('common.unit'),
                  dataIndex: 'material_unit',
                  width: 90,
                  render: (value: unknown) => String(value ?? '').trim() || '-',
                },
                {
                  title: t('app.kuaizhizao.warehouseCommon.colDemandQty'),
                  dataIndex: 'requested_quantity',
                  align: 'right',
                  width: 110,
                  render: (value: unknown) => formatQuantity(value),
                },
                {
                  title: t('app.kuaizhizao.warehouseCommon.colDeliveredQty'),
                  dataIndex: 'delivered_quantity',
                  align: 'right',
                  width: 110,
                  render: (value: unknown) => formatQuantity(value),
                },
                {
                  title: t('app.kuaizhizao.warehouseInbound.col.pendingQty'),
                  key: 'pending_quantity',
                  align: 'right',
                  width: 110,
                  render: (_: unknown, it: any) =>
                    formatQuantity(
                      Number(it.requested_quantity ?? 0) - Number(it.delivered_quantity ?? 0),
                    ),
                },
              ]}
            />
          ),
        }}
        request={async (params, sort, _filter, searchFormValues, meta?: UniTableRequestMeta) => {
          try {
            const listParams = resolveBatchingCenterTaskListParams(searchFormValues, sort);
            const res = await batchingOrderApi.listTasks({
              skip: ((params.current ?? 1) - 1) * (params.pageSize ?? 20),
              limit: params.pageSize ?? 20,
              task_type: taskType,
              ...listParams,
              ...(workOrderCodeFilter
                ? { work_order_code: workOrderCodeFilter }
                : {}),
            });
            const { data: raw, total } = normalizeWarehouseListResponse(res);
            const data =
              taskType === 'batching_draft' && meta?.purpose !== 'prefetch'
                ? await enrichBatchingRecordsWithCustomFields(
                    (raw as BatchingTaskRow[]).map((row) => ({
                      ...row,
                      id: row.task_id,
                    })),
                  )
                : raw;
            return { data, total, success: true };
          } catch {
            return { data: [], total: 0, success: false };
          }
        }}
        params={{ workOrderCodeFilter: workOrderCodeFilter || '' }}
        skipFuzzyPinyinClientFilter
      />
      {lineSideWarehouseModal}
    </>
  );
};

export default BatchingTaskQueue;

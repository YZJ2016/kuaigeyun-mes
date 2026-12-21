/**
 * 销售订单详情顶栏：编辑、下推、删除、提交、审核、打印。
 * 审核下拉与列表共用 useAuditBatchRunner；下推按预览默认可下推数量确认后提交。
 */
import React, { useMemo } from 'react';
import { App, Button, Space, Tooltip } from 'antd';
import { DeleteOutlined, EditOutlined, PrinterOutlined } from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { ActionConfirmPopconfirm } from '../../../../../../components/action-confirm';
import { salesOrderEditPath } from '../../../../../../components/linked-document-detail/documentDetailTab';
import {
  UniBatchMenuButton,
  defaultAuditBatchAllowed,
  pickCapability,
  runCapabilityBatchLoop,
  useAuditBatchRunner,
  withDocumentSubmitCombinedItem,
  type AuditBatchAction,
  type UniBatchMenuItem,
} from '../../../../../../components/uni-batch';
import { buildUniPushMenuItem, UniPushToolbarButton } from '../../../../../../components/uni-push';
import { salesOrderCapabilityReasonMessage } from '../../../../../../hooks/useDocumentCapabilities';
import { useAuditRequired } from '../../../../../../hooks/useAuditRequired';
import type { ResourcePermissionGates } from '../../../../../../hooks/useResourcePermissions';
import { useResourcePermissions } from '../../../../../../hooks/useResourcePermissions';
import { getApiErrorMessage } from '../../../../../../utils/errorHandler';
import { isPendingReviewStatus, isSubmittedStatus } from '../../../../constants/documentStatus';
import { resolveKuaizhizaoDocumentAction } from '../../../../constants/documentActionRegistry';
import { deliveryProjectApi } from '../../../../services/delivery-project';
import { salesContractApi } from '../../../../services/sales-contract';
import {
  approveSalesOrder,
  previewBackfillSalesContract,
  previewPushSalesOrderToComputation,
  previewPushSalesOrderToDelivery,
  previewPushSalesOrderToInvoice,
  previewPushSalesOrderToPrepayment,
  previewPushSalesOrderToPurchaseOrder,
  previewPushSalesOrderToPurchaseRequisition,
  previewPushSalesOrderToSalesReturn,
  previewPushSalesOrderToShipmentNotice,
  previewPushSalesOrderToWorkOrder,
  pushSalesOrderToComputation,
  pushSalesOrderToInvoice,
  pushSalesOrderToPrepayment,
  pushSalesOrderToSalesReturn,
  pushSalesOrderToShipmentNotice,
  pushSalesOrderToWorkOrder,
  resolveDefaultPushQuantity,
  resolveWorkOrderDefaultPushQuantity,
  submitSalesOrder,
  submitSalesOrderForReview,
  unapproveSalesOrder,
  withdrawSalesOrder,
  withdrawSalesOrderFromComputation,
  type PushPreviewResponse,
  type SalesOrder,
} from '../../../../services/sales-order';
import {
  handoffSalesOrderToPurchaseOrderCreate,
  handoffSalesOrderToPurchaseRequisitionCreate,
  handoffSalesOrderToSalesDeliveryCreate,
} from '../../../../utils/documentFlowHandoff';

type PreviewRow = PushPreviewResponse['items'][number] & {
  requires_serial_number?: boolean;
  requires_batch_number?: boolean;
  batch_number?: string;
};

function errorText(error: unknown, fallback: string): string {
  return getApiErrorMessage(error, fallback);
}

function defaultLineSelection(preview: PushPreviewResponse, workOrder: boolean) {
  const ids: number[] = [];
  const quantities: Record<number, number> = {};
  const rows = preview.items ?? [];
  for (const row of rows) {
    const itemId = Number(row.item_id);
    if (!(itemId > 0)) continue;
    const qty = workOrder ? resolveWorkOrderDefaultPushQuantity(row) : resolveDefaultPushQuantity(row);
    if (qty > 0) {
      ids.push(itemId);
      quantities[itemId] = qty;
    }
  }
  return { ids, quantities, rows };
}

export function SalesOrderDetailActions({
  order,
  gates,
  salesOrderPerms,
  onReload,
  onDelete,
  onPrint,
}: {
  order: SalesOrder;
  gates: {
    update: { disabled: boolean; title?: string };
    delete: { disabled: boolean; title?: string };
    print: { disabled: boolean; title?: string };
  };
  salesOrderPerms: ResourcePermissionGates;
  onReload: () => void;
  onDelete: () => void;
  onPrint: () => void;
}) {
  const { t } = useTranslation();
  const { message: messageApi, modal } = App.useApp();
  const navigate = useNavigate();
  const auditEnabled = useAuditRequired('sales_order', false);
  const orderId = Number(order.id);
  const rows = useMemo(() => [order], [order]);
  const selectedKeys = useMemo(() => (orderId > 0 ? [orderId] : []), [orderId]);
  const permDeniedTitle = t('common.noPermission');
  const purchaseRequisitionPerms = useResourcePermissions('kuaizhizao:purchase-requisition');
  const purchaseOrderPerms = useResourcePermissions('kuaizhizao:purchase-order');
  const salesContractPerms = useResourcePermissions('kuaizhizao:sales-contract');
  const deliveryProjectPerms = useResourcePermissions('kuaizhizao:delivery-project');

  const auditRunner = useAuditBatchRunner<SalesOrder>({
    permGates: salesOrderPerms,
    handlers: {
      submit: submitSalesOrder,
      withdraw: withdrawSalesOrder,
      approve: approveSalesOrder,
      revoke: unapproveSalesOrder,
    },
    onBatchComplete: onReload,
    resolveIdFromKey: (key) => {
      const id = Number(key);
      return Number.isFinite(id) && id > 0 ? id : null;
    },
    auditEntity: {
      entityType: 'sales_order',
      entityName: t('app.kuaizhizao.salesOrder.entityName'),
    },
    selectedRecords: rows,
  });

  const auditMenus = useMemo(() => {
    const canPerm = (action: AuditBatchAction) => {
      const perm = action === 'approve' ? 'audit' : action === 'submit' ? 'submit' : 'revoke';
      return salesOrderPerms.canAction?.(perm) ?? false;
    };
    const item = (
      key: string,
      action: AuditBatchAction,
      label: string,
      capKey: string,
      matched: SalesOrder[],
    ): UniBatchMenuItem => ({
      key,
      label,
      disabled: !defaultAuditBatchAllowed(matched, canPerm(action), capKey, (row) => row),
      onClick: (keys) => {
        const idSet = new Set(matched.map((row) => String(row.id)));
        return auditRunner.runAction(
          action,
          keys.filter((rowKey) => idSet.has(String(rowKey))),
          matched,
          auditEnabled,
        );
      },
    });
    const capOn = (row: SalesOrder, capKey: string) => pickCapability(row, capKey)?.allowed === true;
    const submittedRows = rows.filter((row) => isSubmittedStatus(row.status) && capOn(row, 'withdraw_submit'));
    const pendingRows = rows.filter((row) => isPendingReviewStatus(row.status) && capOn(row, 'withdraw_submit'));
    const submitReviewRows = rows.filter((row) => (row.audit?.allowed_actions ?? []).includes('submit_review'));
    const canSubmitReview = salesOrderPerms.canAction?.('submit') ?? false;
    const submitRows = rows.filter((row) => capOn(row, 'submit'));
    const submitMenuItem = item('submit', 'submit', t('common.submit'), 'submit', submitRows);
    return {
      submit: withDocumentSubmitCombinedItem(
        [
          submitMenuItem,
          item('withdraw-submit', 'withdraw', t('app.kuaizhizao.salesOrder.toolbar.withdrawSubmit'), 'withdraw_submit', submittedRows),
          {
            key: 'submit-review',
            label: t('app.kuaizhizao.salesOrder.toolbar.submitReview'),
            disabled: !(canSubmitReview && submitReviewRows.length > 0),
            onClick: (keys: React.Key[]) => runCapabilityBatchLoop({
              keys,
              records: submitReviewRows,
              capabilityKey: 'submit_review',
              permAllowed: canSubmitReview,
              notAllowedMessage: t('app.kuaizhizao.salesOrder.toolbar.submitReviewNotAllowed'),
              onRun: (id) => submitSalesOrderForReview(id),
              message: messageApi,
              t,
              onSuccess: onReload,
              resolveId: (key) => {
                const id = Number(key);
                return Number.isFinite(id) && id > 0 ? id : null;
              },
            }),
          },
        ],
        {
          t,
          message: messageApi,
          disabled: Boolean(submitMenuItem.disabled),
          commitRecords: submitRows,
          permAllowed: canSubmitReview,
          resolveId: (key) => {
            const id = Number(key);
            return Number.isFinite(id) && id > 0 ? id : null;
          },
          commit: (id) => submitSalesOrder(id),
          submitReview: (id) => submitSalesOrderForReview(id),
          onSuccess: onReload,
        },
      ),
      audit: [
        item('approve', 'approve', t('components.uniAction.audit'), 'approve', rows.filter((row) => capOn(row, 'approve'))),
        item('withdraw-review', 'withdraw', t('app.kuaizhizao.salesOrder.toolbar.withdrawReview'), 'withdraw_submit', pendingRows),
        item('revoke', 'revoke', t('app.kuaizhizao.salesOrder.toolbar.revoke'), 'revoke_approval', rows.filter((row) => capOn(row, 'revoke_approval'))),
      ] satisfies UniBatchMenuItem[],
    };
  }, [auditEnabled, auditRunner, messageApi, onReload, rows, salesOrderPerms, t]);

  const pushReason = (
    cap: { allowed?: boolean; reason?: string | null } | undefined,
    permAllowed: boolean,
  ): string | undefined => {
    if (!permAllowed) return permDeniedTitle;
    if (!cap?.allowed) return salesOrderCapabilityReasonMessage(cap?.reason, t) || t('app.kuaizhizao.salesOrder.pushRequiresApproved');
    return undefined;
  };

  const confirmPush = (title: string, run: () => Promise<void>) => {
    modal.confirm({
      title,
      content: t('app.kuaizhizao.salesOrder.detailPage.pushDefaultConfirm'),
      onOk: () => run(),
    });
  };

  const loadPreview = async (load: () => Promise<PushPreviewResponse>) => {
    const preview = await load();
    if (preview.has_blocking_issues && preview.blocking_reason) {
      messageApi.warning(
        salesOrderCapabilityReasonMessage(preview.blocking_reason, t) || t('app.kuaizhizao.salesOrder.pushFailed'),
      );
      return null;
    }
    return preview;
  };

  const pushLines = async (
    title: string,
    load: () => Promise<PushPreviewResponse>,
    workOrder: boolean,
    run: (preview: PushPreviewResponse, ids: number[], quantities: Record<number, number>, rows: PreviewRow[]) => Promise<void>,
  ) => {
    try {
      const preview = await loadPreview(load);
      if (!preview) return;
      const selected = defaultLineSelection(preview, workOrder);
      if (!selected.ids.length) {
        const hasPushable = selected.rows.some((row) => Number(row.max_push_quantity ?? 0) > 0);
        messageApi.warning(
          hasPushable
            ? t('app.kuaizhizao.salesOrder.selectAtLeastOneLine')
            : t('app.kuaizhizao.salesOrder.pushQtyFullyUsed'),
        );
        return;
      }
      confirmPush(title, async () => {
        try {
          await run(preview, selected.ids, selected.quantities, selected.rows);
          onReload();
        } catch (error: unknown) {
          messageApi.error(errorText(error, t('app.kuaizhizao.salesOrder.pushFailed')));
          throw error;
        }
      });
    } catch (error: unknown) {
      messageApi.error(errorText(error, t('app.kuaizhizao.salesOrder.loadPreviewFailed')));
    }
  };

  const lineWarehouses = (ids: number[], previewRows: PreviewRow[], missingKey: string) => {
    const warehouses: Record<number, number> = {};
    for (const id of ids) {
      const row = previewRows.find((item) => Number(item.item_id) === id);
      const warehouseId = Number(row?.warehouse_id);
      if (!(warehouseId > 0)) {
        messageApi.warning(t(missingKey, { material: row?.material_code || row?.material_name || id }));
        return null;
      }
      warehouses[id] = warehouseId;
    }
    return warehouses;
  };

  const pushMenuItems = useMemo(() => {
    const computationReason = pushReason(order.capabilities?.push_computation, salesOrderPerms.canUpdate);
    const workOrderReason = pushReason(order.capabilities?.push_work_order, salesOrderPerms.canCreate);
    const requisitionReason = pushReason(order.capabilities?.push_purchase_requisition, purchaseRequisitionPerms.canCreate);
    const purchaseOrderReason = pushReason(order.capabilities?.push_purchase_order, purchaseOrderPerms.canCreate);
    const invoiceReason = pushReason(order.capabilities?.push_invoice, salesOrderPerms.canUpdate);
    const prepaymentReason = pushReason(order.capabilities?.push_prepayment, salesOrderPerms.canUpdate);
    const shipmentReason = pushReason(order.capabilities?.push_shipment_notice, salesOrderPerms.canUpdate);
    const deliveryReason = pushReason(order.capabilities?.push_sales_delivery, salesOrderPerms.canUpdate);
    const returnReason = pushReason(order.capabilities?.push_sales_return, salesOrderPerms.canUpdate);
    const projectReason = pushReason(order.capabilities?.push_delivery_project, deliveryProjectPerms.canCreate);
    const contractReason = pushReason(order.capabilities?.backfill_sales_contract, salesContractPerms.canCreate);
    const withdrawReason = salesOrderPerms.canUpdate
      ? order.capabilities?.withdraw_computation?.allowed
        ? undefined
        : salesOrderCapabilityReasonMessage(order.capabilities?.withdraw_computation?.reason, t)
      : permDeniedTitle;
    const changeReason = salesOrderPerms.canUpdate ? undefined : permDeniedTitle;

    return [
      buildUniPushMenuItem({
        key: 'computation',
        label: resolveKuaizhizaoDocumentAction(t, 'demand_computation.pull_from_sales_order').label,
        disabledReason: computationReason,
        onClick: () => void pushLines(
          resolveKuaizhizaoDocumentAction(t, 'demand_computation.pull_from_sales_order').label,
          () => previewPushSalesOrderToComputation(orderId),
          false,
          async (_preview, ids, quantities) => {
            await pushSalesOrderToComputation(orderId, { selected_item_ids: ids, selected_quantities: quantities });
            messageApi.success(t('app.kuaizhizao.salesOrder.demandComputationCreated'));
          },
        ),
      }),
      buildUniPushMenuItem({
        key: 'workorder',
        label: resolveKuaizhizaoDocumentAction(t, 'work_order.pull_from_sales_order').label,
        disabledReason: workOrderReason,
        onClick: () => void pushLines(
          resolveKuaizhizaoDocumentAction(t, 'work_order.pull_from_sales_order').label,
          () => previewPushSalesOrderToWorkOrder(orderId),
          true,
          async (preview, ids, quantities, previewRows) => {
            const remarks: Record<number, string> = {};
            previewRows.forEach((row) => {
              const itemId = Number(row.item_id);
              const notes = String(row.item_notes ?? '').trim();
              if (itemId > 0 && notes) remarks[itemId] = notes;
            });
            const result = await pushSalesOrderToWorkOrder(orderId, {
              push_mode: preview.push_mode_default === 'confirm' ? 'confirm' : 'draft',
              work_order_granularity: 'grouped',
              selected_item_ids: ids,
              selected_quantities: quantities,
              selected_item_remarks: remarks,
            });
            messageApi.success(t('app.kuaizhizao.salesOrder.workOrderCreated'));
            const docs = (result.target_documents ?? []).filter((doc) => doc.type === 'work_order' && Number(doc.id) > 0);
            if (docs.length === 1 && preview.push_mode_default !== 'confirm') {
              navigate(`/apps/kuaizhizao/production-execution/work-orders/${docs[0].id}/edit`);
            }
          },
        ),
      }),
      buildUniPushMenuItem({
        key: 'purchase-requisition',
        label: resolveKuaizhizaoDocumentAction(t, 'purchase_requisition.pull_from_sales_order').label,
        disabledReason: requisitionReason,
        onClick: () => void pushLines(
          resolveKuaizhizaoDocumentAction(t, 'purchase_requisition.pull_from_sales_order').label,
          () => previewPushSalesOrderToPurchaseRequisition(orderId),
          false,
          async (_preview, ids, quantities) => {
            await handoffSalesOrderToPurchaseRequisitionCreate(navigate, orderId, {
              selected_item_ids: ids,
              selected_quantities: quantities,
            });
          },
        ),
      }),
      buildUniPushMenuItem({
        key: 'purchase-order',
        label: resolveKuaizhizaoDocumentAction(t, 'purchase_order.pull_from_sales_order').label,
        disabledReason: purchaseOrderReason,
        onClick: () => void pushLines(
          resolveKuaizhizaoDocumentAction(t, 'purchase_order.pull_from_sales_order').label,
          () => previewPushSalesOrderToPurchaseOrder(orderId),
          false,
          async (_preview, ids, quantities) => {
            await handoffSalesOrderToPurchaseOrderCreate(navigate, orderId, {
              selected_item_ids: ids,
              selected_quantities: quantities,
            });
          },
        ),
      }),
      buildUniPushMenuItem({
        key: 'delivery-project',
        label: t('app.kuaizhizao.deliveryProject.pushFromSalesOrder'),
        disabledReason: projectReason,
        onClick: () => void (async () => {
          try {
            const preview = await deliveryProjectApi.previewPushFromSalesOrder(orderId) as {
              sales_order_code?: string;
              existing_project_code?: string | null;
            };
            if (preview.existing_project_code) {
              messageApi.warning(t('app.kuaizhizao.deliveryProject.alreadyExists', { code: preview.existing_project_code }));
              return;
            }
            modal.confirm({
              title: t('app.kuaizhizao.deliveryProject.pushConfirmTitle'),
              content: t('app.kuaizhizao.deliveryProject.pushConfirmContent', { order: preview.sales_order_code ?? orderId }),
              onOk: async () => {
                const project = await deliveryProjectApi.pushFromSalesOrder(orderId, {});
                messageApi.success(t('app.kuaizhizao.deliveryProject.pushSuccess'));
                navigate(`/apps/kuaizhizao/delivery-project/projects/${project.id}`);
              },
            });
          } catch (error: unknown) {
            messageApi.error(errorText(error, t('common.operationFailed')));
          }
        })(),
      }),
      { type: 'divider' as const, key: 'push-divider-finance' },
      buildUniPushMenuItem({
        key: 'invoice',
        label: resolveKuaizhizaoDocumentAction(t, 'sales_invoice.pull_from_sales_order').label,
        disabledReason: invoiceReason,
        onClick: () => void (async () => {
          try {
            const preview = await loadPreview(() => previewPushSalesOrderToInvoice(orderId));
            if (!preview) return;
            const pushable = (preview.items ?? []).filter((row) => Number(row.max_push_quantity ?? 0) > 0);
            if (!pushable.length) {
              messageApi.warning(t('app.kuaizhizao.salesOrder.pushQtyFullyUsed'));
              return;
            }
            confirmPush(resolveKuaizhizaoDocumentAction(t, 'sales_invoice.pull_from_sales_order').label, async () => {
              const res = await pushSalesOrderToInvoice(orderId);
              messageApi.success(res?.message || t('app.kuaizhizao.salesOrder.invoiceCreated'));
              onReload();
            });
          } catch (error: unknown) {
            messageApi.error(errorText(error, t('app.kuaizhizao.salesOrder.loadPreviewFailed')));
          }
        })(),
      }),
      buildUniPushMenuItem({
        key: 'prepayment',
        label: resolveKuaizhizaoDocumentAction(t, 'receipt.pull_from_sales_order').label,
        disabledReason: prepaymentReason,
        onClick: () => void (async () => {
          try {
            const preview = await loadPreview(() => previewPushSalesOrderToPrepayment(orderId));
            if (!preview) return;
            const amount = Number(preview.prepayment_amount ?? 0);
            if (!(amount > 0)) {
              messageApi.warning(t('app.kuaizhizao.salesOrder.pushPrepaymentAmountInvalid'));
              return;
            }
            confirmPush(resolveKuaizhizaoDocumentAction(t, 'receipt.pull_from_sales_order').label, async () => {
              const res = await pushSalesOrderToPrepayment(orderId, { amount });
              messageApi.success(res?.message || t('app.kuaizhizao.salesOrder.pushPrepaymentSuccess', { code: res?.receipt_code || '' }));
              onReload();
            });
          } catch (error: unknown) {
            messageApi.error(errorText(error, t('app.kuaizhizao.salesOrder.loadPreviewFailed')));
          }
        })(),
      }),
      buildUniPushMenuItem({
        key: 'shipment',
        label: resolveKuaizhizaoDocumentAction(t, 'shipment_notice.pull_from_sales_order').label,
        disabledReason: shipmentReason,
        onClick: () => void pushLines(
          resolveKuaizhizaoDocumentAction(t, 'shipment_notice.pull_from_sales_order').label,
          () => previewPushSalesOrderToShipmentNotice(orderId),
          false,
          async (_preview, ids, quantities, previewRows) => {
            const warehouses = lineWarehouses(ids, previewRows, 'app.kuaizhizao.salesOrder.pushShipmentSelectLineWarehouse');
            if (!warehouses) throw new Error(t('app.kuaizhizao.salesOrder.pushFailed'));
            await pushSalesOrderToShipmentNotice(orderId, {
              selected_item_ids: ids,
              selected_quantities: quantities,
              line_warehouses: warehouses,
            });
            messageApi.success(t('app.kuaizhizao.salesOrder.shipmentNoticeCreated'));
          },
        ),
      }),
      buildUniPushMenuItem({
        key: 'delivery',
        label: resolveKuaizhizaoDocumentAction(t, 'sales_delivery.pull_from_sales_order').label,
        disabledReason: deliveryReason,
        onClick: () => void pushLines(
          resolveKuaizhizaoDocumentAction(t, 'sales_delivery.pull_from_sales_order').label,
          () => previewPushSalesOrderToDelivery(orderId),
          false,
          async (_preview, ids) => {
            // 只勾选明细：确认后打开销售出库草稿，仓库/数量/备注在草稿里填，保存才生成出库单
            const opened = await handoffSalesOrderToSalesDeliveryCreate(navigate, orderId, ids);
            if (!opened) throw new Error(t('app.kuaizhizao.salesOrder.pushFailed'));
            messageApi.success(
              t('app.kuaizhizao.documentFlow.openedDownstreamCreate', {
                target: resolveKuaizhizaoDocumentAction(t, 'sales_delivery.pull_from_sales_order').targetLabel,
              }),
            );
          },
        ),
      }),
      buildUniPushMenuItem({
        key: 'sales-return',
        label: resolveKuaizhizaoDocumentAction(t, 'sales_return.pull_from_sales_order').label,
        disabledReason: returnReason,
        onClick: () => void pushLines(
          resolveKuaizhizaoDocumentAction(t, 'sales_return.pull_from_sales_order').label,
          () => previewPushSalesOrderToSalesReturn(orderId),
          false,
          async (_preview, ids, quantities, previewRows) => {
            const warehouses = lineWarehouses(ids, previewRows, 'app.kuaizhizao.salesOrder.pushReturnSelectLineWarehouse');
            if (!warehouses) throw new Error(t('app.kuaizhizao.salesOrder.pushFailed'));
            const batchNumbers: Record<number, string> = {};
            for (const id of ids) {
              const row = previewRows.find((item) => Number(item.item_id) === id);
              if (row?.requires_serial_number) {
                messageApi.warning(t('app.kuaizhizao.warehouseOutbound.entry.serialCountMismatch', {
                  material: row.material_code || row.material_name || id,
                  required: Math.round(quantities[id] ?? 0),
                  actual: 0,
                }));
                throw new Error(t('app.kuaizhizao.salesOrder.pushFailed'));
              }
              if (row?.requires_batch_number) {
                const batchNo = String(row.batch_number ?? '').trim();
                if (!batchNo) {
                  messageApi.warning(t('app.kuaizhizao.salesOrder.pushReturnSelectLineBatch', {
                    material: row.material_code || row.material_name || id,
                  }));
                  throw new Error(t('app.kuaizhizao.salesOrder.pushFailed'));
                }
                batchNumbers[id] = batchNo;
              }
            }
            const warehouseId = Number(Object.values(warehouses)[0]);
            const result = await pushSalesOrderToSalesReturn(orderId, {
              warehouse_id: warehouseId,
              return_quantities: quantities,
              batch_numbers: Object.keys(batchNumbers).length ? batchNumbers : undefined,
            });
            messageApi.success(t('app.kuaizhizao.salesOrder.returnCreated', {
              code: result?.return_code || t('app.kuaizhizao.salesOrder.createdFallback'),
            }));
          },
        ),
      }),
      buildUniPushMenuItem({
        key: 'sales-order-change',
        label: resolveKuaizhizaoDocumentAction(t, 'sales_order_change.pull_from_sales_order').label,
        disabledReason: changeReason,
        onClick: () => navigate(`/apps/kuaizhizao/sales-management/sales-order-changes/new?source_order_id=${orderId}`),
      }),
      { type: 'divider' as const, key: 'push-divider-contract' },
      buildUniPushMenuItem({
        key: 'backfill-sales-contract',
        label: resolveKuaizhizaoDocumentAction(t, 'sales_contract.pull_from_sales_order').label,
        disabledReason: contractReason,
        onClick: () => void (async () => {
          try {
            const preview = await loadPreview(() => previewBackfillSalesContract(orderId));
            if (!preview) return;
            confirmPush(resolveKuaizhizaoDocumentAction(t, 'sales_contract.pull_from_sales_order').label, async () => {
              const res = await salesContractApi.convertFromSalesOrder(orderId);
              messageApi.success(t('app.kuaizhizao.salesOrder.backfillSalesContractSuccess', {
                code: res?.contract_code || t('app.kuaizhizao.salesOrder.createdFallback'),
              }));
              onReload();
            });
          } catch (error: unknown) {
            messageApi.error(errorText(error, t('app.kuaizhizao.salesOrder.loadPreviewFailed')));
          }
        })(),
      }),
      { type: 'divider' as const, key: 'push-divider-withdraw' },
      buildUniPushMenuItem({
        key: 'withdraw',
        label: t('app.kuaizhizao.salesOrder.withdrawComputation'),
        disabledReason: withdrawReason,
        onClick: () => {
          modal.confirm({
            title: t('app.kuaizhizao.salesOrder.withdrawTitle'),
            content: t('app.kuaizhizao.salesOrder.withdrawConfirm'),
            onOk: async () => {
              await withdrawSalesOrderFromComputation(orderId);
              onReload();
            },
          });
        },
      }),
    ];
  }, [
    deliveryProjectPerms.canCreate,
    messageApi,
    modal,
    navigate,
    onReload,
    order,
    orderId,
    permDeniedTitle,
    purchaseOrderPerms.canCreate,
    purchaseRequisitionPerms.canCreate,
    salesContractPerms.canCreate,
    salesOrderPerms.canCreate,
    salesOrderPerms.canUpdate,
    t,
  ]);

  return (
    <>
      <Space size="small" wrap style={{ marginLeft: 'auto' }}>
        <Tooltip title={gates.update.disabled ? gates.update.title : t('common.edit')}>
          <span>
            <Button
              icon={<EditOutlined />}
              disabled={gates.update.disabled || orderId <= 0}
              onClick={() => {
                if (!gates.update.disabled && orderId > 0) navigate(salesOrderEditPath(orderId));
              }}
            >
              {t('common.edit')}
            </Button>
          </span>
        </Tooltip>
        <UniPushToolbarButton
          menuItems={pushMenuItems}
          disabled={orderId <= 0}
          sourceDocument={orderId > 0 ? { type: 'sales_order', id: orderId } : null}
          pushTargets={{
            computation: 'demand_computation',
            workorder: 'work_order',
            'purchase-requisition': 'purchase_requisition',
            'purchase-order': 'purchase_order',
            'delivery-project': 'delivery_project',
            invoice: 'sales_invoice',
            prepayment: 'receipt',
            shipment: 'shipment_notice',
            delivery: 'sales_delivery',
            'sales-return': 'sales_return',
            'sales-order-change': 'sales_order_change',
            'backfill-sales-contract': 'sales_contract',
          }}
        />
        <Tooltip title={gates.delete.disabled ? gates.delete.title : t('common.delete')}>
          {gates.delete.disabled ? (
            <span>
              <Button danger icon={<DeleteOutlined />} disabled>
                {t('common.delete')}
              </Button>
            </span>
          ) : (
            <ActionConfirmPopconfirm
              title={t('app.kuaizhizao.salesOrder.confirmDelete')}
              description={t('app.kuaizhizao.salesOrder.deleteConfirm', { count: 1 })}
              okType="danger"
              onConfirm={onDelete}
            >
              <Button danger icon={<DeleteOutlined />}>
                {t('common.delete')}
              </Button>
            </ActionConfirmPopconfirm>
          )}
        </Tooltip>
        <UniBatchMenuButton
          selectedRowKeys={selectedKeys}
          menuItems={auditMenus.submit}
          buttonText={t('common.submit')}
        />
        <UniBatchMenuButton
          selectedRowKeys={selectedKeys}
          menuItems={auditMenus.audit}
          buttonText={t('components.uniAction.audit')}
        />
        <Tooltip title={gates.print.disabled ? gates.print.title || t('components.uniAction.print') : t('components.uniAction.print')}>
          <span>
            <Button icon={<PrinterOutlined />} disabled={gates.print.disabled} onClick={() => { if (!gates.print.disabled) onPrint(); }}>
              {t('components.uniAction.print')}
            </Button>
          </span>
        </Tooltip>
      </Space>
      {auditRunner.auditModal}
    </>
  );
}

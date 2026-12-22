export const REWORK_ORDER_LIST_PATH = '/apps/kuaizhizao/production-execution/rework-orders';

export const reworkOrderEditPath = (id: number) =>
  `${REWORK_ORDER_LIST_PATH}/${Number(id)}/edit`;

export const reworkOrderCreatePath = (
  workOrderId: number,
  options?: { sourceInspectionId?: number; quantity?: number; maxQuantity?: number },
) => {
  const params = [`work_order_id=${Number(workOrderId)}`];
  if (options?.sourceInspectionId != null) {
    params.push(`source_inspection_id=${Number(options.sourceInspectionId)}`);
  }
  if (options?.quantity != null) {
    params.push(`quantity=${Number(options.quantity)}`);
  }
  if (options?.maxQuantity != null) {
    params.push(`max_quantity=${Number(options.maxQuantity)}`);
  }
  return `${REWORK_ORDER_LIST_PATH}/new?${params.join('&')}`;
};

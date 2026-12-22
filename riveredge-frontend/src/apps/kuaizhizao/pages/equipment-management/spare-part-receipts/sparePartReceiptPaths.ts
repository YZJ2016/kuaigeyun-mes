export const SPARE_PART_RECEIPT_LIST_PATH =
  '/apps/kuaizhizao/equipment-management/spare-part-receipts';

export const sparePartReceiptCreatePath = () => `${SPARE_PART_RECEIPT_LIST_PATH}/new`;

export const sparePartReceiptEditPath = (id: number) =>
  `${SPARE_PART_RECEIPT_LIST_PATH}/${Number(id)}/edit`;

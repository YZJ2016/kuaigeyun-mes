import { resolveReferenceDisplay } from '../../../../../utils/referenceDisplay';

/** 采购入库草稿：预览批号只展示，不作为正式 batch_no 落库。 */

export function persistablePurchaseReceiptBatchNumber(
  current: unknown,
  preview: unknown,
): string | undefined {
  const value = String(current ?? '').trim();
  if (!value) return undefined;
  const previewValue = String(preview ?? '').trim();
  if (previewValue && value === previewValue) return undefined;
  return value;
}

/** 与确认过账相同：按本单/订单 supplier_id 取 Supplier.code，供预览发号。 */
export async function resolvePurchaseReceiptPreviewSupplierCode(
  supplierId: unknown,
  hostResource?: string,
): Promise<string | undefined> {
  const id = Number(supplierId);
  if (!Number.isFinite(id) || id <= 0) return undefined;
  const items = await resolveReferenceDisplay({
    resource: 'master-data:supply-chain:supplier',
    recordIds: [id],
    hostResource,
  });
  const code = String(items[0]?.code ?? '').trim();
  return code || undefined;
}

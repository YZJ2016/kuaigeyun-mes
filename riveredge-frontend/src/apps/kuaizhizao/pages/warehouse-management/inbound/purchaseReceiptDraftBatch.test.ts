import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { beforeEach, describe, expect, it, vi } from 'vitest';

import { resolveReferenceDisplay } from '../../../../../utils/referenceDisplay';
import {
  persistablePurchaseReceiptBatchNumber,
  resolvePurchaseReceiptPreviewSupplierCode,
} from './purchaseReceiptDraftBatch';

vi.mock('../../../../../utils/referenceDisplay', () => ({
  resolveReferenceDisplay: vi.fn(),
}));

const resolveReferenceDisplayMock = vi.mocked(resolveReferenceDisplay);
const inboundDir = dirname(fileURLToPath(import.meta.url));

describe('persistablePurchaseReceiptBatchNumber', () => {
  it('drops empty and preview-only values', () => {
    expect(persistablePurchaseReceiptBatchNumber('', 'RM01')).toBeUndefined();
    expect(persistablePurchaseReceiptBatchNumber('RM01', 'RM01')).toBeUndefined();
  });

  it('keeps a manually entered batch number', () => {
    expect(persistablePurchaseReceiptBatchNumber('SUP-LOT-9', 'RM01')).toBe('SUP-LOT-9');
    expect(persistablePurchaseReceiptBatchNumber('SUP-LOT-9', undefined)).toBe('SUP-LOT-9');
  });
});

describe('resolvePurchaseReceiptPreviewSupplierCode', () => {
  beforeEach(() => {
    resolveReferenceDisplayMock.mockReset();
  });

  it('resolves inbound supplier_id to Supplier.code', async () => {
    resolveReferenceDisplayMock.mockResolvedValue([
      { id: 12, code: 'SUP-A', name: '供应商A', label: 'SUP-A - 供应商A' },
    ]);
    await expect(resolvePurchaseReceiptPreviewSupplierCode(12, 'kuaizhizao:inbound')).resolves.toBe(
      'SUP-A',
    );
    expect(resolveReferenceDisplayMock).toHaveBeenCalledWith({
      resource: 'master-data:supply-chain:supplier',
      recordIds: [12],
      hostResource: 'kuaizhizao:inbound',
    });
  });

  it('omits supplier code when inbound supplier_id is missing', async () => {
    await expect(resolvePurchaseReceiptPreviewSupplierCode(undefined)).resolves.toBeUndefined();
    expect(resolveReferenceDisplayMock).not.toHaveBeenCalled();
  });
});

describe('purchase receipt preview generate', () => {
  it('passes inbound supplier code with preview on the receipt form', () => {
    const src = readFileSync(join(inboundDir, 'PurchaseReceiptCreateModal.tsx'), 'utf8');
    expect(src).toContain('resolvePurchaseReceiptPreviewSupplierCode');
    expect(src).toContain("getFieldValue('supplier_id')");
    expect(src).toContain('preview: true');
    expect(src).toContain('supplierCode');
  });

  it('passes order supplier code with preview on PO pull', () => {
    const src = readFileSync(join(inboundDir, 'InboundPoPullEntryPage.tsx'), 'utf8');
    expect(src).toContain('resolvePurchaseReceiptPreviewSupplierCode');
    expect(src).toContain('order?.supplier_id');
    expect(src).toContain('preview: true');
    expect(src).toContain('supplierCode');
  });
});

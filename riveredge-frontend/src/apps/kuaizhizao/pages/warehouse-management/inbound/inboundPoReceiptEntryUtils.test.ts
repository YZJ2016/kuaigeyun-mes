import { describe, expect, it } from 'vitest';

import type { PurchaseOrderItem } from '../../../services/purchase';
import { getPoItemDefaultReceiptQuantity, getPoItemReceivableMax } from './inboundPoReceiptEntryUtils';

function item(partial: Partial<PurchaseOrderItem>): PurchaseOrderItem {
  return {
    material_id: 1,
    material_code: 'M1',
    material_name: '物料',
    ordered_quantity: 10,
    unit: '件',
    unit_price: 1,
    total_price: 10,
    tax_rate: 13,
    received_quantity: 0,
    outstanding_quantity: 10,
    required_date: '2026-12-10',
    ...partial,
  };
}

describe('getPoItemDefaultReceiptQuantity', () => {
  it('defaults to unreceived quantity and keeps the tolerance cap as the max', () => {
    const row = item({ outstanding_quantity: 10, max_receivable_quantity: 12 });
    expect(getPoItemReceivableMax(row)).toBe(12);
    expect(getPoItemDefaultReceiptQuantity(row)).toBe(10);
  });

  it('does not default above the cap', () => {
    const row = item({ outstanding_quantity: 10, max_receivable_quantity: 8 });
    expect(getPoItemDefaultReceiptQuantity(row)).toBe(8);
  });
});

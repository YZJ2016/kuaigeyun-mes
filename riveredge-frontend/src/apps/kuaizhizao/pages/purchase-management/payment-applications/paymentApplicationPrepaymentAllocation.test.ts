import { describe, expect, it } from 'vitest';

import { applyHeaderAmountToPrepaymentLines } from './paymentApplicationPrepaymentAllocation';
import { mapPreviewLineToFormRow } from './paymentApplicationPoPullMerge';

function poRow(
  sourceId: number,
  requestAmount: number,
  maxRequestAmount: number,
): Record<string, unknown> {
  return {
    sourceType: 'purchase_order',
    sourceId,
    sourceOrderAmount: maxRequestAmount,
    maxRequestAmount,
    requestAmount,
  };
}

function amounts(rows: Record<string, unknown>[]): number[] {
  return rows.map((row) => Number(row.requestAmount));
}

describe('paymentApplicationPrepaymentAllocation', () => {
  it('keeps preview line allocation instead of copying the order-level cap to every line', () => {
    const row = mapPreviewLineToFormRow(
      { requestAmount: 25 },
      { sourceOrderAmount: 100, maxRequestAmount: 100 },
    );

    expect(row.requestAmount).toBe(25);
    expect(row.maxRequestAmount).toBe(100);
  });

  it('splits a header amount inside one purchase order by existing line weights', () => {
    const result = applyHeaderAmountToPrepaymentLines(50, [
      poRow(1, 60, 100),
      poRow(1, 40, 100),
    ]);

    expect(amounts(result)).toEqual([30, 20]);
    expect(amounts(result).reduce((sum, amount) => sum + amount, 0)).toBe(50);
    result.forEach((row) => expect(Number(row.requestAmount)).toBeLessThanOrEqual(100));
  });

  it('treats repeated maxRequestAmount as an order-group cap and redistributes clipped residue', () => {
    const result = applyHeaderAmountToPrepaymentLines(120, [
      poRow(1, 60, 40),
      poRow(1, 40, 40),
      poRow(2, 100, 100),
    ]);

    expect(amounts(result)).toEqual([24, 16, 80]);
    expect(Number(result[0].requestAmount) + Number(result[1].requestAmount)).toBe(40);
    expect(Number(result[2].requestAmount)).toBe(80);
    expect(amounts(result).reduce((sum, amount) => sum + amount, 0)).toBe(120);
  });

  it('keeps cent tail in the final line instead of dropping it', () => {
    const result = applyHeaderAmountToPrepaymentLines(0.01, [
      poRow(1, 1, 100),
      poRow(1, 1, 100),
      poRow(1, 1, 100),
    ]);

    expect(amounts(result)).toEqual([0, 0, 0.01]);
  });
});

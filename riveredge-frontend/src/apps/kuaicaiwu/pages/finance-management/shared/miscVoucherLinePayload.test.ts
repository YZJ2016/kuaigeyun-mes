import { describe, expect, it } from 'vitest';

import {
  buildMiscVoucherLinePayloads,
  miscVoucherLinesMissingPayee,
} from './miscVoucherLinePayload';

const names: Record<number, string> = {
  11: '张三',
  22: '李四',
};

function resolvePayeeName(payeeId?: number): string | undefined {
  return payeeId ? names[payeeId] : undefined;
}

describe('miscVoucherLinePayload', () => {
  it('preserves existing line payees instead of overwriting them with the header payee', () => {
    const lines = buildMiscVoucherLinePayloads(
      [
        { category_code: 'TRAVEL', amount: 100, payee_id: 11, payee_name: '张三' },
        { category_code: 'TRAVEL', amount: 80, payee_id: 22, payee_name: '李四' },
      ],
      {
        employeeAdvance: true,
        headerPayeeId: 11,
        resolvePayeeName,
      },
    );

    expect(lines.map((line) => line.payee_id)).toEqual([11, 22]);
    expect(lines.map((line) => line.payee_name)).toEqual(['张三', '李四']);
    expect(miscVoucherLinesMissingPayee(lines)).toBe(false);
  });

  it('uses the header payee only for rows that have no line payee', () => {
    const lines = buildMiscVoucherLinePayloads(
      [
        { category_code: 'TRAVEL', amount: 100, payee_id: 22, payee_name: '李四' },
        { category_code: 'MEAL', amount: 30 },
      ],
      {
        employeeAdvance: true,
        headerPayeeId: 11,
        resolvePayeeName,
      },
    );

    expect(lines.map((line) => line.payee_id)).toEqual([22, 11]);
    expect(lines.map((line) => line.payee_name)).toEqual(['李四', '张三']);
  });

  it('drops payee fields when the payment method is not employee advance', () => {
    const lines = buildMiscVoucherLinePayloads(
      [{ category_code: 'TRAVEL', amount: 100, payee_id: 11, payee_name: '张三' }],
      {
        employeeAdvance: false,
        headerPayeeId: 11,
        resolvePayeeName,
      },
    );

    expect(lines).toEqual([{ category_code: 'TRAVEL', amount: 100, description: undefined }]);
  });

  it('marks employee-advance rows without a resolvable payee as incomplete', () => {
    const lines = buildMiscVoucherLinePayloads(
      [{ category_code: 'TRAVEL', amount: 100 }],
      {
        employeeAdvance: true,
        headerPayeeId: undefined,
        resolvePayeeName,
      },
    );

    expect(miscVoucherLinesMissingPayee(lines)).toBe(true);
  });
});

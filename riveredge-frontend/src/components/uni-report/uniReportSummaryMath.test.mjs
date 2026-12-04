import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  formatUniReportSummaryValue,
  sumUniReportPageField,
} from './uniReportSummaryMath.ts';

test('summary sum preserves quantity precision up to six decimals', () => {
  const total = sumUniReportPageField([
    { quantity: 0.004 },
    { quantity: 1.005 },
    { quantity: '2.999001' },
  ], 'quantity');
  assert.equal(total, 4.008001);
});

test('summary sum does not round each row to cents', () => {
  const total = sumUniReportPageField([{ quantity: 0.004 }, { quantity: 0.004 }], 'quantity');
  assert.equal(total, 0.008);
});

test('generic numeric summary trims integer zeros and keeps fractional precision', () => {
  assert.equal(formatUniReportSummaryValue(3), '3');
  assert.equal(formatUniReportSummaryValue(0.004001), '0.004001');
  assert.equal(formatUniReportSummaryValue(0.1 + 0.2), '0.3');
});

test('digit summary uses the same generic numeric precision', () => {
  assert.equal(formatUniReportSummaryValue(3, 'digit'), '3');
  assert.equal(formatUniReportSummaryValue(1.234567, 'digit'), '1.234567');
});

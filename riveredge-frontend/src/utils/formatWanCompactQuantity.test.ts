import { describe, expect, it } from 'vitest';
import { formatQuantity, formatWanCompactQuantity } from './format';

describe('formatWanCompactQuantity', () => {
  it('keeps quantities below 10000 on the normal quantity formatter', () => {
    expect(formatWanCompactQuantity(9999)).toBe(formatQuantity(9999));
  });

  it('uses wan with at most two rounded decimal places and no trailing zeroes', () => {
    expect(formatWanCompactQuantity(10000)).toBe('1万');
    expect(formatWanCompactQuantity(12345)).toBe('1.23万');
    expect(formatWanCompactQuantity(10100)).toBe('1.01万');
    expect(formatWanCompactQuantity(12000)).toBe('1.2万');
  });
});

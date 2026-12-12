import dayjs from 'dayjs';
import { beforeAll, describe, expect, it, vi } from 'vitest';

vi.hoisted(() => {
  const data = new Map<string, string>();
  Object.defineProperty(globalThis, 'localStorage', {
    configurable: true,
    value: {
      getItem: (key: string) => data.get(key) ?? null,
      setItem: (key: string, value: string) => {
        data.set(key, String(value));
      },
      removeItem: (key: string) => {
        data.delete(key);
      },
      clear: () => data.clear(),
    },
  });
});

import { useConfigStore } from '../../../../../stores/configStore';
import { toApiDateString } from '../../../../../utils/formDate';
import {
  calculateProductionReceiptExpiryDate,
  inferProductionReceiptExpiryManual,
  resolveExpiryAfterProductionDateChange,
  resolveMaterialShelfLifeDays,
} from './productionReceiptExpiry';

const shelfLifeMaterial = {
  shelfLifeManaged: true,
  shelfLifeDays: 30,
};

beforeAll(() => {
  useConfigStore.setState((state) => ({
    configs: { ...state.configs, timezone: 'Australia/Sydney' },
  }));
});

describe('productionReceiptExpiry', () => {
  it('按后端同一边界计算：生产日期 + 保质期天数', () => {
    const expiry = calculateProductionReceiptExpiryDate('2026-12-01', shelfLifeMaterial);
    expect(toApiDateString(expiry)).toBe('2026-12-31');
  });

  it('未启用保质期或没有有效天数时不生成自动有效期', () => {
    expect(resolveMaterialShelfLifeDays({ shelfLifeManaged: false, shelfLifeDays: 30 })).toBeUndefined();
    expect(resolveMaterialShelfLifeDays({ shelf_life_managed: true, shelf_life_days: null })).toBeUndefined();
    expect(
      calculateProductionReceiptExpiryDate('2026-12-01', {
        shelfLifeManaged: false,
        shelfLifeDays: 30,
      }),
    ).toBeUndefined();
    expect(
      calculateProductionReceiptExpiryDate('2026-12-01', {
        shelf_life_managed: true,
        shelf_life_days: null,
      }),
    ).toBeUndefined();
  });

  it('未手改有效期时生产日期变化会重算；不能重算时清空自动值', () => {
    const recalculated = resolveExpiryAfterProductionDateChange({
      productionDate: dayjs('2026-12-02'),
      currentExpiryDate: dayjs('2026-12-31'),
      expiryDateManual: false,
      material: shelfLifeMaterial,
    });
    expect(toApiDateString(recalculated)).toBe('2027-01-01');

    expect(
      resolveExpiryAfterProductionDateChange({
        productionDate: undefined,
        currentExpiryDate: dayjs('2026-12-31'),
        expiryDateManual: false,
        material: shelfLifeMaterial,
      }),
    ).toBeUndefined();
  });

  it('手改有效期后再次修改生产日期不覆盖手改值', () => {
    const manualExpiry = dayjs('2027-02-15');
    const resolved = resolveExpiryAfterProductionDateChange({
      productionDate: dayjs('2026-12-02'),
      currentExpiryDate: manualExpiry,
      expiryDateManual: true,
      material: shelfLifeMaterial,
    });
    expect(toApiDateString(resolved)).toBe('2027-02-15');
  });

  it('清空不是持久化手改值：回到未手改状态后按保质期重算，无保质期则保持空', () => {
    // 清空在表单中提交为 undefined/缺省（不是 null 覆盖）；因此清空后 manual=false。
    expect(toApiDateString(null)).toBeUndefined();
    const recalculatedAfterClear = resolveExpiryAfterProductionDateChange({
      productionDate: dayjs('2026-12-01'),
      currentExpiryDate: undefined,
      expiryDateManual: false,
      material: shelfLifeMaterial,
    });
    expect(toApiDateString(recalculatedAfterClear)).toBe('2026-12-31');

    expect(
      resolveExpiryAfterProductionDateChange({
        productionDate: dayjs('2026-12-01'),
        currentExpiryDate: undefined,
        expiryDateManual: false,
        material: { shelfLifeManaged: false, shelfLifeDays: null },
      }),
    ).toBeUndefined();
  });

  it('编辑重开时只把仍等于自动值的日期视为未手改', () => {
    expect(
      inferProductionReceiptExpiryManual({
        productionDate: '2026-12-01',
        expiryDate: '2026-12-31',
        material: shelfLifeMaterial,
      }),
    ).toBe(false);
    expect(
      inferProductionReceiptExpiryManual({
        productionDate: '2026-12-01',
        expiryDate: '2027-02-15',
        material: shelfLifeMaterial,
      }),
    ).toBe(true);
    expect(
      inferProductionReceiptExpiryManual({
        productionDate: '2026-12-01',
        expiryDate: undefined,
        material: shelfLifeMaterial,
      }),
    ).toBe(false);
    expect(
      inferProductionReceiptExpiryManual({
        productionDate: '2026-12-01',
        expiryDate: '2027-02-15',
        material: { shelfLifeManaged: false, shelfLifeDays: null },
      }),
    ).toBe(true);
  });
});

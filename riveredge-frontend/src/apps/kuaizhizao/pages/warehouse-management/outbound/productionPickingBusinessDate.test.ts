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
import {
  coerceProductionPickingBusinessDate,
  productionPickingBusinessDatePayload,
  productionPickingBusinessDateString,
  productionPickingBusinessDateUpdatePayload,
} from './productionPickingBusinessDate';

beforeAll(() => {
  useConfigStore.setState((state) => ({
    configs: { ...state.configs, timezone: 'Australia/Sydney' },
  }));
});

describe('productionPickingBusinessDate', () => {
  it('用户选择的日期按日历日提交为 picking_date，不携带时分秒', () => {
    expect(productionPickingBusinessDatePayload(dayjs('2026-03-05 15:42:30'))).toEqual({
      picking_date: '2026-03-05',
    });
  });

  it('空值不默认今天，也不生成 picking_date 键', () => {
    expect(productionPickingBusinessDatePayload(undefined)).toEqual({});
    expect(productionPickingBusinessDatePayload(null)).toEqual({});
    expect(productionPickingBusinessDatePayload('')).toEqual({});
    expect(productionPickingBusinessDateString(undefined)).toBeUndefined();
  });

  it('后端 DateField 字符串可回显为表单日期', () => {
    const parsed = coerceProductionPickingBusinessDate('2026-03-05');
    expect(parsed?.isValid()).toBe(true);
    expect(parsed?.format('YYYY-MM-DD HH:mm:ss')).toBe('2026-03-05 00:00:00');
  });

  it('带时区 ISO 按站点日历日换算，禁止直接截取 UTC 前十位', () => {
    expect(productionPickingBusinessDateString('2026-03-05T16:30:00.000Z')).toBe('2026-03-06');
  });

  it('编辑时已有值被清空才显式传 null，原本为空仍缺省', () => {
    expect(
      productionPickingBusinessDateUpdatePayload(undefined, { clearWhenEmpty: true }),
    ).toEqual({ picking_date: null });
    expect(
      productionPickingBusinessDateUpdatePayload(undefined, { clearWhenEmpty: false }),
    ).toEqual({});
    expect(productionPickingBusinessDateUpdatePayload(undefined)).toEqual({});
  });
});

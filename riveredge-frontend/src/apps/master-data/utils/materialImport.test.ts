import { describe, expect, it } from 'vitest';

import { parseMaterialImportRows, type MaterialImportColumnIndex } from './materialImport';
import { parseMaterialSourceTypeImportMulti } from './materialSourceType';

const IDX: MaterialImportColumnIndex = {
  code: 0,
  name: 1,
  unit: 2,
  spec: 3,
  type: 4,
  group: 5,
  variantManaged: 6,
  isActive: 7,
  batchManaged: 8,
  serialManaged: 9,
};

function row(sourceType: string): unknown[] {
  return ['M-1', '物料A', '个', '', sourceType, '', '否', '是', '否', '否'];
}

function parseRows(rows: unknown[][]) {
  return parseMaterialImportRows(rows, IDX, () => undefined, 3);
}

describe('parseMaterialSourceTypeImportMulti', () => {
  it('parses comma and enumeration-comma separated values, trims blanks and dedupes canonically', () => {
    expect(parseMaterialSourceTypeImportMulti(' 采购件、自制件，采购件 ')).toEqual({
      values: ['Buy', 'Make'],
      primary: 'Make',
      unknownValues: [],
    });
    expect(parseMaterialSourceTypeImportMulti('Make, Buy')).toEqual({
      values: ['Make', 'Buy'],
      primary: 'Make',
      unknownValues: [],
    });
  });

  it('keeps unknown tokens visible for row-level validation', () => {
    const parsed = parseMaterialSourceTypeImportMulti('采购件,不存在的来源');
    expect(parsed.values).toEqual(['Buy']);
    expect(parsed.unknownValues).toEqual(['不存在的来源']);
  });
});

describe('parseMaterialImportRows source types', () => {
  it('submits multi-source imports in the same shape as the material form', () => {
    const { items, errors } = parseRows([row('采购件、自制件，采购件')]);
    expect(errors).toEqual([]);
    expect(items).toHaveLength(1);
    expect(items[0].data.sourceType).toBe('Make');
    expect(items[0].data.sourceConfig).toEqual({ source_types: ['Buy', 'Make'] });
  });

  it('accepts a single source value without changing the existing rule', () => {
    const { items, errors } = parseRows([row('采购件')]);
    expect(errors).toEqual([]);
    expect(items[0].data.sourceType).toBe('Buy');
    expect(items[0].data.sourceConfig).toEqual({ source_types: ['Buy'] });
  });

  it('rejects unknown source values with row and field information', () => {
    const { items, errors } = parseRows([row('采购件,不存在的来源')]);
    expect(items).toEqual([]);
    expect(errors).toHaveLength(1);
    expect(errors[0].row).toBe(3);
    expect(errors[0].message).toContain('物料来源类型');
    expect(errors[0].message).toContain('不存在的来源');
  });

  it('rejects blank source values instead of inventing a default', () => {
    const { items, errors } = parseRows([row('  ')]);
    expect(items).toEqual([]);
    expect(errors).toHaveLength(1);
    expect(errors[0].row).toBe(3);
    expect(errors[0].message).toContain('物料来源类型');
  });
});

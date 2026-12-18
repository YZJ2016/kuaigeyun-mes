import { describe, expect, it } from 'vitest';

import {
  convertFromBaseQuantity,
  convertQuantityBetweenUnits,
  convertToBaseQuantity,
  pruneMaterialScenarioUnits,
  resolveMaterialScenarioUnit,
} from './materialScenarioUnit';

describe('resolveMaterialScenarioUnit trade-unit consolidation', () => {
  const material = {
    baseUnit: '个',
    units: {
      units: [{ unit: '箱', numerator: 10, denominator: 1 }],
      scenarios: { purchase: '箱', sale: '箱', production: '箱', inventory: '个' },
    },
  };

  it('returns the main unit for purchase and sale defaults even when legacy scenario values exist', () => {
    expect(resolveMaterialScenarioUnit(material, 'purchase')).toBe('个');
    expect(resolveMaterialScenarioUnit(material, 'sale')).toBe('个');
  });

  it('keeps production scenario resolution unchanged', () => {
    expect(resolveMaterialScenarioUnit(material, 'production')).toBe('箱');
  });

  it('does not persist legacy purchase/sale scenario mappings when pruning material units', () => {
    expect(pruneMaterialScenarioUnits(material.baseUnit, material.units)).toEqual({
      production: '箱',
      inventory: '个',
    });
  });
});

describe('unit ratio quantity conversion', () => {
  const gramMaterial = {
    baseUnit: '公斤',
    units: {
      units: [{ unit: '克', numerator: 1, denominator: 1000, conversionType: 'fixed' as const }],
    },
  };

  it('converts 1.04 g to 0.00104 kg and back', () => {
    const base = convertToBaseQuantity(gramMaterial, 1.04, '克');
    expect(String(base)).toBe('0.00104');
    expect(String(convertFromBaseQuantity(gramMaterial, base, '克'))).toBe('1.04');
    expect(String(convertQuantityBetweenUnits(gramMaterial, 1.04, '克', '公斤'))).toBe('0.00104');
    expect(String(convertQuantityBetweenUnits(gramMaterial, 0.00104, '公斤', '克'))).toBe('1.04');
  });

  it('keeps a tenth ratio that is not a binary fraction', () => {
    const material = {
      baseUnit: '公斤',
      units: { units: [{ unit: '克', numerator: 1, denominator: 10 }] },
    };
    expect(String(convertToBaseQuantity(material, 1.2, '克'))).toBe('0.12');
    expect(String(convertFromBaseQuantity(material, 0.12, '克'))).toBe('1.2');
  });

  it('does not convert a floating unit', () => {
    const material = {
      baseUnit: '公斤',
      units: {
        units: [{ unit: '克', numerator: 1, denominator: 1000, conversionType: 'floating' as const }],
      },
    };
    expect(convertToBaseQuantity(material, 1.04, '克')).toBe(1.04);
    expect(convertFromBaseQuantity(material, 0.00104, '克')).toBe(0.00104);
  });
});

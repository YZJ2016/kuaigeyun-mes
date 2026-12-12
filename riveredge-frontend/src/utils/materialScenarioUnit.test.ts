import { describe, expect, it } from 'vitest';

import { pruneMaterialScenarioUnits, resolveMaterialScenarioUnit } from './materialScenarioUnit';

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

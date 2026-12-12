import { describe, expect, it } from 'vitest';

import type { MaterialUnit } from '../types/material';
import {
  buildMaterialConversionPreviewValues,
  normalizeMaterialUnitsForSubmit,
  rationalizeMaterialConversionPair,
  resolveMaterialConversionDisplayPair,
  syncMaterialUnitConversionFromDisplay,
} from './materialConversionRatio';

function fixedUnit(patch: Partial<MaterialUnit> = {}): MaterialUnit {
  return {
    unit: '箱',
    conversionType: 'fixed',
    numerator: 12,
    denominator: 1,
    ...patch,
  };
}

describe('materialConversionRatio', () => {
  it('rationalizes decimal display input to a positive integer pair', () => {
    expect(rationalizeMaterialConversionPair(1, 9.5)).toEqual({ numerator: 2, denominator: 19 });
  });

  it('does not guess 1/1 for invalid ratios', () => {
    expect(rationalizeMaterialConversionPair(1, 0)).toBeNull();
    expect(rationalizeMaterialConversionPair(null, 1)).toBeNull();
    expect(rationalizeMaterialConversionPair(Number.NaN, 1)).toBeNull();
  });

  it('builds forward and reverse preview coefficients for 12:1', () => {
    expect(buildMaterialConversionPreviewValues(fixedUnit())).toEqual({
      forward: '12',
      reverse: '1/12',
    });
  });

  it('previews decimal input in both directions without changing its meaning', () => {
    expect(
      buildMaterialConversionPreviewValues(
        fixedUnit({ numerator: 2, denominator: 19, numeratorInput: 1, denominatorInput: 9.5 }),
      ),
    ).toEqual({ forward: '1/9.5', reverse: '9.5' });
  });

  it('keeps decimal display input while submitting the canonical integer pair', () => {
    const [row] = normalizeMaterialUnitsForSubmit([
      fixedUnit({ numerator: 2, denominator: 19, numeratorInput: 1, denominatorInput: 9.5 }),
    ]);
    expect(row.numerator).toBe(2);
    expect(row.denominator).toBe(19);
    expect(row.numeratorInput).toBe(1);
    expect(row.denominatorInput).toBe(9.5);
  });

  it('preserves cleared or zero input as invalid instead of clamping it to 1', () => {
    const row = syncMaterialUnitConversionFromDisplay(fixedUnit(), 12, null);
    expect(row.denominatorInput).toBeNull();
    expect(buildMaterialConversionPreviewValues(row)).toBeNull();
    const [submitted] = normalizeMaterialUnitsForSubmit([row]);
    expect(submitted.denominatorInput).toBeNull();

    const zeroRow = syncMaterialUnitConversionFromDisplay(fixedUnit(), 12, 0);
    expect(resolveMaterialConversionDisplayPair(zeroRow).denominator).toBe(0);
    expect(buildMaterialConversionPreviewValues(zeroRow)).toBeNull();
  });
});

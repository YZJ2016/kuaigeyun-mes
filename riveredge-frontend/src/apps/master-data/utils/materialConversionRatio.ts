import type { MaterialUnit } from '../types/material';
import {
  CONVERSION_TYPE_FIXED,
  normalizeMaterialConversionType,
} from './materialConversionType';

function gcdInt(a: number, b: number): number {
  let x = Math.abs(Math.trunc(a));
  let y = Math.abs(Math.trunc(b));
  while (y !== 0) {
    const t = y;
    y = x % y;
    x = t;
  }
  return x || 1;
}

function decimalPlaces(n: number): number {
  if (!Number.isFinite(n)) return 0;
  const s = String(n);
  if (s.includes('e') || s.includes('E')) {
    const [mantissa, expPart] = s.toLowerCase().split('e');
    const exp = Number(expPart ?? 0);
    const frac = mantissa.includes('.') ? mantissa.split('.')[1].length : 0;
    return Math.max(0, frac - exp);
  }
  if (!s.includes('.')) return 0;
  return s.split('.')[1].replace(/0+$/, '').length;
}

function pickInputNumber(
  row: MaterialUnit,
  camel: 'numeratorInput' | 'denominatorInput',
  snake: 'numerator_input' | 'denominator_input',
): number | null | undefined {
  if (Object.prototype.hasOwnProperty.call(row, camel)) {
    const direct = row[camel];
    return typeof direct === 'number' ? direct : null;
  }
  if (Object.prototype.hasOwnProperty.call(row, snake)) {
    const legacy = (row as unknown as Record<string, unknown>)[snake];
    return typeof legacy === 'number' ? legacy : null;
  }
  return undefined;
}

function finiteNumberOrNull(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function isPositiveFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value) && value > 0;
}

function formatPositiveNumber(value: number): string {
  return String(Number(value.toFixed(8)));
}

function dropLegacyConversionInputKeys(row: MaterialUnit): void {
  const mutableRow = row as unknown as Record<string, unknown>;
  delete mutableRow.numerator_input;
  delete mutableRow.denominator_input;
}

/**
 * 将可能含小数的分子/分母转为正整数对（与后端 int 存储一致），例如 1/9.5 → 2/19。
 * 零分母、空值、非有限数或非正值不猜测默认值，返回 null 交由表单/后端显式校验。
 */
export function rationalizeMaterialConversionPair(
  numerator: number | null | undefined,
  denominator: number | null | undefined,
): { numerator: number; denominator: number } | null {
  if (
    !isPositiveFiniteNumber(numerator) ||
    !isPositiveFiniteNumber(denominator)
  ) {
    return null;
  }
  const places = Math.min(Math.max(decimalPlaces(numerator), decimalPlaces(denominator)), 8);
  const scale = 10 ** places;
  let n = Math.round(numerator * scale);
  let d = Math.round(denominator * scale);
  const g = gcdInt(n, d);
  n = Math.trunc(n / g);
  d = Math.trunc(d / g);
  if (n <= 0 || d <= 0) return null;
  return { numerator: n, denominator: d };
}

/**
 * 界面展示用分子/分母（优先用户保存的 numeratorInput / denominatorInput）。
 * 空输入、缺失或非数字值保留为 null；零/负数原样展示供校验提示，不回填 1。
 */
export function resolveMaterialConversionDisplayPair(row: MaterialUnit): {
  numerator: number | null;
  denominator: number | null;
} {
  const numIn = pickInputNumber(row, 'numeratorInput', 'numerator_input');
  const denIn = pickInputNumber(row, 'denominatorInput', 'denominator_input');
  return {
    numerator: numIn === undefined ? finiteNumberOrNull(row.numerator) : finiteNumberOrNull(numIn),
    denominator: denIn === undefined ? finiteNumberOrNull(row.denominator) : finiteNumberOrNull(denIn),
  };
}

export function getMaterialConversionInvalidParts(row: MaterialUnit): {
  numerator: boolean;
  denominator: boolean;
} {
  if (normalizeMaterialConversionType(row.conversionType) !== CONVERSION_TYPE_FIXED) {
    return { numerator: false, denominator: false };
  }
  const display = resolveMaterialConversionDisplayPair(row);
  return {
    numerator: !isPositiveFiniteNumber(display.numerator),
    denominator: !isPositiveFiniteNumber(display.denominator),
  };
}

export function findInvalidMaterialUnitConversionRows(units: MaterialUnit[] | undefined): Array<{
  index: number;
  row: MaterialUnit;
  parts: { numerator: boolean; denominator: boolean };
}> {
  return (units ?? [])
    .map((row, index) => ({ index, row, parts: getMaterialConversionInvalidParts(row) }))
    .filter((item) => item.parts.numerator || item.parts.denominator);
}

function formatConversionCoefficient(numerator: number, denominator: number): string {
  const value = numerator / denominator;
  if (Number.isInteger(value)) return String(value);
  if (denominator === 1) return formatPositiveNumber(numerator);
  return `${formatPositiveNumber(numerator)}/${formatPositiveNumber(denominator)}`;
}

/** 固定换算双向预览系数；非法比例返回 null，不显示猜测值 */
export function buildMaterialConversionPreviewValues(row: MaterialUnit): {
  forward: string;
  reverse: string;
} | null {
  const invalid = getMaterialConversionInvalidParts(row);
  if (invalid.numerator || invalid.denominator) return null;
  const display = resolveMaterialConversionDisplayPair(row);
  const numerator = display.numerator as number;
  const denominator = display.denominator as number;
  return {
    forward: formatConversionCoefficient(numerator, denominator),
    reverse: formatConversionCoefficient(denominator, numerator),
  };
}

function shouldPersistConversionInput(displayNum: number, displayDen: number, intNum: number, intDen: number): boolean {
  return (
    displayNum !== intNum ||
    displayDen !== intDen ||
    !Number.isInteger(displayNum) ||
    !Number.isInteger(displayDen)
  );
}

/** 提交前：整数比写入 numerator/denominator，小数展示写入 *Input；非法输入原样保留供服务端拒绝 */
export function prepareMaterialUnitConversionForSubmit(row: MaterialUnit): MaterialUnit {
  if (normalizeMaterialConversionType(row.conversionType) !== CONVERSION_TYPE_FIXED) {
    const {
      numerator,
      denominator,
      numeratorInput,
      denominatorInput,
      ...rest
    } = row;
    return rest as MaterialUnit;
  }
  const display = resolveMaterialConversionDisplayPair(row);
  const pair = rationalizeMaterialConversionPair(display.numerator, display.denominator);
  if (!pair) {
    const invalidRow: MaterialUnit = {
      ...row,
      numeratorInput: display.numerator,
      denominatorInput: display.denominator,
    };
    dropLegacyConversionInputKeys(invalidRow);
    return invalidRow;
  }
  const next: MaterialUnit = {
    ...row,
    numerator: pair.numerator,
    denominator: pair.denominator,
  };
  dropLegacyConversionInputKeys(next);
  if (shouldPersistConversionInput(display.numerator as number, display.denominator as number, pair.numerator, pair.denominator)) {
    next.numeratorInput = display.numerator;
    next.denominatorInput = display.denominator;
  } else {
    delete next.numeratorInput;
    delete next.denominatorInput;
  }
  return next;
}

/** 编辑态：同步展示字段与整数比；非法比例只保留输入供校验，不改写为 1/1 */
export function syncMaterialUnitConversionFromDisplay(
  row: MaterialUnit,
  displayNumerator: number | null,
  displayDenominator: number | null,
): MaterialUnit {
  const pair = rationalizeMaterialConversionPair(displayNumerator, displayDenominator);
  if (!pair) {
    const invalidRow: MaterialUnit = {
      ...row,
      numeratorInput: displayNumerator,
      denominatorInput: displayDenominator,
    };
    dropLegacyConversionInputKeys(invalidRow);
    return invalidRow;
  }
  const next: MaterialUnit = { ...row, numerator: pair.numerator, denominator: pair.denominator };
  dropLegacyConversionInputKeys(next);
  if (shouldPersistConversionInput(displayNumerator as number, displayDenominator as number, pair.numerator, pair.denominator)) {
    next.numeratorInput = displayNumerator;
    next.denominatorInput = displayDenominator;
  } else {
    delete next.numeratorInput;
    delete next.denominatorInput;
  }
  return next;
}

export function normalizeMaterialUnitsForSubmit(units: MaterialUnit[] | undefined): MaterialUnit[] {
  if (!units?.length) return units ?? [];
  return units.map(prepareMaterialUnitConversionForSubmit);
}

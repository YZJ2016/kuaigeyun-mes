import type { Material, MaterialUnit, MaterialUnits } from '../apps/master-data/types/material';
import { isFloatingMaterialUnit } from '../apps/master-data/utils/materialConversionType';

export type MaterialScenario = 'purchase' | 'sale' | 'production' | 'inventory';

type MaterialUnitLike = Pick<Material, 'baseUnit' | 'units'> & {
  base_unit?: string;
  inventoryUnit?: string;
  inventory_unit?: string;
  units?: MaterialUnits | string | null;
};

const PERSISTED_SCENARIO_KEYS: Array<'production' | 'inventory'> = ['production', 'inventory'];

function readBaseUnit(material?: MaterialUnitLike | null): string {
  return String(material?.baseUnit ?? material?.base_unit ?? '').trim();
}

/** 解析物料 units JSON（含历史字符串/纯数组结构） */
export function parseMaterialUnitsConfig(raw: unknown): MaterialUnits | undefined {
  if (raw == null) return undefined;
  if (typeof raw === 'string') {
    const text = raw.trim();
    if (!text) return undefined;
    try {
      return parseMaterialUnitsConfig(JSON.parse(text));
    } catch {
      return undefined;
    }
  }
  if (Array.isArray(raw)) {
    return { units: raw as MaterialUnit[], scenarios: {} };
  }
  if (typeof raw !== 'object') return undefined;
  const obj = raw as Record<string, unknown>;
  const list = Array.isArray(obj.units) ? (obj.units as MaterialUnit[]) : [];
  const scenariosRaw = obj.scenarios;
  const scenarios =
    scenariosRaw && typeof scenariosRaw === 'object' && !Array.isArray(scenariosRaw)
      ? (scenariosRaw as NonNullable<MaterialUnits['scenarios']>)
      : {};
  return { units: list, scenarios };
}

function collectAllowedUnits(baseUnit: string, unitsCfg?: MaterialUnits): Set<string> {
  const allowed = new Set<string>();
  if (baseUnit) allowed.add(baseUnit);
  for (const row of unitsCfg?.units ?? []) {
    const name = String(row?.unit ?? '').trim();
    if (name) allowed.add(name);
  }
  return allowed;
}

/**
 * 裁掉已不在「基础单位+辅助单位」集合中的场景映射。
 * 无辅助单位时场景区会隐藏，须清空残留的 production；purchase/sale 不再作为可持久化场景单位。
 */
export function pruneMaterialScenarioUnits(
  baseUnit: string,
  unitsCfg?: MaterialUnits | null,
): NonNullable<MaterialUnits['scenarios']> {
  const aux = unitsCfg?.units ?? [];
  if (aux.length === 0) return {};
  const allowed = collectAllowedUnits(String(baseUnit ?? '').trim(), unitsCfg ?? undefined);
  const next: NonNullable<MaterialUnits['scenarios']> = {};
  const scenarios = unitsCfg?.scenarios ?? {};
  for (const key of PERSISTED_SCENARIO_KEYS) {
    const raw = scenarios[key];
    if (raw == null) continue;
    const unit = String(raw).trim();
    if (unit && allowed.has(unit)) next[key] = unit;
  }
  return next;
}

export function resolveMaterialScenarioUnit(
  material: MaterialUnitLike | null | undefined,
  scenario: MaterialScenario,
): string {
  const baseUnit = readBaseUnit(material);
  if (scenario === 'inventory') {
    const invField = String(material?.inventoryUnit ?? material?.inventory_unit ?? '').trim();
    if (invField) return invField;
    const unitsCfg = parseMaterialUnitsConfig(material?.units);
    const mappedInv = unitsCfg?.scenarios?.inventory;
    if (mappedInv != null && String(mappedInv).trim()) {
      const unit = String(mappedInv).trim();
      const allowed = collectAllowedUnits(baseUnit, unitsCfg);
      if (allowed.has(unit)) return unit;
    }
    return baseUnit;
  }
  if (scenario === 'purchase' || scenario === 'sale') {
    return baseUnit;
  }

  const unitsCfg = parseMaterialUnitsConfig(material?.units);
  const mapped = unitsCfg?.scenarios?.[scenario];
  if (mapped != null && String(mapped).trim()) {
    const unit = String(mapped).trim();
    const aux = unitsCfg?.units ?? [];
    // 无辅助单位时场景映射 UI 不可见，残留 production 不得覆盖基础单位
    if (aux.length === 0) return baseUnit;
    const allowed = collectAllowedUnits(baseUnit, unitsCfg);
    if (allowed.has(unit)) return unit;
    return baseUnit;
  }
  return baseUnit;
}

type ScaledDecimal = { negative: boolean; digits: bigint; scale: number };

type FixedUnitRatio = { numerator: number; denominator: number };

function numberToScaledDecimal(value: number): ScaledDecimal | null {
  if (!Number.isFinite(value)) return null;
  if (value === 0) return { negative: false, digits: 0n, scale: 0 };
  const negative = value < 0;
  const raw = String(Math.abs(value)).toLowerCase();
  let mantissa = raw;
  let exp = 0;
  const expIndex = raw.indexOf('e');
  if (expIndex >= 0) {
    mantissa = raw.slice(0, expIndex);
    exp = Number(raw.slice(expIndex + 1));
    if (!Number.isFinite(exp)) return null;
  }
  const [whole, frac = ''] = mantissa.split('.');
  const digitsText = `${whole}${frac}`;
  if (!/^\d+$/.test(digitsText)) return null;
  let scale = frac.length - exp;
  let digits = BigInt(digitsText);
  if (scale < 0) {
    digits *= 10n ** BigInt(-scale);
    scale = 0;
  }
  return { negative, digits, scale };
}

function gcdBig(a: bigint, b: bigint): bigint {
  let x = a < 0n ? -a : a;
  let y = b < 0n ? -b : b;
  while (y !== 0n) {
    const next = x % y;
    x = y;
    y = next;
  }
  return x || 1n;
}

function incrementDecimalText(whole: bigint, frac: string): string {
  const digits = `${whole.toString()}${frac}`;
  const bumped = (BigInt(digits) + 1n).toString().padStart(digits.length, '0');
  if (!frac) return bumped;
  const wholeLength = bumped.length - frac.length;
  return `${bumped.slice(0, wholeLength)}.${bumped.slice(wholeLength)}`;
}

/** 有理数写成十进制再转 number。能除尽则不舍入；循环小数在第 20 位后按余数进位。 */
function rationalToNumber(numer: bigint, denom: bigint): number | null {
  if (denom === 0n) return null;
  const negative = (numer < 0n) !== (denom < 0n);
  let n = numer < 0n ? -numer : numer;
  let d = denom < 0n ? -denom : denom;
  const g = gcdBig(n, d);
  n /= g;
  d /= g;
  const whole = n / d;
  let rem = n % d;
  if (rem === 0n) {
    return Number(`${negative ? '-' : ''}${whole.toString()}`);
  }
  let frac = '';
  while (rem !== 0n && frac.length < 20) {
    rem *= 10n;
    frac += (rem / d).toString();
    rem %= d;
  }
  let text = `${whole.toString()}.${frac}`;
  if (rem !== 0n) {
    rem *= 10n;
    if (rem / d >= 5n) {
      text = incrementDecimalText(whole, frac);
    }
  }
  return Number(`${negative ? '-' : ''}${text}`);
}

function scaledProduct(parts: ScaledDecimal[]): { negative: boolean; digits: bigint; scale: number } {
  let digits = 1n;
  let scale = 0;
  let negative = false;
  for (const part of parts) {
    digits *= part.digits;
    scale += part.scale;
    negative = negative !== part.negative;
  }
  return { negative, digits, scale };
}

/** quantity * numerator / denominator，用分子分母的十进制整数乘除，不先做成浮点因子。 */
export function multiplyByUnitRatio(
  quantity: number,
  numerator: number,
  denominator: number,
): number | null {
  const qty = numberToScaledDecimal(quantity);
  const num = numberToScaledDecimal(numerator);
  const den = numberToScaledDecimal(denominator);
  if (!qty || !num || !den || num.digits <= 0n || den.digits <= 0n) return null;
  const left = scaledProduct([qty, num]);
  let numer = left.digits;
  let denom = den.digits;
  let scale = left.scale - den.scale;
  if (scale > 0) {
    denom *= 10n ** BigInt(scale);
  } else if (scale < 0) {
    numer *= 10n ** BigInt(-scale);
  }
  const value = rationalToNumber(left.negative ? -numer : numer, denom);
  return value;
}

function resolveFixedUnitRatio(
  material: MaterialUnitLike | null | undefined,
  unitName?: string | null,
): FixedUnitRatio | null | 'identity' {
  const target = String(unitName ?? '').trim();
  const baseUnit = readBaseUnit(material);
  if (!target || !baseUnit || target === baseUnit) return 'identity';

  const unitsCfg = parseMaterialUnitsConfig(material?.units);
  const matched = (unitsCfg?.units ?? []).find((u) => String(u.unit ?? '').trim() === target);
  if (!matched) return 'identity';
  if (isFloatingMaterialUnit(matched)) return null;

  const numerator = Number(matched.numerator ?? 1);
  const denominator = Number(matched.denominator ?? 1);
  if (!Number.isFinite(numerator) || !Number.isFinite(denominator) || numerator <= 0 || denominator <= 0) {
    return null;
  }
  return { numerator, denominator };
}

export function resolveUnitToBaseFactor(
  material: MaterialUnitLike | null | undefined,
  unitName?: string | null,
  lineConversionRate?: number | null,
): number | null {
  if (lineConversionRate != null) {
    const rate = Number(lineConversionRate);
    if (Number.isFinite(rate) && rate > 0) return rate;
  }

  const ratio = resolveFixedUnitRatio(material, unitName);
  if (ratio === 'identity') return 1;
  if (ratio == null) return null;
  return multiplyByUnitRatio(1, ratio.numerator, ratio.denominator);
}

export function convertToBaseQuantity(
  material: MaterialUnitLike | null | undefined,
  quantity: number,
  fromUnit?: string | null,
): number {
  const qty = Number(quantity);
  if (!Number.isFinite(qty) || qty <= 0) return qty;
  const unitName = fromUnit ?? resolveMaterialScenarioUnit(material, 'production');
  const ratio = resolveFixedUnitRatio(material, unitName);
  if (ratio === 'identity') return qty;
  if (ratio == null) return qty;
  const converted = multiplyByUnitRatio(qty, ratio.numerator, ratio.denominator);
  return converted == null ? qty : converted;
}

export function convertFromBaseQuantity(
  material: MaterialUnitLike | null | undefined,
  baseQuantity: number,
  toUnit?: string | null,
): number {
  const qty = Number(baseQuantity);
  if (!Number.isFinite(qty) || qty <= 0) return qty;
  const unitName = toUnit ?? resolveMaterialScenarioUnit(material, 'production');
  const baseUnit = readBaseUnit(material);
  if (!unitName || unitName === baseUnit) return qty;
  const ratio = resolveFixedUnitRatio(material, unitName);
  if (ratio === 'identity') return qty;
  if (ratio == null) return qty;
  const converted = multiplyByUnitRatio(qty, ratio.denominator, ratio.numerator);
  return converted == null ? qty : converted;
}

/** 切换业务单位时重算数量：一次有理数乘除，不经过浮点中间因子。 */
export function convertQuantityBetweenUnits(
  material: MaterialUnitLike | null | undefined,
  quantity: number,
  fromUnit?: string | null,
  toUnit?: string | null,
): number {
  const qty = Number(quantity);
  if (!Number.isFinite(qty)) return qty;
  const from = String(fromUnit ?? '').trim();
  const to = String(toUnit ?? '').trim();
  if (!from || !to || from === to) return qty;
  if (qty <= 0) return qty;
  const fromRatio = resolveFixedUnitRatio(material, from);
  const toRatio = resolveFixedUnitRatio(material, to);
  if (fromRatio == null) return convertFromBaseQuantity(material, qty, to);
  if (toRatio == null || toRatio === 'identity') {
    if (fromRatio === 'identity') return qty;
    const converted = multiplyByUnitRatio(qty, fromRatio.numerator, fromRatio.denominator);
    return converted == null ? qty : converted;
  }
  if (fromRatio === 'identity') {
    const converted = multiplyByUnitRatio(qty, toRatio.denominator, toRatio.numerator);
    return converted == null ? qty : converted;
  }
  const converted = multiplyByUnitRatio(
    qty,
    fromRatio.numerator * toRatio.denominator,
    fromRatio.denominator * toRatio.numerator,
  );
  return converted == null ? qty : converted;
}

export function usesProductionDisplayUnit(record: {
  product_unit?: string;
  productUnit?: string;
  base_unit?: string;
  baseUnit?: string;
}): boolean {
  const productUnit = String(record.product_unit ?? record.productUnit ?? '').trim();
  const baseUnit = String(record.base_unit ?? record.baseUnit ?? '').trim();
  return Boolean(productUnit && baseUnit && productUnit !== baseUnit);
}

export function productionFactorFromWorkOrder(record: {
  unit_to_base_factor?: number;
  unitToBaseFactor?: number;
}): number {
  const factor = Number(record.unit_to_base_factor ?? record.unitToBaseFactor);
  return Number.isFinite(factor) && factor > 0 ? factor : 1;
}

export function convertProductionInputToBaseQty(
  quantity: number,
  ctx: {
    unit_to_base_factor?: number;
    unitToBaseFactor?: number;
    product_unit?: string;
    productUnit?: string;
    base_unit?: string;
    baseUnit?: string;
  },
): number {
  const qty = Number(quantity);
  if (!Number.isFinite(qty)) return qty;
  if (!usesProductionDisplayUnit(ctx)) return qty;
  return qty * productionFactorFromWorkOrder(ctx);
}

export function convertBaseQtyToProductionDisplay(
  baseQuantity: number,
  ctx: {
    unit_to_base_factor?: number;
    unitToBaseFactor?: number;
    product_unit?: string;
    productUnit?: string;
    base_unit?: string;
    baseUnit?: string;
  },
): number {
  const qty = Number(baseQuantity);
  if (!Number.isFinite(qty)) return qty;
  if (!usesProductionDisplayUnit(ctx)) return qty;
  const factor = productionFactorFromWorkOrder(ctx);
  return qty / factor;
}

/** 工单表单录入：与列表展示同一口径，并归一化为有限 number（避免 1.6E+2 等科学计数法串） */
export function resolveWorkOrderFormQuantity(
  record: Parameters<typeof formatWorkOrderDisplayQuantity>[0] & {
    quantity?: number | string;
    unit_to_base_factor?: number;
    unitToBaseFactor?: number;
  },
  qtyField: Parameters<typeof formatWorkOrderDisplayQuantity>[1] = 'quantity',
  material?: MaterialUnitLike | null,
): number | undefined {
  if (qtyField === 'quantity' && material) {
    const converted = convertFromBaseQuantity(material, Number(record.quantity) || 0);
    if (Number.isFinite(converted)) return converted;
  }

  if (qtyField !== 'quantity') {
    const { value } = formatWorkOrderDisplayQuantity(record, qtyField);
    return Number.isFinite(value) ? value : undefined;
  }

  const displayRaw =
    (record as { display_quantity?: number | string; displayQuantity?: number | string })
      .display_quantity ??
    (record as { display_quantity?: number | string; displayQuantity?: number | string })
      .displayQuantity;
  if (displayRaw != null && displayRaw !== '') {
    const display = Number(displayRaw);
    if (Number.isFinite(display)) return display;
  }

  const converted = convertBaseQtyToProductionDisplay(Number(record.quantity) || 0, record);
  return Number.isFinite(converted) ? converted : undefined;
}

export function formatWorkOrderDisplayQuantity(
  record: {
    quantity?: number;
    display_quantity?: number;
    displayQuantity?: number;
    product_unit?: string;
    productUnit?: string;
    base_unit?: string;
    baseUnit?: string;
  },
  qtyField: 'quantity' | 'split_remaining_quantity' | 'completed_quantity' = 'quantity',
): { value: number; unit: string } {
  const productUnit = String(record.product_unit ?? record.productUnit ?? '').trim();
  const baseUnit = String(record.base_unit ?? record.baseUnit ?? '').trim();
  const useProduction = Boolean(productUnit && baseUnit && productUnit !== baseUnit);

  if (qtyField === 'quantity') {
    const display = Number(record.display_quantity ?? record.displayQuantity);
    if (useProduction && Number.isFinite(display)) {
      return { value: display, unit: productUnit };
    }
  }
  if (qtyField === 'split_remaining_quantity') {
    const display = Number(
      (record as Record<string, unknown>).display_split_remaining_quantity ??
        (record as Record<string, unknown>).displaySplitRemainingQuantity,
    );
    if (useProduction && Number.isFinite(display)) {
      return { value: display, unit: productUnit };
    }
  }

  const raw = Number((record as Record<string, unknown>)[qtyField]);
  const unit = useProduction ? productUnit : baseUnit;
  return {
    value: Number.isFinite(raw) ? raw : NaN,
    unit,
  };
}

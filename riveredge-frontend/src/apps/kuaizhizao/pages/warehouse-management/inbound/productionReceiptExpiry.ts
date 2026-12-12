import type { Dayjs } from 'dayjs';

import { coerceFormDate, toApiDateString } from '../../../../../utils/formDate';

/**
 * 成品/半成品入库行有效期计算。
 *
 * 后端唯一真源：MaterialBatchService.resolve_batch_expiry_date。
 * 只有物料启用保质期管理且天数 >= 1 时，有效期 = 生产日期 + 保质期天数；
 * 显式有效期优先。表单空白提交为 undefined（JSON 中缺省），不是持久化的手工空值覆盖。
 */
export function resolveMaterialShelfLifeDays(material: unknown): number | undefined {
  if (!material || typeof material !== 'object') return undefined;
  const row = material as {
    shelfLifeManaged?: unknown;
    shelf_life_managed?: unknown;
    shelfLifeDays?: unknown;
    shelf_life_days?: unknown;
  };
  const managed = Boolean(row.shelfLifeManaged ?? row.shelf_life_managed);
  if (!managed) return undefined;
  const rawDays = row.shelfLifeDays ?? row.shelf_life_days;
  const days =
    typeof rawDays === 'number'
      ? rawDays
      : typeof rawDays === 'string' && rawDays.trim()
        ? Number(rawDays)
        : NaN;
  if (!Number.isFinite(days) || days < 1) return undefined;
  return Math.floor(days);
}

/** 与后端一致：生产日期 + 保质期天数（不额外减一天）。 */
export function calculateProductionReceiptExpiryDate(
  productionDate: unknown,
  material: unknown,
): Dayjs | undefined {
  const days = resolveMaterialShelfLifeDays(material);
  const production = coerceFormDate(productionDate);
  if (!days || !production) return undefined;
  return production.add(days, 'day');
}

/** 生产日期变化时的行有效期：手改过的不动；未手改的按物料保质期重算，不能算则清空自动值。 */
export function resolveExpiryAfterProductionDateChange(params: {
  productionDate: unknown;
  currentExpiryDate: unknown;
  expiryDateManual: unknown;
  material: unknown;
}): Dayjs | undefined {
  if (params.expiryDateManual) {
    return coerceFormDate(params.currentExpiryDate) ?? undefined;
  }
  return calculateProductionReceiptExpiryDate(params.productionDate, params.material);
}

function sameBusinessDate(left: unknown, right: unknown): boolean {
  const a = toApiDateString(left);
  const b = toApiDateString(right);
  return !!a && !!b && a === b;
}

/**
 * 编辑重开后的手改推断。后端只保存日期结果，不保存“是否手改”标记；
 * 因此仅在当前有效期仍等于按当前生产日期算出的自动值时视为未手改，其余非空值都按手改保护。
 */
export function inferProductionReceiptExpiryManual(params: {
  productionDate: unknown;
  expiryDate: unknown;
  material: unknown;
}): boolean {
  const expiry = coerceFormDate(params.expiryDate);
  if (!expiry) return false;
  const auto = calculateProductionReceiptExpiryDate(params.productionDate, params.material);
  if (!auto) return true;
  return !sameBusinessDate(expiry, auto);
}

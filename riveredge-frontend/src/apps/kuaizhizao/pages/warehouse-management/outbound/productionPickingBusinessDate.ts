import type { Dayjs } from 'dayjs';
import { coerceFormDate, toApiDateString } from '../../../../../utils/formDate';

/** 领料业务日表单回显：DateField 只保留用户所见日历日。 */
export function coerceProductionPickingBusinessDate(value: unknown): Dayjs | null {
  const parsed = coerceFormDate(value);
  return parsed?.isValid() ? parsed.startOf('day') : null;
}

/** 领料业务日 API 值；空值返回 undefined，绝不以前端当前日期代填。 */
export function productionPickingBusinessDateString(value: unknown): string | undefined {
  return toApiDateString(value);
}

/** 创建/取单提交：只在用户选择了业务日时携带 picking_date。 */
export function productionPickingBusinessDatePayload(
  value: unknown,
): { picking_date?: string } {
  const pickingDate = productionPickingBusinessDateString(value);
  return pickingDate ? { picking_date: pickingDate } : {};
}

/** 编辑提交：已有值被用户清空时显式传 null；原本为空且不选择时仍不携带。 */
export function productionPickingBusinessDateUpdatePayload(
  value: unknown,
  options?: { clearWhenEmpty?: boolean },
): { picking_date?: string | null } {
  const pickingDate = productionPickingBusinessDateString(value);
  if (pickingDate) return { picking_date: pickingDate };
  return options?.clearWhenEmpty ? { picking_date: null } : {};
}

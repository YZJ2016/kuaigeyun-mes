import {
  allocateAmountByWeights,
  roundBusinessAmount,
} from '../../../utils/documentLineAmounts';

type AllocationRow = Record<string, unknown>;

type AllocationGroup = {
  rowIndexes: number[];
  weight: number;
  cap: number;
};

function positiveNumber(value: unknown): number {
  const num = Number(value);
  return Number.isFinite(num) && num > 0 ? num : 0;
}

function resolveStableLineWeight(row: AllocationRow): number {
  return (
    positiveNumber(row.allocationWeight)
    || positiveNumber(row.sourceLineAmount)
    || positiveNumber(row.lineAmount)
    || positiveNumber(row.amount)
    || positiveNumber(row.requestAmount)
  );
}

function allocationGroupKey(row: AllocationRow, index: number): string {
  const sourceType = String(row.sourceType || '').trim();
  const sourceId = Number(row.sourceId ?? 0);
  if (sourceType && sourceId > 0) {
    return `${sourceType}:${sourceId}`;
  }
  return `row:${index}`;
}

/**
 * 预付付款申请：表头申请额回分明细。
 *
 * maxRequestAmount 是采购订单级剩余可请款额度；同一订单多行会重复携带同一个值，
 * 不能当作单行独立上限。先按订单组做上限约束分摊，再在组内按当前行金额权重分摊，
 * allocateAmountByWeights 的末行尾差保证合计守恒。
 */
export function applyHeaderAmountToPrepaymentLines(
  headerAmount: number,
  rows: AllocationRow[],
): AllocationRow[] {
  if (!rows.length) {
    return rows;
  }

  const groups = new Map<string, AllocationGroup>();
  const rowWeights = rows.map((row) => resolveStableLineWeight(row));
  rows.forEach((row, index) => {
    const key = allocationGroupKey(row, index);
    const existing = groups.get(key) ?? {
      rowIndexes: [],
      weight: 0,
      cap: 0,
    };
    existing.rowIndexes.push(index);
    existing.weight += rowWeights[index];
    const rowCap = positiveNumber(row.maxRequestAmount);
    if (rowCap > existing.cap) {
      existing.cap = rowCap;
    }
    groups.set(key, existing);
  });

  const groupList = [...groups.values()].map((group) => {
    const firstRow = rows[group.rowIndexes[0]] ?? {};
    const cap = group.cap > 0 ? roundBusinessAmount(group.cap) : Number.POSITIVE_INFINITY;
    const fallbackWeight =
      positiveNumber(group.weight)
      || positiveNumber(firstRow.sourceOrderAmount)
      || (Number.isFinite(cap) ? cap : 0)
      || 1;
    return { ...group, weight: fallbackWeight, cap };
  });

  const total = roundBusinessAmount(headerAmount);
  const groupAmounts = groupList.map(() => 0);
  let remaining = total;

  // 订单组上限不足时，余额继续分给仍有额度余量的订单组。
  for (
    let iteration = 0;
    iteration <= groupList.length + 1 && remaining > 0.000001;
    iteration += 1
  ) {
    const active = groupList
      .map((_, index) => index)
      .filter((index) => groupList[index].cap - groupAmounts[index] > 0.000001);
    if (!active.length) {
      break;
    }
    const shares = allocateAmountByWeights(
      remaining,
      active.map((index) => groupList[index].weight),
    );
    let progressed = false;
    active.forEach((groupIndex, activeIndex) => {
      const room = groupList[groupIndex].cap - groupAmounts[groupIndex];
      const take = roundBusinessAmount(Math.min(shares[activeIndex] ?? 0, room));
      if (take <= 0) {
        return;
      }
      groupAmounts[groupIndex] = roundBusinessAmount(groupAmounts[groupIndex] + take);
      remaining = roundBusinessAmount(remaining - take);
      progressed = true;
    });
    if (!progressed) {
      break;
    }
  }

  // 输入额超过全部订单剩余额度时没有合法分配。仍保留输入合计并放到最后一组，
  // 由行合计/后端订单余额校验明确拒绝，不能静默丢尾差。
  if (remaining > 0.000001) {
    const lastGroupIndex = groupAmounts.length - 1;
    groupAmounts[lastGroupIndex] = roundBusinessAmount(groupAmounts[lastGroupIndex] + remaining);
  }

  const parts = rows.map(() => 0);
  groupList.forEach((group, groupIndex) => {
    const groupTotal = groupAmounts[groupIndex];
    if (groupTotal <= 0) {
      return;
    }
    const lineWeights = group.rowIndexes.map((rowIndex) => {
      const weight = rowWeights[rowIndex];
      return weight > 0 ? weight : 1;
    });
    const lineAmounts = allocateAmountByWeights(groupTotal, lineWeights);
    group.rowIndexes.forEach((rowIndex, lineIndex) => {
      parts[rowIndex] = lineAmounts[lineIndex] ?? 0;
    });
  });

  return rows.map((row, index) => ({
    ...row,
    ...(rowWeights[index] > 0 && !(positiveNumber(row.allocationWeight) > 0)
      ? { allocationWeight: rowWeights[index] }
      : {}),
    requestAmount: parts[index],
  }));
}

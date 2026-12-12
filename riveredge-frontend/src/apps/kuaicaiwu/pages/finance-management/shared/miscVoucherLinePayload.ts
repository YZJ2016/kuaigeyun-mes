export type MiscVoucherLinePayloadRow = {
  category_code?: string;
  amount?: number;
  description?: string;
  payee_id?: number;
  payee_name?: string;
};

export type MiscVoucherLinePayload = {
  category_code?: string;
  amount?: number;
  description?: string;
  payee_id?: number;
  payee_name?: string;
};

type BuildOptions = {
  employeeAdvance: boolean;
  headerPayeeId?: number;
  resolvePayeeName: (payeeId?: number) => string | undefined;
};

function positivePayeeId(value: unknown): number | undefined {
  const id = Number(value ?? 0);
  return Number.isFinite(id) && id > 0 ? id : undefined;
}

/**
 * 其他费用支出明细提交载荷。
 *
 * 领款人的持久化真源在行上。编辑或从支出申请加载时，行内已有领款人必须保留；
 * 只有空白行才使用表头当前选择的垫付人补齐，避免保存重开把不同行领款人压成同一人。
 */
export function buildMiscVoucherLinePayloads(
  rows: MiscVoucherLinePayloadRow[],
  options: BuildOptions,
): MiscVoucherLinePayload[] {
  return rows
    .filter((line) => line.category_code && line.amount != null && Number(line.amount) > 0)
    .map((line) => {
      const base: MiscVoucherLinePayload = {
        category_code: line.category_code,
        amount: line.amount,
        description: line.description,
      };
      if (!options.employeeAdvance) {
        return base;
      }

      const existingPayeeId = positivePayeeId(line.payee_id);
      const payeeId = existingPayeeId ?? positivePayeeId(options.headerPayeeId);
      const existingName = String(line.payee_name ?? '').trim();
      const payeeName = existingPayeeId
        ? existingName || options.resolvePayeeName(existingPayeeId)
        : options.resolvePayeeName(payeeId);
      return {
        ...base,
        payee_id: payeeId,
        payee_name: payeeName,
      };
    });
}

export function miscVoucherLinesMissingPayee(lines: MiscVoucherLinePayload[]): boolean {
  return lines.some((line) => !line.payee_id || !String(line.payee_name ?? '').trim());
}

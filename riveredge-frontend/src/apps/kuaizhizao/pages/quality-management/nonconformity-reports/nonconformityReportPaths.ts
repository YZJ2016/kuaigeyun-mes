export const NONCONFORMITY_REPORT_LIST_PATH =
  '/apps/kuaizhizao/quality-management/nonconformity-reports';

/** 从别的单据（如外审）开出不符合报告时的灌单来源 */
export type NcSourceSeed = {
  sourceType: string;
  sourceId: number;
  sourceCode?: string;
};

export const nonconformityReportCreatePath = (seed?: NcSourceSeed | null) => {
  if (!seed) return `${NONCONFORMITY_REPORT_LIST_PATH}/new`;
  const params = new URLSearchParams({
    sourceType: seed.sourceType,
    sourceId: String(seed.sourceId),
  });
  if (seed.sourceCode) params.set('sourceCode', seed.sourceCode);
  return `${NONCONFORMITY_REPORT_LIST_PATH}/new?${params.toString()}`;
};

export const nonconformityReportEditPath = (id: number) =>
  `${NONCONFORMITY_REPORT_LIST_PATH}/${Number(id)}/edit`;

/** 新建页签按地址栏还原灌单来源；参数不全视为空白新建 */
export function parseNcSourceSeed(search: string): NcSourceSeed | null {
  const params = new URLSearchParams(search);
  const sourceType = params.get('sourceType');
  const sourceId = Number(params.get('sourceId'));
  if (!sourceType || !Number.isFinite(sourceId) || sourceId <= 0) return null;
  return {
    sourceType,
    sourceId,
    sourceCode: params.get('sourceCode') || undefined,
  };
}

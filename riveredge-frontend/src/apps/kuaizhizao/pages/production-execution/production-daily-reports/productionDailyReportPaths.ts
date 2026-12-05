export const PRODUCTION_DAILY_REPORT_LIST_PATH =
  '/apps/kuaizhizao/production-execution/production-daily-reports';

export const productionDailyReportCreatePath = () =>
  `${PRODUCTION_DAILY_REPORT_LIST_PATH}/new`;

/** 已提交的日报没有单独的详情路由，同一个地址按只读展示 */
export const productionDailyReportEditPath = (id: number) =>
  `${PRODUCTION_DAILY_REPORT_LIST_PATH}/${Number(id)}/edit`;

export const QUALITY_OBJECTIVE_LIST_PATH = '/apps/kuaizhizao/quality-management/quality-objectives';

export const qualityObjectiveCreatePath = () => `${QUALITY_OBJECTIVE_LIST_PATH}/new`;

export const qualityObjectiveEditPath = (id: number) =>
  `${QUALITY_OBJECTIVE_LIST_PATH}/${Number(id)}/edit`;

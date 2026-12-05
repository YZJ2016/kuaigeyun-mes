export const CORRECTIVE_ACTION_LIST_PATH =
  '/apps/kuaizhizao/quality-management/corrective-actions';

export const correctiveActionCreatePath = () => `${CORRECTIVE_ACTION_LIST_PATH}/new`;

export const correctiveActionEditPath = (id: number) =>
  `${CORRECTIVE_ACTION_LIST_PATH}/${Number(id)}/edit`;

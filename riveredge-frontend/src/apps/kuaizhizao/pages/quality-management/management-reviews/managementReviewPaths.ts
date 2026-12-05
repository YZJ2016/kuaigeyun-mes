export const MANAGEMENT_REVIEW_LIST_PATH = '/apps/kuaizhizao/quality-management/management-reviews';

export const managementReviewCreatePath = () => `${MANAGEMENT_REVIEW_LIST_PATH}/new`;

export const managementReviewEditPath = (id: number) =>
  `${MANAGEMENT_REVIEW_LIST_PATH}/${Number(id)}/edit`;

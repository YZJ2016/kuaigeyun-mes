export const BANK_ACCOUNT_LIST_PATH = '/apps/kuaicaiwu/finance-management/bank-accounts';

export const bankAccountCreatePath = () => `${BANK_ACCOUNT_LIST_PATH}/new`;

export const bankAccountEditPath = (id: number) =>
  `${BANK_ACCOUNT_LIST_PATH}/${Number(id)}/edit`;
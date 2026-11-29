import { kuaioaDelete, kuaioaGet, kuaioaList, kuaioaPost, kuaioaPut } from './kuaioaApi';

const BASE = '/apps/kuaioa/expenses';

export const listExpenseRequests = (params?: Record<string, unknown>) =>
  kuaioaList<Record<string, unknown>>(`${BASE}/requests`, params);

export const getExpenseRequest = (id: number) =>
  kuaioaGet<Record<string, unknown>>(`${BASE}/requests/${id}`);

export const createExpenseRequest = (data: Record<string, unknown>) =>
  kuaioaPost<Record<string, unknown>>(`${BASE}/requests`, data);

export const updateExpenseRequest = (id: number, data: Record<string, unknown>) =>
  kuaioaPut<Record<string, unknown>>(`${BASE}/requests/${id}`, data);

export const deleteExpenseRequest = (id: number) => kuaioaDelete(`${BASE}/requests/${id}`);

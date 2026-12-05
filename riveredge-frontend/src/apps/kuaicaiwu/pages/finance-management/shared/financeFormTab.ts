/**
 * 财务单据的页签表单：列表与表单是同一路由组件，这里集中放路径、页签识别，
 * 以及「取单弹窗确认 → 预览 → 新建页签」的交接。
 *
 * 交接用 location.state 携带预览结果，不进 documentFormDraftCache：预览体里的日期字符串
 * 会被草稿缓存反序列化成 dayjs，回填后表格与字符串截取会出错。页签 key 带 flow 与来源 id，
 * 同一单据的空白新建、不同来源的取单各占一个页签。
 */
import type { NavigateFunction } from 'react-router-dom';

const FINANCE_BASE = '/apps/kuaicaiwu/finance-management';

export const financeListPath = (route: string) => `${FINANCE_BASE}/${route}`;

export const financeCreatePath = (route: string) => `${financeListPath(route)}/new`;

export const financeEditPath = (route: string, id: number) =>
  `${financeListPath(route)}/${Number(id)}/edit`;

export const financeDetailPath = (route: string, id: number) =>
  `${financeListPath(route)}/${Number(id)}`;

export function matchFinanceFormRoute(pathname: string, route: string) {
  const listPath = financeListPath(route);
  const editMatch = pathname.match(new RegExp(`^${listPath}/(\\d+)/edit$`));
  const editRouteId = editMatch ? Number(editMatch[1]) : null;
  const isEditPage =
    editRouteId != null && Number.isFinite(editRouteId) && editRouteId > 0;
  const isCreatePage = pathname === `${listPath}/new`;
  return { isCreatePage, isEditPage, editRouteId, isFormPage: isCreatePage || isEditPage };
}

export type FinancePullDraft<TPreview = unknown> = {
  /** 取单来源类型（地址栏 flow），预览分支按它区分 */
  kind: string;
  sourceIds: number[];
  /** 取单预览接口的原样返回，新建页签由它算表单初值 */
  preview: TPreview;
  [extra: string]: unknown;
};

type FinancePullDraftState<TPreview> = { financePullDraft?: FinancePullDraft<TPreview> };

/** 地址栏带 flow 却没有预览结果（刷新后状态丢失、手工输入地址）时返回 null，由页面提示重新取单 */
export function readFinancePullDraft<TPreview>(state: unknown): FinancePullDraft<TPreview> | null {
  const draft = (state as FinancePullDraftState<TPreview> | null)?.financePullDraft;
  if (!draft || typeof draft !== 'object') return null;
  if (typeof draft.kind !== 'string' || !draft.kind) return null;
  if (!Array.isArray(draft.sourceIds) || !draft.sourceIds.length) return null;
  if (draft.preview == null || typeof draft.preview !== 'object') return null;
  return draft;
}

export function openFinancePullFormPage<TPreview>(
  navigate: NavigateFunction,
  route: string,
  draft: FinancePullDraft<TPreview>,
): void {
  const search = `?flow=${encodeURIComponent(draft.kind)}&ids=${draft.sourceIds.join(',')}`;
  navigate(`${financeCreatePath(route)}${search}`, { state: { financePullDraft: draft } });
}

/**
 * 表单页签保存后转到详情页签：用详情替换表单页签的历史记录并关掉它，
 * 详情页原有的「返回」（navigate(-1)）才会回到列表而不是已关闭的表单页。
 */
export function replaceFinanceFormTabWith(
  navigate: NavigateFunction,
  toPath: string,
  formTabKey: string,
): void {
  navigate(toPath, { replace: true, state: { closeTab: formTabKey } });
}

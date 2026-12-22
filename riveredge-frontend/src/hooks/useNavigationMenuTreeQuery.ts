/**
 * 导航菜单树（/core/menus/navigation-tree）统一查询 Hook。
 *
 * 侧边栏、工作台快捷入口、面包屑解析、各管理页等都消费同一份导航树。
 * 必须使用同一 queryKey，否则 React Query 视为不同 query，会在同一页面重复
 * 拉取 navigation-tree（侧栏一次、工作台又一次）。此处集中规范 queryKey 与
 * 查询参数，所有消费方复用，确保 staleTime 内命中同一缓存、只发一次请求。
 *
 * 失效仍可用前缀 [NAVIGATION_MENU_TREE_QUERY_KEY] 匹配（React Query 默认前缀匹配）。
 *
 * 注意：navigation-tree 为租户级全量启用菜单，RBAC 在前端 filter；queryKey
 * 不得含 permission_version，否则 /auth/me 回写版本时会丢缓存并二次拉取，APP 菜单闪空。
 */

import { useMemo } from 'react';
import { layoutShellQueryOptions } from '../config/reactQuery';
import { useQuery } from '@tanstack/react-query';
import type { TFunction } from 'i18next';
import { getNavigationMenuTree, type MenuTree } from '../services/menu';
import type { CurrentUser } from '../types/api';
import { translateAppMenuItemName, translateMenuName } from '../utils/menuTranslation';
import { useCurrentUser } from './useCurrentUser';
import { NAVIGATION_MENU_TREE_QUERY_KEY } from '../utils/navigationMenuInvalidation';

/** 与 clearSessionQueries / 各失效点共用，避免侧栏与工作台菜单缓存不一致 */
export { NAVIGATION_MENU_TREE_QUERY_KEY };

/** 规范的导航树 queryKey：按租户缓存；权限变更只重算前端过滤，不重拉树 */
export function buildNavigationMenuTreeQueryKey(
  user?: Pick<CurrentUser, 'tenant_id'> | null,
) {
  return [NAVIGATION_MENU_TREE_QUERY_KEY, user?.tenant_id ?? null] as const;
}

export interface UseNavigationMenuTreeQueryOptions {
  /** 额外的启用条件（与「已登录」做与运算） */
  enabled?: boolean;
}

/**
 * 统一的导航菜单树查询。所有消费方都应使用本 Hook（而非各自手写 useQuery），
 * 以共用同一 queryKey 与缓存，消除重复请求。
 */
export function useNavigationMenuTreeQuery(
  options: UseNavigationMenuTreeQueryOptions = {},
) {
  const { enabled = true } = options;
  const currentUser = useCurrentUser();

  const queryKey = useMemo(
    () => buildNavigationMenuTreeQueryKey(currentUser),
    [currentUser?.tenant_id],
  );

  return useQuery<MenuTree[]>({
    queryKey,
    queryFn: () => getNavigationMenuTree(),
    enabled: !!currentUser && enabled,
    ...layoutShellQueryOptions,
    staleTime: 5 * 60 * 1000,
  });
}

/**
 * 配置类页面（编号规则 / 自定义字段）左栏菜单树节点（19-59、19-63）。
 * 结构按已开启应用的菜单层级展开；叶子为可配置页面。
 */
export interface FeaturePageMenuTreeNode {
  key: string;
  /** 结构节点（菜单分组 / 菜单页）的已翻译显示名；叶子节点由消费方自行渲染 */
  menuName?: string;
  /** 叶子节点对应的页面 pageCode；结构节点为空 */
  pageCode?: string;
  children?: FeaturePageMenuTreeNode[];
}

export interface FeaturePageTreePageRef {
  pageCode: string;
  pagePath: string;
}

function normalizeFeaturePagePath(path?: string): string {
  return (path ?? '').replace(/\/+$/, '');
}

function resolveFeatureMenuNodeName(node: MenuTree, t: TFunction): string {
  const raw = typeof node.name === 'string' ? node.name : '';
  if (!raw) return '';
  const translated = translateAppMenuItemName(raw, node.path, t, node.children, node.meta);
  if (translated && !translated.includes('.menu')) return translated;
  const fallback = translateMenuName(raw, t, node.path);
  return fallback || translated || raw;
}

/**
 * 按导航菜单树组织功能页面：
 * - 菜单叶子节点只命中 1 个页面时，该节点直接作为页面叶子（key 为 `page:<pageCode>`）；
 * - 同一菜单路径命中多个页面时，菜单节点保留，页面作为其子叶子；
 * - 没有命中任何页面的菜单节点裁剪掉；
 * - 未命中任何菜单路径的页面放进返回值的 unmatchedPageCodes，由消费方兜底分组。
 */
export function buildFeaturePageMenuTree(
  menuTree: MenuTree[] | undefined,
  pages: FeaturePageTreePageRef[],
  t: TFunction,
): { nodes: FeaturePageMenuTreeNode[]; unmatchedPageCodes: string[] } {
  // 先收集全部菜单路径；页面优先精确命中菜单路径，未命中时挂到最长前缀菜单
  // （对应菜单项或同一分组下，不再堆在应用根上，19-61）。
  const menuPaths: string[] = [];
  const collectPaths = (nodes: MenuTree[]) => {
    for (const node of nodes) {
      const path = normalizeFeaturePagePath(node.path);
      if (path) menuPaths.push(path);
      if (node.children?.length) collectPaths(node.children);
    }
  };
  collectPaths(menuTree || []);
  // 长的在前，保证最长前缀优先
  menuPaths.sort((a, b) => b.length - a.length);

  const assignedByMenuPath = new Map<string, FeaturePageTreePageRef[]>();
  const matched = new Set<string>();
  for (const page of pages) {
    const pagePath = normalizeFeaturePagePath(page.pagePath);
    if (!pagePath) continue;
    const hit = menuPaths.find((mp) => pagePath === mp || pagePath.startsWith(`${mp}/`));
    if (!hit) continue;
    matched.add(page.pageCode);
    const list = assignedByMenuPath.get(hit);
    if (list) list.push(page);
    else assignedByMenuPath.set(hit, [page]);
  }

  const walk = (nodes: MenuTree[]): FeaturePageMenuTreeNode[] => {
    const out: FeaturePageMenuTreeNode[] = [];
    for (const node of nodes) {
      const childNodes = node.children?.length ? walk(node.children) : [];
      const path = normalizeFeaturePagePath(node.path);
      const hitPages = (path && assignedByMenuPath.get(path)) || [];
      const nodeKey = String(node.uuid || node.path || node.name || '');

      if (hitPages.length === 1 && childNodes.length === 0) {
        // 菜单叶子与页面一一对应：节点本身就是页面叶子
        out.push({
          key: `page:${hitPages[0].pageCode}`,
          pageCode: hitPages[0].pageCode,
        });
        continue;
      }

      const pageLeaves: FeaturePageMenuTreeNode[] = hitPages.map((page) => ({
        key: `page:${page.pageCode}`,
        pageCode: page.pageCode,
      }));

      const children = [...pageLeaves, ...childNodes];
      if (children.length === 0) continue;
      out.push({
        key: `menu:${nodeKey}`,
        menuName: resolveFeatureMenuNodeName(node, t),
        children,
      });
    }
    return out;
  };

  const nodes = walk(menuTree || []);
  const unmatchedPageCodes = pages
    .map((page) => page.pageCode)
    .filter((pageCode) => !matched.has(pageCode));
  return { nodes, unmatchedPageCodes };
}

/** 收集含子节点的树节点 key，供默认全部展开 */
export function collectTreeBranchKeys(
  nodes: readonly { key: React.Key; children?: readonly unknown[] }[],
): React.Key[] {
  const keys: React.Key[] = [];
  const walk = (items: readonly { key: React.Key; children?: readonly unknown[] }[]) => {
    for (const item of items) {
      if (item.children?.length) {
        keys.push(item.key);
        walk(item.children as readonly { key: React.Key; children?: readonly unknown[] }[]);
      }
    }
  };
  walk(nodes);
  return keys;
}

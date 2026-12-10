export type DataTabSaveRequest<T> =
  | {
      kind: 'with-function-grants';
      policies: T[];
      functionCodes: string[];
    }
  | {
      kind: 'policies';
      policies: T[];
    };

/**
 * 数据页签的一次保存。
 * 当前角色的数据策略尚未成功加载时，不组装替换请求。空列表在这时不能发出。
 * 加载成功之后，空列表仍是整表替换：库里本来就是空的，或用户加载后清空，都要发出。
 * 功能权限有未落库改动且这次加载已成功时，空列表和授权放在同一次请求里，不另发一次。
 */
export function dataTabSaveRequest<T>(params: {
  policies: T[];
  hasUnsavedFunctionGrants: boolean;
  functionCodes: string[];
  dataPoliciesLoaded: boolean;
}): DataTabSaveRequest<T> | null {
  if (!params.dataPoliciesLoaded) {
    return null;
  }
  if (params.hasUnsavedFunctionGrants) {
    return {
      kind: 'with-function-grants',
      policies: params.policies,
      functionCodes: params.functionCodes,
    };
  }
  return {
    kind: 'policies',
    policies: params.policies,
  };
}

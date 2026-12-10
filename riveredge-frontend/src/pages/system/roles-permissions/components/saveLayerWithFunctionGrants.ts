import { apiRequest } from '../../../../services/api';
import type {
  DataPermissionPolicy,
  FieldPermissionPolicy,
  RoleFunctionGrants,
} from '../../../../services/role';
import type { DataPolicySaveItem } from './dataPolicySave';

export type FieldPolicySaveItem = Pick<
  FieldPermissionPolicy,
  'resource' | 'field_name' | 'mask_level'
>;

export interface DataPoliciesWithFunctionGrantsResult {
  policies: DataPermissionPolicy[];
  function_grants: RoleFunctionGrants;
}

export interface FieldPoliciesWithFunctionGrantsResult {
  policies: FieldPermissionPolicy[];
  function_grants: RoleFunctionGrants;
}

/** 一次请求：功能授权与数据策略在同一后端事务中写入。 */
export async function saveDataPoliciesWithFunctionGrants(
  roleUuid: string,
  policies: DataPolicySaveItem[],
  functionCodes: string[],
): Promise<DataPoliciesWithFunctionGrantsResult> {
  return apiRequest<DataPoliciesWithFunctionGrantsResult>(
    `/core/permission-policies/roles/${roleUuid}/data-with-function-grants`,
    {
      method: 'PUT',
      data: { policies, function_codes: functionCodes },
    },
  );
}

/** 一次请求：功能授权与字段策略在同一后端事务中写入。 */
export async function saveFieldPoliciesWithFunctionGrants(
  roleUuid: string,
  policies: FieldPolicySaveItem[],
  functionCodes: string[],
): Promise<FieldPoliciesWithFunctionGrantsResult> {
  return apiRequest<FieldPoliciesWithFunctionGrantsResult>(
    `/core/permission-policies/roles/${roleUuid}/field-with-function-grants`,
    {
      method: 'PUT',
      data: { policies, function_codes: functionCodes },
    },
  );
}

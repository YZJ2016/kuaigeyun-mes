import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import {
  dataPoliciesDirty,
  fieldPoliciesDirty,
  functionGrantsDirty,
} from './permissionLayerDirty.ts';
import type { DataPermissionPolicy, FieldPermissionPolicy } from '../../../../services/role';

function dataPolicy(
  resource: string,
  scope: DataPermissionPolicy['scope_type'],
): DataPermissionPolicy {
  return { uuid: resource, role_uuid: 'role-1', resource, scope_type: scope };
}

function fieldPolicy(
  resource: string,
  fieldName: string,
  mask: FieldPermissionPolicy['mask_level'],
): FieldPermissionPolicy {
  return {
    uuid: `${resource}-${fieldName}`,
    role_uuid: 'role-1',
    resource,
    field_name: fieldName,
    mask_level: mask,
  };
}

describe('permission layer dirty checks', () => {
  it('detects a function grant change and ignores code case', () => {
    assert.equal(functionGrantsDirty(['App:Order:Read'], ['app:order:read']), false);
    assert.equal(functionGrantsDirty(['app:order:read', 'app:order:create'], ['app:order:read']), true);
  });

  it('detects a data scope change and ignores row order', () => {
    const baseline = [dataPolicy('app:a', 'scope_all'), dataPolicy('app:b', 'scope_self')];
    assert.equal(
      dataPoliciesDirty([dataPolicy('app:b', 'scope_self'), dataPolicy('app:a', 'scope_all')], baseline),
      false,
    );
    assert.equal(
      dataPoliciesDirty([dataPolicy('app:a', 'scope_department'), dataPolicy('app:b', 'scope_self')], baseline),
      true,
    );
  });

  it('detects a field mask change', () => {
    const baseline = [fieldPolicy('app:a', 'total_amount', 'full')];
    assert.equal(fieldPoliciesDirty([fieldPolicy('app:a', 'total_amount', 'full')], baseline), false);
    assert.equal(fieldPoliciesDirty([fieldPolicy('app:a', 'total_amount', 'hidden')], baseline), true);
  });
});
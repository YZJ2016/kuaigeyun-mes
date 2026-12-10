import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { dataTabSaveRequest } from './dataTabSaveRequest.ts';

describe('dataTabSaveRequest', () => {
  it('does not build an empty replace request before data policies load successfully', () => {
    const request = dataTabSaveRequest({
      policies: [],
      hasUnsavedFunctionGrants: false,
      functionCodes: ['app:order:read'],
      dataPoliciesLoaded: false,
    });
    assert.equal(request, null);
  });

  it('does not build an empty replace request when grants are dirty but the load has not succeeded', () => {
    const request = dataTabSaveRequest({
      policies: [],
      hasUnsavedFunctionGrants: true,
      functionCodes: ['app:order:read'],
      dataPoliciesLoaded: false,
    });
    assert.equal(request, null);
  });

  it('does not build a replace request from a previous list before the current role load succeeds', () => {
    const request = dataTabSaveRequest({
      policies: [{ resource: 'app:order', scope_type: 'scope_self' }],
      hasUnsavedFunctionGrants: true,
      functionCodes: ['app:order:read'],
      dataPoliciesLoaded: false,
    });
    assert.equal(request, null);
  });

  it('sends an empty policy list with pending function grants in one request after a successful load', () => {
    const request = dataTabSaveRequest({
      policies: [],
      hasUnsavedFunctionGrants: true,
      functionCodes: ['app:order:read'],
      dataPoliciesLoaded: true,
    });
    assert.deepStrictEqual(request, {
      kind: 'with-function-grants',
      policies: [],
      functionCodes: ['app:order:read'],
    });
  });

  it('still sends an empty policy list after a successful empty load when function grants are already saved', () => {
    const request = dataTabSaveRequest({
      policies: [],
      hasUnsavedFunctionGrants: false,
      functionCodes: ['app:order:read'],
      dataPoliciesLoaded: true,
    });
    assert.deepStrictEqual(request, {
      kind: 'policies',
      policies: [],
    });
  });
});

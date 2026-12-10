import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import { resolvePolicyKind } from '../../../../utils/fieldMaskPermission.ts';

describe('field tab amount and party kinds', () => {
  it('classifies amount columns with the existing amount kind', () => {
    assert.equal(resolvePolicyKind('amount'), 'amount');
    assert.equal(resolvePolicyKind('total_amount'), 'amount');
    assert.equal(resolvePolicyKind('unit_price'), 'amount');
  });

  it('classifies customer and supplier names with the existing party kind', () => {
    assert.equal(resolvePolicyKind('party_name'), 'party_name');
    assert.equal(resolvePolicyKind('customer_name'), 'party_name');
    assert.equal(resolvePolicyKind('supplier_name'), 'party_name');
  });

  it('does not treat an ordinary field as amount or party', () => {
    assert.equal(resolvePolicyKind('remark'), undefined);
  });
});

import { describe, expect, it } from 'vitest';

import {
  PURCHASE_REQUISITION_ACTIVE_SOURCE_MARKER_COLOR,
  purchaseRequisitionSourceMarkerColor,
} from './purchaseRequisitionSourceType';

const SIX_SOURCES = [
  '',
  'WorkOrder',
  'DemandComputation',
  'SalesOrder',
  'ReplenishmentSuggestion',
  'MaterialCallRequest',
] as const;

describe('purchaseRequisitionSourceMarkerColor', () => {
  it('gives the six purchase requisition sources different colors', () => {
    const colors = SIX_SOURCES.map((source) => purchaseRequisitionSourceMarkerColor(source));
    expect(new Set(colors).size).toBe(SIX_SOURCES.length);
    expect(colors[0]).toBe(PURCHASE_REQUISITION_ACTIVE_SOURCE_MARKER_COLOR);
  });

  it('uses the same color for snake_case and PascalCase of one source', () => {
    expect(purchaseRequisitionSourceMarkerColor('demand_computation')).toBe(
      purchaseRequisitionSourceMarkerColor('DemandComputation'),
    );
    expect(purchaseRequisitionSourceMarkerColor('material_call')).toBe(
      purchaseRequisitionSourceMarkerColor('MaterialCallRequest'),
    );
  });
});

import { describe, expect, it } from 'vitest';
import type { TFunction } from 'i18next';
import {
  buildWarehouseDocExportColumns,
  flattenOutboundHubForExport,
} from './warehouseDocListExport';

const t = ((key: string) => key) as unknown as TFunction;

describe('buildWarehouseDocExportColumns 领用人/领用部门列', () => {
  it('includeRecipientColumns 为 false 时导出不含领用人与领用部门列', () => {
    const keys = buildWarehouseDocExportColumns({ t, includeRecipientColumns: false }).map(
      (col) => col.key,
    );
    expect(keys).not.toContain('picker_name');
    expect(keys).not.toContain('pick_department_name');
    expect(keys).toContain('doc_code');
  });

  it('includeRecipientColumns 为 true 时导出保留领用人与领用部门列', () => {
    const keys = buildWarehouseDocExportColumns({ t, includeRecipientColumns: true }).map(
      (col) => col.key,
    );
    expect(keys).toContain('picker_name');
    expect(keys).toContain('pick_department_name');
  });
});

describe('flattenOutboundHubForExport 领用快照', () => {
  const baseOrder = {
    id: 1,
    outbound_type: 'sales_delivery',
    picker_name: '张三',
    pick_department_name: '生产部',
    items: [],
  };

  it('销售出库行即使带有快照字段也导出一律留空', () => {
    const rows = flattenOutboundHubForExport([baseOrder as never]);
    expect(rows).toHaveLength(1);
    expect(rows[0].picker_name).toBe('');
    expect(rows[0].pick_department_name).toBe('');
  });

  it('生产领料保留领用人与领用部门快照', () => {
    const rows = flattenOutboundHubForExport([
      { ...baseOrder, outbound_type: 'production_picking' } as never,
    ]);
    expect(rows[0].picker_name).toBe('张三');
    expect(rows[0].pick_department_name).toBe('生产部');
  });

  it('其它出库保留领用人与领用部门快照', () => {
    const rows = flattenOutboundHubForExport([
      { ...baseOrder, outbound_type: 'other_outbound' } as never,
    ]);
    expect(rows[0].picker_name).toBe('张三');
    expect(rows[0].pick_department_name).toBe('生产部');
  });
});

import { beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../services/purchase-requisition', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../services/purchase-requisition')>();
  return {
    ...actual,
    draftPurchaseOrdersFromRequisitionItems: vi.fn(),
  };
});

import {
  continuePoHandoffQueueIfAny,
  getPoHandoffQueueSummary,
  handoffRequisitionToPurchaseOrderCreate,
  markPoHandoffDraftFailed,
  resumePoHandoffQueue,
} from './documentFlowHandoff';
import { draftPurchaseOrdersFromRequisitionItems } from '../services/purchase-requisition';


class LocalStorageMock {
  private store = new Map<string, string>();

  getItem(key: string): string | null {
    return this.store.get(key) ?? null;
  }

  setItem(key: string, value: string): void {
    this.store.set(key, String(value));
  }

  removeItem(key: string): void {
    this.store.delete(key);
  }

  clear(): void {
    this.store.clear();
  }
}

function setSessionIdentity(userId: number, tenantId = 1, organizationId = 1): void {
  localStorage.setItem('user_info', JSON.stringify({ id: userId, tenant_id: tenantId }));
  localStorage.setItem('tenant_id', String(organizationId));
}

class SessionStorageMock {
  private store = new Map<string, string>();

  getItem(key: string): string | null {
    return this.store.get(key) ?? null;
  }

  setItem(key: string, value: string): void {
    this.store.set(key, String(value));
  }

  removeItem(key: string): void {
    this.store.delete(key);
  }

  clear(): void {
    this.store.clear();
  }
}

function searchOf(url: unknown): string {
  const text = String(url);
  const index = text.indexOf('?');
  return index >= 0 ? text.slice(index) : '';
}

describe('purchase order handoff draft queue', () => {
  beforeEach(() => {
    Object.defineProperty(globalThis, 'sessionStorage', {
      value: new SessionStorageMock(),
      configurable: true,
    });
    Object.defineProperty(globalThis, 'localStorage', {
      value: new LocalStorageMock(),
      configurable: true,
    });
    setSessionIdentity(9, 1, 1);
    vi.mocked(draftPurchaseOrdersFromRequisitionItems).mockReset();
  });

  it('keeps cancelled or failed drafts resumable and does not skip on duplicate continuation', async () => {
    vi.mocked(draftPurchaseOrdersFromRequisitionItems).mockResolvedValue({
      target_type: 'purchase_order',
      source_type: 'purchase_requisition',
      drafts: [
        {
          create_payload: { supplier_id: 5, items: [{ source_id: 21 }] },
          document_flow: { documentFlowRequisitionItemIds: [21] },
        },
        {
          create_payload: { supplier_id: 8, items: [{ source_id: 22 }] },
          document_flow: { documentFlowRequisitionItemIds: [22] },
        },
      ],
    } as never);
    const navigate = vi.fn();

    await handoffRequisitionToPurchaseOrderCreate(navigate, { item_ids: [21, 22] });

    expect(navigate).toHaveBeenCalledTimes(1);
    const firstUrl = navigate.mock.calls[0]?.[0];
    const firstSearch = searchOf(firstUrl);
    expect(firstSearch).toContain('seq=1');
    expect(getPoHandoffQueueSummary()).toMatchObject({
      remaining: 2,
      activeSeq: 1,
      total: 2,
      failedCount: 0,
    });

    // 取消第一张只是离开页面，不移出队列；从列表续队仍回到第一张草稿。
    expect(resumePoHandoffQueue(navigate)).toBe(true);
    expect(navigate).toHaveBeenCalledTimes(2);
    expect(searchOf(navigate.mock.calls[1]?.[0])).toContain('seq=1');

    expect(continuePoHandoffQueueIfAny(navigate, firstSearch)).toBe(true);
    expect(navigate).toHaveBeenCalledTimes(3);
    const secondUrl = navigate.mock.calls[2]?.[0];
    const secondSearch = searchOf(secondUrl);
    expect(secondSearch).toContain('seq=2');

    // 第一次续队已经完成第一张；用同一个 search 重复触发不得跳过第二张。
    expect(continuePoHandoffQueueIfAny(navigate, firstSearch)).toBe(false);
    expect(navigate).toHaveBeenCalledTimes(3);
    expect(getPoHandoffQueueSummary()).toMatchObject({
      remaining: 1,
      activeSeq: 2,
      total: 2,
    });

    markPoHandoffDraftFailed(secondSearch);
    expect(getPoHandoffQueueSummary()).toMatchObject({
      remaining: 1,
      activeSeq: 2,
      failedCount: 1,
    });
    expect(resumePoHandoffQueue(navigate)).toBe(true);
    expect(navigate).toHaveBeenCalledTimes(4);
    expect(searchOf(navigate.mock.calls[3]?.[0])).toContain('seq=2');
  });


  it('resumes the existing queued draft instead of pushing the same requisition lines twice', async () => {
    vi.mocked(draftPurchaseOrdersFromRequisitionItems).mockResolvedValue({
      target_type: 'purchase_order',
      source_type: 'purchase_requisition',
      drafts: [
        {
          create_payload: { supplier_id: 5, items: [{ source_id: 21 }] },
          document_flow: { documentFlowRequisitionItemIds: [21] },
        },
      ],
    } as never);
    const navigate = vi.fn();

    const first = await handoffRequisitionToPurchaseOrderCreate(navigate, { item_ids: [21] });
    const second = await handoffRequisitionToPurchaseOrderCreate(navigate, { item_ids: [21] });

    expect(first).toBe('started');
    expect(second).toBe('resumed_existing');
    expect(vi.mocked(draftPurchaseOrdersFromRequisitionItems)).toHaveBeenCalledTimes(1);
    expect(navigate).toHaveBeenCalledTimes(2);
    expect(searchOf(navigate.mock.calls[1]?.[0])).toContain('seq=1');
    expect(getPoHandoffQueueSummary()).toMatchObject({ remaining: 1, activeSeq: 1 });
  });


  it('scopes queued drafts by tenant organization and user identity', async () => {
    vi.mocked(draftPurchaseOrdersFromRequisitionItems).mockResolvedValue({
      target_type: 'purchase_order',
      source_type: 'purchase_requisition',
      drafts: [
        {
          create_payload: { supplier_id: 5, items: [{ source_id: 21 }] },
          document_flow: { documentFlowRequisitionItemIds: [21] },
        },
      ],
    } as never);
    const navigate = vi.fn();

    await handoffRequisitionToPurchaseOrderCreate(navigate, { item_ids: [21] });
    expect(getPoHandoffQueueSummary()).toMatchObject({ remaining: 1 });

    setSessionIdentity(10, 1, 1);
    expect(getPoHandoffQueueSummary()).toBeNull();
    expect(resumePoHandoffQueue(navigate)).toBe(false);

    setSessionIdentity(9, 1, 2);
    expect(getPoHandoffQueueSummary()).toBeNull();

    setSessionIdentity(9, 1, 1);
    expect(getPoHandoffQueueSummary()).toMatchObject({ remaining: 1 });
    expect(resumePoHandoffQueue(navigate)).toBe(true);
  });


  it('warns once and clears malformed handoff queue JSON', () => {
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => undefined);
    const key = 'kuaizhizao:document-flow-po-handoff-queue:tenant%3A1:org%3A1:user%3A9';
    sessionStorage.setItem(key, '{broken-json');

    expect(getPoHandoffQueueSummary()).toBeNull();
    expect(getPoHandoffQueueSummary()).toBeNull();
    expect(warn).toHaveBeenCalledTimes(1);
    expect(warn.mock.calls[0]?.[0]).toContain('解析失败');

    warn.mockRestore();
  });

});

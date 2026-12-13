import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { TFunction } from 'i18next';
import { confirmBomDefaults } from './confirmBomDefaults';

const { confirm, update, error, success } = vi.hoisted(() => ({
  confirm: vi.fn(), update: vi.fn(), error: vi.fn(), success: vi.fn(),
}));
vi.mock('../../../../../utils/antdAppApis', () => ({
  getAntdModal: () => ({ confirm }),
  getAntdMessage: () => ({ error, success }),
}));
vi.mock('../../../services/material', () => ({ bomApi: { update } }));

const t = ((key: string, values?: { versions: string }) => values?.versions ?? key) as TFunction;
const root = { material: 'A', version: '2.0', uuid: 'root' };
const child = { material: 'B', version: '3.1', uuid: 'child' };

describe('BOM 升版默认选择', () => {
  beforeEach(() => { vi.resetAllMocks(); });

  it.each([[root], [root, child]].map(versions => ({ versions })))('拒绝时不修改原默认 $versions', async ({ versions }) => {
    confirm.mockResolvedValue(false);
    await confirmBomDefaults(versions, t);
    expect(confirm).toHaveBeenCalledTimes(1);
    expect(update).not.toHaveBeenCalled();
  });

  it('多层升版只询问一次，确认后逐物料设置', async () => {
    confirm.mockResolvedValue(true);
    await confirmBomDefaults([root, child], t);
    expect(confirm).toHaveBeenCalledTimes(1);
    expect(update.mock.calls).toEqual([['root', { isDefault: true }], ['child', { isDefault: true }]]);
    expect(success).toHaveBeenCalledOnce();
  });

  it('设置失败时指出对应物料，继续处理后续版本', async () => {
    confirm.mockResolvedValue(true);
    update.mockRejectedValueOnce(new Error());
    await confirmBomDefaults([root, child], t);
    expect(update).toHaveBeenCalledTimes(2);
    expect(error).toHaveBeenCalledWith('A (2.0)');
    expect(success).not.toHaveBeenCalled();
  });

  it('清空子件未产生版本行时不询问', async () => {
    await confirmBomDefaults([], t);
    expect(confirm).not.toHaveBeenCalled();
  });
});

import { api } from '../../../services/api';
import type {
  MaterialTexture,
  MaterialTextureCreate,
  MaterialTextureListParams,
  MaterialTextureUpdate,
} from '../types/material-texture';

const BASE = '/apps/master-data/materials';

/** 与后端 textures 列表 Query(le=500) 对齐 */
export const TEXTURE_LIST_LIMIT_MAX = 500;

function clampTextureListLimit(limit: unknown): number | undefined {
  const n = typeof limit === 'number' ? limit : typeof limit === 'string' ? Number(limit) : NaN;
  if (!Number.isFinite(n)) return undefined;
  return Math.max(1, Math.min(TEXTURE_LIST_LIMIT_MAX, Math.trunc(n)));
}

export const materialTextureApi = {
  list: async (params?: MaterialTextureListParams): Promise<{ items: MaterialTexture[]; total: number }> => {
    const limit = clampTextureListLimit(params?.limit);
    const res = await api.get<{ items: MaterialTexture[]; total: number }>(`${BASE}/textures`, {
      params: limit != null ? { ...params, limit } : params,
    });
    if (Array.isArray(res)) return { items: res, total: res.length };
    return { items: res?.items ?? [], total: res?.total ?? 0 };
  },

  create: (data: MaterialTextureCreate) => api.post<MaterialTexture>(`${BASE}/textures`, data),

  get: (uuid: string) => api.get<MaterialTexture>(`${BASE}/textures/${uuid}`),

  update: (uuid: string, data: MaterialTextureUpdate) =>
    api.put<MaterialTexture>(`${BASE}/textures/${uuid}`, data),

  delete: (uuid: string) => api.delete(`${BASE}/textures/${uuid}`),
};

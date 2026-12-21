/**
 * 材质档案类型定义（spec 453）
 */

export interface MaterialTexture {
  id: number;
  uuid: string;
  code: string;
  name: string;
  is_active: boolean;
  sort_order: number;
  description?: string | null;
  created_by?: number | null;
  created_by_name?: string | null;
  updated_by?: number | null;
  updated_by_name?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface MaterialTextureCreate {
  code: string;
  name: string;
  is_active?: boolean;
  sort_order?: number;
  description?: string | null;
}

export interface MaterialTextureUpdate {
  code?: string;
  name?: string;
  is_active?: boolean;
  sort_order?: number;
  description?: string | null;
}

export interface MaterialTextureListParams {
  skip?: number;
  limit?: number;
  keyword?: string;
  is_active?: boolean;
  sort_by?: string;
  sort_order?: 'asc' | 'desc';
}

export interface MaterialTextureListResponse {
  items: MaterialTexture[];
  total: number;
}

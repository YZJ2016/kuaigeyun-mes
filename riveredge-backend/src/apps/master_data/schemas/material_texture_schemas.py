"""材质档案 API schema。"""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class MaterialTextureBase(BaseModel):
    code: str = Field(..., min_length=1, max_length=50, description="材质编码")
    name: str = Field(..., min_length=1, max_length=100, description="材质名称")
    is_active: bool = Field(True, description="是否启用")
    sort_order: int = Field(0, description="排序")
    description: Optional[str] = Field(None, max_length=500, description="备注")


class MaterialTextureCreate(MaterialTextureBase):
    pass


class MaterialTextureUpdate(BaseModel):
    code: Optional[str] = Field(None, min_length=1, max_length=50, description="材质编码")
    name: Optional[str] = Field(None, min_length=1, max_length=100, description="材质名称")
    is_active: Optional[bool] = None
    sort_order: Optional[int] = None
    description: Optional[str] = Field(None, max_length=500)


class MaterialTextureResponse(MaterialTextureBase):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True, by_alias=True)

    id: int
    uuid: str
    created_by: Optional[int] = None
    created_by_name: Optional[str] = None
    updated_by: Optional[int] = None
    updated_by_name: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class MaterialTextureListResponse(BaseModel):
    items: List[MaterialTextureResponse]
    total: int

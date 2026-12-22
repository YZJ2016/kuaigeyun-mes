"""备件入库单 Schema。"""

from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class SparePartReceiptLineInput(BaseModel):
    spare_part_id: int
    quantity: int = Field(..., ge=1)
    warehouse_location: Optional[str] = Field(default="默认库位", max_length=100)
    remark: Optional[str] = None


class SparePartReceiptLineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    line_no: int
    spare_part_id: int
    spare_part_uuid: Optional[str] = None
    part_no: Optional[str] = None
    part_name: Optional[str] = None
    quantity: int
    warehouse_location: Optional[str] = None
    unit: Optional[str] = None
    remark: Optional[str] = None


class SparePartReceiptBase(BaseModel):
    receipt_date: Optional[date] = None
    supplier_name: Optional[str] = Field(None, max_length=200)
    reference_no: Optional[str] = Field(None, max_length=100)
    remark: Optional[str] = None
    lines: List[SparePartReceiptLineInput] = Field(default_factory=list)


class SparePartReceiptCreate(SparePartReceiptBase):
    pass


class SparePartReceiptUpdate(BaseModel):
    receipt_date: Optional[date] = None
    supplier_name: Optional[str] = Field(None, max_length=200)
    reference_no: Optional[str] = Field(None, max_length=100)
    remark: Optional[str] = None
    lines: Optional[List[SparePartReceiptLineInput]] = None


class SparePartReceiptResponse(SparePartReceiptBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    uuid: str
    tenant_id: int
    receipt_no: str
    created_by: Optional[int] = None
    created_by_name: Optional[str] = None
    updated_by: Optional[int] = None
    updated_by_name: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    lines: List[SparePartReceiptLineResponse] = Field(default_factory=list)


class SparePartReceiptListResponse(BaseModel):
    items: List[SparePartReceiptResponse]
    total: int
    skip: int
    limit: int

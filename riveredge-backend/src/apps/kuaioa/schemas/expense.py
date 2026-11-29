"""费用报销单 schemas。"""

from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, Field


class ExpenseLine(BaseModel):
    department_name: Optional[str] = Field(None, max_length=100)
    content: str = Field(..., max_length=500)
    amount: Decimal = Field(..., ge=0)


class ExpenseRequestCreate(BaseModel):
    title: str = Field(..., max_length=200)
    company_name: str = Field(..., max_length=200)
    expense_type: str = Field(..., max_length=50)
    payee: str = Field(..., max_length=100)
    lines: List[ExpenseLine] = Field(default_factory=list)
    attachment_uuids: List[str] = Field(default_factory=list)
    department_name: Optional[str] = None
    notes: Optional[str] = None


class ExpenseRequestUpdate(BaseModel):
    title: Optional[str] = Field(None, max_length=200)
    company_name: Optional[str] = Field(None, max_length=200)
    expense_type: Optional[str] = Field(None, max_length=50)
    payee: Optional[str] = Field(None, max_length=100)
    lines: Optional[List[ExpenseLine]] = None
    attachment_uuids: Optional[List[str]] = None
    department_name: Optional[str] = None
    notes: Optional[str] = None

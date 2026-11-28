"""结算行导入 schemas。"""

from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, Field


class PayrollLineImportRow(BaseModel):
    employee_name: str = Field(..., max_length=100)
    amount: Decimal
    target_field: Literal["basic_wage", "piece_wage"] = "basic_wage"


class PayrollLineImportRequest(BaseModel):
    rows: list[PayrollLineImportRow] = Field(..., min_length=1)


class PayrollAnnualImportRow(BaseModel):
    """年度工资宽表导入行：1～12 月应发/生活费/社保按列给出。"""

    employee_name: Optional[str] = Field(None, max_length=100)
    employee_code: Optional[str] = Field(None, max_length=50)
    workshop_name: Optional[str] = Field(None, max_length=100)
    wage_m01: Optional[Decimal] = None
    wage_m02: Optional[Decimal] = None
    wage_m03: Optional[Decimal] = None
    wage_m04: Optional[Decimal] = None
    wage_m05: Optional[Decimal] = None
    wage_m06: Optional[Decimal] = None
    wage_m07: Optional[Decimal] = None
    wage_m08: Optional[Decimal] = None
    wage_m09: Optional[Decimal] = None
    wage_m10: Optional[Decimal] = None
    wage_m11: Optional[Decimal] = None
    wage_m12: Optional[Decimal] = None
    living_m01: Optional[Decimal] = None
    living_m02: Optional[Decimal] = None
    living_m03: Optional[Decimal] = None
    living_m04: Optional[Decimal] = None
    living_m05: Optional[Decimal] = None
    living_m06: Optional[Decimal] = None
    living_m07: Optional[Decimal] = None
    living_m08: Optional[Decimal] = None
    living_m09: Optional[Decimal] = None
    living_m10: Optional[Decimal] = None
    living_m11: Optional[Decimal] = None
    living_m12: Optional[Decimal] = None
    insurance_m01: Optional[Decimal] = None
    insurance_m02: Optional[Decimal] = None
    insurance_m03: Optional[Decimal] = None
    insurance_m04: Optional[Decimal] = None
    insurance_m05: Optional[Decimal] = None
    insurance_m06: Optional[Decimal] = None
    insurance_m07: Optional[Decimal] = None
    insurance_m08: Optional[Decimal] = None
    insurance_m09: Optional[Decimal] = None
    insurance_m10: Optional[Decimal] = None
    insurance_m11: Optional[Decimal] = None
    insurance_m12: Optional[Decimal] = None
    tax_deduct: Optional[Decimal] = None
    rent_utility_deduct: Optional[Decimal] = None


class PayrollAnnualImportRequest(BaseModel):
    """年度工资导入：行级车间缺省时回落页筛选车间，再回落档案车间。"""

    year: int = Field(..., ge=2000, le=2100)
    rows: list[PayrollAnnualImportRow] = Field(..., min_length=1)
    workshop_name: Optional[str] = Field(None, max_length=100)
    auto_confirm: bool = True


class PayrollAnnualDeleteRequest(BaseModel):
    """勾选人员删除当年各月结算明细行。"""

    year: int = Field(..., ge=2000, le=2100)
    employee_ids: list[int] = Field(..., min_length=1)


class PayrollSettlementLineAllocation(BaseModel):
    line_total_output: Optional[Decimal] = None
    line_total_hours: Optional[Decimal] = None
    line_total_wage: Optional[Decimal] = None
    line_bonus_rate: Optional[Decimal] = None

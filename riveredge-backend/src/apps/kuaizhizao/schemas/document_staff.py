"""单据表头「业务员 / 部门」schema 字段（id + 姓名 / 名称快照）。

下游单据（发货通知 / 销售出库 / 销售退货 / 送货单 / 变更单）用这个混入：
建单时请求体传了用请求体的，否则从来源销售订单带过来并落库。
"""

from typing import Optional

from pydantic import Field

from core.schemas.base import BaseSchema


class DocumentStaffSchemaMixin(BaseSchema):
    salesman_id: Optional[int] = Field(None, description="业务员ID（没传取来源销售订单）")
    salesman_name: Optional[str] = Field(None, max_length=100, description="业务员姓名快照")
    department_id: Optional[int] = Field(None, description="部门ID（没传取来源销售订单）")
    department_name: Optional[str] = Field(None, max_length=100, description="部门名称快照")

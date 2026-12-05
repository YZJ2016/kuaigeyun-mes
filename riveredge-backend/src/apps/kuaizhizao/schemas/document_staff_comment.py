from datetime import datetime
from typing import Optional

from pydantic import Field

from core.schemas.base import BaseSchema


class DocumentStaffCommentCreate(BaseSchema):
    body: str = Field(..., min_length=1, max_length=2000)
    mention_user_ids: list[int] = Field(default_factory=list, max_length=20)


class DocumentStaffCommentOut(BaseSchema):
    id: int
    body: str
    created_by: Optional[int] = None
    created_by_name: Optional[str] = None
    created_at: datetime

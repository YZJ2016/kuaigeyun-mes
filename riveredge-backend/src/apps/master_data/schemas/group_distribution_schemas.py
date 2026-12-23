"""集团主数据分配 API Schema。"""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class GroupDistributionTargetResponse(BaseModel):
    id: int
    uuid: str
    name: str
    domain: str
    organization_type: str = Field(alias="organizationType")

    model_config = ConfigDict(populate_by_name=True)


class GroupDistributeRequest(BaseModel):
    source_record_uuids: List[str] = Field(
        ..., min_length=1, max_length=200, alias="sourceRecordUuids"
    )
    target_tenant_ids: List[int] = Field(
        ..., min_length=1, max_length=100, alias="targetTenantIds"
    )
    same_code_strategy: str = Field(..., alias="sameCodeStrategy")

    model_config = ConfigDict(populate_by_name=True)


class GroupSyncRequest(BaseModel):
    source_record_uuids: List[str] = Field(
        ..., min_length=1, max_length=200, alias="sourceRecordUuids"
    )
    target_tenant_ids: Optional[List[int]] = Field(None, max_length=100, alias="targetTenantIds")

    model_config = ConfigDict(populate_by_name=True)


class GroupAssignmentActionRequest(GroupSyncRequest):
    pass


class GroupDistributionResultResponse(BaseModel):
    object_type: Optional[str] = Field(None, alias="objectType")
    target_tenant_id: Optional[int] = Field(None, alias="targetTenantId")
    source_record_id: Optional[int] = Field(None, alias="sourceRecordId")
    source_record_uuid: Optional[str] = Field(None, alias="sourceRecordUuid")
    source_record_code: Optional[str] = Field(None, alias="sourceRecordCode")
    target_record_id: Optional[int] = Field(None, alias="targetRecordId")
    target_record_uuid: Optional[str] = Field(None, alias="targetRecordUuid")
    target_record_code: Optional[str] = Field(None, alias="targetRecordCode")
    assignment_id: Optional[int] = Field(None, alias="assignmentId")
    assignment_status: Optional[str] = Field(None, alias="assignmentStatus")
    status: str
    message: str = ""

    model_config = ConfigDict(populate_by_name=True)


class GroupAssignmentResponse(BaseModel):
    id: int
    object_type: str = Field(alias="objectType")
    source_tenant_id: int = Field(alias="sourceTenantId")
    source_record_id: int = Field(alias="sourceRecordId")
    source_record_uuid: str = Field(alias="sourceRecordUuid")
    source_record_code: str = Field(alias="sourceRecordCode")
    target_tenant_id: int = Field(alias="targetTenantId")
    target_tenant_name: Optional[str] = Field(None, alias="targetTenantName")
    target_record_id: int = Field(alias="targetRecordId")
    target_record_uuid: str = Field(alias="targetRecordUuid")
    status: str
    locked_fields: List[str] = Field(default_factory=list, alias="lockedFields")
    created_at: Optional[datetime] = Field(None, alias="createdAt")
    updated_at: Optional[datetime] = Field(None, alias="updatedAt")

    model_config = ConfigDict(populate_by_name=True)

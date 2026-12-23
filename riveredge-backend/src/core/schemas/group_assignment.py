"""集团账号/员工下发接口契约。"""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _unique_ints(values: list[int]) -> list[int]:
    seen: set[int] = set()
    result: list[int] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def _unique_strings(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        normalized = str(value).strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        result.append(normalized)
    return result


class GroupAssignmentSchema(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class GroupAssignmentTargetItem(GroupAssignmentSchema):
    tenant_id: int = Field(alias="tenantId")
    tenant_uuid: str | None = Field(default=None, alias="tenantUuid")
    tenant_code: str | None = Field(default=None, alias="tenantCode")
    tenant_name: str = Field(alias="tenantName")
    organization_type: str | None = Field(default=None, alias="organizationType")


class GroupAssignmentTargetsResponse(GroupAssignmentSchema):
    items: list[GroupAssignmentTargetItem]


class GroupAssignmentResultItem(GroupAssignmentSchema):
    object_type: str = Field(alias="objectType")
    source_record_id: int | None = Field(default=None, alias="sourceRecordId")
    source_record_uuid: str | None = Field(default=None, alias="sourceRecordUuid")
    source_record_code: str | None = Field(default=None, alias="sourceRecordCode")
    target_tenant_id: int | None = Field(default=None, alias="targetTenantId")
    target_tenant_name: str | None = Field(default=None, alias="targetTenantName")
    target_record_id: int | None = Field(default=None, alias="targetRecordId")
    target_record_uuid: str | None = Field(default=None, alias="targetRecordUuid")
    assignment_id: int | None = Field(default=None, alias="assignmentId")
    assignment_status: str | None = Field(default=None, alias="assignmentStatus")
    action_status: str = Field(alias="actionStatus")
    message: str | None = None


class GroupAssignmentBatchResponse(GroupAssignmentSchema):
    total_count: int = Field(alias="totalCount")
    success_count: int = Field(alias="successCount")
    failure_count: int = Field(alias="failureCount")
    skipped_count: int = Field(alias="skippedCount")
    results: list[GroupAssignmentResultItem]


class GroupAssignmentRelationItem(GroupAssignmentSchema):
    assignment_id: int = Field(alias="assignmentId")
    object_type: str = Field(alias="objectType")
    source_tenant_id: int = Field(alias="sourceTenantId")
    source_tenant_name: str | None = Field(default=None, alias="sourceTenantName")
    target_tenant_id: int = Field(alias="targetTenantId")
    target_tenant_name: str | None = Field(default=None, alias="targetTenantName")
    source_record_id: int = Field(alias="sourceRecordId")
    source_record_uuid: str | None = Field(default=None, alias="sourceRecordUuid")
    source_record_code: str | None = Field(default=None, alias="sourceRecordCode")
    target_record_id: int = Field(alias="targetRecordId")
    target_record_uuid: str | None = Field(default=None, alias="targetRecordUuid")
    status: str
    locked_fields: list[str] = Field(alias="lockedFields")
    created_at: datetime = Field(alias="createdAt")
    updated_at: datetime = Field(alias="updatedAt")


class GroupAssignmentRelationListResponse(GroupAssignmentSchema):
    items: list[GroupAssignmentRelationItem]


class GroupAccountBatchAssignRequest(GroupAssignmentSchema):
    source_record_uuids: list[str] = Field(min_length=1, max_length=200, alias="sourceRecordUuids")
    target_tenant_ids: list[int] = Field(min_length=1, max_length=50, alias="targetTenantIds")
    same_code_strategy: Literal["claim", "skip"] = Field(default="skip", alias="sameCodeStrategy")

    @field_validator("source_record_uuids")
    @classmethod
    def validate_source_uuids(cls, value: list[str]) -> list[str]:
        result = _unique_strings(value)
        if not result:
            raise ValueError("来源系统账户不能为空")
        return result

    @field_validator("target_tenant_ids")
    @classmethod
    def validate_target_ids(cls, value: list[int]) -> list[int]:
        result = _unique_ints(value)
        if not result:
            raise ValueError("目标子公司不能为空")
        return result


class GroupEmployeeBatchAssignRequest(GroupAssignmentSchema):
    source_record_ids: list[int] = Field(min_length=1, max_length=200, alias="sourceRecordIds")
    target_tenant_ids: list[int] = Field(min_length=1, max_length=50, alias="targetTenantIds")
    same_code_strategy: Literal["claim", "skip"] = Field(default="skip", alias="sameCodeStrategy")

    @field_validator("source_record_ids")
    @classmethod
    def validate_source_ids(cls, value: list[int]) -> list[int]:
        result = _unique_ints(value)
        if not result:
            raise ValueError("来源员工不能为空")
        return result

    @field_validator("target_tenant_ids")
    @classmethod
    def validate_target_ids(cls, value: list[int]) -> list[int]:
        result = _unique_ints(value)
        if not result:
            raise ValueError("目标子公司不能为空")
        return result


class GroupAccountActionRequest(GroupAssignmentSchema):
    source_record_uuids: list[str] = Field(min_length=1, max_length=200, alias="sourceRecordUuids")
    target_tenant_ids: list[int] | None = Field(default=None, max_length=50, alias="targetTenantIds")

    @field_validator("source_record_uuids")
    @classmethod
    def validate_source_uuids(cls, value: list[str]) -> list[str]:
        result = _unique_strings(value)
        if not result:
            raise ValueError("来源系统账户不能为空")
        return result

    @field_validator("target_tenant_ids")
    @classmethod
    def validate_target_ids(cls, value: list[int] | None) -> list[int] | None:
        if value is None:
            return None
        result = _unique_ints(value)
        if not result:
            raise ValueError("目标子公司不能为空")
        return result


class GroupEmployeeActionRequest(GroupAssignmentSchema):
    source_record_ids: list[int] = Field(min_length=1, max_length=200, alias="sourceRecordIds")
    target_tenant_ids: list[int] | None = Field(default=None, max_length=50, alias="targetTenantIds")

    @field_validator("source_record_ids")
    @classmethod
    def validate_source_ids(cls, value: list[int]) -> list[int]:
        result = _unique_ints(value)
        if not result:
            raise ValueError("来源员工不能为空")
        return result

    @field_validator("target_tenant_ids")
    @classmethod
    def validate_target_ids(cls, value: list[int] | None) -> list[int] | None:
        if value is None:
            return None
        result = _unique_ints(value)
        if not result:
            raise ValueError("目标子公司不能为空")
        return result

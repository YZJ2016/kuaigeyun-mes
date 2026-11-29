"""体系清单并入交付物：填充态计算。"""

from apps.kuaiplm.constants.rd_project_system_archive import RdSystemArchiveFillStatus
from apps.kuaiplm.models.rd_project import RdProjectDeliverable
from apps.kuaiplm.services.rd_project_deliverable_system_archive_service import (
    compute_deliverable_fill_status,
    enrich_deliverable_system_archive_fields,
    summarize_archive_deliverables,
)


def test_compute_deliverable_fill_status_numeric_upload():
    row = RdProjectDeliverable(
        tenant_id=1,
        name="设计任务计划书",
        system_archive_type_code="design_task_plan",
        file_uuid="abc",
    )
    assert compute_deliverable_fill_status(row) == RdSystemArchiveFillStatus.UPLOADED.value


def test_enrich_deliverable_system_archive_fields():
    row = RdProjectDeliverable(
        tenant_id=1,
        name="项目建议书",
        system_archive_type_code="project_proposal",
        linked_target_id=9,
        linked_target_name="PP-001",
    )
    extra = enrich_deliverable_system_archive_fields(row)
    assert extra["fill_status"] == RdSystemArchiveFillStatus.LINKED.value
    assert extra["modes"] == ["link"]
    assert extra["system_archive_type_name"] == "项目建议书"


def test_fill_status_text_only_link_counts_as_linked():
    """仅填关联单号/名称（无 id/uuid）亦视为已关联，否则该入口无法过门。"""
    row = RdProjectDeliverable(
        tenant_id=1,
        name="设计评审记录",
        system_archive_type_code="design_review",
        linked_target_code="DR-001",
        linked_target_name="设计评审",
    )
    assert compute_deliverable_fill_status(row) == RdSystemArchiveFillStatus.LINKED.value


def test_summarize_pending_acceptance_counts_filled_not_accepted():
    """已填报未验收计入 pending_acceptance（合并态无独立 pending 字段）。"""
    items = [
        RdProjectDeliverable(
            tenant_id=1,
            name="项目建议书",
            system_archive_type_code="project_proposal",
            file_uuid="f1",
            status="PENDING",
        ),
        RdProjectDeliverable(
            tenant_id=1,
            name="设计评审记录",
            system_archive_type_code="design_review",
            file_uuid="f2",
            status="APPROVED",
        ),
        RdProjectDeliverable(
            tenant_id=1,
            name="项目总结",
            system_archive_type_code="project_summary",
            status="PENDING",
        ),
    ]
    summary = summarize_archive_deliverables(items)
    assert summary["filled"] == 2
    assert summary["accepted"] == 1
    assert summary["pending_acceptance"] == 1

"""研发项目：旧体系归档表回填至交付物表（一步切合并态，幂等）。

旧表 apps_kuaiplm_rd_project_system_archive_items 只读保留不删表；
已废弃的 prototype_build_sheet 汇总行不迁移。
"""

from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        INSERT INTO "apps_kuaiplm_rd_project_deliverables" (
            "uuid", "tenant_id", "project_id", "project_code", "gate_id",
            "name", "description", "deliverable_type",
            "status", "version",
            "file_url", "file_name", "file_uuid",
            "material_code", "legacy_material_code",
            "submitted_at", "approved_at", "issued_at", "issued_by", "issued_by_name",
            "system_archive_type_code",
            "linked_target_type", "linked_target_id", "linked_target_uuid",
            "linked_target_code", "linked_target_name",
            "missing_notes", "missing_marked_at",
            "missing_marked_by", "missing_marked_by_name",
            "acceptance_notes", "accepted_at", "accepted_by", "accepted_by_name",
            "created_by", "created_by_name", "updated_by", "updated_by_name",
            "deleted_at", "created_at", "updated_at"
        )
        SELECT
            gen_random_uuid()::text,
            i."tenant_id", i."project_id", p."project_code", NULL,
            i."archive_type_name", i."notes", 'system_archive',
            CASE
                WHEN i."acceptance_status" = 'accepted' THEN 'APPROVED'
                WHEN i."acceptance_status" = 'rejected' THEN 'REJECTED'
                ELSE 'PENDING'
            END,
            'A0',
            i."file_url", i."file_name", i."file_uuid",
            NULL, NULL,
            NULL,
            CASE WHEN i."acceptance_status" = 'accepted' THEN i."accepted_at" END,
            NULL, NULL, NULL,
            i."archive_type_code",
            i."linked_target_type", i."linked_target_id", i."linked_target_uuid",
            i."linked_target_code", i."linked_target_name",
            i."missing_notes", i."missing_marked_at",
            i."missing_marked_by", i."missing_marked_by_name",
            i."acceptance_notes", i."accepted_at", i."accepted_by", i."accepted_by_name",
            i."updated_by", i."updated_by_name", i."updated_by", i."updated_by_name",
            NULL, i."created_at", i."updated_at"
        FROM "apps_kuaiplm_rd_project_system_archive_items" i
        JOIN "apps_kuaiplm_rd_projects" p
            ON p."id" = i."project_id" AND p."tenant_id" = i."tenant_id"
            AND p."deleted_at" IS NULL
        WHERE i."archive_type_code" <> 'prototype_build_sheet'
          AND NOT EXISTS (
            SELECT 1 FROM "apps_kuaiplm_rd_project_deliverables" d
            WHERE d."tenant_id" = i."tenant_id"
              AND d."project_id" = i."project_id"
              AND d."system_archive_type_code" = i."archive_type_code"
              AND d."deleted_at" IS NULL
        );
    """


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        DELETE FROM "apps_kuaiplm_rd_project_deliverables" d
        WHERE d."deliverable_type" = 'system_archive'
          AND d."system_archive_type_code" IS NOT NULL
          AND EXISTS (
            SELECT 1 FROM "apps_kuaiplm_rd_project_system_archive_items" i
            WHERE i."tenant_id" = d."tenant_id"
              AND i."project_id" = d."project_id"
              AND i."archive_type_code" = d."system_archive_type_code"
        );
    """

---
title: 研发项目体系归档合并态与项目闭环
slug: kuaiplm-system-archive-merge
status: delivered
domain: kuaiplm
when: 改项目体系归档清单、交付物归档列、阶段门过门校验、归档关联弹窗、建议书下推、BOM 多级导入
keywords:
  - 体系归档
  - system_archive_type_code
  - push-rd-project
  - RD_DELIVERABLE_TYPE
  - BOM多级展开
  - Phase2ProjectSelect
standard: 归档并入 RdProjectDeliverable 单一真源（14 列）；7 端点在 /deliverables/{id}/system-archive/*；下推走 source_proposal_id
---

# 研发项目体系归档合并态与项目闭环

## 目标

上游 PRO 逆向复刻（Spec 227 / 需求 26 批次 3）：体系清单 25 项并入项目交付物表，阶段门过门校验本阶段归档，工作台实验委托/ECN 按 project_id 闭环，建议书一键下推。

## 何时读 / 禁止另起

- 何时读：归档清单条目/阶段映射/关联校验改动、旧归档表数据、交付物类型字典、4 单据项目代号手填
- 禁止：恢复 `apps_kuaiplm_rd_project_system_archive_items` 旧表写入（只读保留）；另写第二套归档端点或关联弹窗

## 标准入口

| 层 | 标准 |
|----|------|
| 常量 | `constants/rd_project_system_archive.py`：25 项 + `SYSTEM_ARCHIVE_GATE_KEY_BY_CODE`（25 项 → 6 个使用门：concept/design/prototype/pilot/release/service_handover，用户确认版）+ `ARCHIVE_PROTOTYPE_ROUND_BY_CODE` |
| 服务 | `services/rd_project_deliverable_system_archive_service.py`：seed/enrich + upload/link/mark-missing/clear/accept/reject/withdraw-acceptance |
| 过门 | `rd_project_service.update_gate` → `_assert_gate_system_archive_ready`；`_assert_gate_deliverables_ready` 排除带 `system_archive_type_code` 的行 |
| 下推 | `project_proposal_service.push_rd_project` + `POST /{id}/push-rd-project`（execute + approved/issued + 无 project_id） |
| 关联弹窗 | `utils/deliverableSystemArchiveLinkForm.ts` + `components/DeliverableSystemArchiveLinkFormFields.tsx`（9 类单据按 project_id/项目代号过滤） |
| 面板 | `components/RdProjectSystemArchivePanel.tsx`（字段 `system_archive_type_code/name`、验收态、撤回验收） |
| 字典 | `RD_DELIVERABLE_TYPE`：`DictionarySelect`+`simpleQuickCreate`+`DictionaryLabel`；preset 用 `rdDeliverableTypeExcludeValuesForPreset`（exclude，禁止 options 白名单挡自建项） |
| 4 单据 | `Phase2ProjectSelect(allowManualProjectCode)` + `resolveProjectRefPick`（project_id 或手填 project_code）；prototype-build-sheets/material-reviews/mold-sample-orders/bom-collaborations |
| 多级导入 | `utils/bomCollabExcelImport.ts` `parseBomCollabWorkbook`：识别「BOM多级展开」表（表头=层次+子项物料代码），电子=位号或线路板子树或层级≥3 |

## 关键文件

| 角色 | 路径 |
|------|------|
| 回填迁移 | `riveredge-backend/migrations/models/20261128103000_rd_project_system_archive_backfill.py` |
| 下推迁移 | `riveredge-backend/migrations/models/20261128104000_rd_project_source_proposal.py` |
| 合并态服务 | `riveredge-backend/src/apps/kuaiplm/services/rd_project_deliverable_system_archive_service.py` |
| 归档面板 | `riveredge-frontend/src/apps/kuaiplm/components/RdProjectSystemArchivePanel.tsx` |

## 踩坑

- 阶段门 key 映射是业务契约不在上游测试断言里，已按 sort_order 时序映射并经用户确认（concept/design/prototype/pilot/release/service_handover）。
- 标缺 `missing_marked` 计入已填；过门校验只看本阶段 gate_key 映射的条目。
- 旧归档表无 `created_by`，回填用 `updated_by` 兜底；回填列必须含 `uuid`（`gen_random_uuid()`）。
- OA 关联归属靠 `form_data` 内项目代号（camelCase/rd_ 前缀键），无独立 project_id 列。
- BOM 多级展开层级 = 「层次」列前导点数；「线路板」父项整棵子树归电子分区。

## 关联

- 上游契约：`docs/04.specs/227.kuaiplm-project-workbench-and-archive-merge.md`、`docs/02.requirements/26.*` G2-PLM-*
- AOCI 记忆：`rd-deliverable-type-dictionary.md`、`drawing-mgmt-integrate-download.md`（3 个废除图纸子菜单已并图纸管理）

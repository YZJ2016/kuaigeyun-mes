---
title: 工单保存草稿不自动提交
slug: work-order-explicit-save-draft
status: delivered
domain: mes-production
when: 工单新建页点保存草稿后仍被手动创建后自动提交
keywords:
  - skipPostCreateLifecycle
  - skip_post_create_lifecycle
  - explicit_save_draft_requested
  - DocumentLifecycleIntentMixin
standard: 保存草稿传 skipPostCreateLifecycle；保存并审核不传，仍走页面提交
---

# 工单保存草稿不自动提交

## 目标

工单点「保存草稿」后保持草稿，不被「手动创建后自动提交」带走。

## 何时读 / 禁止另起

- 何时读：改工单新建保存、创建后自动提交。
- 禁止：不要另写一套草稿状态推断；未传该字段的旧调用仍保持原自动化。

## 标准入口

| 层 | 标准 |
|----|------|
| FE | 新建保存且未点保存并审核/提交时带 `skipPostCreateLifecycle: true` |
| BE | `WorkOrderCreate` 混入 `DocumentLifecycleIntentMixin`；`create_work_order` 把 `explicit_save_draft_requested` 传给 `apply_manual_create_auto_submit(skip=...)` |

## 关键文件

| 角色 | 路径 |
|------|------|
| 意图字段 | `riveredge-backend/src/apps/kuaizhizao/schemas/document_lifecycle.py` |
| 创建 Schema | `riveredge-backend/src/apps/kuaizhizao/schemas/work_order.py` |
| 创建服务 | `riveredge-backend/src/apps/kuaizhizao/services/work_order_service.py` |
| 开单页 | `riveredge-frontend/src/apps/kuaizhizao/pages/production-execution/work-orders/index.tsx` |

## 扩展点

1. 保存并审核仍由页面在创建后提交，创建请求不要带 skip。
2. 该字段 `exclude=True`，不得写入工单表。

## 踩坑

- 工单新建页 `showCommitSubmit` 为真时，中间按钮就是「保存草稿」，即使 `showSaveDraft={false}`。

## 关联

- `features/purchase-order-progress-change-and-draft.md`
- `README.md`

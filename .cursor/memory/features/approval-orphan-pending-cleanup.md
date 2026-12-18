---
title: 解析失败回滚待审与无待办残留关闭
slug: approval-orphan-pending-cleanup
status: delivered
domain: approval
when: 改提交审核失败后的残留待审，或打开审批配置时的进行中门禁时
keywords:
  - close_taskless_pending_instances
  - taskless_closed
  - create_approval_instance
standard: 创建与解析同一事务；打开配置时关闭无 pending 任务的实例，有待办的仍拦截
---

# 解析失败回滚待审与无待办残留关闭

## 目标

审批人解析失败时本次 pending 实例不提交。打开审批配置或流程详情时，关掉没有待办任务的残留待审，并留下 `taskless_closed` 历史，不记成审批通过。

## 何时读 / 禁止另起

- 何时读：提交审核解析审批人失败、审批配置被无待办 pending 挡住
- 禁止：把门禁改成忽略全部 pending；把关闭记成 approve

## 标准入口

| 层 | 标准 |
|----|------|
| 创建 | `ApprovalInstanceService.create_approval_instance` 里 `in_transaction` 包住保存与 `bootstrap_instance_workflow` |
| 打开配置 | `close_taskless_pending_and_count`：审核绑定列表与流程详情计数之前 |

## 踩坑

- 关闭条件是该实例没有 pending 任务。停在条件节点、本来就没有待办的在途实例也会被关掉。
- 有 pending 任务的实例继续计入门禁。

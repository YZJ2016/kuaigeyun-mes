---
title: 审批完成通知 Outbox
slug: approval-completion-notification-outbox
status: delivered
domain: approval
when: 改审批完成申请人通知、站内信幂等、消息重试或通知与业务事务边界时
keywords:
  - core_message_logs
  - dedupe_key
  - complete_internal_message_log
  - retry_pending_internal_messages
  - approval_instance:
standard: 审批完成通知复用 core_message_logs outbox，不新建第二套审批流程记录
---

# 审批完成通知 Outbox

## 目标

审批完成后的申请人站内通知先持久化、提交后投递、失败可补投；同一完成键重复回调不重复通知。

## 何时读 / 禁止另起

- 何时读：付款申请、其他费用支出申请、审批流实例终态通知，或排查重复/漏发/中断后补发。
- 禁止：不要新建第二套审批通知流水表，也不要把实时、IM、推送副作用失败伪报为站内信写库失败。

## 标准入口

| 层 | 标准 |
|----|------|
| BE | `MessageService.create_message` 持久化 outbox；`complete_internal_message_log` 在提交后认领并标记送达 |
| BE | `ApprovalInstanceService._send_document_approval_completion_notification` 按完成键查重/写通知 |
| BE | `manual_completion_notification.schedule_manual_approval_completion_notification` 供直审路径调用 |
| Worker | `MessageService.retry_pending_internal_messages` 分钟级补投 pending/超时 sending |

## 关键文件

| 角色 | 路径 |
|------|------|
| 消息 outbox | `riveredge-backend/src/core/services/messaging/message_service.py` |
| 消息模型 | `riveredge-backend/src/core/models/message_log.py` |
| 迁移 | `riveredge-backend/migrations/models/20261212160000_message_log_dedupe_key.py` |
| 审批实例通知 | `riveredge-backend/src/core/services/approval/approval_instance_service.py` |
| 直审入口 | `riveredge-backend/src/core/services/approval/manual_completion_notification.py` |
| 分钟补投 | `riveredge-backend/src/core/workflows/functions/scheduled_task_scheduler.py` |
| 聚焦测试 | `riveredge-backend/tests/core/services/messaging/test_internal_message_outbox.py`、`riveredge-backend/tests/core/services/approval/test_approval_completion_notification.py` |

## 扩展点

1. 新直审单据要通知申请人时，在审核事务内 `await schedule_manual_approval_completion_notification`，完成键必须包含实体、审核时间和终态。
2. 流程实例通知使用 `approval_instance:{instance_id}:{status}`；撤审重审后的新实例或新审核时间允许再次通知。
3. 新通知类型若复用 outbox，必须提供稳定 `_completion_dedupe_key`，不能用随机 UUID 或每次变化的文本。

## 踩坑

- 退回上一节点的中间态不是最终驳回，不发送完成通知。
- `complete_internal_message_log` 先用状态与 retry_count 条件更新认领，sending 超过约 5 分钟才可回收，避免并发重复投递。
- 跨系统/跨进程副作用不能并入本地数据库事务；outbox 保证的是站内信记录与补投，不承诺外部通道 exactly-once。

## 关联

- `features/wecom-push-from-pc-messages.md`
- `features/mobile-approval-uni-audit-parity.md`
- `README.md`（已加路由行）

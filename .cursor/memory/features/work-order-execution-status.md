---
title: 工单拆分与开工状态
slug: work-order-execution-status
status: delivered
domain: kuaizhizao-shopfloor
when: 改工单能否拆分、已拆分主单能否开工
keywords:
  - assert_work_order_split_status
  - assert_work_order_can_start
  - 已拆分主工单
standard: 拆分和开工的状态判断只在工单资格 module
---

# 工单拆分与开工状态

## 目标

草稿、已下达、已拆分能不能拆，以及已拆分主单能不能开工，只在一处判断。

## 何时读 / 禁止另起

- 何时读：改 `split_work_order` 或开工状态门禁。
- 禁止：不要在工单执行里再写一套 status 白名单。报工记录和剩余数量仍由拆分入口自己查。

## 标准入口

| 层 | 标准 |
|----|------|
| BE | `assert_work_order_split_status`、`assert_work_order_can_start` |

## 关键文件

| 角色 | 路径 |
|------|------|
| 资格 | `riveredge-backend/src/apps/kuaizhizao/services/document_action_policy/work_order.py` |
| 调用 | `riveredge-backend/src/apps/kuaizhizao/services/work_order_service.py` |

## 踩坑

- 报工计划上限只读工序上的 `max_reportable_quantity`。超报规则只在后端 `max_completed_quantity_for_plan`。
- 列表树只在 `WorkOrderTreeService.compose_list_forest` 组好。前端不再按组、BOM、编码重挂。

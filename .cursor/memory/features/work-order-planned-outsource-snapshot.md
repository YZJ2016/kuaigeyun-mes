---
title: 工单工序计划委外快照
slug: work-order-planned-outsource-snapshot
status: delivered
domain: mes-production
when: 新建工单要把产品工艺或工艺路线上的计划委外写到工序，卡片标题显示计划委外和委外单位
keywords:
  - parse_route_step_outsource
  - outsource_kind
  - default_outsource_supplier_name
  - _iter_route_sequence_steps
standard: 开单时从产品工艺/路线步骤快照计划委外；旧工单不回填
---

# 工单工序计划委外快照

## 目标

新建工单时，把产品工艺或工艺路线上已开启的计划委外写到工单工序；工序卡片标题显示计划委外和委外单位。

## 何时读 / 禁止另起

- 何时读：改工单开单工序复制、工序卡片委外展示。
- 禁止：不要回填已做好的工单；不要在读卡片时再查当前路线覆盖历史快照。

## 标准入口

| 层 | 标准 |
|----|------|
| BE | 自动展开走 `_generate_work_order_operations_from_route`；手工带工序走 `_route_step_by_operation_id` / `_uuid` + `parse_route_step_outsource` |
| FE | 工序卡片标题读工单工序上的 `outsource_kind` 与 `outsource_supplier_name` |

## 关键文件

| 角色 | 路径 |
|------|------|
| 解析 | `riveredge-backend/src/apps/kuaizhizao/utils/outsource_operation.py` |
| 开单 | `riveredge-backend/src/apps/kuaizhizao/services/work_order_service.py` |
| 工序模型 | `riveredge-backend/src/apps/kuaizhizao/models/work_order_operation.py` |
| 卡片 | `riveredge-frontend/src/apps/kuaizhizao/pages/production-execution/work-orders/index.tsx` |

## 扩展点

1. 路线序列可能是 `{operations: [...]}` 或步骤列表，索引前先走 `_iter_route_sequence_steps`。
2. 计划委外不占本厂人员、工位、设备。

## 踩坑

- PC 开单通常会提交工序清单，必须按路线/产品工艺步骤快照，不能只改自动展开分支。
- 已做好的工单不会补写，需重新开单。

## 关联

- `features/work-order-execution-status.md`
- `README.md`

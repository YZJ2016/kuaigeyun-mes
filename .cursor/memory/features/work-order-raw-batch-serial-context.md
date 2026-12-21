---
title: 工单发号传入原材料批次上下文
slug: work-order-raw-batch-serial-context
status: delivered
domain: mes-production
when: 工单预览、下达或完工生成序列号，规则要取本次工单原材料批次
keywords:
  - raw_material_batch
  - raw_material_batch_lines
  - extra_context
  - previewTracking
  - load_raw_material_batch_extra_context
standard: 工单发号走 WorkOrderTrackingService，把本单原材料 material_code + batch_no 经 generate_serial_no(extra_context=) 传入
---

# 工单发号传入原材料批次上下文

## 目标

工单生成序列号时带上本单原材料批次；多原料时把各行物料编码一并交给规则，由组件上的物料编码取值。

## 何时读 / 禁止另起

- 何时读：改工单预览、下达、完工补生成序列号。
- 禁止：不要改序列号规则页或 `code_generation_service.py` 来补工单上下文；不要用工单页直接调主数据 `/serials/generate`。

## 标准入口

| 层 | 标准 |
|----|------|
| BE | `WorkOrderTrackingService.load_raw_material_batch_extra_context` → `MaterialSerialService.generate_serial_no(..., extra_context=)` |
| FE | 开单预览 `workOrderApi.previewTracking`，带当前 `bom_lines` |

## 关键文件

| 角色 | 路径 |
|------|------|
| 发号 | `riveredge-backend/src/apps/kuaizhizao/services/work_order_tracking_service.py` |
| 预览接口 | `riveredge-backend/src/apps/kuaizhizao/api/productions/work_orders.py` |
| 开单预览 | `riveredge-frontend/src/apps/kuaizhizao/pages/production-execution/work-orders/components/WorkOrderTrackingFields.tsx` |

## 扩展点

1. 只收录存货类别为原材料且已填批号的子件行。
2. 多原料时上下文保留每行 `material_code`，由规则组件上的物料编码匹配。
3. 序列号拆分子单没有子件行时，读父单已保存子件行。

## 踩坑

- 主数据 `POST /serials/generate` 不能传 `extra_context`；工单预览必须走 `/work-orders/tracking/preview`。
- 开单保存子件行晚于序列号拆分，预览必须用表单当前行，不能等落库。

## 关联

- `features/work-order-manual-components.md`
- `README.md`

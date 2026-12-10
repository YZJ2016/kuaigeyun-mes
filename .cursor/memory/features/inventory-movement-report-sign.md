---
title: 收发存按流水符号分入出
slug: inventory-movement-report-sign
status: delivered
domain: kuaizhizao-warehouse
when: 改收发存汇总、明细、台账的入出方向或期末
keywords:
  - resolve_inventory_movement_report_quantities
  - staging_to_line
  - defect_quarantine
  - SIGNED_STOCK_POSTING_MOVEMENT_TYPES
standard: 过账写入的库存流水按该行已存储的正负计入入库或出库
---

# 收发存按流水符号分入出

## 目标

收发存汇总、明细、台账把 `MaterialStockMovement.quantity` 的正负当成该行库存增减。

## 何时读 / 禁止另起

- 何时读：改 `resolve_inventory_movement_report_quantities`、线边备料、不良隔离、调拨、物料绑定的报表方向。
- 禁止：用移动类型表把正数增加 `abs` 成出库；空白或未知类型按正负猜成入库；另写一套期末公式。

## 标准入口

| 层 | 标准 |
|----|------|
| FE | 不另算方向 |
| BE | `resolve_inventory_movement_report_quantities` |
| 权限 | 沿用库存报表 |

## 关键文件

| 角色 | 路径 |
|------|------|
| 方向 | `riveredge-backend/src/apps/kuaizhizao/services/report_enhancements.py` |
| 过账 | `riveredge-backend/src/apps/kuaizhizao/services/inventory_service.py` |

## 扩展点

1. 新的过账 `movement_type` 先确认 `increase_stock` / `decrease_stock` 写入的符号，再加入 `SIGNED_STOCK_POSTING_MOVEMENT_TYPES`。
2. 入库撤回、销售出库撤回、领料撤回、借料撤回仍走原有来源与符号分支。

## 过程

1. `increase_stock` 存正数，`decrease_stock` 存负数。
2. 线边备料和调拨各写来源仓减少、目标仓增加两行，按行符号分入出。
3. 不良隔离增加是正数，计入库。盘点 `adjust_inventory` 不写流水，`adjust` 不编方向。

## 踩坑

- 出库类型表对 `staging_to_line`、`defect_quarantine` 用绝对值，截止日后的增加会让期末偏离即时库存。
- 空白类型不得落到入库。报错须带 `movement_id` 和 `movement_type`。

## 关联

- 外层 `docs/04.specs/239.inventory-movement-report-chain.md`
- `README.md`（加路由行）

---
title: 下游占用
slug: downstream-draft-occupancy
status: delivered
domain: kuaizhizao-purchase
when: 改可下推余量、草稿占用、哪些状态算占用
keywords:
  - purchase_receipt_draft_occupies
  - sales_delivery_not_void
  - occupied_purchase_order_qty_by_requisition_item_ids
standard: 占用状态判断在 downstream_draft_occupancy
---

# 下游占用

## 目标

来源行被下游单据占住的数量，按同一套状态判断。查询仍按单据边分开。

## 何时读 / 禁止另起

- 何时读：采购入库占用采购订单、收货通知、发货通知被出库占用、请购被采购订单或询价占用。
- 禁止：不要在各查询里再写一套作废/已入库状态集合。

## 标准入口

| 层 | 标准 |
|----|------|
| BE | `purchase_receipt_draft_occupies`、`purchase_receipt_not_void`、`sales_delivery_not_void` |

## 关键文件

| 角色 | 路径 |
|------|------|
| 状态 | `riveredge-backend/src/apps/kuaizhizao/services/downstream_draft_occupancy.py` |
| 入库与出库查询 | `warehouse_service.py` 里的 occupied_* |
| 请购 | 同上 module，请购服务只转发 |

## 踩坑

- 采购订单行的草稿占用不含已入库。收货通知和发货通知的占用含已完成、不含作废。
- 已确认入库数量仍由 `_sum` 已入库路径单独统计。

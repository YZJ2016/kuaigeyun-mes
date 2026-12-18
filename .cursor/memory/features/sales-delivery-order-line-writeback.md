---
title: 销售出库回写唯一订单行与表头挂出库展示
slug: sales-delivery-order-line-writeback
status: delivered
domain: kuaizhizao-sales
when: 销售出库确认或撤回已交数量、物料页看不到只挂表头的出库或发货通知
keywords:
  - _apply_confirmed_delivery_to_sales_order_items
  - _rollback_confirmed_delivery_from_sales_order_items
  - _sales_order_material_shipments
  - sales_order_item_id
  - delivered_quantity
standard: 有订单行 id 只改该行；没有时未删除同物料恰好一行才改。物料页和发货进度的出库列表共用 _sales_order_material_shipments。
---

# 销售出库回写唯一订单行与表头挂出库展示

## 目标

确认出库把已交数量记到指定订单行，或记到该物料唯一未删除行。销售订单物料页列出表头已挂本单、明细没有订单行的出库和发货通知。

## 何时读 / 禁止另起

- 何时读：改销售出库确认、撤回已交数量，或销售订单物料页发货与出库、发货进度出库列表。
- 禁止：按同物料多行依次分摊；把空的 `sales_order_item_id` 回写成猜测的行；物料页和发货进度各写一套筛选。

## 标准入口

| 层 | 标准 |
|----|------|
| 回写 | `SalesDeliveryService._apply_confirmed_delivery_to_sales_order_items` 与 `_rollback_confirmed_delivery_from_sales_order_items` |
| 列表 | `SalesOrderService._sales_order_material_shipments` |

## 关键文件

| 角色 | 路径 |
|------|------|
| 确认与撤回 | `riveredge-backend/src/apps/kuaizhizao/services/warehouse_service.py` |
| 物料页与发货进度 | `riveredge-backend/src/apps/kuaizhizao/services/sales_order_service.py` |
| 变更取消旧行 | `riveredge-backend/src/apps/kuaizhizao/services/sales_order_change_service.py` 的 `apply` |

## 扩展点

1. 出库明细已有订单行 id：只改该未删除行。行已不在未删除候选里时，不改其他行。
2. 没有订单行 id：未删除的同物料行恰好一行才改。多行不分配，确认出库仍成功。
3. 撤回用同一选择。不回填出库明细的订单行 id。
4. 变更取消旧行是 `SalesOrderItem.delete()` 物理删除，不是把数量改为 0。数量为 0 且未删除的行仍算候选。
5. 表头挂本单且明细都没有订单行 id 的通知和出库进入物料页。已有本单行的单据只显示这些行，不把空行再补一遍。明细写了其他订单行且没有本单行的单据不混入。发货进度的 `deliveries` 取这份结果里的销售出库。

## 踩坑

- 只排除 `deleted_at`、仍按物料依次分摊，会把多行数量摊开。
- 相关单据下游查询不是这份列表，不要在那里再抄一套条件。

---
title: 采购订单履约页签与变更价税
slug: purchase-order-progress-change-and-draft
status: delivered
domain: mes-purchase
when: 采购订单已确认/执行中/账款发票/已完成页签、已入库不能变更、采购变更价格列、保存草稿不送审、采购申请下推不填单价
keywords:
  - lifecycle_stage
  - get_purchase_order_lifecycle
  - purchase_order.create_change.received
  - skip_post_create_lifecycle
  - _fill_purchase_change_price_split
  - item_unit_prices
standard: 履约页签走列表 lifecycle_stage；已确认入库阻断变更；变更金额在服务端按价类拆分
---

# 采购订单履约页签与变更价税

## 目标

采购订单后段页签按收货和开票付款进度分开；已入库不能再建或生效变更；变更明细展示价税；保存草稿不自动送审；申请下推不在弹窗填单价。

## 何时读 / 禁止另起

- 何时读：改这五个行为的入口、筛选或金额列。
- 禁止：再把执行中和账款发票都映射成 IN_PROGRESS；在变更表格里用浮点重算税额；放宽手工采购订单的单价规则来放过申请下推。

## 标准入口

| 层 | 标准 |
|----|------|
| 页签 | `purchaseOrderLifecycle.ts` 四个履约阶段传 `lifecycle_stage`；`PurchaseService.list_purchase_orders` 用 `get_purchase_order_lifecycle` |
| 变更阻断 | `purchase_order_ids_with_confirmed_receipt` + `purchase_order.create_change.received` |
| 价税列 | `_fill_purchase_change_price_split`；采购变更才传 `purchasePriceType` |
| 草稿 | 新建页 `skipPostCreateLifecycle`；保存并审核仍走页面提交审核 |
| 申请下推 | `purchase-requisitions` 确认弹窗不提交 `item_unit_prices` |

## 关键文件

| 角色 | 路径 |
|------|------|
| 生命周期 | `riveredge-backend/src/apps/kuaizhizao/services/document_lifecycle_service.py` |
| 列表 | `riveredge-backend/src/apps/kuaizhizao/services/purchase_service.py` |
| 变更 | `riveredge-backend/src/apps/kuaizhizao/services/purchase_order_change_service.py` |
| 变更表 | `riveredge-frontend/src/apps/kuaizhizao/components/order-change/OrderChangeItemsTable.tsx` |
| 订单页 | `riveredge-frontend/src/apps/kuaizhizao/pages/purchase-management/purchase-orders/index.tsx` |
| 申请页 | `riveredge-frontend/src/apps/kuaizhizao/pages/purchase-management/purchase-requisitions/index.tsx` |

## 扩展点

1. 已确认入库状态只用 `_PURCHASE_RECEIPT_CONFIRMED_STATUSES`。
2. 页签阶段：未开始收货为已确认；已有收货通知、来料检验或已确认入库数量为执行中；收货完成且开票或付款已开始为账款发票；开票和付款都到 100，或订单状态已完成，为已完成。
3. 变更价税列只在传入采购价类时出现，销售变更表不改。

## 踩坑

1. 采购订单新建页保存并审核已经在保存后调用提交审核。创建请求若再关掉 skip，会和自动送审各走一遍。
2. 详情接口曾把开票付款进度传给生命周期函数，函数当时不收这两个参数。

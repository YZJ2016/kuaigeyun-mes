---
title: 下游占用
slug: downstream-draft-occupancy
status: delivered
domain: kuaizhizao-purchase
when: 改可下推余量、草稿占用、采购申请多下游进度或询价转采购占用门禁时
keywords:
  - downstream_draft_occupancy
  - occupied_purchase_order_qty_breakdown_by_requisition_item_ids
  - purchase_order_occupancy_is_confirmed
  - purchase_inquiry_occupies_requisition
standard: 来源行占用状态与多下游累计口径只在 downstream_draft_occupancy 判定
---

# 下游占用

## 目标

来源行被下游单据占住的数量按同一套状态、同一套多下游累计口径计算；列表、详情、预览和执行校验不得各自解释。

## 何时读 / 禁止另起

- 何时读：采购入库占用采购订单、收货通知/发货通知占用、采购申请被采购订单或询价占用、采购订单编辑/删除后的占用重算。
- 禁止：不要在各查询里再写一套作废/已入库状态集合；不要只认申请行或询价行上保存的单个下游链接 ID。

## 标准入口

| 层 | 标准 |
|----|------|
| BE | `purchase_receipt_draft_occupies`、`purchase_receipt_not_void`、`sales_delivery_not_void` 判定仓储下游占用 |
| BE | `occupied_purchase_order_qty_breakdown_by_requisition_item_ids` 汇总申请行全部未删除采购订单的主/副数量，并分草稿侧与已确认侧 |
| BE | `purchase_inquiry_occupies_requisition` 判定询价是否仍占用申请行；已取消释放，定标/已转单仍占用 |
| BE | 采购订单编辑、删除、finalize 后必须按受影响申请行并集重算占用与状态 |

## 关键文件

| 角色 | 路径 |
|------|------|
| 占用真源 | `riveredge-backend/src/apps/kuaizhizao/services/downstream_draft_occupancy.py` |
| 申请列表/详情/预览/执行 | `riveredge-backend/src/apps/kuaizhizao/services/purchase_requisition_service.py` |
| 采购订单编辑/删除重算 | `riveredge-backend/src/apps/kuaizhizao/services/purchase_service.py` |
| 询价定标与行链接 | `riveredge-backend/src/apps/kuaizhizao/services/purchase_inquiry_service.py` |
| 生命周期聚焦测试 | `riveredge-backend/tests/apps/kuaizhizao/services/test_supplier_split_conversion_execution.py`、`riveredge-backend/tests/apps/kuaizhizao/services/test_purchase_requisition_po_plan_merge.py` |

## 扩展点

1. 新增下游单据若占用申请行，必须进入中央 breakdown 或显式证明属于另一来源链，不得在页面侧加减数量。
2. 采购订单编辑门禁要排除当前订单自身旧占用，再对新旧来源行并集重算；不能只校验新建路径。
3. 询价行到采购订单的血脉以实际订单明细为准；finalize 不得把已从未保存订单中删除的行回写成已转单。

## 踩坑

- 采购订单草稿、审核中、已驳回等未生效状态归入未确认/草稿侧但仍占用；已审核、已确认、执行、完成、关闭归入已确认侧。
- 撤回采购订单不释放数量：订单仍存在为草稿，只是从 confirmed 桶转入 draft 桶；删除订单才释放。
- 历史断链或重复链接不能靠读侧猜测修复；需要另行有证据的数据修复。

## 关联

- `features/purchase-requisition-open-quantity-draft-handoff.md`
- `features/pull-source-display-echo.md`

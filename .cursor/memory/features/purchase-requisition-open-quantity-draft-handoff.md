---
title: 采购申请实际余量与订单草稿队列
slug: purchase-requisition-open-quantity-draft-handoff
status: delivered
domain: mes-purchase
when: 修改采购申请开口取单、分批转单、供应商拆单、撤回重开或采购订单草稿接续时
keywords:
  - pull_open_line_quantity
  - list_purchase_order_pull_lines
  - handoffRequisitionToPurchaseOrderCreate
  - startPoHandoffDraftQueue
  - documentFlowHandoff
  - resumePoHandoffQueue
standard: 主数量按中央占用计算；多供应商草稿经 documentFlowHandoff sessionStorage 队列逐张接续
---

# 采购申请实际余量与订单草稿队列

## 目标

采购申请/询价按行供应商拆成多张采购订单草稿，并在同一浏览器标签页内逐张打开、保存后续办；服务端按真实剩余量兜底防超推。

## 何时读 / 禁止另起

- 何时读：采购申请分批下推、询价定标转采购、取单数量列、订单草稿多张接续、撤回后重新取单。
- 禁止：仅凭 `purchase_order_id` 就把整行判为转满；把主数量映射解包成并不存在的主副数量 tuple。
- 禁止：缺少 ORM 副数量读写闭环时伪造辅助数量字段，或新建第二套草稿/引用展示实现。
- 禁止：声称 handoff 队列支持跨标签页续办；当前语义是 sessionStorage 标签页隔离。

## 标准入口

- 服务：`riveredge-backend/src/apps/kuaizhizao/services/purchase_requisition_service.py`。
- 占用真源：`riveredge-backend/src/apps/kuaizhizao/services/downstream_draft_occupancy.py`。
- 询价拆分：`riveredge-backend/src/apps/kuaizhizao/services/purchase_inquiry_service.py`。
- 前端接续：`riveredge-frontend/src/apps/kuaizhizao/utils/documentFlowHandoff.ts` 的 `handoffRequisitionToPurchaseOrderCreate` / `handoffInquiryToPurchaseOrderCreate` / `resumePoHandoffQueue`。
- 采购申请/采购订单页：同应用 `pages/purchase-management/purchase-requisitions/index.tsx`、`purchase-orders/index.tsx`。
- 来源筛选：既有 `loadPullSourceReferenceOptions` + `PULL_SOURCE_REFERENCE.purchaseRequisition`，宿主 `kuaizhizao:purchase-order`；不为了筛选去打开来源完整列表读取权限。

## 契约与扩展点

1. 可选数量仍以主数量为门禁，中央实际占用决定已转/剩余；链接 ID 并非占满证明。
2. 直接转单按每张采购订单计划独立执行并返回逐单成功/失败；不得把部分成功伪报为整批成功。
3. handoff 队列 key 含租户、组织、用户身份；新批次追加到未完成队列后，取消或失败的草稿仍可在采购订单列表恢复。
4. 同一申请行/询价行重复发起时，若队列已有相同来源草稿，直接恢复原队列，不重复造草稿；`continuePoHandoffQueueIfAny` 在重复触发时不得跳过下一张。
5. sessionStorage JSON 解析失败或结构不是数组时警告并清理损坏队列，不静默丢草稿。
6. 预览/规划和采购订单编辑都检查服务端真实剩余量，前端禁选不能代替后端校验。

## 验证入口

- `riveredge-backend/tests/apps/kuaizhizao/services/test_supplier_split_conversion_execution.py` 与 `test_purchase_requisition_po_plan_merge.py` 覆盖拆分、占用、finalize/删除/编辑血脉。
- `riveredge-frontend/src/apps/kuaizhizao/utils/documentFlowHandoff.test.ts` 覆盖队列追加、重复来源恢复、不能跳过下一张和损坏 JSON 清理。
- 既有 `riveredge-backend/tests/apps/kuaizhizao/services/test_purchase_requisition_required_date.py` 包含实际服务调用的分批、链接行重开及闭组合并回归。

## 踩坑

- 采购订单撤回不释放申请数量；删除订单才释放。撤回只是 confirmed 桶转 draft 桶。
- 询价行 `purchase_order_id` 只能以实际仍存在的采购订单明细为准；finalize 不回写已从未保存订单中删除的行。
- 若扩副数量，必须先评 ORM、迁移和占用写读闭环，不直接把上游 aux helper 整段覆盖到本地。

## 关联

- `features/downstream-draft-occupancy.md`
- `features/purchase-requisition-line-delivery-carry.md`
- `features/pull-source-display-echo.md`

---
title: 销售订单行客户订单号显式/继承标记
slug: sales-line-customer-order-no
status: delivered
domain: kuaizhizao-sales
when: 改销售订单明细、发货通知、销售出库或打印的客户订单号取值时
keywords:
  - customer_order_no
  - customer_order_no_is_explicit
  - 客户订单号
  - 发货通知仓库
standard: 行显式标记驱动继承，禁止按值相等反推；发货通知仓库只在通知仓库动作写入
---

# 销售订单行客户订单号显式/继承标记

## 目标

销售订单每行可单独填客户订单号；空行继承表头；发货通知建单/编辑不写仓库，仓库只在「通知仓库」时选。

## 何时读 / 禁止另起

- 何时读：改销售订单行、发货通知、销售出库、打印模板里任何 customer_order_no 取值或表头同步逻辑。
- 禁止：**不要**用「行值等于表头」推断行是否显式填写——用户显式填了和表头一样的号也必须是显式。不要在建单/编辑发货通知时写 warehouse_id / warehouse_name。

## 标准入口

| 层 | 标准 |
|----|------|
| BE 存储 | `SalesOrderItem.customer_order_no` + `customer_order_no_is_explicit`（迁移 `20261228122000_sales_order_item_customer_order_no_explicit.py`） |
| BE 帮助函数 | `sales_order_service._customer_order_no_storage_values / _customer_order_no_effective_value / _apply_customer_order_no_to_item_row` |
| BE 下游取值 | `warehouse_service._customer_order_no_from_so_item`（显式行用行值，否则表头） |
| BE 通知建单 | `shipment_notice_service.create_shipment_notice` 排除 warehouse 字段；`update_shipment_notice` dump 排除 warehouse，保存不抹仓库分配 |
| FE | 销售订单明细列 `customer_order_no` 可编辑，placeholder 显示表头继承值；发货通知新建/编辑表单无仓库字段 |

## 关键文件

| 角色 | 路径 |
|------|------|
| BE | `riveredge-backend/src/apps/kuaizhizao/services/sales_order_service.py` |
| BE | `riveredge-backend/src/apps/kuaizhizao/services/shipment_notice_service.py` |
| BE | `riveredge-backend/src/apps/kuaizhizao/services/sales_order_change_service.py` |
| FE | `riveredge-frontend/src/apps/kuaizhizao/pages/sales-management/sales-orders/index.tsx` |
| FE | `riveredge-frontend/src/apps/kuaizhizao/pages/sales-management/shipment-notices/index.tsx` |
| 测试 | `riveredge-backend/tests/apps/kuaizhizao/test_customer_order_no_helpers.py`、`services/test_sales_chain_field_carry.py` |

## 扩展点

1. 表头变更且未传 items 时只批量更新 `customer_order_no_is_explicit=False` 的行；变更单生效同步同理。
2. 历史行迁移后全部为继承（false），编辑重存时按用户输入重新标记，行为无损（历史行本就等于表头）。

## 踩坑

- 行库存的是快照值但**不代表有效值**：继承行的快照可能过期，有效值一律走 `_customer_order_no_effective_value`（显式用行值，否则表头）。
- 销售退货下推仍用逐行仓库选择（`pushShipmentNoticeLineWh` 状态被退货流程复用，不要当发货通知残留删掉）。

## 关联

- `features/sales-delivery-order-line-writeback.md`
- `README.md`（路由行已加）

---
title: 后补采购应付关联既有发票
slug: purchase-payable-existing-invoices
status: delivered
domain: finance
when: 改采购入库应付、采购发票、收票占用或 PI→PY→PK 单据关系时
keywords:
  - payable
  - purchase invoice
  - DocumentRelation
  - allocated_amount
  - 后补应付
standard: 后补应付只补发票关系和收票标记，关联金额走 DocumentRelation.notes.allocated_amount，不重复写收票占用
---

# 后补采购应付关联既有发票

## 目标

采购入库先开票、后确认或补立应付时，应付能挂上既有采购发票并显示已收票，且收票占用只记一次。

## 何时读 / 禁止另起

- 何时读：改采购入库财务生命周期、采购发票保存/审核、付款前收票状态或单据关系链。
- 禁止：不要在补关联时再次调用收票占用写入；不要只查一种 DocumentRelation 方向。

## 标准入口

| 层 | 标准 |
|----|------|
| BE 补关联 | `purchase_order_finance_lifecycle.link_existing_purchase_invoices_to_receipt_payable` |
| BE 正关联 | `link_purchase_invoice_to_order_receipt_payables` |
| BE 金额 | `invoice_source_allocation.encode_relation_allocated_amount / parse_relation_allocated_amount` |
| BE 关系 | `finance_integration_hooks.link_finance_document_relation` |

## 关键文件

| 角色 | 路径 |
|------|------|
| BE | `riveredge-backend/src/apps/kuaicaiwu/services/purchase_order_finance_lifecycle.py` |
| BE | `riveredge-backend/src/apps/kuaicaiwu/services/invoice_source_allocation.py` |
| BE | `riveredge-backend/src/apps/kuaicaiwu/services/purchase_invoice_pull_service.py` |
| 测试 | `riveredge-backend/tests/apps/kuaicaiwu/test_payable_existing_invoice_links.py` |
| 测试 | `riveredge-backend/tests/apps/kuaicaiwu/services/test_invoice_source_allocation.py` |

## 扩展点

1. 候选发票先按入库明细/关系证据过滤；订单候选没有入库证据时不得把属于另一张入库的发票误挂过来。
2. 合并开票多源时必须写 `allocated_amount`；历史缺省才按源单总额比例分摊。

## 踩坑

- 发票先开时入库行收票占用已落账；补立应付只补 `DocumentRelation`、`invoice_received` 和发票号。
- 任一方向已有 `purchase_invoice→payable` 或 `payable→purchase_invoice` 都视为已关联，避免重复行。

## 关联

- `features/purchase-receipt-invoice-protection.md`
- `features/purchase-invoice-discount-approval-payable.md`
- `README.md`（路由行已加）

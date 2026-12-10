---
title: 财务审核后立账
slug: finance-approval-completion
status: delivered
domain: kuaicaiwu
when: 采购发票或销售发票审核通过后要生成应付或应收
keywords:
  - complete_finance_document_approval
  - ensure_payable_after_purchase_invoice_approved
  - ensure_receivable_after_sales_invoice_approved
standard: 审核入口只调用 complete_finance_document_approval
---

# 财务审核后立账

## 目标

采购发票、销售发票审核通过后的应付或应收补齐只有一个入口。

## 何时读 / 禁止另起

- 何时读：自动审核或人工审核之后要立账。
- 禁止：不要在审核流程和发票审核里再各写一次 ensure。往来对账单的失败回滚仍留在审核流程。

## 标准入口

| 层 | 标准 |
|----|------|
| BE | `kuaicaiwu/services/finance_approval_completion.py` |

## 关键文件

| 角色 | 路径 |
|------|------|
| 入口 | `riveredge-backend/src/apps/kuaicaiwu/services/finance_approval_completion.py` |
| 采购发票 | `finance_audit_workflow.py`、`finance_service.py` |
| 销售发票 | `sales_invoice_audit_service.py` |

## 踩坑

- 来源单据直接创建应收应付（入库、其他费用、价格结算）还不在这个入口里。

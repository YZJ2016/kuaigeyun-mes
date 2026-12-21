---
title: 发票币种落库与列表列
slug: invoice-currency
status: delivered
domain: finance-ui
when: 采购/销售/委外发票币种、取单预填、历史回填
keywords:
  - invoice currency
  - purchase_invoice
  - sales_invoice
  - 币种
standard: 字段 currency；请求值优先，否则唯一源单币种，否则 CNY；不读组织本位币
---

# 发票币种落库与列表列

## 目标

采购、销售、委外汇总/明细发票保存并展示币种，列表把币种放在税率前。

## 何时读 / 禁止另起

- 何时读：改发票创建默认币种、取单预览、列表币种列、历史回填
- 禁止：读 `read_tenant_base_currency`；另起 `currency_code` 发票字段；把币种列插进税额中间

## 标准入口

| 层 | 标准 |
|----|------|
| BE | `apps/kuaicaiwu/services/invoice_currency.py` |
| 模型 | `PurchaseInvoice.currency`、`Invoice.currency` |
| FE 列表 | 四页 `key: invoice_currency`，rank `invoice_currency: 33.35` |
| FE 表单 | `getCurrencySelectOptions`，取单预览 `currency` 预填 |

## 关键文件

| 角色 | 路径 |
|------|------|
| 解析 | `riveredge-backend/src/apps/kuaicaiwu/services/invoice_currency.py` |
| 迁移 | `riveredge-backend/migrations/models/20261227133200_invoice_currency.py` |
| 采购创建 | `riveredge-backend/src/apps/kuaicaiwu/services/finance_service.py` |
| 销售创建 | `riveredge-backend/src/apps/kuaicaiwu/api/finance/sales_invoices.py` |

## 扩展点

1. 新开票入口必须走同一解析函数，禁止页面自己写死 CNY 后不传源单。
2. 列表列序只改 `invoice_currency` rank，不要占用通用 `currency` 键。

## 过程

1. 创建：请求有币种则落库；否则追溯采购入库/订单 `currency`、销售出库/订单 `currency_code`、委外订单/工单 `currency`；应付/应收再溯源入库/出库。
2. 仍空或源单币种不唯一则写 `CNY`。
3. 历史行同样按唯一源单回填，否则 `CNY`，列非空。

## 踩坑

- `GLOBAL_DOC_LIST_FIELD_RANK.currency` 会带动采购询价、委外工单等已有币种列，发票列必须用 `invoice_currency`。
- 取单预览分发测试断言 `out is preview`，币种只能原地写入 preview。

## 关联

- `features/purchase-invoice-pull-detail-lines.md`

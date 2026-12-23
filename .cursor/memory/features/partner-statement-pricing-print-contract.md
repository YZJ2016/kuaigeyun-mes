---
title: 往来对账双单价与打印精简列
slug: partner-statement-pricing-print-contract
status: delivered
domain: finance-ui
when: 改客户/供应商/委外对账明细列、金额字段、PDF/Excel、打印按钮或销售出库单价列时
keywords:
  - partner statement
  - unit_price_incl
  - unit_price_excl
  - 对账单打印
  - 客户订单号
standard: 页面恢复原明细列并按快照分列双单价；PDF/Excel 走后端精简列，打印按钮直接打印 PDF
---

# 往来对账双单价与打印精简列

## 目标

三类往来对账页面保留完整对账操作列，金额字段连续排列；PDF/Excel 使用精简列并合计数量与价税合计。

## 何时读 / 禁止另起

- 何时读：改 `partnerStatementLineColumns`、对账详情页、对账导出/打印、来源行金额快照或销售出库详情价格列。
- 禁止：不要在导出时重新读取当前物料/订单主数据补历史价格；不要把打印按钮退回 `window.print()` 打当前网页。

## 标准入口

| 层 | 标准 |
|----|------|
| BE 快照 | `partner_statement_service.py` 写入 `unit_price_incl/unit_price_excl/price_type/tax_rate/customer_order_no` 等行快照 |
| BE 导出 | `PartnerStatementService` 的 PDF/Excel 精简列：日期、单号、物料、规格、数量、双单价、不含税金额、税额、价税合计、末列客户订单号或摘要 |
| FE 页面 | `utils/partnerStatementLineColumns.tsx` 控制三类对账金额列连续排列和末行合计 |
| FE 打印 | `partner-statements/detail.tsx` 的打印按钮取 `printPdf` blob 并打印 PDF |

## 关键文件

| 角色 | 路径 |
|------|------|
| BE | `riveredge-backend/src/apps/kuaicaiwu/services/partner_statement_service.py` |
| BE | `riveredge-backend/src/apps/kuaicaiwu/services/partner_statement_line_service.py` |
| BE 测试 | `riveredge-backend/tests/apps/kuaicaiwu/services/test_partner_statement_export_columns.py` |
| FE | `riveredge-frontend/src/apps/kuaicaiwu/pages/finance-management/partner-statements/detail.tsx` |
| FE | `riveredge-frontend/src/apps/kuaicaiwu/utils/partnerStatementLineColumns.tsx` |
| FE | `riveredge-frontend/src/apps/kuaizhizao/pages/warehouse-management/shared/warehouseLineDetailColumns.tsx` |

## 扩展点

1. 新增来源单据时先写来源行快照，再让导出只读快照；缺税率或缺另一口径时留空，不写 0。
2. 页面列与打印列 intentional 不同：页面保留本次对账金额和操作，打印只保留交付核对需要的精简列。

## 踩坑

- 销售出库只存一个录入口径单价；另一口径只能用行税率和 `price_type` 换算，税率缺失必须空白。
- 客户对账末列是客户订单号；供应商/委外末列仍是摘要，不能统一成一种。
- 对账明细横向阴影必须挂在不随表体滚动的外层，不能放在 `.ant-table-content` 内。

## 关联

- `features/partner-statement-push-invoice-date.md`
- `README.md`（路由行已加）

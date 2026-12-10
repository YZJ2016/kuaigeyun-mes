---
title: 采购行税率
slug: purchase-line-tax-rate
status: delivered
domain: kuaizhizao-purchase
when: 改采购下推税率、0% 被改成 13%、采购行税率取值
keywords:
  - coalesce_purchase_tax_percent
  - resolve_purchase_line_tax_rate_percent
  - 采购行税率
standard: 已经给出的税率含显式 0；没有给出才用下一级
---

# 采购行税率

## 目标

采购明细上已经写出的税率只按一种规则读取，显式 0 不被默认 13% 盖掉。

## 何时读 / 禁止另起

- 何时读：销售下推采购、预测下推、请购、采购保存上的税率。
- 禁止：不要再写「大于 0 才算税率，否则 13%」。

## 标准入口

| 层 | 标准 |
|----|------|
| BE | `coalesce_purchase_tax_percent` 取第一个已给出的值。保存路径用 `resolve_purchase_line_tax_rate_percent`，行缺失才用头税率 |

## 关键文件

| 角色 | 路径 |
|------|------|
| 下推 | `riveredge-backend/src/apps/kuaizhizao/utils/purchase_order_line_amounts.py` |
| 保存 | `riveredge-backend/src/apps/kuaicaiwu/services/purchase_settlement.py` |

## 踩坑

- 候选全空时下推默认 13%，保存默认 0%。两条都调用 `coalesce_purchase_tax_percent`，只是默认参数不同。

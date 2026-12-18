---
title: BOM 主副数量按分子分母换算
slug: bom-unit-fraction-quantity
status: delivered
domain: master-data-ui
when: BOM 或单据主副数量出现 1.039999999999998 这类长尾，或要改单位换算
keywords:
  - multiplyByUnitRatio
  - convertQuantityBetweenUnits
  - convertToBaseQuantity
  - numerator
  - denominator
standard: materialScenarioUnit 用分子分母做十进制乘除，禁止先除成浮点因子再乘
---

# BOM 主副数量按分子分母换算

## 目标

子件主数量与副数量按换算分子、分母得到十进制结果。1.04 克对应 0.00104 公斤。

## 何时读 / 禁止另起

- 何时读：改 BOM 单位换算、主副数量、`resolveUnitToBaseFactor`
- 禁止：在 BOM 页面 `toFixed` 掩盖误差；不要另写一套换算

## 标准入口

| 层 | 标准 |
|----|------|
| FE | `multiplyByUnitRatio` / `convertToBaseQuantity` / `convertFromBaseQuantity` / `convertQuantityBetweenUnits` |
| BOM | `designer.tsx` 继续调用 `convertQuantityBetweenUnits` |
| 双数量 | `materialDualQuantity.ts` 的固定换算数量走上述函数 |

## 关键文件

| 角色 | 路径 |
|------|------|
| 换算 | `riveredge-frontend/src/utils/materialScenarioUnit.ts` |
| 设计器 | `riveredge-frontend/src/apps/master-data/pages/materials/bom/designer.tsx` |

## 扩展点

1. 浮动单位仍不换算。
2. 能除尽的比例不舍入；循环小数在 20 位后按余数进位，避免先变成浮点因子。
3. 后端 BOM 没有另一套分子分母换算。

## 踩坑

- `resolveUnitToBaseFactor` 仍给需要比率数字的字段使用。数量不要再乘这个因子。

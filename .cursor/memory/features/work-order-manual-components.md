---
title: 工单手填子件与 BOM 版本提示
slug: work-order-manual-components
status: delivered
domain: mes-production
when: 新建工单可不选成品 BOM、手填子件、BOM 版本说明改标题问号
keywords:
  - _work_order_payload_has_manual_bom_lines
  - relax_bom_requirements
  - product_bom_version
  - formProductBomVersionHint
standard: 有效手填子件（物料已选且应发数量大于 0）才允许不选成品 BOM；说明只挂标题问号
---

# 工单手填子件与 BOM 版本提示

## 目标

工单已手工填写有效子件时，可以不选成品 BOM 版本；BOM 版本说明改到标题后的问号。

## 何时读 / 禁止另起

- 何时读：改工单开单 BOM 校验、子件明细保存、BOM 版本字段提示。
- 禁止：不要把占位空行或数量为 0 的行当成已录子件；不要在保存后再读侧补 BOM。

## 标准入口

| 层 | 标准 |
|----|------|
| BE | `create_work_order` 用 `_work_order_payload_has_manual_bom_lines` 决定 `relax_bom_requirements` |
| FE | 新建工单 `product_bom_version` 用 `formLabelWithHint`，字段本身非必填 |

## 关键文件

| 角色 | 路径 |
|------|------|
| 校验 | `riveredge-backend/src/apps/kuaizhizao/services/work_order_service.py` |
| 来源校验 | `riveredge-backend/src/apps/kuaizhizao/utils/material_source_helper.py` |
| 子件行 | `riveredge-backend/src/apps/kuaizhizao/services/work_order_bom_line_service.py` |
| 开单页 | `riveredge-frontend/src/apps/kuaizhizao/pages/production-execution/work-orders/index.tsx` |

## 扩展点

1. 有效子件必须同时有 `material_id > 0` 且 `required_quantity > 0`。
2. 选定版本后仍走原有 BOM 展开。
3. 工单发号取原材料批次见 `features/work-order-raw-batch-serial-context.md`。

## 踩坑

- 手工加料默认应发数量为 0，未改数量前不能替代成品 BOM。
- 序列号规则组件上的物料编码由编码规则单元承接；工单发号只负责传入本单原材料批次上下文。

## 关联

- `features/mrp-work-order-bom-snapshot.md`
- `README.md`

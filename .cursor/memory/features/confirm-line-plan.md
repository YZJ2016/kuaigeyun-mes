---
title: 确认落行
slug: confirm-line-plan
status: delivered
domain: kuaizhizao-warehouse
when: 改仓储确认的库位编码、主副数量或多批拆行合计
keywords:
  - 确认落行
  - plan_confirm_location
  - confirm_line_quantities
  - plan_batch_split
  - 库位编码
standard: 确认落行只出方案，单据自己落库，过账换算留在过账
---

# 确认落行

## 目标

确认提交之后、过账之前，库位、批号拆分和明细主副数量只在一个 module 里决定。

## 何时读 / 禁止另起

- 何时读：改生产领料、销售出库、采购入库、销售退货、其他出入库、借料的确认落行。
- 禁止：不要在确认路径再写占位库位编码，也不要把批号日期、序列号冲突判断、库存单位换算收进这个 module。

## 标准入口

| 层 | 标准 |
|----|------|
| FE | 确认体仍提交库位 id。编码由后端按主数据决定 |
| BE | `services/confirm_line_plan.py`。生产库位查询用 `StorageLocationLookup`，测试用 `InMemoryLocationLookup` |
| 权限 | 沿用各单据确认权限 |

## 关键文件

| 角色 | 路径 |
|------|------|
| 方案 | `riveredge-backend/src/apps/kuaizhizao/services/confirm_line_plan.py` |
| 调用 | `riveredge-backend/src/apps/kuaizhizao/services/warehouse_service.py` |
| 词汇 | `riveredge-backend/src/apps/kuaizhizao/GLOSSARY.md` |

## 扩展点

1. 新的确认落行调用 `_write_confirm_location` 与 `confirm_line_quantities`。
2. 多批拆行合计走 `plan_batch_split`，日期和序列号判断留在单据。
3. 整仓只由生产 adapter 创建。

## 踩坑

- 有库位 id 时忽略确认体自带编码。
- 出库 `location_id=0` 是未分库位，编码为空。入库的 0 走整仓。
- 编辑单据时的库位写法不在这次范围内。

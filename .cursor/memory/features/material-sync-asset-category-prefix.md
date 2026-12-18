---
title: 99 开头物料同步写入资产存货类别
slug: material-sync-asset-category-prefix
status: delivered
domain: sync-from-source
when: 物料入站同步、编码以 99 开头、存货类别应为资产
keywords:
  - INVENTORY_CATEGORY_ASSET
  - CHLB08_SYS
  - inventory_category
  - resolve_synced_material_inventory_category
standard: 标量写入之后按主编码前缀强制资产，不另做一条映射规则
---

# 99 开头物料同步写入资产存货类别

## 目标

金蝶物料同步时，主编码以 99 开头的物料存货类别写成资产预置编码。

## 何时读 / 禁止另起

- 何时读：同步后 99 物料类别不对，或要改这条前缀规则
- 禁止：在同步映射里再配一条用户规则代替；不要改手工新建物料

## 标准入口

| 层 | 标准 |
|----|------|
| BE | `resolve_synced_material_inventory_category`，新建和更新在 `_apply_material_extra_scalars` 之后调用 |
| 常量 | `INVENTORY_CATEGORY_ASSET`（`CHLB08_SYS`） |

## 关键文件

| 角色 | 路径 |
|------|------|
| 同步 | `riveredge-backend/src/apps/kuaiconnect/services/inbound_sync/material_sync_service.py` |
| 类别 | `riveredge-backend/src/apps/master_data/constants/material_inventory_category.py` |

## 扩展点

1. 前缀只认主编码 `main_code`，空编码不套用。
2. 非 99 仅当行内带 `inventory_category` 时写入规范化值；非法值抛校验错误。
3. 更新比较必须把解析后的类别放进 proposed，否则类别单独变化会被跳过。

## 踩坑

- `inventory_category` 不在通用标量字段集里，不能靠映射配置补这条发布行为。
- 更新字段列表是整批共用的；非 99 行不要改内存里的类别，批量更新才会写回原值。

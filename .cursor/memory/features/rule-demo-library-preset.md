---
title: 序列号/批号示范库按保留编码预置
slug: rule-demo-library-preset
status: delivered
domain: code-rule
when: 示范库预置、重复预置、刀片序列号、原材料批次号、原材料批次序列号
keywords:
  - SerialRuleDemoLibraryModal
  - SERIAL_DEMO_BLADE
  - SERIAL_DEMO_RAW_BATCH
  - BATCH_DEMO_RAW
  - applyRuleDemoPreset
  - serial-rules
  - batch-rules
standard: 示范库按保留编码 list 精确匹配后 create/update，禁止按名称匹配
---

# 序列号/批号示范库按保留编码预置

## 目标

从序列号/批号示范库把示范格式写入对应规则，重复预置覆盖同一保留编码的组件。

## 何时读 / 禁止另起

- 何时读：改示范库预置、重复预置、保留编码、规则新建编码校验。
- 禁止：按显示名称匹配规则；覆盖同名但编码不同的用户规则；新增公开预置 URL。

## 标准入口

| 层 | 标准 |
|----|------|
| FE | `SerialRuleDemoLibraryModal` → `applyRuleDemoPreset` |
| BE | 现有 `POST/PUT /apps/master-data/materials/serial-rules` 与 `/batch-rules` |
| 权限 | 序列号 `master-data:material-serial:create/update`；批号 `master-data:material-batch-rule:create/update` |

## 关键文件

| 角色 | 路径 |
|------|------|
| 预置常量与写入 | `riveredge-frontend/src/apps/master-data/constants/ruleDemoPresets.ts` |
| 示范库弹窗 | `riveredge-frontend/src/apps/master-data/components/SerialRuleDemoLibraryModal.tsx` |
| 序列号规则页 | `riveredge-frontend/src/apps/master-data/pages/materials/serial-rules/index.tsx` |
| 批号规则页 | `riveredge-frontend/src/apps/master-data/pages/materials/batch-rules/index.tsx` |
| 快速新建弹窗 | `riveredge-frontend/src/apps/master-data/components/BatchSerialRuleFormModal.tsx` |

## 扩展点

1. 新增示范项：在 `ruleDemoPresets.ts` 增加保留编码与组件，不要按名称查找。
2. 列表 `code` 过滤是模糊匹配，写入前必须对返回项做编码全等。

## 踩坑

- 软删除后的保留编码仍占用，现有 create 不能恢复，需另报缺口，不要发明恢复接口。
- 序列号示范库预置「原材料批次号」走批号规则 API，需要批号规则读写权限。
- `SERIAL_DEMO_RAW_BATCH` 预置组件是 `raw_material_batch` + 现有 `auto_counter`（4 位、不重置）；重复预置必须覆盖成这套组件。

## 关联

- `features/code-rule-page-config-load.md`

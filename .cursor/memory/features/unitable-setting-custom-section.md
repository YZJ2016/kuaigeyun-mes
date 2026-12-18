---
title: UniTable 列设置自定义区
slug: unitable-setting-custom-section
status: delivered
domain: pc-unitable
when: 改列设置齿轮里的斑马纹、自动测量列宽、重置或页面额外开关的位置时
keywords:
  - columnSettingCustom
  - uni-table-column-setting-custom
  - setting.extra
standard: 自定义区只写在 UniTable setting.extra，标题与测宽重置一行，开关在下一行
---

# UniTable 列设置自定义区

## 目标

列展示上方单独放自定义区。页面开关仍从 `options.setting.extra` 进入开关行。

## 何时读 / 禁止另起

- 何时读：改列设置面板布局
- 禁止：逐页改业务列表；把重置放进列清单

## 标准入口

| 层 | 标准 |
|----|------|
| FE | `riveredge-frontend/src/components/uni-table/index.tsx` 的 `setting.extra` |
| 样式 | `riveredge-frontend/src/components/uni-table/uni-table.less` |

## 踩坑

- ProTable 把 `extra` 放在「列展示」同一标题里。自定义区用 `order: -1` 整行放到列展示上方。

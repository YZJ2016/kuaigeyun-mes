---
title: 手机其他费用类别与可引用部门
slug: mobile-expense-reference-department
status: delivered
domain: mobile
when: 改移动端其他费用支出、部门选择器、reference-display 或费用类别字典时
keywords:
  - mobile expense
  - reference-display
  - 其他费用支出
  - 费用类别
  - 部门
standard: 类别走财务支出类别字典；部门候选走 reference-display，任职部门只作新建默认值
---

# 手机其他费用类别与可引用部门

## 目标

手机端新建其他费用支出时，费用类别从字典点选，部门按可引用范围选择，同时保留任职部门默认带出。

## 何时读 / 禁止另起

- 何时读：改移动端费用新建/详情、部门 sheet picker、后端其他支出部门校验或 reference-display。
- 禁止：不要把任职部门列表当作可选部门全集；不要放开后端 `check_reference_display` 校验。

## 标准入口

| 层 | 标准 |
|----|------|
| Mobile | `features/finance/expense-create/index.uvue` 拉取类别字典与部门 reference-display |
| Mobile UI | `shared/ui/sheet-picker.uvue` 支持长中文换行 |
| BE | `other_expense_service.py` 用 reference-display 校验部门可引用 |
| 测试 | `tests/expense-selectors.test.cjs` 与 `test_other_expense_department_reference.py` |

## 关键文件

| 角色 | 路径 |
|------|------|
| Mobile | `kuaigeyun-client/riveredge-app-mobile/features/finance/expense-create/index.uvue` |
| Mobile | `kuaigeyun-client/riveredge-app-mobile/features/finance/http.uts` |
| Mobile | `kuaigeyun-client/riveredge-app-mobile/shared/ui/sheet-picker.uvue` |
| BE | `riveredge-backend/src/apps/kuaicaiwu/services/other_expense_service.py` |

## 扩展点

1. 任职部门只负责默认值；用户可改选任何 reference-display 返回且后端校验通过的可引用部门。
2. 详情页只回显已保存部门，不为回显扩大可编辑候选范围。

## 踩坑

- 移动端长部门名不能用单行裁切；sheet picker 文案必须允许换行。
- 后端不能只信移动端传参，必须在保存时重新校验 reference-display。

## 关联

- `features/uni-material-select-reference-display.md`
- `README.md`（路由行已加）

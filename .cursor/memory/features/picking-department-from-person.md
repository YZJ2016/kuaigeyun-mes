---
title: 领用人换人时写入所属部门
slug: picking-department-from-person
status: delivered
domain: kuaizhizao
when: 生产领料、工单领料、其他出库选择领用人后要带出或清空领用部门
keywords:
  - pickDepartmentFormValues
  - useApplyPickDepartmentFromPerson
  - applyPersonDepartment
  - personDepartmentFromUser
  - pick_department_id
standard: 三个入口调用 pickDepartmentFormValues；部门取选人结果里已有的部门，再对齐领用部门下拉已加载的选项
---

# 领用人换人时写入所属部门

## 目标

生产领料、工单领料、其他出库在更换领用人时，把领用部门改成该人所属部门；该人没有部门时清空，并允许手选。

## 何时读 / 禁止另起

- 何时读：领用人与领用部门联动、换人后部门不更新、无部门时被写进错误部门
- 禁止：只在部门空白时填写；各页自己按部门编码再查组织树；为带部门新调组织架构接口

## 标准入口

| 层 | 标准 |
|----|------|
| 部门字段 | `pickDepartmentFormValues` |
| 表单页 | `useApplyPickDepartmentFromPerson` |
| 工单领料 | `useOutboundPickDepartmentSelect().applyPersonDepartment` |
| 人员部门 | `personDepartmentFromUser`（选人 display / 用户对象上已有的部门） |

## 关键文件

| 角色 | 路径 |
|------|------|
| 填部门 | `riveredge-frontend/src/apps/kuaizhizao/pages/warehouse-management/outbound/outboundEntryShared.tsx` |
| 人员部门 | `riveredge-frontend/src/utils/userDisplay.ts` |
| 工单领料选人 | `riveredge-frontend/src/apps/kuaizhizao/pages/warehouse-management/inbound/inboundEntryShared.tsx` |
| 生产领料 | `riveredge-frontend/src/apps/kuaizhizao/pages/warehouse-management/outbound/ProductionPickingCreateModal.tsx` |
| 工单领料页 | `riveredge-frontend/src/apps/kuaizhizao/pages/warehouse-management/outbound/OutboundWorkOrderPullEntryPage.tsx` |
| 其他出库 | `riveredge-frontend/src/apps/kuaizhizao/pages/warehouse-management/other-outbound/index.tsx` |

## 扩展点

1. 新的领用录入页在人员变更时调用 `pickDepartmentFormValues`，不要再写一套「部门为空才填」。
2. 部门下拉选项必须带 `uuid`，才能把选人结果里的 `department_uuid` 对上已有的部门 id。

## 过程

1. 选人结果只有部门 uuid 和名称，没有部门数字 id，也没有部门编码。
2. 用 uuid 对齐本页已经加载的领用部门选项，取出 id 和编码。
3. 换人一律覆盖；没有部门则把 id、编码、名称清空。

## 踩坑

- 以前按 `department.code` 匹配。展示选人接口不返回编码，所以部门实际上带不出来。
- `setFieldsValue` 要写入 `null` 才能清空。只省略字段会留下上一个部门。
- 打开页面时预填的当前登录人不会走这次变更。要等用户重新选择领用人。
- 工单领料的选人回调只在选项来自本次查询时触发。列表外补的回显项没有部门，不能当成「这个人没有部门」。

## 关联

- `features/uni-material-select-reference-display.md`
- `principles/reuse-existing-patterns.md`

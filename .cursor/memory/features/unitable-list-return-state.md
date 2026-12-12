---
title: UniTable 列表返回状态
slug: unitable-list-return-state
status: delivered
domain: master-data-ui
when: 改 UniTable 列表查询、分页返回、重置清空快照或嵌入表格 opt-out 时
keywords:
  - listReturnState
  - useUniTableListReturnState
  - uniTableListReturnAuto
  - disableListReturnState
  - querySnapshot
standard: UniTable 中央自动启用共享 listReturnState，页面不逐页手写快照存取
---

# UniTable 列表返回状态

## 目标

列表进入详情或编辑再返回时恢复已提交查询与页码；重置先清快照，分组/视图/列偏好不混进查询快照。

## 何时读 / 禁止另起

- 何时读：任何 UniTable 列表需要「返回保留查询与页码」「reset 后不复活旧查询」「按用户/租户/组织隔离」。
- 禁止：不要逐页再写 sessionStorage key、不要在 `request` 里同步当前行缓存，不要把分组/列偏好当成查询快照。

## 标准入口

| 层 | 标准 |
|----|------|
| FE | `useUniTableListReturnState` 统一读写/清理查询快照 |
| FE | `uniTableListReturnAuto` 在有稳定 `columnPersistenceId` 且未显式传 `listReturnState` 时自动启用 |
| FE | `disableListReturnState` 是唯一 opt-out，用于嵌入表、按父记录过滤的子表、管理弹窗内表格 |

## 关键文件

| 角色 | 路径 |
|------|------|
| 中央自动接入 | `riveredge-frontend/src/components/uni-table/uniTableListReturnAuto.ts` |
| 状态控制器 | `riveredge-frontend/src/components/uni-table/useUniTableListReturnState.ts` |
| 存储与身份键 | `riveredge-frontend/src/components/uni-table/listReturnStateStorage.ts` |
| UniTable 主体 | `riveredge-frontend/src/components/uni-table/index.tsx` |
| 聚焦测试 | `riveredge-frontend/src/components/uni-table/listReturnStateStorage.test.ts`、`riveredge-frontend/src/components/uni-table/uniTableListReturnAuto.test.ts` |

## 扩展点

1. 标准独立列表只提供稳定唯一的 `columnPersistenceId`；不要显式拼第二套 pageKey。
2. 非标首帧查询可由 `initialState` 提供已合成快照，但仍走同一控制器与同一 sessionStorage 真源。
3. 嵌入表或按父记录过滤的子表必须显式 `disableListReturnState`，避免父子快照串扰。

## 踩坑

- 快照键包含用户、租户、组织和页面 key；切身份后不得复用他人快照。
- display 请求写快照，prefetch 不写快照；否则会恢复错误页码。
- reset 要先清查询快照，清理失败即中止，不能先刷新列表再让旧快照复活。
- 存储读、写、清失败都按 `UniTableListReturnStateStorageError` 类型化提示，不静默吞掉。

## 关联

- `features/purchase-requisition-open-quantity-draft-handoff.md`
- `README.md`（已加路由行）

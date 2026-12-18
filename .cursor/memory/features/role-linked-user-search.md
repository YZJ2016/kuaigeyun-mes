---
title: 角色关联用户按姓名账号搜索
slug: role-linked-user-search
status: delivered
domain: rbac
when: 改角色权限里添加关联用户的选人方式时
keywords:
  - searchUserDisplay
  - searchAddRoleUsers
  - roleUsersAdd
standard: 打开弹窗不预拉；输入姓名或账号后带 keyword 调 searchUserDisplay
---

# 角色关联用户按姓名账号搜索

## 目标

角色添加关联用户时，输入姓名或账号再向服务端搜索。已关联用户从结果中排除。

## 何时读 / 禁止另起

- 何时读：角色关联用户弹窗
- 禁止：改成人员管理全量接口；打开时拉第一页；清空输入后再拉全量

## 标准入口

| 层 | 标准 |
|----|------|
| FE | `riveredge-frontend/src/pages/system/roles-permissions/index.tsx` 的 `searchAddRoleUsers` |
| BE | `user_display_service` 的 keyword 已匹配 username 与 full_name，不新加 URL |

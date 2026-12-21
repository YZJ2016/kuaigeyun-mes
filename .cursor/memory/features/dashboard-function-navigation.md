---
title: 仪表板功能导航
slug: dashboard-function-navigation
status: delivered
domain: system
when: 仪表板功能导航、泳道图、四应用功能清单
keywords:
  - function-navigation
  - 功能导航
  - /system/dashboard/function-navigation
standard: GET /core/menus/function-navigation 只返回菜单目录与 accessible；页面 /system/dashboard/function-navigation
---

# 仪表板功能导航

## 目标

在仪表板下提供制造运营、质量管理、设备管理、基础数据的功能泳道，点组看页面，点页面直达。

## 何时读 / 禁止另起

- 何时读：功能导航、泳道、四应用功能清单
- 禁止：另起一套菜单源；禁止在目录接口返回业务单据

## 标准入口

| 层 | 标准 |
|----|------|
| BE | `GET /core/menus/function-navigation` → `FunctionNavigationService.build_catalog` |
| FE | `pages/system/dashboard/function-navigation.tsx` |
| 菜单 | BasicLayout 仪表板子项，权限同工作台 `system:application:read` / `system:menu:read` |

## 关键文件

| 角色 | 路径 |
|------|------|
| 目录 | `riveredge-backend/src/core/services/system/function_navigation_service.py` |
| API | `riveredge-backend/src/core/api/menus/menus.py` |
| 页面 | `riveredge-frontend/src/pages/system/dashboard/function-navigation.tsx` |

## 踩坑

- 菜单真源是 navigation-tree；当前 kuaizhizao manifest 未挂 quality-management / equipment-management 路径时，对应列为空，不要手补菜单
- 不可用功能标灰，直达仍走原页面权限

---
title: 客户跟进列表按客户取最新一条
slug: customer-follow-up-latest-per-customer
status: delivered
domain: kuaizhizao-sales
when: 客户跟进列表重复客户、分页总数、详情行编辑、行上报价单销售订单
keywords:
  - latest_per_customer
  - pick_latest_follow_up_ids
  - customer-follow-ups
standard: 列表接口默认每个客户最新一条；历史查询显式 latest_per_customer=false
---

# 客户跟进列表按客户取最新一条

## 目标

客户跟进列表每个客户只显示最新一条，详情仍能看到该客户全部记录。

## 何时读 / 禁止另起

- 何时读：改跟进列表分页、详情近期表、同客户历史
- 禁止：用看板 `dashboard_follow_up_snapshot` 的 latest 代替列表；不要另开历史 URL

## 标准入口

| 层 | 标准 |
|----|------|
| BE | `CustomerFollowUpService.list_follow_ups(..., latest_per_customer=)` |
| 选取 | `pick_latest_follow_up_ids`：`occurred_at` 最新，相同则 `id` 更大 |
| FE 列表 | `customerFollowUpApi.list({ latest_per_customer: true })` |
| FE 历史 | 详情近期表、跟进弹窗关联记录、销售看板最近记录传 `false` |

## 关键文件

| 角色 | 路径 |
|------|------|
| 服务 | `riveredge-backend/src/apps/kuaizhizao/services/customer_follow_up_service.py` |
| 接口 | `riveredge-backend/src/apps/kuaizhizao/api/customer_follow_ups/customer_follow_ups.py` |
| 页面 | `riveredge-frontend/src/apps/kuaizhizao/pages/sales-management/customer-follow-ups/index.tsx` |

## 扩展点

1. 筛选先作用在记录上，再按客户取最新。跟进次数仍是该客户全部未删除记录。
2. 外贸跟进接口不传该参数，服务默认仍按记录分页。
3. 行上打开报价单、销售订单前看对应资源的 read 权限，无权限不导航。

## 踩坑

- 列表默认聚合后，详情如果仍调用不带 `latest_per_customer=false` 的列表，一个客户只会剩一条。

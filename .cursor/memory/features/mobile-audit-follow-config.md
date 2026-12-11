---
title: 移动端报工与领料跟随审核配置
slug: mobile-audit-follow-config
status: delivered
domain: mobile
when: 改手机扫码报工、我的报工、报工审核、生产领料确认，或单据要按组织是否审核决定提交/审核/确认
keywords:
  - uni-audit
  - reporting_record
  - production_picking
  - capabilities
standard: 手机按单据 capabilities 调用 POST /core/uni-audit/{entity}/{id}/{action}，不另读一套业务配置
---

# 移动端报工与领料跟随审核配置

## 目标

组织开审核时，手机能把报工送进待审核，也能先审核领料再确认。免审时不出现这些按钮。

## 何时读 / 禁止另起

- 何时读：扫码报工后停在草稿、报工审核列表空、领料确认被「待审核」拒绝。
- 禁止：不要为了手机去打开「手动建单自动提交」，也不要绕过 uni-audit 直接改状态。

## 标准入口

| 层 | 标准 |
|----|------|
| FE | `features/workshop/audit.uts`；领料在 `features/warehouse/board.uvue` 读 capabilities |
| BE | `POST /core/uni-audit/reporting_record/{id}/submit|submit_review|approve`；`POST /core/uni-audit/production_picking/{id}/submit|approve` |
| 权限 | 报工 `production-execution-reporting:submit|approve`；领料 `inbound:approve` |

## 关键文件

| 角色 | 路径 |
|------|------|
| 报工动作 | `kuaigeyun-client/riveredge-app-mobile/features/workshop/audit.uts` |
| 领料详情 | `kuaigeyun-client/riveredge-app-mobile/features/warehouse/board.uvue` |
| 能力 | `document_action_policy/reporting_record.py`、`warehouse_outbound_hub.py` |

## 扩展点

1. 其它仓储单据若同样「待审核不能确认」，按领料读 `capabilities.approve` / `capabilities.confirm`，不要写死状态文案。

## 踩坑

- 报工审核列表只展示 `capabilities.approve`。草稿要先在扫码结果或我的报工里提交审核。
- 领料开审核时新建单已是待审核，手机第一步是审核通过，通过后状态变为待领料才能确认。

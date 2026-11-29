---
title: 快报表分发治理/免登单组件刷新/制造大屏组件与全链路追溯（spec 231）
slug: kuaireport-distribution-widgets-extensions
status: delivered
domain: kuaireport
when: 改 kuaireport 订阅/分享、大屏组件、追溯页，或 ind_foreign_trade 内外贸客户、kuaiai 引导页时读
keywords:
  - kuaireport 订阅 试发
  - share-access-logs share-settings
  - shared query-metric query-list shared/execute
  - device_card work_order_card oee_board andon_strip pareto_bar
  - sales-order-full-trace material-lifecycle-trace
  - market_scope 国内客户
  - KUAI_GUIDE_APPEND /apps/kuaiai/guide
standard: s148/s149 slices 扩路由 + DashboardWidgets 组件注册 + document-relations trace 复用
---

# 快报表批次 5B（spec 231）

## 目标

订阅治理 CRUD/试发、分享访问日志与就地更新、免登单组件轮询、8 个制造组件、3 张追溯页；外贸 CRM market_scope；kuaiai 实施引导页。

## 何时读 / 禁止另起

- 何时读：改 `slices/s148_share.py`、`s149_distribution.py`、`DashboardWidgets.tsx`、追溯页、`ind_foreign_trade` market_scope、`chat_service.py` capability_mode。
- 禁止：不要在 s149 挂 `/reports/xxx` 前缀路由（会被 s146 `/reports/{report_id:int}` 遮蔽）——订阅路由走 `subscriptions_router` 根级路径再并入模块 `router`；不要在 share 接口绕过 `evaluate_share` 链（is_shared→密码 hash→过期→解锁 cookie→IP CIDR）。

## 标准入口

| 层 | 标准 |
|----|------|
| BE 订阅 | `s149_distribution.py` 底部 `subscriptions_router`（GET/PUT/DELETE `/reports/subscriptions/{id}`、`POST .../run`）；update/delete 必须同步 `ScheduledTaskService`（`scheduled_task_uuid`） |
| BE 分享 | `s148_share.py`：`list_access_logs`、`open_dashboard_widget`、`update_share_settings`、`POST/GET /reports/shared/execute`、`GET /dashboards/shared/query-{metric,list}`；轮询只读且过完整 evaluate_share |
| BE 执行 | 订阅试发复用 `SubscriptionService.execute_subscription`；shared/execute 走 `execute_report` 白名单（KRP-D3，禁任意 SQL） |
| FE 分发 | `pages/distribution/index.tsx`（订阅治理+访问日志 Tab）；`distribution/api.ts` |
| FE 分享 | `ReportSharedView.tsx` 带筛重算；`ShareModal.tsx` edit 模式走 `PUT {type}/{id}/share-settings` |
| FE 组件 | `DashboardWidgets.tsx` 制造组件区（`mfgRows`/`strField`/`numField`/`statusTone`）；样例行常量 `SAMPLE_*`；palette/inspector 注册在 `DashboardDesignPage.tsx`（`MFG_WIDGET_TYPES`） |
| FE 追溯 | `pages/traces/OrderTracePage.tsx`（共享）+ `sales-order-full-trace`/`purchase-order-full-trace`/`material-lifecycle-trace`；桑基复用 kuaizhizao `TraceSankeyChart`，接口 `GET /apps/kuaizhizao/document-relations/{type}/{id}/trace` |
| FE 轮询 | `useSharedWidgetResult(widget, shareToken)`：shareToken 存在且类型在 `SHARED_DATA_WIDGET_TYPES` 才轮询，失败停在旧数据 |
| 权限 | `kuaireport:distribution:display|manage`、`kuaireport:share:manage`、`ind-foreign-trade:follow-up:export`（新增）、`kuaiai:entry:read`（guide） |
| kuaiai | `constants.py KUAI_GUIDE_APPEND` + chat_service `capability_mode=="guide"` 注入；`pages/guide/` 经 `setPendingAssistant`+`openAssistantDrawer` 发首问 |

## 扩展点

1. 新制造组件：注册 `SHARED_DATA_WIDGET_TYPES`（轮询）、`WidgetBody` 分支、`itemHeight`、`MFG_WIDGET_TYPES`+PALETTE+inspector、样例行、CSS `kb-mfg-*`。
2. Logo `source=site` 已接 `useSiteLogoUrl`；新增 source 取值在 logo 分支扩展。
3. ind_foreign_trade 新查询页沿用 `_market_scope()`（闭集 all|export|domestic）与 `_row_market_scope()`（空→domestic，与 kuaizhizao 序列化同口径）；create 默认 export、update 缺省沿用原值。

## 扩展点（review 回填）

- 新制造/数据组件**必须四处注册**：后端 `WIDGET_TYPES`+`DATA_WIDGET_TYPES`（s148 顶部）、前端 `dashboardStage.DATA_WIDGET_TYPES`（保存时透传 `data_source_id`）、`SHARED_DATA_WIDGET_TYPES`（轮询）。漏注册 → 保存 400 / data_source_id 静默丢失 / 轮询 403。
- ind_foreign_trade 查询接口的 `all` 必须经 `_service_market_scope` 翻译为服务层 `crm`（export+domestic）；直接传 `all` 会被字面值精确匹配成空表。`CustomerCreate` schema 默认 `domestic`，create 判"未显式传"用 `body.model_fields_set`。
- 免登分享页站点 Logo：后端 `_dashboard_payload` 注入 `site_logo_url`（site_logo UUID→preview_url），前端 `SharedSiteLogoContext` 透传（`useSiteLogoUrl` 在 shared 路径拿不到站点配置）。
- 大屏组件绑了 `data_source_id` 但 result 为空时**禁止回退样例数据**（`mfgRows`→`MfgEmpty` 空态）；echarts 空→有数据须 `getDom()!==host` 时 dispose 重建。
- document-relations trace 喂 `TraceSankeyChart`：单据类型须在 `traceToSankey.STAGE_RANK` 有 rank，否则落默认 50 被 `dropBackwardSankeyLinks` 误丢真实边；direction 映射 upstream→backward/downstream→forward；`shared/execute` 等公开写端点须加 `interactive_client_guard._EXEMPT_PREFIXES`。

## 踩坑

- FastAPI 先匹配静态段：`/reports/subscriptions/{id}` 不能挂在 `/reports/{report_id:int}` 后面。
- 免登轮询失败必须静默（TV 场景），不得打断整屏。
- `TestClient` 会持久化分享解锁 cookie（`kuaireport_share_unlock`），断言锁定态前先清 cookie。
- 工作区 kuaioa manifest 未提交 audit 重复声明会炸 audit_registry：测试用 `APPS_MANIFEST_DIR` 临时镜像（剔除重复项）绕过，勿改用户文件。
- `PurchaseOrderListResponse` 用 `data` 字段（非 `items`）；SalesOrder 列表直接返回数组。

## 关联

- spec：`docs/04.specs/231.kuaireport-distribution-widgets-and-extensions.md`；总账 `docs/02.requirements/26.*` G5-REPORT-DIST/G5-FT-CRM/G5-AI-GUIDE 已勾选
- 视觉规范：`.agents/skills/dashboard-visual/SKILL.md`
- kuaiai 报表问数工具待 spec 221 后接（勿提前开放）

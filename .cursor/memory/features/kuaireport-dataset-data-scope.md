---
title: 数据集用户级数据范围与 AI 报表问数
slug: kuaireport-dataset-data-scope
status: delivered
domain: kuaireport
when: 数据集 SQL 加数据域范围、报表问数 Tool、execute_report 传 user、data_domain/data_scope_field
keywords:
  - data_domain
  - data_scope_field
  - resolve_scope_user_ids
  - _inject_scope_filter_sql
  - list_accessible_reports
  - execute_report
  - report_query
standard: 数据集执行器 DatasetService.execute_query 统一注入用户级范围；AI 问数走 apps/kuaiai/services/tools/report_query.py
---

# 数据集用户级数据范围与 AI 报表问数

## 目标

SQL 数据集声明数据域后，报表/预览/AI 查询按当前用户 DataScope 收敛行级明细，与业务列表页口径一致（spec 221；spec 231 开放项收口）。

## 何时读 / 禁止另起

- 何时读：改 `DatasetService` 执行链、给数据集挂数据域、加 AI 报表 Tool、免登分享/订阅范围口径评审
- 禁止：不要在各调用方手写行过滤；不要绕过 `enforce_grant_view` 直接执行报表给 AI

## 标准入口

| 层 | 标准 |
|----|------|
| BE 元数据 | `Dataset.data_domain`（资源键如 `kuaizhizao:sales-order`）+ `data_scope_field`（结果集归属人用户 id 列名），Create/Update schema 已放开，迁移 `998_20261128120000` |
| BE 执行 | `DatasetService.execute_query(..., user=None)`：声明数据域（任一字段非空）+ 有 user 时，缺一字段或非 sql 类型 → 失败关闭返回错误；`DataScopeService.resolve_scope_user_ids` → `None`=不限制 / `[]`=无可见行 / `list[int]`=归属人集合；`_inject_scope_filter_sql` 外包子查询 `IN (:__scope_N)`，空集 `WHERE 1=0` |
| BE 报表 | `execute_report(..., user=None)` → `_load_rows`/`_execute_platform_dataset` → `run_dataset_query` 全链透传 |
| 权限 | 执行前 `enforce_grant_view`；AI 工具权限码 `kuaireport:report:display` / `kuaireport:report:execute` |
| AI | `apps/kuaiai/services/tools/report_query.py`：`list_accessible_reports` / `execute_report`，handler 经 manifest `ai_tools` 注册，须在 `constants.ENABLED_TOOL_NAMES` 闭集登记 |

## 关键文件

| 角色 | 路径 |
|------|------|
| 范围解析 | `riveredge-backend/src/core/services/authorization/data_scope_service.py`（`resolve_scope_user_ids`） |
| 执行注入 | `riveredge-backend/src/core/services/data/dataset_service.py`（`execute_query` / `_inject_scope_filter_sql` / `_execute_sql_query`） |
| 报表链 | `riveredge-backend/src/apps/kuaireport/services/execute_service.py`、`api/execute.py`、`slices/s146_center.py`（excel 导出 `viewer`） |
| AI 工具 | `riveredge-backend/src/apps/kuaiai/services/tools/report_query.py`、`manifest.json`、`constants.py` |
| 测试 | `tests/core/services/data/test_dataset_sql_scope_injection.py`、`tests/core/services/test_data_scope_multi_role.py` |

## 扩展点

1. 数据集声明数据域后，结果集**必须投影范围字段列**，否则外层 `WHERE 列 IN` 由数据库报错（失败关闭）
2. `resolve_scope_user_ids` 投影口径与 `apply()` 对齐：任一 ALL/管理员旁路/无策略厂内默认→不限制；SELF→本人；DEPARTMENT→部门成员并集；**无法投影为归属人 id 的情形一律 `[]` 失败关闭**——画像挂 `no_policy_default_resolver` / `self_scope_resolver` / `partner_code_field`（外部合作方编码维）、混合外部角色的策略、`scope_custom`/未知类型均不贡献集合（宁缺勿滥，禁止向放开方向偏移）
3. 投影是单字段近似（`data_scope_field` 一维）：`apply` 的待审批人并集、DEPARTMENT 的 `department_uuid_field` 维、SELF 双字段不投影——数据集侧只会少看不会多看
4. 无 user 的调用方（免登分享 `s148`、订阅调度、内部同步/push/preview 系统流）仅租户隔离——这是 spec 221 记录的例外；登录态准入点已全部透传：`/reports/{id}/execute`、excel 导出、数据集预览（core+kuaiconnect）、`/code/{code}/query`、`/metrics/by-page`、向导 preview/fields（s150）、看板预览（s148 `SourceExecutor` 契约）、kuaiai 工具
5. api/sql_write 类型声明数据域 + user → 执行器失败关闭返回错误（非 SQL 无法注入）；未声明维持现状
6. `data_domain`/`data_scope_field` schema 层有标识符校验 + 成对校验（Create 模型校验、Update 合并后校验）；前端表单未开放，走 API 登记；填错资源键按「无角色授予 → 空集合」失败关闭

## 踩坑

- `execute_report` 链路所有测试 fake（`fake_execute`/`fake_run`）签名须加 `user=None` kwarg；`ENABLED_TOOL_NAMES` 与两处测试闭集（`test_s2_tools._EXPECTED_PERMISSIONS`、`test_spec190_tool_rename._EXPECTED_CLOSED_SET`）新增 Tool 时同步登记
- `export_full_excel` 不要在函数体内 `User.get_or_none` 回查——切片测试无 DB 连接；调用方直接传 `current_user`
- 迁移号按 14 位时间戳续接 `998_`（严禁续接连续号）

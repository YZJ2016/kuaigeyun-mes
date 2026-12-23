---
title: 集团账户与员工档案分配
slug: group-account-distribution
status: delivered
domain: organization
when: 集团下发系统账户或 OA 员工、调整临时密码/强制改密、受控账户字段锁定、员工显式绑定账户、同步/脱离/取消账户或员工分配时必须读
keywords:
  - group-account-distribution
  - GroupAccountDistributionService
  - assert_system_account_fields_editable
  - assert_employee_fields_editable
  - must_change_password
  - sourceRecordUuids
standard: 后端唯一入口是 core/services/organization/group_account_distribution_service.py 与 users/employees 的 group-assignments API
---

# 集团账户与员工档案分配

## 目标

管控型集团把系统账户或 OA 员工档案下发到直属子公司；账户建立独立登录身份并强制改密，员工档案不隐式创建或绑定账户。

## 何时读 / 禁止另起

- 何时读：新增集团人员下发入口、调整账户/员工锁定字段、修改用户编辑/批量编辑/个人资料/员工编辑/员工绑定账户路径、调整 `:assign` 权限。
- 禁止：不要复制源账户凭据、角色、管理员身份、部门职位或默认登录范围；不要在员工下发时隐式创建或绑定登录账户；不要另建一套关系表或锁字段规则。

## 标准入口

| 层 | 标准 |
|----|------|
| FE | 用户/员工列表与详情只调用 `groupAssignment.ts` 暴露的 `/users/group-assignments/*`、`/employees/group-assignments/*` |
| BE | `GroupAccountDistributionService`；普通写路径先走 `assert_system_account_fields_editable` / `assert_employee_fields_editable` |
| 权限 | 读取复用 `system:user:read`、`kuaioa:employee:read`；分配动作使用 `system:user:assign`、`kuaioa:employee:assign` |

## 关键文件

| 角色 | 路径 |
|------|------|
| 分配领域服务 | `riveredge-backend/src/core/services/organization/group_account_distribution_service.py` |
| 固定锁定字段 | `riveredge-backend/src/core/services/organization/group_assignment_field_locks.py` |
| API Schema | `riveredge-backend/src/core/schemas/group_assignment.py` |
| 用户 API | `riveredge-backend/src/core/api/users/users.py` |
| 员工 API | `riveredge-backend/src/apps/kuaioa/api/employees.py` |
| 关系底座 | `riveredge-backend/src/infra/services/group_assignment_service.py`、`riveredge-backend/src/infra/models/group_assignment.py` |
| 聚焦测试 | `riveredge-backend/tests/core/services/test_group_account_distribution.py` |

## 扩展点

1. 调整账户锁定字段：改 `SYSTEM_ACCOUNT_LOCKED_FIELDS` 后核对用户普通编辑、批量编辑、管理员管理、个人资料与入职/离职相关写路径。
2. 调整员工锁定字段：改 `EMPLOYEE_LOCKED_FIELDS` 后核对员工编辑、批量导入/编辑、账户绑定与 OA 侧档案写路径。
3. 新增对象类型必须复用 `GroupAssignmentService` 平台级关系，并在复制、同码认领、同步、脱离/取消四个动作逐条事务化。

## 过程

1. 系统账户下发为目标组织独立账户，按目标组织密码策略生成临时密码，只写散列并设置 `must_change_password=True`、`source='group_assignment'`。
2. 员工下发复制 `EMPLOYEE_COPY_FIELDS`；目标 `user_id`、入离职接收人与证件文件为空，后续可由子公司管理员显式绑定账户。
3. `claim` 只在名称等身份字段不冲突时认领先存记录；冲突直接失败，不写关系、不覆盖目标。
4. `sync/release/cancel` 均以 `sourceRecordUuids`（可加 `targetTenantIds`）定位来源记录；解除动作保留目标记录，只改变分配关系状态。

## 踩坑

- 临时密码不能进接口响应或日志；测试只验证散列可认证，真实交付依赖子公司管理员重置/线下交付流程。
- `user_id` 不属于员工锁定字段；受控员工允许显式绑定登录账户，但绑定动作不能改写员工锁定身份字段。
- 平台级分配关系不走普通租户隔离；所有关系查询都必须显式带 source/target tenant 与对象类型。
- 普通编辑、批量编辑、个人资料编辑、员工编辑都可能绕过入口校验，必须在服务层统一拦截锁定字段。

## 关联

- `features/group-master-data-distribution.md`
- `principles/reuse-existing-patterns.md`
- `principles/api-write-protection.md`

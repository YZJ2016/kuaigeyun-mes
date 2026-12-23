---
title: 集团主数据分配与受控字段
slug: group-master-data-distribution
status: delivered
domain: master-data
when: 物料/客户/供应商集团分配、同码认领、受控字段锁定、同步变更、脱离管控或取消分配时必须读
keywords:
  - group-data-distribution
  - GroupDataDistributionService
  - assert_group_update_allowed
  - filter_records_with_locked_changes
  - sameCodeStrategy
  - sourceRecordUuids
standard: 后端唯一入口是 apps/master_data/services/group_distribution_service.py 与 /group-data-distribution API
---

# 集团主数据分配与受控字段

## 目标

管控型集团将物料、客户、供应商分配或认领给直属子公司；锁定字段由集团同步，子公司只能改未锁定字段。

## 何时读 / 禁止另起

- 何时读：新增集团主数据分配入口、调整锁定字段、接入前端分配弹窗/列表、修改物料/客户/供应商批量编辑或入站同步写路径。
- 禁止：不要另写一套分配关系表、复制逻辑或前端直改锁定字段的规则；必须复用 526 的 `GroupAssignmentService` 与 527 的守卫函数。

## 标准入口

| 层 | 标准 |
|----|------|
| FE | 后续 530/531 页面只调用 `/group-data-distribution/*`；前端不做业务复制与锁定判定 |
| BE | `GroupDataDistributionService`；普通写路径先走 `assert_group_update_allowed` / `filter_records_with_locked_changes` |
| 权限 | 读取复用对象 `:read`；分配/同步/脱离/取消使用对象 `:assign`（`master-data:material:assign`、`master-data:supply-chain:customer:assign`、`master-data:supply-chain:supplier:assign`），经 `ensure_permission_codes` 校验 |

## 关键文件

| 角色 | 路径 |
|------|------|
| 分配领域服务 | `riveredge-backend/src/apps/master_data/services/group_distribution_service.py` |
| API 路由 | `riveredge-backend/src/apps/master_data/api/group_distribution.py` |
| API Schema | `riveredge-backend/src/apps/master_data/schemas/group_distribution_schemas.py` |
| 关系底座 | `riveredge-backend/src/infra/services/group_assignment_service.py`、`riveredge-backend/src/infra/models/group_assignment.py` |
| 聚焦测试 | `riveredge-backend/tests/apps/master_data/services/test_group_data_distribution.py` |

## 扩展点

1. 新增对象类型：扩 `OBJECT_TYPES`、`MODEL_BY_TYPE`、`COPY_FIELDS_BY_TYPE`、`LOCKED_FIELDS_BY_TYPE`、API `_OBJECT_PERMISSION_MODULE`，并逐条审计该对象全部写路径。
2. 新增/调整锁定字段：改 `LOCKED_FIELDS_BY_TYPE` 后必须核对所有直接 `update_from_dict().save()`、批量写、导入、入站同步及级联改写路径。
3. 目标组织本地引用不复制：物料分组、工艺路线、批/序列号规则、质检、source_config/defaults/扩展字段、客户池/业务员、采购员/评级保持目标自管。

## 过程

1. 分配复用平台级关系表；目标复制/认领与关系创建在同一数据库事务内。
2. 同码策略：`claim` 对名称、主编码、规格、基础单位、属性组合/税号等冲突直接拒绝；`skip` 不覆盖目标本地记录。
3. `release` 保留目标记录并解除后续管控；`cancel` 表示取消分配关系，两者均以 `sourceRecordUuids`（可加 `targetTenantIds`）定位来源记录，同一动作幂等完成。
4. 单位编码重命名会跨租户级联 `base_unit/units`，已改用逐记录过滤而不是整批无条件改名。

## 踩坑

- 不能只看普通编辑入口：物料批量维护、来源类型变更、入站同步（物料/客户/供应商/多单位/批次/库存）、需求计算回填、单位重命名、物料编码合并都可能写锁定字段。
- 同步/导入整批写入不要物化全表；先在关系表缩小受控 UUID，再逐记录比较 canonical JSON。
- 平台级分配关系不带普通租户过滤；读取和写入关系时必须显式传 source/target tenant。

## 关联

- `principles/reuse-existing-patterns.md`
- `principles/api-write-protection.md`

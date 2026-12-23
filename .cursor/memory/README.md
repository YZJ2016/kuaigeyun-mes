# 快格云开发记忆库

供 Agent **先检索、再实现**。同类需求只允许一套标准做法；代码合入后必须在此落笔记。

位置：`.cursor/memory/`（仓库内永久，随 git）。跨仓总纲与文档索引见外层 `../AGENTS.md` 与 `../docs/00.doc-map.md`。

## Agent 读取协议（每次开发先做）

MES 改代码时，**先按总纲与总索引定位边界**，再用本文件做功能路由。细则：`principles/mes-vault-index.md`。

1. 总纲与索引：[外层 AGENTS.md](../../../AGENTS.md) → [外层文档地图](../../../docs/00.doc-map.md)
2. **再读本文件**：用下方「关键词路由」对上任务，不要通读全部 features。
3. **打开命中笔记**：只读 `when` 匹配的 1～3 篇。
4. **对齐标准入口**：按笔记里的组件 / API / 扩展点改，禁止平行第二套。
5. **交付后按需回写**：复制 `features/_TEMPLATE.md` → `features/<slug>.md`，并在本文件索引表加一行。书写细则：`principles/memory-note-format.md`。

Grep 建议：在 `.cursor/memory/` 搜任务里的组件名、权限码、`source_type`、脚本名。frontmatter 的 `keywords` 就是为这次检索准备的。

## 关键词路由

| 任务在说… | 先读 |
|-----------|------|
| **新建 PC 页、新列表、新单据、脚手架、缺新建按钮、showCreateButton、没按规范** | **`principles/new-pc-page-hard-gate.md`** → 外层根仓 **`../.agents/skills/new-document-page/SKILL.md`** → AOCI `keyword=new-document-page`；**禁止等用户口头提醒** |
| 工位服务器设置、开发态工单不是设置地址、X-Station-Api-Origin | `features/station-settings-api-origin.md` |
| 工位人脸录入、已录入账号采样、设备设置录脸、触屏专用角色 | `features/station-face-settings-manage.md` |
| 工位指派给我、班组派工、assigned_worker_id 看不到班组工单 | `features/station-assigned-wo-includes-team.md` |
| 工位齐套缺料顶栏叫料、呼叫闪烁、安灯发起呼叫预警 | `features/station-shortage-andon-call.md` |
| 工位工单筛选固定/共享对齐、workOrderQueue | `features/station-wo-queue-shared-filter.md` |
| 交接班摘要全 0、device_info.workstation_id、shift summary | `features/station-shift-handover-summary.md` |
| 工位工时计时、暂停含停机、多次报工翻倍 | `features/station-work-hours-timer.md` |
| 工序暂停与 PC/移动对齐、停机原因码 | `features/station-pause-cross-client.md` |
| 生产入库待入库筛出退料、待退料混入 | `features/inbound-hub-pending-excludes-returns.md` |
| 确认落行、库位占位、确认主数量 | `features/confirm-line-plan.md` |
| 采购行税率、0% 被改成 13%、coalesce_purchase_tax_percent | `features/purchase-line-tax-rate.md` |
| 工单拆分状态、已拆分主单开工 | `features/work-order-execution-status.md` |
| 工单手填子件、无成品 BOM 开单、BOM 版本标题提示 | `features/work-order-manual-components.md` |
| 工单发号取原材料批次、raw_material_batch、previewTracking | `features/work-order-raw-batch-serial-context.md` |
| 工单工序计划委外快照、卡片标题计划委外 | `features/work-order-planned-outsource-snapshot.md` |
| 工单保存草稿不自动提交、skipPostCreateLifecycle | `features/work-order-explicit-save-draft.md` |
| 发票审核立账、complete_finance_document_approval | `features/finance-approval-completion.md` |
| 收票补写、已收完行上限为零、应付删除保护、下推目标已删除 | `features/purchase-receipt-invoice-protection.md` |
| 下游占用、草稿占用、可下推余量 | `features/downstream-draft-occupancy.md` |
| 返工单起始工序不显示、返工报工起始工序 | `features/rework-order-start-operation-display.md` |
| 生产工单二次拆分、列表看不到子单、拆分子单进度串、拆分完工进度 0% | `features/work-order-nested-split-list-tree.md` |
| 需求计算 BOM 版本、下推工单 BOM 不一致、MRP 齐套版本 | `features/mrp-work-order-bom-snapshot.md` |
| 追溯报告导出、Maximum call stack、桑基图爆栈、快制造应用加载错误 | `features/traceability-sankey-stack-overflow.md` |
| 工位字被裁、看不清、ellipsis、中区滚不动 | `features/station-hmi-info-visibility.md` |
| 移动端 S2 门禁、代报 assign、仓储 confirm、tokenRefresh 误登出 | `features/mobile-v2-s2-contract-fixes.md` |
| 移动端报工提交审核、领料待审核后再确认、跟随组织审核配置 | `features/mobile-audit-follow-config.md` |
| 多仓拓扑、跨端落点、kuaigeyun-client、4 PRO 真源 | `principles/three-repo-map.md` |
| AOCI blocked orphan、gitignore pro 应用、maintain 无 candidates | `features/aoci-safe-inventory-orphan.md` |
| 跨仓文档、架构总索引、PC/Mobile/Station 落点 | `principles/mes-vault-index.md` → `../docs/00.doc-map.md` |
| 即时库存同步、batch_no 非空、无批号 | `features/inventory-sync-empty-batch-no.md` |
| 收发存入出方向、线边备料、不良隔离、staging_to_line | `features/inventory-movement-report-sign.md` |
| 同步/推送 Hub、外推、DocumentPush、preferIds、`:sync` / `:push` | `features/sync-push-hub-master-data.md` |
| 多单位/批号管理/库位关系同步、其他同步下拉、location-ref | `features/master-data-inbound-sync-domains.md` |
| SyncFromSource、多源映射、只补缺字段、match_key 合并 | `features/sync-from-source-multi-source-merge.md` |
| 通知仓库 504、服务器暂时不可用、NestedTransaction 死锁 | `features/notify-warehouse-nested-tx-deadlock.md` |
| BOM 外领料、allow_non_bom_production_issue、工单取单加料 | `features/non-bom-production-picking.md` |
| 领用人带出领用部门、换人覆盖部门、生产领料/工单领料/其他出库 | `features/picking-department-from-person.md` |
| 企业微信、消息提醒推企微、push wecom、站内信不进企微 | `features/wecom-push-from-pc-messages.md` |
| 审批完成重复通知、通知漏发补投、dedupe_key、core_message_logs outbox | `features/approval-completion-notification-outbox.md` |
| UniTable 返回保留查询页码、reset 不复活旧查询、disableListReturnState | `features/unitable-list-return-state.md` |
| UniTable 列设置自定义区、斑马纹、自动测量列宽、列展示上方 | `features/unitable-setting-custom-section.md` |
| 单位/物料同步串扰、单位写成物料编码、query_measureunits | `features/unit-material-sync-decouple.md` |
| 单位显示成编码、库存/工单见吨(T)、MaterialUnitLabel、单位名称 | `features/material-unit-display-name.md` |
| 来源类型转换没生效、FErpClsID、source_type 仍 Buy | `features/sync-material-source-type-conversion.md` |
| 99 开头物料、存货类别资产、CHLB08_SYS | `features/material-sync-asset-category-prefix.md` |
| 客户跟进列表每个客户一条、最新跟进、行内编辑 | `features/customer-follow-up-latest-per-customer.md` |
| BOM 主副数量长尾小数、分子分母换算、1.04 克 | `features/bom-unit-fraction-quantity.md` |
| BOM 自制件下拉空、mainMaterialScope make 找不到 | `features/bom-main-material-make-scope.md` |
| 物料分组空拉、BD_MATERIALGROUP、FormId 名对体错 | `features/sync-material-group-empty-pull.md` |
| entry / FEntity、嵌套明细摊平、`normalizeApiBodyToRows` | `features/sync-from-source-nested-detail-expand.md` |
| BOM `line_key`、父件+子件匹配键 | `features/sync-bom-line-key-derived.md` |
| 苍穹增量、水位、无变更跳过、batchQuery | `features/sync-from-source-cosmic-incremental.md` |
| 仓库列表、createorg_number、苍穹组织编码 | `features/cosmic-warehouse-createorg.md` |
| 导入 limit 2000、物料列表 le、采购订单 Excel | `features/list-api-import-limit.md` |
| 业务自动化、需求计算自动执行、采购自动审核、收货通知自动下推 | `features/planning-procurement-automation.md` |
| 定时任务、Taskiq、缺少 event、租户隔离 | `features/scheduled-task-tenant-isolation-event.md` |
| Taskiq worker 停滞退出、领任务失活、事件循环心跳 180 秒 | `features/taskiq-worker-stall-exit.md` |
| 数据备份、任务堆积、pending 卡住、reclaim | `features/data-backup-stalled-reclaim.md` |
| 数据备份定时、对象存储落点、保留天数/份数清理 | `features/data-backup-policy-schedule-storage.md` |
| 应用连接器 RustFS、S3 兼容存储、文件/备份落点 | `features/connector-storage-rustfs.md` |
| 备份一开始失败、error=`read`、UnsupportedOperation | `features/data-backup-csv-dump-newline.md` |
| 备份下载 Connection Failed、ERR_CONNECTION_REFUSED | `features/data-backup-download-same-origin.md` |
| 平台管理员全平台备份、backup_scope=all | `features/data-backup-platform-all-tenants.md` |
| 备份列表卡死、Worker 未知、解压 dump | `features/data-backup-list-no-zip-extract.md` |
| 租户恢复 parent_id、部门树 FK、fk_core_departments_parent_id | `features/tenant-restore-self-fk-nullify.md` |
| 备份恢复 ID/UUID 对不上、软引用未跟偏移 | `features/data-backup-restore-id-align.md` |
| 快数采、kuaiiot、MES 写回、边缘协议、fill_target | `features/kuaiiot-phased-hardening.md` |
| 快视觉、kuaivision、视觉入站、检测记录、边缘节点 Token | `features/kuaivision-p0-shell.md` |
| 快视觉边缘、edge-agent、心跳、厚度步骤 POC、bump-config | `features/kuaivision-p2-edge.md` |
| 快视觉样本、模型制品、保留天数、运维告警、promote-sample | `features/kuaivision-p3-governance.md` |
| 编码规则、页面配置、testGenerateCode、编号预览慢 | `features/code-rule-page-config-load.md` |
| 示范库预置、重复预置、SERIAL_DEMO_BLADE、BATCH_DEMO_RAW、刀片序列号 | `features/rule-demo-library-preset.md` |
| 设备台账、车间/产线/工位快速新增、UniDropdown.quickCreate | `features/equipment-factory-binding-quick-add.md` |
| 工装保养/维修方案、快速新建保养项/维修项、bulkAdd.quickCreate | `features/tool-scheme-item-quick-create.md` |
| 好力 GO 模具/设备台账批量导出、导出选中 | `features/haoligo-ledger-batch-export.md` |
| 月度工厂台账提交财务、开票信息、finance_submitted | `features/haoligo-monthly-ledger-submit-finance.md` |
| 订单跟踪发货付款、排产完成拆分、submit-production | `features/haoligo-order-tracking-workflow.md` |
| 产出单扫码带出生产部门、注塑机/设备产出单 | `features/haoligo-output-record-production-dept.md` |
| 质检方案快速新建、方案类型空白、defaultPlanType | `features/inspection-plan-quick-type-default.md` |
| 委外检验、质量巡检、OSQC、plan_type outsource/patrol | `features/quality-outsource-patrol.md` |
| 图纸气泡标注、drawing_balloon、FAI 导入特性、PRO OCR | `features/drawing-balloon-sheet-pro.md` |
| 定制图纸详情、主文件附加文件、afterBasic、FilePreviewModal | `features/funide-oa-drawing-detail-files-section.md` |
| 设备管理附件预览、计量证书、校准记录「N 个附件」、DocumentAttachmentsReadonly | `features/equipment-attachment-online-preview.md` |
| 客诉 8D、工作台跳系统首页、eight-d-reports/:id、host-mirror | `features/funide-oa-eight-d-workbench-route.md` |
| 图纸下发保存没反应、图档发放部门使用人、issueDepartmentId | `features/funide-oa-drawing-distribution-party.md` |
| 产品固件软件12位编码、软件描述、software_description | `features/funide-oa-firmware-software-description.md` |
| 研发电子/结构菜单、2D/3D/模具交付物、试验委托 general | `features/funide-oa-rd-electronics-structure-menu.md` |
| 交付物类型字典、RD_DELIVERABLE_TYPE、快速新增类型 | `features/rd-deliverable-type-dictionary.md` |
| 构建 dist、deploy、H5、launch.dev、fast-deploy、开机自启 install-service | `features/fast-deploy-scripts.md` |
| APP 转 PRO、compose、财务管理托管、数据中心占位 | `features/app-pro-migration-compose.md` |
| 应用中心开关慢、启用禁用卡顿、ensure_permissions force | `features/app-enable-disable-perf.md` |
| 侧栏本地生产不一致、菜单接管抢 is_active、财务管理缺分组 | `features/menu-takeover-single-source.md` |
| 菜单同步仍平铺、menu_config 过期、只认后端 manifest | `features/menu-config-disk-manifest-source.md` |
| KU-AI 能力矩阵、调用分析、insights 菜单、hub 加载慢 | `features/kuaiai-insights-in-hub.md` |
| KU-AI 异常感知、Pulse 下线 | `features/kuaiai-pulse-offline.md` |
| KU-AI 信任中心下线 | `features/kuaiai-trust-offline.md` |
| KU-AI 只读 Tool、ai_tools 注册、SOP 知识同步、工艺路线 AI 查询 | `features/kuaiai-scene-tools-pattern.md` |
| 报表订阅治理、分享访问日志、免登大屏轮询、制造大屏组件、全链路追溯页、外贸内外贸客户、KU-AI 引导页 | `features/kuaireport-distribution-widgets-extensions.md` |
| 数据集数据域、data_scope_field、报表问数 Tool、execute_report 传 user | `features/kuaireport-dataset-data-scope.md` |
| 构建推送、要不要编前端、只改后端怎么推、web/H5/工位选哪条 | `principles/code-push-routing.md` + 规则 `build-push-aoci.mdc` |
| 构建推送前 AOCI、提交前先索引、要不要跑 AOCI、每次 push 是否 maintain | `principles/aoci-git-commit.md` |
| riveredge-app 组装、mklink、工位/TV/小程序私仓 | `features/riveredge-app-client-junctions.md` |
| kuaicaiwu receivable ModuleNotFound、compose 空壳、external_master_data_sync | `features/compose-kuaicaiwu-empty-husk.md` |
| 回显权限、display、reference_resources、轻办公人事选人/车间回显、预设角色物料回显 | `features/permission-display-echo.md` |
| 轻办公报销单、费用报销、kuaioa_expense、报销明细 | `features/kuaioa-expense-reimbursement.md` |
| 研发体系归档合并、交付物归档列、阶段门归档校验、归档关联弹窗、建议书下推研发项目、BOM多级展开导入、RD_DELIVERABLE_TYPE | `features/kuaiplm-system-archive-merge.md` |
| 年度工资统计、车间联动人员、月度工资宽表导入、annual-stats | `features/kuaioa-annual-payroll-stats-import.md` |
| 请假考勤没扣、代录请假、apply_leave_to_attendance、半天假仍正常、自动通过撤销审核 | `features/leave-attendance-employee-match.md` |
| 月度考勤选产线后人员空白、分产线刷新名单 | `features/kuaioa-attendance-line-roster.md` |
| 入离职登记接收人、人员接收人、车间主任通知、employee-movements recipient | `features/kuaioa-employee-movement-recipient.md` |
| 生活费预支勾选带动发放表、living-payout 独立权限 | `features/kuaioa-living-payout-permission-split.md` |
| 取单 403、pull-lines 要不要开查看、来源筛选项直调 list | `features/pull-source-display-echo.md` |
| 采购合计取舍、单价 0.195 合计 0.20、DocumentAmountSummary | `features/document-amount-summary-precision.md` |
| 数值精度、数量/单价/金额小数位、0–6、configTree max | `features/numeric-precision-decimal-places-6.md` |
| 往来对账单下推付款申请/采购收票、开票日期 | `features/partner-statement-push-invoice-date.md` |
| 采购收票预览、开票明细、进项发票源单物料 | `features/purchase-invoice-pull-detail-lines.md` |
| 发票币种、取单预填、列表币种列、历史回填 | `features/invoice-currency.md` |
| 收票优惠 discount_amount、W=I+D、审核生应付、优惠应付早退 | `features/purchase-invoice-discount-approval-payable.md` |
| 选物料 403、仅回显加载物料列表失败、UniMaterialSelect | `features/uni-material-select-reference-display.md` |
| 个性化主题保存后又暗、偏好与标签互相冲掉、jsonb merge | `features/user-preference-atomic-merge.md` |
| 单据明细客户料号、伙伴料号、material_model、document_line_material_snapshot | `features/document-line-partner-material-snapshot.md` |
| 建议供应商无搜索、SupplierSelectDropdown、UniDropdown 可搜 | `features/supplier-select-dropdown.md` |
| 客户供应商多收付款账户、settlementAccounts、付款账户 | `features/partner-settlement-accounts.md` |
| 付款申请、采购请款、push_payment_application、可请款占用 | `features/payment-application-procurement.md` |
| 付款单来源单据、打印导出、FINANCE_PAYMENT_PRINT | `features/finance-payment-source-print.md` |
| 单据打印独立页面、保存 Excel、采购订单打印费用、付款申请打印次数 | `features/document-print-preview-page.md` |
| 付款凭证必传、requirePaymentVoucher、付款申请要求上传凭证 | `features/payment-require-voucher.md` |
| 期初余额、科目余额表有期初期初页没有、应交税费 2221、非末级残留期初、rollup | `features/gl-nonleaf-opening-residual.md` |
| 其他费用收入、其他费用支出、支出申请、收支类别、other_income / other_expense_application | `features/finance-other-misc-vouchers.md` |
| 其他费用应收应付、misc_voucher_finance_bridge、确认收款付款 | `features/finance-other-misc-ar-ap-chain.md` |
| 应付/应收审核要点两遍、流程过了单据仍待审、FinanceService | `features/finance-ar-ap-audit-writeback.md` |
| 新建销售订单很慢、进页预拉物料 2000 | `features/sales-order-form-material-preload.md` |
| 销售订单列表慢、菜单销售订单徽章不显示 | `features/sales-order-list-perf-menu-badge.md` |
| 销售出库回写已交数量、同物料多行不分配、表头挂出库出现在物料页 | `features/sales-delivery-order-line-writeback.md` |
| 销售订单行客户订单号、customer_order_no_is_explicit、发货通知不选仓库、通知仓库时选仓 | `features/sales-line-customer-order-no.md` |
| 对账单双单价、打印精简列、客户订单号末列、对账 PDF 打印 | `features/partner-statement-pricing-print-contract.md` |
| 备份上传撑断、transfer_id、下载进度保护、备份进度局部刷新 | `features/backup-transfer-progress.md` |
| 后补应付挂已收发票、PI→PY→PK、allocated_amount、收票占用重复 | `features/purchase-payable-existing-invoices.md` |
| 手机其他费用类别、可引用部门、reference-display 部门 | `features/mobile-expense-reference-department.md` |
| 角色同步创建职位、职位代码已存在 | `features/role-create-position-reuse-code.md` |
| 角色关联用户搜索、添加关联用户、searchUserDisplay keyword | `features/role-linked-user-search.md` |
| SOP 配错物料、工序兜底、QC 分域 | `features/sop-shopfloor-match-domain.md` |
| Modal 点击穿透、portal 冒泡、遮罩点到列表、maskProps | `features/modal-portal-click-isolation.md` |
| 工作台更新说明、platformUpdateLog、版本卡 | `features/platform-update-log.md` |
| 运营看板、参观模式、visit_mode、手填指标 | `features/business-board-visit-mode.md` |
| 仪表板功能导航、泳道、function-navigation | `features/dashboard-function-navigation.md` |
| 价格本批量登记、bulk、partner-price-book | `features/partner-price-book-bulk-register.md` |
| 简易/加强密码、password_mode、强制改密、站点登录密码策略 | `features/tenant-password-policy.md` |
| 流程造数、sim_mode、场景段、BusinessClock、Kit 预检、操作用户、质检旁路、flow-generate job | `features/flow-data-generate-operator-modes.md` |
| 设备点检造数、保养执行造数、点检单导入 | `features/equipment-ops-data-generate.md` |
| 点检计划已拆除、DJJH、勿再实现计划层、造数改选点检单 | `features/equipment-spot-check-plan.md` |
| 应用初始化缓慢、首次组织引导、消息模板预设、失败重试 | `features/tenant-bootstrap-initialization.md` |
| 保养计划方案真源、设备绑定、维护类型周期 | `features/maintenance-plan-scheme-bind.md` |
| 移动/工位点检跟绑定、保养执行带计划方案 | `features/equip-ops-scheme-bind-clients.md` |
| 审核反审核、空壳待审、writeback_failure、revoke_noop | `features/pc-audit-unreview-empty-pending.md` |
| 审批人解析失败残留待审、无待办 pending 关闭、taskless_closed | `features/approval-orphan-pending-cleanup.md` |
| 终审撤销回到上一级、终审人无审核按钮、撤销应留终审人待办可再审 | `features/audit-revoke-reopen-final-node.md` |
| 审批流撤回反审、viewer_can_revoke、allowSubmitterWithdraw、recall_own | `features/approval-flow-withdraw-revoke-policy.md` |
| 手机待我审批、UniAudit 门控、executeUniAuditAction | `features/mobile-approval-uni-audit-parity.md` |
| /mobile/approval/detail、移动审批附件 PDF、pdf.js 中文缺字/重影 | `features/mobile-approval-pdf-preview.md` |
| 驳回上一级、驳回到制单人、reject_target、reject_options | `features/audit-reject-targets.md` |
| 采购订单采购员空白、不含税金额不能改、金额单价互算 | `features/purchase-order-buyer-amount-edit.md` |
| 采购变更已入库阻断、变更价税列、订单履约页签、保存草稿不送审、申请下推不填单价 | `features/purchase-order-progress-change-and-draft.md` |
| 采购申请到货日带入行、行到货日必填、required_date | `features/purchase-requisition-line-delivery-carry.md` |
| 采购申请分批余量、实际占用、草稿队列建单、取单日期 NameError | `features/purchase-requisition-open-quantity-draft-handoff.md` |
| 采购申请有权限列表空、角标有数、钉住草稿已驳回无单 | `features/purchase-requisition-lifecycle-pin-mode-a.md` |
| 确认入库加载确认预览失败、仓库回显、loadConfirmPreviewFailed | `features/inbound-confirm-preview-warehouse-display.md` |
| 可审人有委托无审核按钮、点审核误报没有权限、列表态未补齐待办、按钮提示待办人仍是上一节点、条件分支未确认就进特批 | `features/audit-hub-approve-button-visible.md` |
| 审核弹窗流程预览连线偏移、生产偏移本地正常、Modal zoom transform | `features/audit-flow-preview-modal-transform.md` |
| 多级审核第二级要点两次、列表分不清已审未审、待我审核、您已审核 | `features/audit-multilevel-second-click.md` |
| 其他费用收支类别接口不存在、finance-misc-categories | `features/finance-other-misc-vouchers.md` |
| 原路反审、下推下游、销售已出库仍能删报工、出库撤回送货单 | `features/downstream-revoke-delete-original-path.md` |
| 集团分配物料/客户/供应商、同码认领、受控字段、脱离管控、取消分配 | `features/group-master-data-distribution.md` |
| 集团下发账户/员工、临时密码强制改密、受控员工显式绑定账户、锁定字段 | `features/group-account-distribution.md` |
| 不要做两套、复用、标准入口 | `principles/reuse-existing-patterns.md` |
| 迁移、菜单同步、manifest、权限码 | `principles/feature-delivery.md` |
| API 写防护、渠道头、幂等 | `principles/api-write-protection.md` |
| 记忆库怎么写 | `principles/memory-note-format.md` |
| AOCI 提交、aoci.txt、勿排除索引、可跳过 maintain 的情形 | `principles/aoci-git-commit.md` |

## 目录

| 路径 | 用途 |
|------|------|
| `principles/` | 长期原则（Agent 行为 + 可检索摘要） |
| `features/` | 已落地实现：标准入口、关键文件、扩展点、踩坑 |

## 索引

### 原则

| slug | 标题 | 状态 |
|------|------|------|
| `principles/mes-vault-index.md` | MES Vault 入口与源码图谱 | 有效 |
| `principles/three-repo-map.md` | 三仓职责与跨端功能落点 | 有效 |
| `principles/reuse-existing-patterns.md` | 复用优先：同一功能一套标准 | 有效 |
| `principles/new-pc-page-hard-gate.md` | 新建 PC 页：先 Skill + AOCI，UniTable 壳硬门禁 | 有效 |
| `principles/feature-delivery.md` | 新功能交付：迁移 + 菜单同步 | 有效 |
| `principles/api-write-protection.md` | API 写防护运维要点 | 有效 |
| `principles/memory-note-format.md` | 记忆库书写与检索约定 | 有效 |
| `principles/aoci-git-commit.md` | AOCI：何时 maintain、提交什么、构建推送顺序 | 有效 |
| `principles/code-push-routing.md` | 代码推送分流：何时只 push、何时构建产物 | 有效 |

### 功能实现

| slug | 标题 | domain | 状态 |
|------|------|--------|------|
| `features/confirm-line-plan.md` | 确认落行：库位编码与主副数量 | kuaizhizao-warehouse | 已交付 |
| `features/purchase-line-tax-rate.md` | 采购行税率保留显式 0 | kuaizhizao-purchase | 已交付 |
| `features/work-order-execution-status.md` | 工单拆分与开工状态资格 | kuaizhizao-shopfloor | 已交付 |
| `features/work-order-manual-components.md` | 工单手填子件与 BOM 版本提示 | mes-production | 已交付 |
| `features/work-order-raw-batch-serial-context.md` | 工单发号传入原材料批次上下文 | mes-production | 已交付 |
| `features/work-order-planned-outsource-snapshot.md` | 工单工序计划委外快照 | mes-production | 已交付 |
| `features/work-order-explicit-save-draft.md` | 工单保存草稿不自动提交 | mes-production | 已交付 |
| `features/finance-approval-completion.md` | 发票审核通过后的立账入口 | kuaicaiwu | 已交付 |
| `features/downstream-draft-occupancy.md` | 下游占用状态判断 | kuaizhizao-purchase | 已交付 |
| `features/kuaioa-annual-payroll-stats-import.md` | 年度工资统计车间联动与月度工资导入 | kuaioa-hr | 已交付 |
| `features/app-enable-disable-perf.md` | 应用启用/禁用增量权限同步 | core-platform | 已交付 |
| `features/funide-oa-rd-electronics-structure-menu.md` | 定制研发电子/结构菜单 | funide-oa | 已交付 |
| `features/funide-oa-drawing-detail-files-section.md` | 定制工程图纸详情图纸文件板块 | funide-oa | 已交付 |
| `features/equipment-attachment-online-preview.md` | 设备管理计量证书与附件在线预览 | kuaizhizao-ops | 已交付 |
| `features/funide-oa-eight-d-workbench-route.md` | 客诉 8D 工作台路由须手挂 | funide-oa | 已交付 |
| `features/funide-oa-drawing-distribution-party.md` | 定制图档发放保存须带部门与使用人 | funide-oa | 已交付 |
| `features/funide-oa-firmware-software-description.md` | 产品固件软件12位编码与软件描述 | funide-oa | 已交付 |
| `features/kuaiai-insights-in-hub.md` | KU-AI 调用分析并入能力矩阵 | kuaiai | 已交付 |
| `features/kuaiai-pulse-offline.md` | KU-AI 异常感知下线 | kuaiai | 已交付 |
| `features/kuaiai-trust-offline.md` | KU-AI 信任中心下线 | kuaiai | 已交付 |
| `features/kuaiai-scene-tools-pattern.md` | KU-AI 业务只读 Tool 模式（spec 195–200） | kuaiai | 已交付 |
| `features/kuaireport-distribution-widgets-extensions.md` | 快报表分发治理/制造组件/全链路追溯（spec 231） | kuaireport | 已交付 |
| `features/kuaireport-dataset-data-scope.md` | 数据集用户级数据范围 + AI 报表问数（spec 221/231） | kuaireport | 已交付 |
| `features/flow-data-generate-operator-modes.md` | 流程造数步骤操作用户模式 | kuaizhizao-ops | 已交付 |
| `features/equipment-ops-data-generate.md` | 设备点检保养造数与点检单导入 | kuaizhizao-ops | 已交付 |
| `features/equipment-spot-check-plan.md` | 点检计划整层拆除（迁移 887；造数改 spot_check_ids） | kuaizhizao-ops | 已拆除 |
| `features/maintenance-plan-scheme-bind.md` | 保养计划绑定保养方案 | kuaizhizao-ops | 已交付 |
| `features/equip-ops-scheme-bind-clients.md` | 移动/工位点检保养方案绑定对齐 | kuaizhizao-ops | 已交付 |
| `features/permission-display-echo.md` | 权限回显 display 矩阵与鉴权 | rbac | 已交付 |
| `features/pull-source-display-echo.md` | 取单来源回显（不必开查看） | rbac | 已交付 |
| `features/document-amount-summary-precision.md` | 单据合计金额精度（先乘后舍） | finance-ui | 已交付 |
| `features/numeric-precision-decimal-places-6.md` | 配置中心数值精度 0–6 与库表 scale | platform-config | 已交付 |
| `features/planning-procurement-automation.md` | 需求计算/采购业务自动化开关与 Taskiq | platform-config | 已交付 |
| `features/partner-statement-push-invoice-date.md` | 对账单下推请款/收票与开票日期列 | finance-ui | 已交付 |
| `features/purchase-invoice-pull-detail-lines.md` | 收票预览展示源单物料明细 | finance-ui | 已交付 |
| `features/invoice-currency.md` | 发票币种默认、回填与列表列 | finance-ui | 已交付 |
| `features/purchase-invoice-discount-approval-payable.md` | 收票优惠占用与审核生应付及保留限制 | finance-ui | 代码已实现，待部署迁移 |
| `features/uni-material-select-reference-display.md` | 物料选择器走 reference-display | rbac | 已交付 |
| `features/user-preference-atomic-merge.md` | 用户偏好 JSON 原子深合并 | system | 已交付 |
| `features/supplier-select-dropdown.md` | 供应商可搜索下拉 SupplierSelectDropdown | master-data | 已交付 |
| `features/partner-settlement-accounts.md` | 客户/供应商多收付款账户 JSON | master-data | 已交付 |
| `features/sales-order-form-material-preload.md` | 销售订单表单物料按需缓存 | master-data-ui | 已交付 |
| `features/sales-order-list-perf-menu-badge.md` | 销售订单列表并行取数与菜单徽章 DataScope | kuaizhizao-sales | 已交付 |
| `features/sales-line-customer-order-no.md` | 销售订单行客户订单号显式/继承标记与发货通知仓库时点 | kuaizhizao-sales | 已交付 |
| `features/sales-delivery-order-line-writeback.md` | 销售出库回写唯一订单行与表头挂出库展示 | kuaizhizao-sales | 已交付 |
| `features/aoci-mcp-three-repos.md` | AOCI MCP 三仓绑定 | tooling | 有效 |
| `features/station-wo-queue-shared-filter.md` | 工位工单队列筛选固定/共享同一套 | mes-station | 已交付 |
| `features/station-shift-handover-summary.md` | 交接班摘要按工位归属与写路径 | mes-station | 已交付 |
| `features/station-work-hours-timer.md` | 工位本次报工工时计时口径 | mes-station | 已交付 |
| `features/station-pause-cross-client.md` | 工序暂停跨端 API/原因码对齐 | mes-station | 已交付 |
| `features/inbound-hub-pending-excludes-returns.md` | 入库 Hub 待入库不含退料退货 | warehouse | 已交付 |
| `features/rework-order-start-operation-display.md` | 返工起始工序列表/报工展示 | mes-production | 已交付 |
| `features/work-order-nested-split-list-tree.md` | 生产工单多级拆分列表树 | mes-production | 已交付 |
| `features/mrp-work-order-bom-snapshot.md` | MRP 下推工单 BOM 版本快照 | mes-plan | 已交付 |
| `features/inventory-sync-empty-batch-no.md` | 即时库存同步空批号落空串 | sync-from-source | 已交付 |
| `features/inventory-movement-report-sign.md` | 收发存按流水符号分入出 | kuaizhizao-warehouse | 已交付 |
| `features/sync-push-hub-master-data.md` | 物料/BOM/工序 SyncPushHub + 外推 | sync-push | 已交付 |
| `features/sync-from-source-multi-source-merge.md` | 入站多源：只补缺字段 + 匹配键合并 | sync-from-source | 已交付 |
| `features/notify-warehouse-nested-tx-deadlock.md` | 通知仓库 Nested 事务死锁修复 | kuaizhizao-warehouse | 已交付 |
| `features/non-bom-production-picking.md` | 生产领料 BOM 外物料组织开关 | kuaizhizao-warehouse | 已交付 |
| `features/wecom-push-from-pc-messages.md` | PC 业务消息提醒推企业微信（user_id 解析） | messaging | 已交付 |
| `features/unit-material-sync-decouple.md` | 单位/物料同步别名与写入前去重拆开 | sync-from-source | 已交付 |
| `features/material-unit-display-name.md` | 用户可见单位一律显示目录名称 | materialUnitDisplay / MaterialUnitLabel | 已交付 |
| `features/sync-material-source-type-conversion.md` | 物料来源类型转换依赖 FieldKeys | sync-from-source | 已交付 |
| `features/material-sync-asset-category-prefix.md` | 99 开头物料同步写入资产存货类别 | sync-from-source | 已交付 |
| `features/customer-follow-up-latest-per-customer.md` | 客户跟进列表按客户取最新一条 | kuaizhizao-sales | 已交付 |
| `features/bom-unit-fraction-quantity.md` | BOM 主副数量按分子分母换算 | master-data-ui | 已交付 |
| `features/bom-main-material-make-scope.md` | BOM 主物料自制件下拉须服务端滤 Make | master-data-ui | 已交付 |
| `features/sync-material-group-empty-pull.md` | 物料分组空拉与 FormId/createorg | sync-from-source | 已交付 |
| `features/sync-from-source-nested-detail-expand.md` | 入站同步：嵌套明细统一摊平 | sync-from-source | 已交付 |
| `features/sync-bom-line-key-derived.md` | BOM 匹配键 line_key 由父件+子件派生 | sync-from-source | 已交付 |
| `features/master-data-inbound-sync-domains.md` | 主数据入站同步三域（多单位/批号/库位关系） | sync-from-source | 已交付 |
| `features/sync-from-source-cosmic-incremental.md` | 入站同步：苍穹增量水位 + 无变更跳过 | sync-from-source | 已交付 |
| `features/cosmic-warehouse-createorg.md` | 苍穹仓库列表自动带 createorg_number | sync-from-source | 已交付 |
| `features/list-api-import-limit.md` | 单据导入物料列表分页不超过 2000 | master-data-ui | 已交付 |
| `features/scheduled-task-tenant-isolation-event.md` | 定时任务执行：租户隔离缺 event | scheduler | 已交付 |
| `features/data-backup-stalled-reclaim.md` | 数据备份堆积回收 | system | 已交付 |
| `features/data-backup-policy-schedule-storage.md` | 数据备份定时/存储/清理策略 | system | 已交付 |
| `features/connector-storage-rustfs.md` | 应用连接器 RustFS 对象存储 | kuaiconnect | 已交付 |
| `features/data-backup-csv-dump-newline.md` | 数据备份 CSV dump 换行探测 | system | 已交付 |
| `features/data-backup-download-same-origin.md` | 备份下载走当前页面 origin | system | 已交付 |
| `features/data-backup-platform-all-tenants.md` | 平台管理员全平台租户备份 | system | 已交付 |
| `features/data-backup-list-no-zip-extract.md` | 备份列表禁止解压 dump | system | 已交付 |
| `features/tenant-restore-self-fk-nullify.md` | 租户恢复自引用 FK 置空 | system | 已交付 |
| `features/data-backup-restore-id-align.md` | 租户恢复 ID/UUID 对齐 | system | 已交付 |
| `features/kuaiiot-phased-hardening.md` | 快数采分阶段硬化 | kuaiiot | 进行中 |
| `features/kuaivision-p0-shell.md` | 快视觉 P0 壳与入站 | kuaivision | 已交付 |
| `features/kuaivision-p2-edge.md` | 快视觉 P2 Edge 与 POC | kuaivision | 已交付 |
| `features/kuaivision-p3-governance.md` | 快视觉 P3 样本模型运维 | kuaivision | 已交付 |
| `features/code-rule-page-config-load.md` | 编码规则页面配置加载 | code-rule | 已交付 |
| `features/equipment-factory-binding-quick-add.md` | 设备台账工厂绑定快速新增 | master-data-ui | 已交付 |
| `features/tool-scheme-item-quick-create.md` | 工装方案快速新建保养项/维修项 | master-data-ui | 已交付 |
| `features/haoligo-ledger-batch-export.md` | 好力 GO 模具/设备台账批量导出 | dedicated-haoligo | 已交付 |
| `features/haoligo-monthly-ledger-submit-finance.md` | 月度工厂台账提交财务选人与开票 | dedicated-haoligo | 已交付 |
| `features/haoligo-order-tracking-workflow.md` | 订单跟踪发货付款与排产拆分 | dedicated-haoligo | 已交付 |
| `features/haoligo-output-record-production-dept.md` | 产出单制令单带出生产部门 | dedicated-haoligo | 已交付 |
| `features/inspection-plan-quick-type-default.md` | 快速新建质检方案默认锁定类型 | master-data-ui | 已交付 |
| `features/quality-outsource-patrol.md` | 委外检验 OSQC 与质量巡检 | quality | 已交付 |
| `features/fast-deploy-scripts.md` | fast-deploy 脚本入口 | deploy | 已交付 |
| `features/riveredge-app-client-junctions.md` | 主仓 riveredge-app 联接到私仓终端 | deploy | 已交付 |
| `features/compose-kuaicaiwu-empty-husk.md` | Pro 空壳导致 kuaicaiwu.models 缺失 | deploy | 已交付 |
| `features/menu-takeover-single-source.md` | 菜单接管只认库内启用，侧栏读路径不写 is_active | system | 已交付 |
| `features/menu-config-disk-manifest-source.md` | 菜单同步只认后端磁盘 manifest 并回写 menu_config | system | 已交付 |
| `features/station-settings-api-origin.md` | 工位 API 走服务器设置 | mes-station | 已交付 |
| `features/station-face-settings-manage.md` | 工位人脸录入与采样管理在设备设置 | mes-station | 已交付 |
| `features/station-assigned-wo-includes-team.md` | 指派给我含班组成员被指派工单 | mes-station | 已交付 |
| `features/station-shortage-andon-call.md` | 齐套缺料预警走底栏呼叫/安灯 | mes-station | 已交付 |
| `features/station-st2-security-contract.md` | 工位 ST2 IPC/刷脸/报工/文档打印契约 | mes-station | 已交付 |
| `features/station-hmi-info-visibility.md` | 工位 HMI 信息可见性 | mes-station | 已交付 |
| `features/mobile-v2-s2-contract-fixes.md` | 移动端第二轮 S2 静态门禁 | mobile | 已交付 |
| `features/mobile-audit-follow-config.md` | 移动端报工与领料跟随审核配置 | mobile | 已交付 |
| `features/role-create-position-reuse-code.md` | 角色同步创建职位遇已有代码则复用 | system | 已交付 |
| `features/sop-shopfloor-match-domain.md` | SOP 现场匹配与分域隔离 | master-data | 已交付 |
| `features/rule-demo-library-preset.md` | 序列号/批号示范库按保留编码预置 | code-rule | 已交付 |
| `features/platform-update-log.md` | 平台更新日志每次交付补一条 | system | 有效 |
| `features/business-board-visit-mode.md` | 运营看板参观模式与手填指标 | system | 有效 |
| `features/dashboard-function-navigation.md` | 仪表板功能导航泳道 | system | 已交付 |
| `features/partner-price-book-bulk-register.md` | 价格本批量登记与冲突策略 | master-data | 有效 |
| `features/tenant-password-policy.md` | 租户简易/加强登录密码策略 | core-platform | 有效 |
| `features/pc-audit-unreview-empty-pending.md` | PC 审核反审核空壳待审与补齐写回 | approval | 已交付 |
| `features/approval-orphan-pending-cleanup.md` | 解析失败回滚待审与无待办残留关闭 | approval | 已交付 |
| `features/role-linked-user-search.md` | 角色关联用户按姓名账号搜索 | rbac | 已交付 |
| `features/taskiq-worker-stall-exit.md` | Taskiq worker 停滞退出 | scheduler | 已交付 |
| `features/audit-revoke-reopen-final-node.md` | 撤销审核重开终审节点待再审 | approval | 已交付 |
| `features/approval-flow-withdraw-revoke-policy.md` | 审批流撤回/反审设计器与身份门控 | approval | 已交付 |
| `features/mobile-approval-uni-audit-parity.md` | 手机审批中心与 PC getApprovalStatus/uni-audit | mobile, approval | 已交付 |
| `features/mobile-approval-pdf-preview.md` | uni-app x 移动审批附件 PDF 预览 | mobile, approval | 已交付 |
| `features/approval-completion-notification-outbox.md` | 审批完成通知 outbox 与分钟补投 | approval | 已交付 |
| `features/unitable-list-return-state.md` | UniTable 中央列表返回状态 | pc-unitable | 已交付 |
| `features/unitable-setting-custom-section.md` | UniTable 列设置自定义区 | pc-unitable | 已交付 |
| `features/audit-reject-targets.md` | 驳回上一级/制单人 reject_target | approval, UniAudit | 已交付 |
| `features/purchase-order-buyer-amount-edit.md` | 采购订单采购员默认与金额单价互算 | mes-purchase | 已交付 |
| `features/purchase-order-progress-change-and-draft.md` | 采购订单履约页签、变更入库阻断与价税列、草稿不送审、申请下推不填单价 | mes-purchase | 已交付 |
| `features/purchase-requisition-line-delivery-carry.md` | 采购申请表头到货日带入行且行必填 | mes-purchase | 已交付 |
| `features/purchase-requisition-open-quantity-draft-handoff.md` | 申请实际余量与采购订单草稿队列 | mes-purchase | 代码已交付，浏览器联验开放 |
| `features/purchase-requisition-lifecycle-pin-mode-a.md` | 采购申请 Mode A 钉住草稿/驳回筛空 | mes-purchase | 已交付 |
| `features/inbound-confirm-preview-warehouse-display.md` | 入库确认预览仓库走回显不拦确认 | mes-warehouse | 已交付 |
| `features/modal-portal-click-isolation.md` | Modal Portal 点击不穿透底层 | modal / portal | 已交付 |
| `features/audit-hub-approve-button-visible.md` | 审核弹窗可审人须有审核按钮 | approval | 已交付 |
| `features/audit-flow-preview-modal-transform.md` | 审核弹窗流程预览 Modal transform 连线偏移 | approval | 已交付 |
| `features/audit-multilevel-second-click.md` | 多级审核一次点击，列表待我审核/您已审核 | approval | 已交付 |
| `features/downstream-revoke-delete-original-path.md` | 下推下游原路反审/删除门禁 | mes-production | 已交付 |
| `features/payment-require-voucher.md` | 付款申请要求付款单上传凭证 | finance | 已交付 |
| `features/kuaioa-expense-reimbursement.md` | 轻办公费用报销单与独立审核流 | kuaioa | 已交付 |
| `features/kuaiplm-system-archive-merge.md` | 研发体系归档合并态/阶段门校验/建议书下推/BOM多级导入 | kuaiplm | 已交付 |
| `features/leave-attendance-employee-match.md` | 请假回写考勤优先档案员工匹配 | kuaioa | 已交付 |
| `features/kuaioa-attendance-line-roster.md` | 月度考勤按产线拉人 | kuaioa | 已交付 |
| `features/kuaioa-employee-movement-recipient.md` | 入离职登记人员接收人站内通知 | kuaioa | 已交付 |
| `features/kuaioa-living-payout-permission-split.md` | 生活费发放表与预支权限拆分 | kuaioa | 已交付 |
| `features/gl-nonleaf-opening-residual.md` | 总账非末级残留期初与科目余额表轧卷 | kuaicaiwu | 已交付 |
| `features/dashboard-todo-rbac-filter.md` | 工作台待办按单据 :read 权限过滤 | rbac | 已交付 |
| `features/print-pdf-playwright-path.md` | 打印/追溯 PDF Playwright 浏览器路径 | core-print | 有效 |
| `features/document-print-preview-page.md` | 单据打印独立预览、Excel、采购费用与打印次数 | kuaizhizao | 已交付 |
| `features/purchase-inquiry-demand-party.md` | 采购询价需方与商务条款 | kuaizhizao-purchase | 已交付 |
| `features/purchase-inquiry-vendor-system-pdf.md` | 采购询价发布按供应商生成系统 PDF | kuaizhizao-purchase | 已交付 |
| `features/picking-department-from-person.md` | 领用人换人时写入所属部门 | kuaizhizao | 已交付 |
| `features/group-master-data-distribution.md` | 集团主数据分配、同码认领与受控字段 | master-data | 已交付 |
| `features/group-account-distribution.md` | 集团账户/员工档案分配与固定锁定字段 | organization | 已交付 |
| `features/partner-statement-pricing-print-contract.md` | 往来对账双单价、页面布局与打印精简列 | finance-ui | 已交付 |
| `features/backup-transfer-progress.md` | 备份分块传输、传输保护与进度局部刷新 | system | 已交付 |
| `features/purchase-payable-existing-invoices.md` | 后补采购应付关联既有发票与精确分摊 | finance | 已交付 |
| `features/mobile-expense-reference-department.md` | 手机其他费用类别与可引用部门 | mobile | 已交付 |

Obsidian 镜像可用 wikilink，Agent 检索请用上表路径，不要只依赖 `[[...]]`。

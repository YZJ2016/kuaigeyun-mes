---
title: 采购入库收票补写与删除保护
slug: purchase-receipt-invoice-protection
status: in_progress
domain: finance
when: 已收完行缺发票占用、删除应付后不能重新取单、收票后删除或撤回、时间线误报成功
standard: 已保存发票按原入库行结算上限重建；删除前查真实发票来源，原子释放应付占用；下推历史保留目标删除状态
---

# 采购入库收票补写与删除保护

- 外层实施单元：`docs/04.specs/255.purchase-invoice-occupancy-and-payable-guards.md`，需求 28 的 10-01、10-02、10-30。
- `purchase_invoice_detail_occupancy.rebuild_detail_purchase_invoice_occupancy` 在可复用事务内软删并重写，失败保留原占用。已保存发票的行校验使用原入库行价税合计减其他占用，不能用过滤了 `invoice_receipt_complete` 的新开票候选；新开票门禁保持。
- `finance_integration_hooks.assert_purchase_receipt_not_invoiced` 按真实 `purchase_receipt` 发票明细及单据关联查有效采购发票，并覆盖入库来源应付的收票标记、发票 payable_id、应付到发票关系。不能仅按占用表的 receipt 数字 ID 查票，因为委外收货批次也使用该存储，可能与入库 ID 相同。
- `PayableService.delete_payable` 检查收票标记/有效关联发票及入库来源保护，未收票删除时在原子事务释放 `Payable` 目标行占用。补立沿用应付页现有入库取单及价税合计服务，不做读取补单或第二套应付生成。
- 采购入库撤回在调用金蝶撤回前先检查发票来源；`warehouse_service.py` 本轮以外已有大量用户变动，维护时避免整文件覆盖。
- 用户 2026-12-11 明确选择：保留原下推关系和历史，目标应付删除后显示“目标已删除”，无成功标记且不可跳转。`DocumentTrackingService` 传递 `is_deleted`，`DocumentTrackingTimelineBody` 消费；不删历史关系。
- 聚焦测试位于 `tests/apps/kuaicaiwu/test_detail_invoice_closed_line_rebuild.py`、`test_purchase_receipt_invoice_delete_guards.py`、`tests/core/test_document_tracking_deleted_payable.py`；外部 ORM/存储替身不代表真实过账已通过。
- 独立复核发现汇总收票提前门禁遗漏，已用三类证据红转绿；扩大聚焦 37 passed。修复移动提交重放测试的 SQLite 路径污染后，最终全量 14 failed / 5531 passed / 0 errors / 27 skipped；14 个剩余失败全部在 255 改前对照集合，不能称全量通过。用户 2026-12-11 选择真实保存/补立/撤回留待环境验收；未整体验收，不标 delivered。

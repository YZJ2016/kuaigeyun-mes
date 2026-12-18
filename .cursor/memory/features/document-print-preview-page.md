---
title: 单据打印独立预览页与采购费用、打印次数
slug: document-print-preview-page
status: delivered
domain: kuaizhizao
when: 改共用单据打印预览、保存 Excel、采购订单打印费用、付款申请或其他费用支出打印次数
keywords:
  - KuaizhizaoDocumentPrintModal
  - useKuaizhizaoPrintModal
  - document-print
  - fee_details
  - print_count
  - PAYMENT_APPLICATION_PRINT
standard: 预览走 /document-print；次数在打印按钮成功后 POST print-count；采购费用只读订单 fee_details
---

# 单据打印独立预览页

## 目标

共用打印主链在独立页面预览，并可按当前打印 HTML 保存 Excel。采购订单有费用时打印费用区。付款申请和其他费用支出在打印时间下显示本次次数。

## 何时读 / 禁止另起

- 何时读：改 `useKuaizhizaoPrintModal`、打印预览载体、采购订单打印费用、这两类单据的打印次数。
- 禁止：另做弹窗 iframe 预览；用列表导出代替打印 Excel；用行上 `additional_fees_details` 当费用明细；在预览 GET 里给次数加一；重做 `WorkOrderPrintModal`。

## 标准入口

| 层 | 标准 |
|----|------|
| 预览页 | `/document-print?key=`，无 BasicLayout。打开前把目标写入 `sessionStorage` |
| 打开 | `useKuaizhizaoPrintModal().openPrint`。打印成功后 `postMessage` 给原页的 `onPrinted` / `onAfterPrint` |
| Excel | `documentPrintExcel.ts`，exceljs 读当前预览 HTML。无数据行的表不导出 |
| 采购费用 | `fee_details` 非空才进入打印数据。模板 `{% if fee_details %}`。合计费用金额用已保存的 `total_fee_amount` |
| 不含税金额列宽 | 列 `width` 为 `28mm`，渲染器写入 `<col style="width:…">` |
| 打印次数 | 预览值为已记录次数加一。打印按钮成功后 `POST …/print-count`。付款申请 `kuaizhizao:payment-application:print`，其他费用支出 `kuaicaiwu:other-expense:print` |
| 含税金额 | 采购订单打印 `tax_inclusive_amount` 用订单头已保存的 `net_amount`（写路径的价税合计） |

## 关键文件

- `riveredge-frontend/src/apps/kuaizhizao/components/KuaizhizaoDocumentPrintModal.tsx`
- `riveredge-frontend/src/apps/kuaizhizao/hooks/useKuaizhizaoPrintModal.tsx`
- `riveredge-backend/src/apps/kuaizhizao/print/designer_presets.py`
- `riveredge-backend/src/apps/kuaizhizao/services/print_service.py`
- 迁移 `migrations/models/20261215180100_payment_application_other_expense_print_count.py`

## 踩坑

- 打开预览会跑加载预设，存量采购订单 / 付款申请 / 其他费用支出模板靠既有升级补列宽、费用区和打印次数。
- 次数列未迁移前，这两类单据的列表和打印次数接口会因缺列失败。
- 浏览器打印对话框里取消，与销售订单一样：`window.print()` 已返回就会计次。关掉预览页、预览失败不计次。

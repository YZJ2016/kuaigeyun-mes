/**
 * 轻管理会计 APP 入口文件
 *
 * 路由约定：
 * - 文件: pages/{path}/index.tsx
 * - Route path: {path}
 * - 完整 URL: /apps/kuaicaiwu/{path}
 */

import React, { Suspense, lazy } from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import PageSkeleton from '../../components/page-skeleton';
import { LinkedDocumentDetailProvider } from '../../components/linked-document-detail';
import { FinanceVoucherDetailProvider } from './components/FinanceVoucherDetailProvider';

const withPageSuspense = (LazyComponent: React.LazyExoticComponent<React.ComponentType<any>>) => (
  <Suspense fallback={<PageSkeleton />}><LazyComponent /></Suspense>
);

// 财务管理页面
const ReceivableListPage = lazy(() => import('./pages/finance-management/receivables'));
const ReceivableFormPage = lazy(
  () => import('./pages/finance-management/receivables/ReceivableFormPage'),
);
const ReceivableDetailPage = lazy(() => import('./pages/finance-management/receivables/detail'));
const PayableListPage = lazy(() => import('./pages/finance-management/payables'));
const PayableFormPage = lazy(
  () => import('./pages/finance-management/payables/PayableFormPage'),
);
const PayableDetailPage = lazy(() => import('./pages/finance-management/payables/detail'));
const PurchaseInvoiceListPage = lazy(() => import('./pages/finance-management/purchase-invoices'));
const PurchaseInvoiceFormPage = lazy(
  () => import('./pages/finance-management/purchase-invoices/PurchaseInvoiceFormPage'),
);
const PurchaseInvoiceDetailPage = lazy(() => import('./pages/finance-management/purchase-invoices/detail'));
const PurchaseDetailInvoiceListPage = lazy(
  () => import('./pages/finance-management/purchase-detail-invoices'),
);
const PurchaseDetailInvoiceFormPage = lazy(
  () => import('./pages/finance-management/purchase-detail-invoices/PurchaseDetailInvoiceFormPage'),
);
const SalesInvoicesPage = lazy(() => import('./pages/finance-management/sales-invoices'));
const SalesInvoiceFormPage = lazy(
  () => import('./pages/finance-management/sales-invoices/SalesInvoiceFormPage'),
);
const SalesInvoiceDetailPage = lazy(() => import('./pages/finance-management/sales-invoices/detail'));
const SalesDetailInvoiceListPage = lazy(
  () => import('./pages/finance-management/sales-detail-invoices'),
);
const SalesDetailInvoiceFormPage = lazy(
  () => import('./pages/finance-management/sales-detail-invoices/SalesDetailInvoiceFormPage'),
);
const ReceiptsPage = lazy(() => import('./pages/finance-management/receipts'));
const ReceiptFormPage = lazy(() => import('./pages/finance-management/receipts/ReceiptFormPage'));
const ReceiptRefundsPage = lazy(() => import('./pages/finance-management/receipt-refunds'));
const ReceiptRefundFormPage = lazy(
  () => import('./pages/finance-management/receipt-refunds/ReceiptRefundFormPage'),
);
const PaymentsPage = lazy(() => import('./pages/finance-management/payments'));
const PaymentFormPage = lazy(() => import('./pages/finance-management/payments/PaymentFormPage'));
const PaymentRefundsPage = lazy(() => import('./pages/finance-management/payment-refunds'));
const PaymentRefundFormPage = lazy(
  () => import('./pages/finance-management/payment-refunds/PaymentRefundFormPage'),
);

// 成本管理页面
const CostRulesPage = lazy(() => import('./pages/cost-management/cost-rules'));
const CostCalculationsPage = lazy(() => import('./pages/cost-management/cost-calculations'));
const CostDetailsPage = lazy(() => import('./pages/cost-management/cost-details'));
const CostComparisonPage = lazy(() => import('./pages/cost-management/cost-comparison'));
const CostOptimizationPage = lazy(() => import('./pages/cost-management/cost-optimization'));
const CostReportPage = lazy(() => import('./pages/cost-management/cost-report'));
const MonthlySettlementPage = lazy(() => import('./pages/cost-management/monthly-settlement'));

// 管理报表
const FinanceCenterDashboard = lazy(() => import('./pages/finance-management/dashboard'));
const SettlementPage = lazy(() => import('./pages/finance-management/settlement'));
const PartnerStatementsPage = lazy(() => import('./pages/finance-management/partner-statements'));
const PartnerStatementDetailPage = lazy(() => import('./pages/finance-management/partner-statements/detail'));
const PriceSettlementPage = lazy(() => import('./pages/finance-management/price-settlement'));
const DocumentReconciliationPage = lazy(() => import('./pages/finance-management/document-reconciliation'));
const BankAccountsPage = lazy(() => import('./pages/finance-management/bank-accounts'));
const FundTransfersPage = lazy(() => import('./pages/finance-management/fund-transfers'));
const FundTransferFormPage = lazy(() => import('./pages/finance-management/fund-transfers/FundTransferFormPage'));
const NotesReceivablePage = lazy(() => import('./pages/finance-management/notes-receivable'));
const NotesReceivableFormPage = lazy(
  () => import('./pages/finance-management/notes-receivable/NotesReceivableFormPage'),
);
const NotesPayablePage = lazy(() => import('./pages/finance-management/notes-payable'));
const NotesPayableFormPage = lazy(
  () => import('./pages/finance-management/notes-payable/NotesPayableFormPage'),
);
const PrepaymentsPage = lazy(() => import('./pages/finance-management/prepayments'));
const OtherIncomeFormPage = lazy(() => import('./pages/finance-management/other-incomes/OtherIncomeFormPage'));
const OtherIncomesPage = lazy(() => import('./pages/finance-management/other-incomes'));
const OtherExpenseFormPage = lazy(() => import('./pages/finance-management/other-expenses/OtherExpenseFormPage'));
const OtherExpensesPage = lazy(() => import('./pages/finance-management/other-expenses'));
const OtherExpenseApplicationFormPage = lazy(() => import('./pages/finance-management/other-expense-applications/OtherExpenseApplicationFormPage'));
const OtherExpenseApplicationsPage = lazy(
  () => import('./pages/finance-management/other-expense-applications'),
);
const StandardCostsPage = lazy(() => import('./pages/cost-management/standard-costs'));

// 总账管理
const GlChartOfAccountsPage = lazy(() => import('./pages/gl-management/chart-of-accounts'));
const GlSettingsPage = lazy(() => import('./pages/gl-management/settings'));
const GlExchangeRatesPage = lazy(() => import('./pages/gl-management/exchange-rates'));
const GlOpeningBalancesPage = lazy(() => import('./pages/gl-management/opening-balances'));
const GlVouchersPage = lazy(() => import('./pages/gl-management/vouchers'));
const GlBooksPage = lazy(() => import('./pages/gl-management/books'));
const GlFinancialStatementsPage = lazy(() => import('./pages/gl-management/financial-statements'));
const GlPeriodClosePage = lazy(() => import('./pages/gl-management/period-close'));
const GlCashierPage = lazy(() => import('./pages/gl-management/cashier'));

const FaMastersPage = lazy(() => import('./pages/fixed-assets/masters'));
const FaAssetsPage = lazy(() => import('./pages/fixed-assets/assets'));
const FaChangesPage = lazy(() => import('./pages/fixed-assets/changes'));
const FaDisposalsPage = lazy(() => import('./pages/fixed-assets/disposals'));
const FaDepreciationRunsPage = lazy(() => import('./pages/fixed-assets/depreciation-runs'));
const FaDepreciationAdjustmentsPage = lazy(() => import('./pages/fixed-assets/depreciation-adjustments'));
const FaDepreciationDetailReportPage = lazy(() => import('./pages/fixed-assets/reports/depreciation-detail'));
const FaDepreciationSummaryReportPage = lazy(() => import('./pages/fixed-assets/reports/depreciation-summary'));
const FaPeriodClosePage = lazy(() => import('./pages/fixed-assets/period-close'));

const TaxSettingsPage = lazy(() => import('./pages/tax-management/settings'));
const VatLedgerPage = lazy(() => import('./pages/tax-management/vat-ledger'));
const InputCertificationPage = lazy(() => import('./pages/tax-management/input-certification'));

const KuaicaiwuApp: React.FC = () => {
  return (
    <LinkedDocumentDetailProvider>
      <FinanceVoucherDetailProvider>
      <Routes>
      {/* 财务管理路由 */}
      <Route path="finance-management/dashboard" element={withPageSuspense(FinanceCenterDashboard)} />
      <Route path="finance-management/receivables/new" element={withPageSuspense(ReceivableFormPage)} />
      <Route path="finance-management/receivables/:id/edit" element={withPageSuspense(ReceivableFormPage)} />
      <Route path="finance-management/receivables" element={withPageSuspense(ReceivableListPage)} />
      <Route path="finance-management/receivables/:id" element={withPageSuspense(ReceivableDetailPage)} />
      <Route path="finance-management/payables/new" element={withPageSuspense(PayableFormPage)} />
      <Route path="finance-management/payables/:id/edit" element={withPageSuspense(PayableFormPage)} />
      <Route path="finance-management/payables" element={withPageSuspense(PayableListPage)} />
      <Route path="finance-management/payables/:id" element={withPageSuspense(PayableDetailPage)} />
      <Route path="finance-management/purchase-invoices/new" element={withPageSuspense(PurchaseInvoiceFormPage)} />
      <Route path="finance-management/purchase-invoices/:id/edit" element={withPageSuspense(PurchaseInvoiceFormPage)} />
      <Route path="finance-management/purchase-invoices" element={withPageSuspense(PurchaseInvoiceListPage)} />
      <Route path="finance-management/purchase-invoices/:id" element={withPageSuspense(PurchaseInvoiceDetailPage)} />
      <Route path="finance-management/purchase-detail-invoices/new" element={withPageSuspense(PurchaseDetailInvoiceFormPage)} />
      <Route path="finance-management/purchase-detail-invoices/:id/edit" element={withPageSuspense(PurchaseDetailInvoiceFormPage)} />
      <Route path="finance-management/purchase-detail-invoices" element={withPageSuspense(PurchaseDetailInvoiceListPage)} />
      <Route path="finance-management/purchase-detail-invoices/:id" element={withPageSuspense(PurchaseInvoiceDetailPage)} />
      {/* 委外汇总 / 明细发票：与采购发票同组件、同 API，仅挂委外入口路径（spec 399） */}
      <Route path="finance-management/outsource-invoices/new" element={withPageSuspense(PurchaseInvoiceFormPage)} />
      <Route path="finance-management/outsource-invoices/:id/edit" element={withPageSuspense(PurchaseInvoiceFormPage)} />
      <Route path="finance-management/outsource-invoices" element={withPageSuspense(PurchaseInvoiceListPage)} />
      <Route path="finance-management/outsource-invoices/:id" element={withPageSuspense(PurchaseInvoiceDetailPage)} />
      <Route path="finance-management/outsource-detail-invoices/new" element={withPageSuspense(PurchaseDetailInvoiceFormPage)} />
      <Route path="finance-management/outsource-detail-invoices/:id/edit" element={withPageSuspense(PurchaseDetailInvoiceFormPage)} />
      <Route path="finance-management/outsource-detail-invoices" element={withPageSuspense(PurchaseDetailInvoiceListPage)} />
      <Route path="finance-management/outsource-detail-invoices/:id" element={withPageSuspense(PurchaseInvoiceDetailPage)} />
      <Route path="finance-management/sales-invoices/new" element={withPageSuspense(SalesInvoiceFormPage)} />
      <Route path="finance-management/sales-invoices/:id/edit" element={withPageSuspense(SalesInvoiceFormPage)} />
      <Route path="finance-management/sales-invoices" element={withPageSuspense(SalesInvoicesPage)} />
      <Route path="finance-management/sales-invoices/:id" element={withPageSuspense(SalesInvoiceDetailPage)} />
      <Route path="finance-management/sales-detail-invoices/new" element={withPageSuspense(SalesDetailInvoiceFormPage)} />
      <Route path="finance-management/sales-detail-invoices/:id/edit" element={withPageSuspense(SalesDetailInvoiceFormPage)} />
      <Route path="finance-management/sales-detail-invoices" element={withPageSuspense(SalesDetailInvoiceListPage)} />
      <Route path="finance-management/sales-detail-invoices/:id" element={withPageSuspense(SalesInvoiceDetailPage)} />
      <Route path="finance-management/receipts/new" element={withPageSuspense(ReceiptFormPage)} />
      <Route path="finance-management/receipts/:id/edit" element={withPageSuspense(ReceiptFormPage)} />
      <Route path="finance-management/receipts" element={withPageSuspense(ReceiptsPage)} />
      <Route path="finance-management/receipt-refunds/new" element={withPageSuspense(ReceiptRefundFormPage)} />
      <Route path="finance-management/receipt-refunds/:id/edit" element={withPageSuspense(ReceiptRefundFormPage)} />
      <Route path="finance-management/receipt-refunds" element={withPageSuspense(ReceiptRefundsPage)} />
      <Route path="finance-management/payments/new" element={withPageSuspense(PaymentFormPage)} />
      <Route path="finance-management/payments/:id/edit" element={withPageSuspense(PaymentFormPage)} />
      <Route path="finance-management/payments" element={withPageSuspense(PaymentsPage)} />
      <Route path="finance-management/payment-refunds/new" element={withPageSuspense(PaymentRefundFormPage)} />
      <Route path="finance-management/payment-refunds/:id/edit" element={withPageSuspense(PaymentRefundFormPage)} />
      <Route path="finance-management/payment-refunds" element={withPageSuspense(PaymentRefundsPage)} />
      <Route path="finance-management/settlement" element={withPageSuspense(SettlementPage)} />
      <Route path="finance-management/partner-statements" element={withPageSuspense(PartnerStatementsPage)} />
      <Route path="finance-management/partner-statements/:id" element={withPageSuspense(PartnerStatementDetailPage)} />
      <Route path="finance-management/customer-statements" element={withPageSuspense(PartnerStatementsPage)} />
      <Route path="finance-management/customer-statements/:id" element={withPageSuspense(PartnerStatementDetailPage)} />
      <Route path="finance-management/supplier-statements" element={withPageSuspense(PartnerStatementsPage)} />
      <Route path="finance-management/supplier-statements/:id" element={withPageSuspense(PartnerStatementDetailPage)} />
      <Route path="finance-management/outsource-statements" element={withPageSuspense(PartnerStatementsPage)} />
      <Route path="finance-management/outsource-statements/:id" element={withPageSuspense(PartnerStatementDetailPage)} />
      <Route path="finance-management/price-settlement" element={withPageSuspense(PriceSettlementPage)} />
      <Route
        path="finance-management/aging-analysis"
        element={<Navigate to="/apps/kuaicaiwu/finance-management/dashboard" replace />}
      />
      <Route path="finance-management/document-reconciliation" element={withPageSuspense(DocumentReconciliationPage)} />
      <Route path="finance-management/bank-accounts" element={withPageSuspense(BankAccountsPage)} />
      <Route path="finance-management/fund-transfers/new" element={withPageSuspense(FundTransferFormPage)} />
      <Route path="finance-management/fund-transfers/:id/edit" element={withPageSuspense(FundTransferFormPage)} />
      <Route path="finance-management/fund-transfers" element={withPageSuspense(FundTransfersPage)} />
      <Route path="finance-management/notes-receivable/new" element={withPageSuspense(NotesReceivableFormPage)} />
      <Route path="finance-management/notes-receivable/:id/edit" element={withPageSuspense(NotesReceivableFormPage)} />
      <Route path="finance-management/notes-receivable" element={withPageSuspense(NotesReceivablePage)} />
      <Route path="finance-management/notes-payable/new" element={withPageSuspense(NotesPayableFormPage)} />
      <Route path="finance-management/notes-payable/:id/edit" element={withPageSuspense(NotesPayableFormPage)} />
      <Route path="finance-management/notes-payable" element={withPageSuspense(NotesPayablePage)} />
      <Route path="finance-management/prepayments" element={withPageSuspense(PrepaymentsPage)} />
      <Route path="finance-management/other-incomes/new" element={withPageSuspense(OtherIncomeFormPage)} />
      <Route path="finance-management/other-incomes/:id/edit" element={withPageSuspense(OtherIncomeFormPage)} />
      <Route path="finance-management/other-incomes" element={withPageSuspense(OtherIncomesPage)} />
      <Route path="finance-management/other-expenses/new" element={withPageSuspense(OtherExpenseFormPage)} />
      <Route path="finance-management/other-expenses/:id/edit" element={withPageSuspense(OtherExpenseFormPage)} />
      <Route path="finance-management/other-expenses" element={withPageSuspense(OtherExpensesPage)} />
      <Route path="finance-management/other-expense-applications/new" element={withPageSuspense(OtherExpenseApplicationFormPage)} />
      <Route path="finance-management/other-expense-applications/:id/edit" element={withPageSuspense(OtherExpenseApplicationFormPage)} />
      <Route
        path="finance-management/other-expense-applications"
        element={withPageSuspense(OtherExpenseApplicationsPage)}
      />
      {/* 成本管理路由 */}
      <Route
        path="cost-management/dashboard"
        element={<Navigate to="/apps/kuaicaiwu/finance-management/dashboard" replace />}
      />
      <Route path="cost-management/cost-rules" element={withPageSuspense(CostRulesPage)} />
      <Route path="cost-management/cost-calculations" element={withPageSuspense(CostCalculationsPage)} />
      <Route path="cost-management/cost-details" element={withPageSuspense(CostDetailsPage)} />
      <Route path="cost-management/cost-comparison" element={withPageSuspense(CostComparisonPage)} />
      <Route path="cost-management/cost-optimization" element={withPageSuspense(CostOptimizationPage)} />
      <Route path="cost-management/cost-report" element={withPageSuspense(CostReportPage)} />
      <Route
        path="cost-management/production-cost"
        element={<Navigate to="/apps/kuaicaiwu/cost-management/cost-calculations?cat=trial&sub=production" replace />}
      />
      <Route
        path="cost-management/outsource-cost"
        element={<Navigate to="/apps/kuaicaiwu/cost-management/cost-calculations?tab=outsource" replace />}
      />
      <Route
        path="cost-management/purchase-cost"
        element={<Navigate to="/apps/kuaicaiwu/cost-management/cost-calculations?cat=trial&sub=purchase" replace />}
      />
      <Route
        path="cost-management/quality-cost"
        element={<Navigate to="/apps/kuaicaiwu/cost-management/cost-calculations?cat=trial&sub=quality" replace />}
      />
      <Route path="cost-management/monthly-settlement" element={withPageSuspense(MonthlySettlementPage)} />
      <Route path="cost-management/standard-costs" element={withPageSuspense(StandardCostsPage)} />
      <Route
        path="management-dashboard"
        element={<Navigate to="/apps/kuaicaiwu/finance-management/dashboard" replace />}
      />
      <Route
        path="management-analysis/margin-report"
        element={<Navigate to="/apps/kuaicaiwu/finance-management/dashboard" replace />}
      />

      {/* 总账管理路由 */}
      <Route path="gl-management/chart-of-accounts" element={withPageSuspense(GlChartOfAccountsPage)} />
      <Route path="gl-management/settings" element={withPageSuspense(GlSettingsPage)} />
      <Route path="gl-management/exchange-rates" element={withPageSuspense(GlExchangeRatesPage)} />
      <Route path="gl-management/opening-balances" element={withPageSuspense(GlOpeningBalancesPage)} />
      <Route path="gl-management/vouchers" element={withPageSuspense(GlVouchersPage)} />
      <Route path="gl-management/books" element={withPageSuspense(GlBooksPage)} />
      <Route
        path="gl-management/financial-statements/balance-sheet"
        element={withPageSuspense(GlFinancialStatementsPage)}
      />
      <Route
        path="gl-management/financial-statements/income"
        element={withPageSuspense(GlFinancialStatementsPage)}
      />
      <Route
        path="gl-management/financial-statements/cash-flow"
        element={withPageSuspense(GlFinancialStatementsPage)}
      />
      <Route path="gl-management/period-close" element={withPageSuspense(GlPeriodClosePage)} />
      <Route path="gl-management/cashier" element={withPageSuspense(GlCashierPage)} />

      {/* 固定资产 */}
      <Route path="fixed-assets/masters" element={withPageSuspense(FaMastersPage)} />
      <Route path="fixed-assets/assets" element={withPageSuspense(FaAssetsPage)} />
      <Route path="fixed-assets/changes" element={withPageSuspense(FaChangesPage)} />
      <Route path="fixed-assets/disposals" element={withPageSuspense(FaDisposalsPage)} />
      <Route path="fixed-assets/depreciation-runs" element={withPageSuspense(FaDepreciationRunsPage)} />
      <Route path="fixed-assets/depreciation-adjustments" element={withPageSuspense(FaDepreciationAdjustmentsPage)} />
      <Route path="fixed-assets/reports/depreciation-detail" element={withPageSuspense(FaDepreciationDetailReportPage)} />
      <Route path="fixed-assets/reports/depreciation-summary" element={withPageSuspense(FaDepreciationSummaryReportPage)} />
      <Route path="fixed-assets/period-close" element={withPageSuspense(FaPeriodClosePage)} />

      {/* 税务管理 */}
      <Route path="tax-management/settings" element={withPageSuspense(TaxSettingsPage)} />
      <Route path="tax-management/vat-ledger" element={withPageSuspense(VatLedgerPage)} />
      <Route path="tax-management/input-certification" element={withPageSuspense(InputCertificationPage)} />

      {/* 默认路由 */}
      <Route path="" element={
        <div style={{ textAlign: 'center' }}>
          <h2>轻财务</h2>
          <p>业务驱动的管理会计，提供成本、账款、盈利分析等核心功能</p>
        </div>
      } />
      </Routes>
      </FinanceVoucherDetailProvider>
    </LinkedDocumentDetailProvider>
  );
};

export default KuaicaiwuApp;

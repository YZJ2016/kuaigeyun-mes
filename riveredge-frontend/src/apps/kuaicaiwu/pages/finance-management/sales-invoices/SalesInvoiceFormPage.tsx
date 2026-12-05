/**
 * 销售发票登记 / 取单新建 UniTab 路由入口：渲染取单套件的页签表单形态。
 * /new 为空白登记（?copy=<源票 id> 为复制新建），/new?flow= 为取单新建（预览结果由列表的取单弹窗经 location.state 交过来）。
 * 外层沿用列表的「发票开立粒度」闸门：组织设为明细发票时，本页与列表一样只出引导，不放开登记。
 */
import { SalesInvoicePullSuite } from './SalesInvoicePullSuite';
import { FinanceInvoiceSettlementModeAlert } from '../shared/FinanceInvoiceSettlementModeAlert';

export default function SalesInvoiceFormPage() {
  return (
    <FinanceInvoiceSettlementModeAlert pageMode="summary" kind="sales">
      <SalesInvoicePullSuite pageMode />
    </FinanceInvoiceSettlementModeAlert>
  );
}

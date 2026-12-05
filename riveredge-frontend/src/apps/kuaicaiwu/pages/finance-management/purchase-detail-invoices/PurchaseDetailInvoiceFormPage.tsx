/**
 * 采购明细发票取单新建 UniTab 路由入口：渲染取单套件的页签表单形态。
 * /new?flow= 为取单新建（预览结果由列表的取单弹窗经 location.state 交过来），本页没有空白登记。
 * 外层沿用列表的「发票开立粒度」闸门：组织设为汇总发票时，本页与列表一样只出引导，不放开登记。
 */
import { PurchaseDetailInvoicePullSuite } from './PurchaseDetailInvoicePullSuite';
import { FinanceInvoiceSettlementModeAlert } from '../shared/FinanceInvoiceSettlementModeAlert';

export default function PurchaseDetailInvoiceFormPage() {
  return (
    <FinanceInvoiceSettlementModeAlert pageMode="detail" kind="purchase">
      <PurchaseDetailInvoicePullSuite pageMode />
    </FinanceInvoiceSettlementModeAlert>
  );
}

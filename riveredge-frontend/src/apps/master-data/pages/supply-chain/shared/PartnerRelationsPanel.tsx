/**
 * 客户/供应商详情「往来」页签（spec 383）。
 *
 * 后端 GET /supply-chain/{party}/{uuid}/relations 已按单据 :read 权限过滤分组、
 * 按角色字段权限脱敏金额；前端只渲染返回的分组。
 * 单号打开该单据现有详情：优先 useLinkedDocumentDetail 嵌套抽屉，
 * 收/付款单走 FinanceVoucherDetailProvider，财务单据页签走路由导航。
 */

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { App, Empty, Spin, Table, Typography } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { useOptionalLinkedDocumentDetail } from '../../../../../components/linked-document-detail';
import { useOptionalFinanceVoucherDetail } from '../../../../kuaicaiwu/components/FinanceVoucherDetailProvider';
import {
  customerApi,
  supplierApi,
  type PartnerRelationDocItem,
  type PartnerRelationGroup,
  type PartnerRelationsResponse,
} from '../../../services/supply-chain';
import { formatDateTimeBySiteSetting } from '../../../../../utils/format';
import { formatNumber } from '../../../../../utils/format';
import { getApiErrorMessage } from '../../../../../utils/errorHandler';
import { supplierEvalRecordEditPath } from '../../../../kuaizhizao/pages/quality-management/supplier-evaluations/supplierEvaluationPaths';

export type PartnerKind = 'customer' | 'supplier';

/** 财务单据：有独立详情页签路由 */
const FINANCE_DETAIL_PATHS: Record<string, (id: number) => string> = {
  receivable: (id) => `/apps/kuaicaiwu/finance-management/receivables/${id}`,
  payable: (id) => `/apps/kuaicaiwu/finance-management/payables/${id}`,
  sales_invoice: (id) => `/apps/kuaicaiwu/finance-management/sales-invoices/${id}`,
  purchase_invoice: (id) => `/apps/kuaicaiwu/finance-management/purchase-invoices/${id}`,
};

/** 收/付款单：FinanceVoucherDetailProvider 嵌套抽屉 */
const FINANCE_VOUCHER_KINDS: Record<string, 'receipt' | 'payment'> = {
  receipt: 'receipt',
  payment: 'payment',
};

/** kuaizhizao 嵌套抽屉可打开的类型（linkedDocumentDetail 注册集） */
const LINKED_DRAWER_TYPES = new Set([
  'sales_order',
  'sales_delivery',
  'sales_return',
  'purchase_order',
  'purchase_receipt',
  'purchase_return',
  'incoming_inspection',
  'after_sales_ticket',
  'payment',
]);

const DOC_TYPE_LABEL_KEYS: Record<string, string> = {
  customer_follow_up: 'app.master-data.partnerRelations.docType.customerFollowUp',
  supplier_evaluation: 'app.master-data.partnerRelations.docType.supplierEvaluation',
  sales_order: 'app.master-data.partnerRelations.docType.salesOrder',
  sales_delivery: 'app.master-data.partnerRelations.docType.salesDelivery',
  sales_return: 'app.master-data.partnerRelations.docType.salesReturn',
  receivable: 'app.master-data.partnerRelations.docType.receivable',
  receipt: 'app.master-data.partnerRelations.docType.receipt',
  sales_invoice: 'app.master-data.partnerRelations.docType.salesInvoice',
  after_sales_ticket: 'app.master-data.partnerRelations.docType.afterSalesTicket',
  purchase_order: 'app.master-data.partnerRelations.docType.purchaseOrder',
  purchase_receipt: 'app.master-data.partnerRelations.docType.purchaseReceipt',
  purchase_return: 'app.master-data.partnerRelations.docType.purchaseReturn',
  payable: 'app.master-data.partnerRelations.docType.payable',
  payment: 'app.master-data.partnerRelations.docType.payment',
  purchase_invoice: 'app.master-data.partnerRelations.docType.purchaseInvoice',
  incoming_inspection: 'app.master-data.partnerRelations.docType.incomingInspection',
};

export const PARTNER_RELATION_TAB_LABEL_KEYS: Record<string, string> = {
  history: 'app.master-data.partnerRelations.tabHistory',
  transactions: 'app.master-data.partnerRelations.tabTransactions',
  accounts: 'app.master-data.partnerRelations.tabAccounts',
  invoices: 'app.master-data.partnerRelations.tabInvoices',
  afterSales: 'app.master-data.partnerRelations.tabAfterSales',
  quality: 'app.master-data.partnerRelations.tabQuality',
};

export function partnerRelationTabLabelKey(tabKey: string): string {
  return PARTNER_RELATION_TAB_LABEL_KEYS[tabKey] ?? tabKey;
}

export function usePartnerRelations(
  party: PartnerKind,
  partyUuid: string | null | undefined,
): { data: PartnerRelationsResponse | null; loading: boolean; error: string | null; reload: () => void } {
  const { t } = useTranslation();
  const [data, setData] = useState<PartnerRelationsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    if (!partyUuid) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    const load =
      party === 'customer'
        ? () => customerApi.getRelations(partyUuid)
        : () => supplierApi.getRelations(partyUuid);
    load()
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch((err) => {
        if (!cancelled) {
          setData(null);
          setError(getApiErrorMessage(err, t('app.master-data.partnerRelations.loadFailed')));
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [party, partyUuid, reloadKey, t]);

  const reload = useCallback(() => setReloadKey((k) => k + 1), []);
  return { data, loading, error, reload };
}

const RelationDocLink: React.FC<{ docType: string; item: PartnerRelationDocItem }> = ({
  docType,
  item,
}) => {
  const navigate = useNavigate();
  const linkedDetail = useOptionalLinkedDocumentDetail();
  const voucherDetail = useOptionalFinanceVoucherDetail();

  const openDoc = useCallback(() => {
    const voucherKind = FINANCE_VOUCHER_KINDS[docType];
    if (voucherKind && voucherDetail && !LINKED_DRAWER_TYPES.has(docType)) {
      voucherDetail.openFinanceVoucherDetail({ kind: voucherKind, id: item.id });
      return;
    }
    if (LINKED_DRAWER_TYPES.has(docType) && linkedDetail?.openLinkedDocumentDetail(docType, item.id)) {
      return;
    }
    if (voucherKind && voucherDetail) {
      voucherDetail.openFinanceVoucherDetail({ kind: voucherKind, id: item.id });
      return;
    }
    // 收款单在 linked-drawer 与 kuaicaiwu 域外无抽屉：回到收款列表并由其打开详情
    if (voucherKind === 'receipt') {
      navigate('/apps/kuaicaiwu/finance-management/receipts', {
        state: { openReceiptId: item.id },
      });
      return;
    }
    const financePath = FINANCE_DETAIL_PATHS[docType];
    if (financePath) {
      navigate(financePath(item.id));
      return;
    }
    if (docType === 'supplier_evaluation') {
      navigate(supplierEvalRecordEditPath(item.id));
      return;
    }
  }, [docType, item.id, linkedDetail, voucherDetail, navigate]);

  if (!item.code) {
    return <Typography.Text>{item.summary || `#${item.id}`}</Typography.Text>;
  }
  const clickable =
    LINKED_DRAWER_TYPES.has(docType) ||
    Boolean(FINANCE_VOUCHER_KINDS[docType]) ||
    Boolean(FINANCE_DETAIL_PATHS[docType]) ||
    docType === 'supplier_evaluation';
  if (!clickable) {
    return <Typography.Text>{item.code}</Typography.Text>;
  }
  return <Typography.Link onClick={openDoc}>{item.code}</Typography.Link>;
};

const RelationGroupTable: React.FC<{ group: PartnerRelationGroup }> = ({ group }) => {
  const { t } = useTranslation();
  const columns = useMemo<ColumnsType<PartnerRelationDocItem>>(() => {
    const cols: ColumnsType<PartnerRelationDocItem> = [
      {
        title: t('app.master-data.partnerRelations.colCode'),
        key: 'code',
        width: 200,
        render: (_, item) => <RelationDocLink docType={group.doc_type} item={item} />,
      },
      {
        title: t('app.master-data.partnerRelations.colDate'),
        dataIndex: 'doc_date',
        width: 160,
        render: (v: string | null) => (v ? formatDateTimeBySiteSetting(v) : '—'),
      },
      {
        title: t('app.master-data.partnerRelations.colStatus'),
        dataIndex: 'status',
        width: 120,
        render: (v: string | null) => v || '—',
      },
    ];
    if (group.doc_type === 'customer_follow_up') {
      cols.push({
        title: t('app.master-data.partnerRelations.colSummary'),
        dataIndex: 'summary',
        ellipsis: true,
        render: (v: string | null) => v || '—',
      });
    }
    cols.push({
      title: t('app.master-data.partnerRelations.colAmount'),
      key: 'amount',
      width: 140,
      align: 'right',
      render: (_, item) => {
        if (item.amount_masked) return '***';
        if (item.amount == null) return '—';
        return formatNumber(item.amount);
      },
    });
    return cols;
  }, [group.doc_type, t]);

  return (
    <Table<PartnerRelationDocItem>
      size="small"
      rowKey="id"
      columns={columns}
      dataSource={group.items}
      pagination={false}
      locale={{ emptyText: t('app.master-data.partnerRelations.emptyGroup') }}
    />
  );
};

/** 单个往来页签内容：按单据类型分组展示 */
export const PartnerRelationsTabContent: React.FC<{
  groups: PartnerRelationGroup[];
}> = ({ groups }) => {
  const { t } = useTranslation();
  if (!groups.length) {
    return <Empty description={t('app.master-data.partnerRelations.emptyTab')} />;
  }
  return (
    <div>
      {groups.map((group, index) => (
        <div key={group.doc_type} style={{ marginBottom: index === groups.length - 1 ? 0 : 24 }}>
          <Typography.Title level={5} style={{ marginTop: 0 }}>
            {t(DOC_TYPE_LABEL_KEYS[group.doc_type] ?? group.doc_type)}
          </Typography.Title>
          <RelationGroupTable group={group} />
        </div>
      ))}
    </div>
  );
};

/** 加载态 / 错误态占位 */
export const PartnerRelationsStatus: React.FC<{
  loading: boolean;
  error: string | null;
  onRetry?: () => void;
}> = ({ loading, error, onRetry }) => {
  const { t } = useTranslation();
  if (loading) {
    return (
      <div style={{ padding: 48, textAlign: 'center' }}>
        <Spin />
      </div>
    );
  }
  if (error) {
    return (
      <Empty
        description={error}
        children={
          onRetry ? (
            <Typography.Link onClick={onRetry}>
              {t('common.retry', { defaultValue: '重试' })}
            </Typography.Link>
          ) : undefined
        }
      />
    );
  }
  return null;
};

export default PartnerRelationsTabContent;

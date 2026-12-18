import React, { useEffect, useMemo, useRef, useState } from 'react';
import type { ActionType, ProColumns } from '@ant-design/pro-components';
import { ProFormMoney, ProFormSelect } from '@ant-design/pro-components';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { App, Button, Tabs } from 'antd';
import { PlusOutlined } from '@ant-design/icons';
import { FormModalTemplate, ListPageTemplate, MultiTabListPageTemplate, MODAL_CONFIG, type StatCard } from '../../../../../components/layout-templates';
import { UniTable } from '../../../../../components/uni-table';
import { UniTableStackedPrimaryCell } from '../../../../../components/uni-table/stackedPrimaryColumn';
import { MarkerTag } from '../../../../../constants/statusBadges';
import { UNI_TABLE_MARKER_BADGE_COLUMN_DEFAULTS } from '../../../../../utils/uniTableLayoutColumns';
import { alignProColumns, SALES_DOC_LIST_FIELD_RANK } from '../../../../kuaizhizao/pages/sales-management/shared/documentFieldAlignment';
import { apiRequest } from '../../../../../services/api';
import { receiptService, type ReceiptListParams } from '../../../services/finance/receipt';
import { paymentService, type PaymentListParams } from '../../../services/finance/payment';
import { prepaymentService } from '../../../services/finance/prepayment';
import { receivableService } from '../../../services/finance/receivable';
import { payableService } from '../../../services/finance/payable';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { formatSettlementType } from '../../../utils/financeUiLabels';
import { buildVoucherStatusEnum } from '../../../utils/financeSharedOptions';
import { receiptCreatePath, type ReceiptCopySeedState } from '../receipts/receiptPaths';
import { paymentCreatePath, type PaymentCopySeedState } from '../payments/paymentPaths';
import type { TFunction } from 'i18next';
import {
  FINANCE_DOC_PINNED_STATUS_FIELD,
  financeDocCodePartnerSearchColumns,
  financeDocCreatedUpdatedColumns,
  prepaymentBalanceSearchColumns,
  resolvePaymentListParams,
  resolvePrepaymentBalanceListParams,
  resolveReceiptListParams,
} from '../../../utils/financeListCore';
import { formDateRangeFormItemProps } from '../../../../../utils/formDate';
import { useResourcePermissions } from '../../../../../hooks/useResourcePermissions';
import { buildDocumentListHelpViewConfig, DOCUMENT_LIST_HELP_KEYS } from '../../../../../components/page-help-wiki';
import { rowActionTransferSettle } from '../../../../../components/uni-action';

type PrepaymentRow = Record<string, unknown>;

const P = 'app.kuaicaiwu.prepayment';
const PREPAYMENT_RESOURCE = 'kuaicaiwu:prepayment';

const prepaymentTag = (type: string | undefined, t: TFunction, side: 'receipt' | 'payment') => {
  if (type === 'prepayment') {
    const label = t(
      side === 'receipt'
        ? 'app.kuaicaiwu.receipt.settlementType.prepayment'
        : 'app.kuaicaiwu.payment.settlementType.prepayment',
    );
    return <MarkerTag color="processing">{label}</MarkerTag>;
  }
  return <MarkerTag>{formatSettlementType(type, t)}</MarkerTag>;
};

const PrepaymentsPage: React.FC = () => {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const sideParam = searchParams.get('side');
  const side = sideParam === 'receipt' || sideParam === 'payment' ? sideParam : null;
  const { message: messageApi } = App.useApp();
  const queryClient = useQueryClient();
  const customerBalanceRef = useRef<ActionType>();
  const supplierBalanceRef = useRef<ActionType>();
  const receiptRef = useRef<ActionType>();
  const paymentRef = useRef<ActionType>();
  const receiptLastListParamsRef = useRef<Record<string, string | number | boolean | undefined>>({});
  const paymentLastListParamsRef = useRef<Record<string, string | number | boolean | undefined>>({});
  const [activeTab, setActiveTab] = useState('receipt');
  const [receiptSubTab, setReceiptSubTab] = useState('summary');
  const [paymentSubTab, setPaymentSubTab] = useState('summary');
  const [applyReceiptVisible, setApplyReceiptVisible] = useState(false);
  const [applyPaymentVisible, setApplyPaymentVisible] = useState(false);
  const [selectedReceipt, setSelectedReceipt] = useState<PrepaymentRow | null>(null);
  const [selectedPayment, setSelectedPayment] = useState<PrepaymentRow | null>(null);
  const [receivableOptions, setReceivableOptions] = useState<{ label: string; value: number; remaining: number }[]>([]);
  const [payableOptions, setPayableOptions] = useState<{ label: string; value: number; remaining: number }[]>([]);
  const [customerOptions, setCustomerOptions] = useState<{ label: string; value: number }[]>([]);
  const [supplierOptions, setSupplierOptions] = useState<{ label: string; value: number }[]>([]);
  const prepaymentPerms = useResourcePermissions(PREPAYMENT_RESOURCE);
  const { data: balances } = useQuery({
    queryKey: ['prepaymentBalances'],
    queryFn: () => prepaymentService.getBalances(),
  });

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [customerRes, supplierRes] = await Promise.all([
          apiRequest<unknown>('/apps/master-data/supply-chain/customers', { params: { limit: 1000, is_active: true } }),
          apiRequest<unknown>('/apps/master-data/supply-chain/suppliers', { params: { limit: 1000, is_active: true } }),
        ]);
        if (cancelled) return;
        const mapOptions = (res: unknown) => {
          const list = Array.isArray(res) ? res : (res as { data?: unknown[]; items?: unknown[] })?.data ?? (res as { items?: unknown[] })?.items ?? [];
          return (Array.isArray(list) ? list : []).map((row: { id: number; name?: string; customer_name?: string; supplier_name?: string; code?: string }) => ({
            label: row.name || row.customer_name || row.supplier_name || row.code || String(row.id),
            value: row.id,
          }));
        };
        setCustomerOptions(mapOptions(customerRes));
        setSupplierOptions(mapOptions(supplierRes));
      } catch {
        if (!cancelled) {
          setCustomerOptions([]);
          setSupplierOptions([]);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const statCards: StatCard[] = useMemo(
    () => {
      const cards: StatCard[] = [
        {
          key: 'customer',
          title: t(`${P}.statCustomerTotal`),
          value: balances?.total_customer_prepayment ?? 0,
          precision: 2,
          prefix: '¥',
        },
        {
          key: 'supplier',
          title: t(`${P}.statSupplierTotal`),
          value: balances?.total_supplier_prepayment ?? 0,
          precision: 2,
          prefix: '¥',
        },
      ];
      if (side === 'receipt') return cards.filter((card) => card.key === 'customer');
      if (side === 'payment') return cards.filter((card) => card.key === 'supplier');
      return cards;
    },
    [balances, side, t],
  );

  const balanceColumns: ProColumns<PrepaymentRow>[] = useMemo(
    () => [
      ...prepaymentBalanceSearchColumns(t(`${P}.col.partner`)),
      {
        // 往来单位长短不一：唯一 RemainderFlex（余额汇总稀疏不叠）
        title: t(`${P}.col.partner`),
        key: 'finance_prepayment_partner',
        dataIndex: 'partner_name',
        minWidth: 160,
        uniTableRemainderFlex: true,
        uniTablePrimaryFlex: true,
        resizable: false,
        ellipsis: true,
        hideInSearch: true,
        sorter: true,
      },
      {
        title: t(`${P}.col.balance`),
        key: 'finance_prepayment_balance',
        dataIndex: 'prepayment_balance',
        valueType: 'money',
        align: 'right',
        width: 130,
        minWidth: 130,
        uniTableKeepWidth: true,
        resizable: false,
        hideInSearch: true,
        sorter: true,
      },
      {
        title: t(`${P}.col.docCount`),
        key: 'finance_prepayment_doc_count',
        dataIndex: 'receipt_count',
        width: 90,
        minWidth: 90,
        uniTableKeepWidth: true,
        resizable: false,
        hideInSearch: true,
        sorter: true,
        render: (_, r) => r.receipt_count ?? r.payment_count,
      },
    ],
    [t],
  );

  const receiptColumns: ProColumns<PrepaymentRow>[] = useMemo(() => [
    ...financeDocCodePartnerSearchColumns({
      docCodeLabel: t(`${P}.col.receiptCode`),
      docCodeField: 'receipt_code',
      partnerLabel: t('app.kuaicaiwu.common.customer'),
      partnerIdField: 'customer_id',
      partnerNameField: 'customer_name',
      partnerOptions: customerOptions,
    }),
    {
      // 有 RemainderFlex：主标识叠列 KeepWidth
      title: t(`${P}.col.receiptCode`),
      key: 'finance_doc_partner_stacked',
      dataIndex: 'receipt_code',
      width: 240,
      minWidth: 240,
      uniTableKeepWidth: true,
      uniTablePrimaryFlex: false,
      resizable: false,
      fixed: 'left',
      hideInSearch: true,
      sorter: true,
      ellipsis: false,
      render: (_, r) => (
        <UniTableStackedPrimaryCell
          primary={String(r.customer_name ?? '')}
          secondary={String(r.receipt_code ?? '')}
        />
      ),
    },
    { title: t('app.kuaicaiwu.common.customer'), dataIndex: 'customer_name', hideInTable: true },
    {
      title: t(`${P}.col.receiptDate`),
      key: 'finance_receipt_date',
      dataIndex: 'receipt_date',
      valueType: 'date',
      width: 120,
      minWidth: 120,
      uniTableKeepWidth: true,
      resizable: false,
      hideInSearch: true,
      sorter: true,
    },
    {
      title: t(`${P}.col.receiptDate`),
      dataIndex: 'receipt_date_range',
      valueType: 'dateRange',
      hideInTable: true,
      order: 20,
      formItemProps: formDateRangeFormItemProps,
    },
    {
      title: t(`${P}.col.receiptAmount`),
      dataIndex: 'total_amount',
      valueType: 'money',
      align: 'right',
      width: 130,
      minWidth: 130,
      uniTableKeepWidth: true,
      resizable: false,
      hideInSearch: true,
      sorter: true,
    },
    {
      title: t(`${P}.col.unsettledBalance`),
      dataIndex: 'unsettled_amount',
      valueType: 'money',
      align: 'right',
      width: 120,
      minWidth: 120,
      uniTableKeepWidth: true,
      resizable: false,
      hideInSearch: true,
      sorter: true,
    },
    {
      title: t(`${P}.col.settlementMethod`),
      dataIndex: 'settlement_type',
      ...UNI_TABLE_MARKER_BADGE_COLUMN_DEFAULTS,
      hideInSearch: true,
      render: (_, r) => prepaymentTag(String(r.settlement_type ?? 'normal'), t, 'receipt'),
    },
    {
      title: t('common.status'),
      dataIndex: 'status',
      ...UNI_TABLE_MARKER_BADGE_COLUMN_DEFAULTS,
      hideInSearch: true,
      sorter: true,
      valueType: 'select',
      valueEnum: buildVoucherStatusEnum(t),
      render: (_, r) => {
        const statusEnum = buildVoucherStatusEnum(t);
        const m = statusEnum[String(r.status) as keyof typeof statusEnum] || { text: String(r.status ?? '') };
        return <MarkerTag>{m.text}</MarkerTag>;
      },
    },
    {
      // 备注长短不一：唯一 RemainderFlex
      title: t('common.remark'),
      dataIndex: 'notes',
      minWidth: 160,
      uniTableRemainderFlex: true,
      uniTablePrimaryFlex: true,
      resizable: false,
      hideInSearch: true,
      ellipsis: true,
      render: (_, r) => (r.notes as string) || '—',
    },
    ...financeDocCreatedUpdatedColumns<PrepaymentRow>(t),
    {
      title: t('common.actions'),
      key: 'action',
      fixed: 'right',
      hideInSearch: true,
      render: (_, r) => {
        if (!prepaymentPerms.canUpdate || Number(r.unsettled_amount) <= 0) return [];
        return [
          <Button
            key="apply"
            {...rowActionTransferSettle('update')}
            onClick={async () => {
              setSelectedReceipt(r);
              const res = await receivableService.listReceivables({
                skip: 0,
                limit: 200,
                customer_id: Number(r.customer_id),
                pending_settlement: true,
              });
              setReceivableOptions((res?.items || []).map((item) => ({
                label: t(`${P}.receivableOption`, {
                  code: item.receivable_code,
                  amount: item.remaining_amount,
                }),
                value: item.id,
                remaining: Number(item.remaining_amount),
              })));
              setApplyReceiptVisible(true);
            }}
          />,
        ];
      },
    },
  ], [t, customerOptions, prepaymentPerms.canUpdate]);

  const paymentColumns: ProColumns<PrepaymentRow>[] = useMemo(() => [
    ...financeDocCodePartnerSearchColumns({
      docCodeLabel: t(`${P}.col.paymentCode`),
      docCodeField: 'payment_code',
      partnerLabel: t('app.kuaicaiwu.common.supplier'),
      partnerIdField: 'supplier_id',
      partnerNameField: 'supplier_name',
      partnerOptions: supplierOptions,
    }),
    {
      title: t(`${P}.col.paymentCode`),
      key: 'finance_doc_partner_stacked',
      dataIndex: 'payment_code',
      width: 240,
      minWidth: 240,
      uniTableKeepWidth: true,
      uniTablePrimaryFlex: false,
      resizable: false,
      fixed: 'left',
      hideInSearch: true,
      sorter: true,
      ellipsis: false,
      render: (_, r) => (
        <UniTableStackedPrimaryCell
          primary={String(r.supplier_name ?? '')}
          secondary={String(r.payment_code ?? '')}
        />
      ),
    },
    { title: t('app.kuaicaiwu.common.supplier'), dataIndex: 'supplier_name', hideInTable: true },
    {
      title: t(`${P}.col.paymentDate`),
      key: 'finance_payment_date',
      dataIndex: 'payment_date',
      valueType: 'date',
      width: 120,
      minWidth: 120,
      uniTableKeepWidth: true,
      resizable: false,
      hideInSearch: true,
      sorter: true,
    },
    {
      title: t(`${P}.col.paymentDate`),
      dataIndex: 'payment_date_range',
      valueType: 'dateRange',
      hideInTable: true,
      order: 20,
      formItemProps: formDateRangeFormItemProps,
    },
    {
      title: t(`${P}.col.paymentAmount`),
      dataIndex: 'total_amount',
      valueType: 'money',
      align: 'right',
      width: 130,
      minWidth: 130,
      uniTableKeepWidth: true,
      resizable: false,
      hideInSearch: true,
      sorter: true,
    },
    {
      title: t(`${P}.col.unsettledBalance`),
      dataIndex: 'unsettled_amount',
      valueType: 'money',
      align: 'right',
      width: 120,
      minWidth: 120,
      uniTableKeepWidth: true,
      resizable: false,
      hideInSearch: true,
      sorter: true,
    },
    {
      title: t(`${P}.col.settlementMethod`),
      dataIndex: 'settlement_type',
      ...UNI_TABLE_MARKER_BADGE_COLUMN_DEFAULTS,
      hideInSearch: true,
      render: (_, r) => prepaymentTag(String(r.settlement_type ?? 'normal'), t, 'payment'),
    },
    {
      title: t('common.status'),
      dataIndex: 'status',
      ...UNI_TABLE_MARKER_BADGE_COLUMN_DEFAULTS,
      hideInSearch: true,
      sorter: true,
      valueType: 'select',
      valueEnum: buildVoucherStatusEnum(t),
      render: (_, r) => {
        const statusEnum = buildVoucherStatusEnum(t);
        const m = statusEnum[String(r.status) as keyof typeof statusEnum] || { text: String(r.status ?? '') };
        return <MarkerTag>{m.text}</MarkerTag>;
      },
    },
    {
      title: t('common.remark'),
      dataIndex: 'notes',
      minWidth: 160,
      uniTableRemainderFlex: true,
      uniTablePrimaryFlex: true,
      resizable: false,
      hideInSearch: true,
      ellipsis: true,
      render: (_, r) => (r.notes as string) || '—',
    },
    ...financeDocCreatedUpdatedColumns<PrepaymentRow>(t),
    {
      title: t('common.actions'),
      key: 'action',
      fixed: 'right',
      hideInSearch: true,
      render: (_, r) => {
        if (!prepaymentPerms.canUpdate || Number(r.unsettled_amount) <= 0) return [];
        return [
          <Button
            key="apply"
            {...rowActionTransferSettle('update')}
            onClick={async () => {
              setSelectedPayment(r);
              const res = await payableService.listPayables({
                skip: 0,
                limit: 200,
                supplier_id: Number(r.supplier_id),
                pending_settlement: true,
              });
              setPayableOptions((res?.items || []).map((item) => ({
                label: t(`${P}.payableOption`, {
                  code: item.payable_code,
                  amount: item.remaining_amount,
                }),
                value: item.id,
                remaining: Number(item.remaining_amount),
              })));
              setApplyPaymentVisible(true);
            }}
          />,
        ];
      },
    },
  ], [t, supplierOptions, prepaymentPerms.canUpdate]);

  const reloadBalanceTables = () => {
    queryClient.invalidateQueries({ queryKey: ['prepaymentBalances'] });
    customerBalanceRef.current?.reload();
    supplierBalanceRef.current?.reload();
  };

  const tabs = useMemo(() => {
    const receiptCreateBtn = prepaymentPerms.canCreate ? (
      <Button
        key="create-prepayment-receipt"
        type="primary"
        icon={<PlusOutlined />}
        onClick={() =>
          navigate(receiptCreatePath(), {
            state: {
              receiptCopySeed: { settlement_type: 'prepayment' },
            } satisfies ReceiptCopySeedState,
          })
        }
      >
        {t(`${P}.createPreReceipt`)}
      </Button>
    ) : null;
    const paymentCreateBtn = prepaymentPerms.canCreate ? (
      <Button
        key="create-prepayment-payment"
        type="primary"
        icon={<PlusOutlined />}
        onClick={() =>
          navigate(paymentCreatePath(), {
            state: {
              paymentCopySeed: { settlement_type: 'prepayment' },
            } satisfies PaymentCopySeedState,
          })
        }
      >
        {t(`${P}.createPrePayment`)}
      </Button>
    ) : null;

    return [
      {
        key: 'receipt',
        label: t(`${P}.tabReceipt`),
        children: (
          <Tabs
            activeKey={receiptSubTab}
            onChange={setReceiptSubTab}
            destroyOnHidden={false}
            items={[
              {
                key: 'summary',
                label: t(`${P}.tabSubSummary`),
                children: (
                  <UniTable<PrepaymentRow>
                    actionRef={customerBalanceRef}
                    enableRowSelection
                    rowKey={(r) => `c-${r.partner_id}`}
        viewTypes={['table', 'help']}
          helpViewConfig={buildDocumentListHelpViewConfig(DOCUMENT_LIST_HELP_KEYS.prepayment)}
                    columnPersistenceId="apps.kuaicaiwu.pages.finance-management.prepayments.customer-balance.list-v2"
                    columns={alignProColumns(balanceColumns, SALES_DOC_LIST_FIELD_RANK)}
                    showAdvancedSearch
                    skipFuzzyPinyinClientFilter
                    request={async (params, sort, _filter, searchFormValues) => {
                      const { current, pageSize } = params;
                      const listParams = resolvePrepaymentBalanceListParams(searchFormValues, sort);
                      try {
                        const res = await prepaymentService.getBalances({
                          partner_type: 'customer',
                          skip: ((current || 1) - 1) * (pageSize || 20),
                          limit: pageSize || 20,
                          ...listParams,
                        });
                        return {
                          data: (res?.items || []) as unknown as PrepaymentRow[],
                          total: res?.total || 0,
                          success: true,
                        };
                      } catch (error: unknown) {
                        const err = error as { message?: string };
                        messageApi.error(err?.message || t('app.kuaicaiwu.common.loadListFailed'));
                        return { data: [], total: 0, success: false };
                      }
                    }}
                    pagination={{ pageSize: 20 }}
                    toolBarRender={() => [receiptCreateBtn].filter(Boolean)}
                  />
                ),
              },
              {
                key: 'detail',
                label: t(`${P}.tabSubDetail`),
                children: (
                  <UniTable<PrepaymentRow>
                    actionRef={receiptRef}
                    enableRowSelection
                    rowKey="id"
                    columnPersistenceId="apps.kuaicaiwu.pages.finance-management.prepayments.receipts.list-v2"
                    columns={alignProColumns(receiptColumns, SALES_DOC_LIST_FIELD_RANK)}
                    showAdvancedSearch
                    skipFuzzyPinyinClientFilter
                    pinnedTabsField={FINANCE_DOC_PINNED_STATUS_FIELD}
                    request={async (params, sort, _filter, searchFormValues) => {
                      const { current, pageSize } = params;
                      const listParams = resolveReceiptListParams(searchFormValues, sort);
                      receiptLastListParamsRef.current = listParams;
                      const apiParams: ReceiptListParams = {
                        skip: ((current || 1) - 1) * (pageSize || 20),
                        limit: pageSize || 20,
                        settlement_type: 'prepayment',
                        ...listParams,
                      };
                      try {
                        const res = await receiptService.listReceipts(apiParams);
                        return {
                          data: (res?.items || []) as unknown as PrepaymentRow[],
                          total: res?.total || 0,
                          success: true,
                        };
                      } catch (error: unknown) {
                        const err = error as { message?: string };
                        messageApi.error(err?.message || t('app.kuaicaiwu.common.loadListFailed'));
                        return { data: [], total: 0, success: false };
                      }
                    }}
                    pagination={{ pageSize: 20 }}
                    toolBarRender={() => [receiptCreateBtn].filter(Boolean)}
                  />
                ),
              },
            ]}
          />
        ),
      },
      {
        key: 'payment',
        label: t(`${P}.tabPayment`),
        children: (
          <Tabs
            activeKey={paymentSubTab}
            onChange={setPaymentSubTab}
            destroyOnHidden={false}
            items={[
              {
                key: 'summary',
                label: t(`${P}.tabSubSummary`),
                children: (
                  <UniTable<PrepaymentRow>
                    actionRef={supplierBalanceRef}
                    enableRowSelection
                    rowKey={(r) => `s-${r.partner_id}`}
                    columnPersistenceId="apps.kuaicaiwu.pages.finance-management.prepayments.supplier-balance.list-v2"
                    columns={alignProColumns(balanceColumns, SALES_DOC_LIST_FIELD_RANK)}
                    showAdvancedSearch
                    skipFuzzyPinyinClientFilter
                    request={async (params, sort, _filter, searchFormValues) => {
                      const { current, pageSize } = params;
                      const listParams = resolvePrepaymentBalanceListParams(searchFormValues, sort);
                      try {
                        const res = await prepaymentService.getBalances({
                          partner_type: 'supplier',
                          skip: ((current || 1) - 1) * (pageSize || 20),
                          limit: pageSize || 20,
                          ...listParams,
                        });
                        return {
                          data: (res?.items || []) as unknown as PrepaymentRow[],
                          total: res?.total || 0,
                          success: true,
                        };
                      } catch (error: unknown) {
                        const err = error as { message?: string };
                        messageApi.error(err?.message || t('app.kuaicaiwu.common.loadListFailed'));
                        return { data: [], total: 0, success: false };
                      }
                    }}
                    pagination={{ pageSize: 20 }}
                    toolBarRender={() => [paymentCreateBtn].filter(Boolean)}
                  />
                ),
              },
              {
                key: 'detail',
                label: t(`${P}.tabSubDetail`),
                children: (
                  <UniTable<PrepaymentRow>
                    actionRef={paymentRef}
                    enableRowSelection
                    rowKey="id"
                    columnPersistenceId="apps.kuaicaiwu.pages.finance-management.prepayments.payments.list-v2"
                    columns={alignProColumns(paymentColumns, SALES_DOC_LIST_FIELD_RANK)}
                    showAdvancedSearch
                    skipFuzzyPinyinClientFilter
                    pinnedTabsField={FINANCE_DOC_PINNED_STATUS_FIELD}
                    request={async (params, sort, _filter, searchFormValues) => {
                      const { current, pageSize } = params;
                      const listParams = resolvePaymentListParams(searchFormValues, sort);
                      paymentLastListParamsRef.current = listParams;
                      const apiParams: PaymentListParams = {
                        skip: ((current || 1) - 1) * (pageSize || 20),
                        limit: pageSize || 20,
                        settlement_type: 'prepayment',
                        ...listParams,
                      };
                      try {
                        const res = await paymentService.listPayments(apiParams);
                        return {
                          data: (res?.items || []) as unknown as PrepaymentRow[],
                          total: res?.total || 0,
                          success: true,
                        };
                      } catch (error: unknown) {
                        const err = error as { message?: string };
                        messageApi.error(err?.message || t('app.kuaicaiwu.common.loadListFailed'));
                        return { data: [], total: 0, success: false };
                      }
                    }}
                    pagination={{ pageSize: 20 }}
                    toolBarRender={() => [paymentCreateBtn].filter(Boolean)}
                  />
                ),
              },
            ]}
          />
        ),
      },
    ];
  }, [
    balanceColumns,
    messageApi,
    paymentColumns,
    paymentSubTab,
    navigate,
    prepaymentPerms.canCreate,
    receiptColumns,
    receiptSubTab,
    t,
  ]);

  const visibleTabs = side ? tabs.filter((tab) => tab.key === side) : tabs;
  const listBody = visibleTabs.length === 1
    ? (
      <ListPageTemplate statCards={statCards}>
        {visibleTabs[0].children}
      </ListPageTemplate>
    )
    : (
      <MultiTabListPageTemplate
        statCards={statCards}
        activeTabKey={activeTab}
        onTabChange={setActiveTab}
        preserveMounted
        tabs={visibleTabs}
      />
    );

  return (
    <>
      {listBody}

      <FormModalTemplate
        title={t(`${P}.convertReceipt`)}
        open={applyReceiptVisible}
        onClose={() => setApplyReceiptVisible(false)}
        width={MODAL_CONFIG.STANDARD_WIDTH}
        initialValues={{
          amount: selectedReceipt ? Number(selectedReceipt.unsettled_amount) : undefined,
        }}
        onFinish={async (values) => {
          if (!selectedReceipt) return;
          await prepaymentService.applyToReceivable({
            receipt_id: Number(selectedReceipt.id),
            receivable_id: values.receivable_id,
            amount: values.amount,
          });
          messageApi.success(t(`${P}.settleSuccessReceipt`));
          reloadBalanceTables();
          receiptRef.current?.reload();
          setApplyReceiptVisible(false);
        }}
      >
        <ProFormSelect
          name="receivable_id"
          label={t(`${P}.targetReceivable`)}
          rules={[{ required: true }]}
          options={receivableOptions}
          showSearch
        />
        <ProFormMoney
          name="amount"
          label={t(`${P}.settleAmount`)}
          min={0.01}
          max={selectedReceipt ? Number(selectedReceipt.unsettled_amount) : undefined}
          rules={[{ required: true }]}
        />
      </FormModalTemplate>

      <FormModalTemplate
        title={t(`${P}.convertPayment`)}
        open={applyPaymentVisible}
        onClose={() => setApplyPaymentVisible(false)}
        width={MODAL_CONFIG.STANDARD_WIDTH}
        initialValues={{
          amount: selectedPayment ? Number(selectedPayment.unsettled_amount) : undefined,
        }}
        onFinish={async (values) => {
          if (!selectedPayment) return;
          await prepaymentService.applyToPayable({
            payment_id: Number(selectedPayment.id),
            payable_id: values.payable_id,
            amount: values.amount,
          });
          messageApi.success(t(`${P}.settleSuccessPayment`));
          reloadBalanceTables();
          paymentRef.current?.reload();
          setApplyPaymentVisible(false);
        }}
      >
        <ProFormSelect
          name="payable_id"
          label={t(`${P}.targetPayable`)}
          rules={[{ required: true }]}
          options={payableOptions}
          showSearch
        />
        <ProFormMoney
          name="amount"
          label={t(`${P}.settleAmount`)}
          min={0.01}
          max={selectedPayment ? Number(selectedPayment.unsettled_amount) : undefined}
          rules={[{ required: true }]}
        />
      </FormModalTemplate>

    </>
  );
};

export default PrepaymentsPage;

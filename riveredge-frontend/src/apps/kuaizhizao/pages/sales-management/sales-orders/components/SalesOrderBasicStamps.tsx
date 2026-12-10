/**
 * 销售订单基本信息区印章：单据状态、打印次数、同步接口。
 * 打印次数只计打印弹窗里的打印按钮。同步印章仅在同步功能开启时出现，
 * 以销售订单同步绑定是否配置了数据接口为准。未配置接口时不显示同步印章。
 */
import React, { useEffect, useState } from 'react';
import { App } from 'antd';
import { useTranslation } from 'react-i18next';
import { resolveDocumentStatusSemantic } from '../../../../../../constants/documentStatusColors';
import { useToolbarSyncPushFlags } from '../../../../../../hooks/useToolbarSyncPushFlags';
import { getApiErrorMessage } from '../../../../../../utils/errorHandler';
import { getSalesOrderSyncBinding, type SalesOrder } from '../../../../services/sales-order';

const STATUS_LABEL_KEY: Record<string, string> = {
  DRAFT: 'documentStatus.draft',
  草稿: 'documentStatus.draft',
  SUBMITTED: 'documentStatus.submitted',
  已提交: 'documentStatus.submitted',
  PENDING_REVIEW: 'documentStatus.pending_review',
  待审核: 'documentStatus.pending_review',
  PENDING: 'documentStatus.pending_review',
  AUDITED: 'documentStatus.audited',
  已审核: 'documentStatus.audited',
  APPROVED: 'documentStatus.audited',
  REJECTED: 'documentStatus.rejected',
  已驳回: 'documentStatus.rejected',
  CONFIRMED: 'documentStatus.confirmed',
  已确认: 'documentStatus.confirmed',
  CANCELLED: 'documentStatus.cancelled',
  已取消: 'documentStatus.cancelled',
  EFFECTIVE: 'documentStatus.effective',
  已生效: 'documentStatus.effective',
  IN_PROGRESS: 'documentStatus.in_progress',
  执行中: 'documentStatus.in_progress',
  COMPLETED: 'documentStatus.completed',
  已完成: 'documentStatus.completed',
  CLOSED: 'documentStatus.closed',
  已关闭: 'documentStatus.closed',
};

function stampTone(raw: string): string {
  const semantic = resolveDocumentStatusSemantic(raw) ?? 'muted';
  if (semantic === 'success') return 'var(--ant-color-success)';
  if (semantic === 'danger') return 'var(--ant-color-error)';
  if (semantic === 'active') return 'var(--ant-color-primary)';
  if (semantic === 'pending') return 'var(--ant-color-warning)';
  return 'var(--ant-color-text-secondary)';
}

/** 蓝色印泥。页面另有 80% 透明度，取色略深，盖上去仍是蓝印。 */
const STAMP_BLUE_INK = '#1a4fbe';

function DocumentStamp({
  color,
  title,
  detail,
  wide,
}: {
  color: string;
  title: string;
  detail?: string;
  wide?: boolean;
}) {
  return (
    <div
      className={wide ? 'sales-order-basic-stamp sales-order-basic-stamp--wide' : 'sales-order-basic-stamp'}
      style={{ color }}
      title={detail ? `${title} ${detail}` : title}
    >
      <span className="sales-order-basic-stamp-title">{title}</span>
      {detail ? <span className="sales-order-basic-stamp-detail">{detail}</span> : null}
    </div>
  );
}

/** 基本信息表格右上的印章。打印次数不传则不画打印章。 */
export function DocumentBasicStamps({
  status,
  printCount,
  showSyncStamp = false,
}: {
  status?: string | null;
  printCount?: number;
  showSyncStamp?: boolean;
}) {
  const { t } = useTranslation();
  const statusRaw = String(status ?? '').trim();
  const statusKey = STATUS_LABEL_KEY[statusRaw];
  const statusLabel = statusKey ? t(statusKey) : statusRaw;
  const printCountValue = printCount != null && Number.isFinite(printCount) ? printCount : undefined;
  const printed = printCountValue != null && printCountValue > 0;
  if (!statusLabel && printCountValue == null && !showSyncStamp) return null;

  return (
    <div className="sales-order-basic-stamps">
      {statusLabel ? (
        <DocumentStamp color={stampTone(statusRaw)} title={statusLabel} />
      ) : null}
      {printCountValue != null ? (
        <DocumentStamp
          color={printed ? STAMP_BLUE_INK : 'var(--ant-color-text-secondary)'}
          wide={printed}
          title={printed
            ? t('app.kuaizhizao.salesOrder.detailPage.stampPrintedLine', { count: printCountValue })
            : t('app.kuaizhizao.salesOrder.detailPage.stampUnprinted')}
        />
      ) : null}
      {showSyncStamp ? (
        <DocumentStamp
          color="var(--ant-color-success)"
          title={t('app.kuaizhizao.salesOrder.detailPage.stampSyncHasApi')}
        />
      ) : null}
    </div>
  );
}

export function SalesOrderBasicStamps({ order }: { order: SalesOrder }) {
  const { t } = useTranslation();
  const { message: messageApi } = App.useApp();
  const syncFlags = useToolbarSyncPushFlags('sales');
  const [syncHasApi, setSyncHasApi] = useState<boolean | null>(null);

  useEffect(() => {
    if (!syncFlags.syncEnabled) {
      setSyncHasApi(null);
      return;
    }
    let cancelled = false;
    void getSalesOrderSyncBinding()
      .then((binding) => {
        if (cancelled) return;
        const apiUuid = String(binding.api_uuid ?? '').trim();
        setSyncHasApi(binding.source_type !== 'dataset' && apiUuid.length > 0);
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        setSyncHasApi(null);
        messageApi.error(getApiErrorMessage(error, t('app.kuaizhizao.salesOrder.detailPage.syncBindingLoadFailed')));
      });
    return () => {
      cancelled = true;
    };
  }, [messageApi, syncFlags.syncEnabled, t]);

  const printCount = Number(order.print_count ?? 0);

  return (
    <DocumentBasicStamps
      status={order.status}
      printCount={Number.isFinite(printCount) ? printCount : 0}
      showSyncStamp={Boolean(syncFlags.syncEnabled && syncHasApi)}
    />
  );
}

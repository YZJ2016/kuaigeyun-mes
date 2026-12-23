/**
 * 往来对账单详情页（快制造财务管理；启用轻财务后由 kuaicaiwu 托管菜单）
 */
import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import {
  Alert,
  App,
  Button,
  Descriptions,
  Input,
  Space,
  Spin,
  Table,
  Typography,
} from 'antd';
import type { TableProps } from 'antd';
import { ProForm } from '@ant-design/pro-components';
import { ArrowLeftOutlined } from '@ant-design/icons';
import { useLocation, useNavigate, useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  DOCUMENT_DETAIL_PAGE_HEADER_STYLE,
  DOCUMENT_DETAIL_PAGE_TITLE_STYLE,
  DetailDrawerSection,
  DocumentFormPageLayout,
  PAGE_SPACING,
} from '../../../../../components/layout-templates';
import {
  partnerStatementService,
  PartnerStatement,
  PartnerStatementAmountBasis,
  PartnerStatementLine,
  downloadBlob,
} from '../../../services/finance/partnerStatement';
import {
  partnerStatementExpandableProps,
  usePartnerStatementInboundDetail,
} from '../../../components/PartnerStatementInboundDetail';
import {
  buildPartnerStatementStatusEnum,
  formatSentChannel,
  shouldShowPartnerStatementReviewApprovedBadge,
} from '../../../utils/financeSharedOptions';
import { renderDocumentStatusTag } from '../../../../../utils/documentLifecycleStatusTag';
import { MarkerTag } from '../../../../../constants/statusBadges';
import {
  formatBusinessDateOnly,
  formatDateTimeBySiteSetting,
  formatCurrencyAmount,
} from '../../../../../utils/format';
import { useResourcePermissions } from '../../../../../hooks/useResourcePermissions';
import {
  LEGACY_PARTNER_STATEMENT_RESOURCE,
  PARTNER_STATEMENT_KIND_RESOURCE,
  lockedPartnerStatementKind,
  mergeStatementPermissionGates,
  partnerStatementListPath,
  type PartnerStatementKind,
} from '../../../utils/partnerStatementAccess';
import { useDetailDrawerFeatures } from '../../../../../hooks/useDetailDrawerFeatures';
import { isDetailTimeFieldHidden } from '../../../../kuaizhizao/constants/detailDrawerTimeFields';
import {
  buildLineAmountPayload,
  patchLineReconciliationComplete,
  patchLineStatementAmount,
  previewLineKey,
  recalcPartnerStatementLines,
  partnerStatementLinesNeedRealign,
  resolvePartnerStatementTableLines,
  isPartnerStatementMaterialTableLine,
  sumPartnerStatementPeriodAmount,
} from '../../../utils/partnerStatementAmountUtils';
import {
  usePartnerStatementLineColumns,
  type PartnerStatementPartnerKind,
} from '../../../utils/partnerStatementLineColumns';
import { useFinanceVoucherDetail } from '../../../components/FinanceVoucherDetailProvider';
import { resolvePartnerStatementVoucherTarget } from '../../../utils/financeVoucherDocType';
import { getAntdModal } from '../../../../../utils/antdAppApis';
import { UniWorkflowActions } from '../../../../../components/uni-workflow-actions';
import { useAuditRequired } from '../../../../../hooks/useAuditRequired';
import { PartnerStatementSettingsBar } from './PartnerStatementSettingsBar';
import DocumentAttachmentsField from '../../../../kuaizhizao/components/DocumentAttachmentsField';
import {
  DocumentAttachmentsReadonly,
  documentAttachmentsFromRecord,
  hasDocumentAttachments,
} from '../../../../kuaizhizao/components/DocumentAttachmentsReadonly';
import {
  mapAttachmentsToUploadList,
  normalizeDocumentAttachments,
} from '../../../../kuaizhizao/utils/documentAttachments';
import './partner-statement-scroll.less';

const PS = 'app.kuaicaiwu.partnerStatement';
const PARTNER_STATEMENT_RESOURCE = LEGACY_PARTNER_STATEMENT_RESOURCE;
const PARTNER_STATEMENT_ENTITY = 'partner_statement';

const money = (v: number | string | undefined) =>
  formatCurrencyAmount(v ?? 0);

/**
 * 明细横向滚动阴影挂在不随表体滚动的外层。左右状态只表示当前视口两侧是否还有内容。
 */
function PartnerStatementLinesTable(props: TableProps<PartnerStatementLine>) {
  const anchorRef = useRef<HTMLDivElement>(null);
  const [xFit, setXFit] = useState(false);
  const [xEdges, setXEdges] = useState({ left: false, right: false });

  useLayoutEffect(() => {
    const root = anchorRef.current;
    if (!root) return undefined;
    let port: HTMLElement | null = null;
    let frame = 0;

    const measure = () => {
      if (!port) return;
      const overflow = port.scrollWidth - port.clientWidth;
      const fits = overflow <= 1;
      const maxLeft = Math.max(0, overflow);
      const next = {
        left: !fits && port.scrollLeft > 1,
        right: !fits && port.scrollLeft < maxLeft - 1,
      };
      setXFit((prev) => (prev === fits ? prev : fits));
      setXEdges((prev) => (
        prev.left === next.left && prev.right === next.right ? prev : next
      ));
    };

    const attach = () => {
      const nextPort =
        root.querySelector<HTMLElement>('.ant-table-content')
        ?? root.querySelector<HTMLElement>('.ant-table-body');
      if (!nextPort) return;
      if (port !== nextPort) {
        port?.removeEventListener('scroll', measure);
        port = nextPort;
        port.addEventListener('scroll', measure, { passive: true });
      }
      measure();
    };

    attach();
    frame = window.requestAnimationFrame(attach);
    const observer = new ResizeObserver(measure);
    observer.observe(root);
    if (port) observer.observe(port);
    window.addEventListener('resize', measure);
    return () => {
      window.cancelAnimationFrame(frame);
      window.removeEventListener('resize', measure);
      port?.removeEventListener('scroll', measure);
      observer.disconnect();
    };
  });

  const className = [
    'partner-statement-detail-lines document-detail-line-scroll',
    xFit ? 'document-detail-line-x-fit' : '',
    xEdges.left ? 'partner-statement-detail-lines-x-left' : '',
    xEdges.right ? 'partner-statement-detail-lines-x-right' : '',
  ].filter(Boolean).join(' ');

  return (
    <div className={className} ref={anchorRef}>
      <Table<PartnerStatementLine>
        {...props}
        size="small"
        bordered
        pagination={false}
        scroll={{ x: 'max-content' }}
        className="document-detail-line-table"
      />
    </div>
  );
}

function resolveStatementAmountBasis(
  data: PartnerStatement | null,
): PartnerStatementAmountBasis {
  const basis = data?.transaction_details?.amount_basis;
  return basis === 'tax_exclusive' ? 'tax_exclusive' : 'tax_inclusive';
}

function resolveStatementLedgerMode(data: PartnerStatement | null): 'immediate' | 'by_invoice' {
  return data?.ledger_posting_mode === 'by_invoice' ? 'by_invoice' : 'immediate';
}

function PartnerStatementHeaderControls({
  data,
  editable,
  linesDirty,
  headerBusy,
  onLedgerChange,
  onAmountBasisChange,
}: {
  data: PartnerStatement;
  editable: boolean;
  linesDirty: boolean;
  headerBusy: boolean;
  onLedgerChange: (mode: 'immediate' | 'by_invoice') => void;
  onAmountBasisChange: (basis: PartnerStatementAmountBasis) => void;
}) {
  if (!editable) {
    return null;
  }
  return (
    <PartnerStatementSettingsBar
      showLedger={data.partner_uses_statement_ledger === true}
      ledgerMode={resolveStatementLedgerMode(data)}
      amountBasis={resolveStatementAmountBasis(data)}
      headerBusy={headerBusy}
      blockAmountBasisChange={linesDirty}
      onLedgerChange={onLedgerChange}
      onAmountBasisChange={onAmountBasisChange}
    />
  );
}

const PartnerStatementDetailPage: React.FC = () => {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const legacyStatementPerms = useResourcePermissions(PARTNER_STATEMENT_RESOURCE);
  const customerStatementPerms = useResourcePermissions(PARTNER_STATEMENT_KIND_RESOURCE.Customer);
  const supplierStatementPerms = useResourcePermissions(PARTNER_STATEMENT_KIND_RESOURCE.Supplier);
  const outsourceStatementPerms = useResourcePermissions(PARTNER_STATEMENT_KIND_RESOURCE.Outsource);
  const { basicUpdatedAtEnabled, timeFieldHidden } = useDetailDrawerFeatures();
  const hideStatementTimeField = (fieldKey: string) =>
    isDetailTimeFieldHidden(fieldKey, 'partner_statement', timeFieldHidden, basicUpdatedAtEnabled);
  const partnerStatementAuditEnabled = useAuditRequired(PARTNER_STATEMENT_ENTITY, false);
  const { id } = useParams<{ id: string }>();
  const location = useLocation();
  const navigate = useNavigate();
  const [loading, setLoading] = useState(true);
  const [data, setData] = useState<PartnerStatement | null>(null);
  const statementPerms = useMemo(() => {
    const kind = (String(data?.partner_type || lockedPartnerStatementKind(location.pathname) || 'Supplier').trim() || 'Supplier') as PartnerStatementKind;
    const typeGates =
      kind === 'Customer'
        ? customerStatementPerms
        : kind === 'Outsource'
          ? outsourceStatementPerms
          : supplierStatementPerms;
    return mergeStatementPermissionGates(typeGates, legacyStatementPerms);
  }, [
    data?.partner_type,
    location.pathname,
    customerStatementPerms,
    supplierStatementPerms,
    outsourceStatementPerms,
    legacyStatementPerms,
  ]);
  const [localLines, setLocalLines] = useState<PartnerStatementLine[]>([]);
  const [localSummary, setLocalSummary] = useState<{
    opening_balance?: number;
    debit_total?: number;
    credit_total?: number;
    closing_balance?: number;
  } | null>(null);
  const [linesDirty, setLinesDirty] = useState(false);
  const linesDirtyRef = useRef(false);
  linesDirtyRef.current = linesDirty;
  const [savingLines, setSavingLines] = useState(false);
  const [exporting, setExporting] = useState<'xlsx' | 'pdf' | null>(null);
  const [printingPdf, setPrintingPdf] = useState(false);
  const [headerBusy, setHeaderBusy] = useState(false);
  const [realigningLines, setRealigningLines] = useState(false);
  const [attachmentForm] = ProForm.useForm();
  const [attachmentsSaving, setAttachmentsSaving] = useState(false);
  const { cache: lineDetailCache, loadLineDetail, clearCache: clearLineDetailCache } = usePartnerStatementInboundDetail();

  const statusEnum = useMemo(() => buildPartnerStatementStatusEnum(t), [t]);

  const tabTitle = data?.statement_code?.trim() || t(`${PS}.pageTitle`);

  useEffect(() => {
    if (!data?.statement_code) return;
    const tabKey = location.pathname + location.search;
    window.dispatchEvent(
      new CustomEvent('riveredge:update-tab-title', {
        detail: { key: tabKey, title: tabTitle },
      }),
    );
  }, [data?.statement_code, location.pathname, location.search, tabTitle]);

  const hydrateWorkingLinesFromStatement = useCallback((statement: PartnerStatement) => {
    const opening = Number(
      statement.transaction_details?.summary?.opening_balance ?? statement.opening_balance ?? 0,
    );
    const srcLines = resolvePartnerStatementTableLines(statement.transaction_details);
    const recalc = recalcPartnerStatementLines(opening, srcLines);
    setLocalLines(recalc.lines);
    setLocalSummary({
      opening_balance: opening,
      debit_total: recalc.debitTotal,
      credit_total: recalc.creditTotal,
      closing_balance: recalc.closingBalance,
    });
  }, []);

  const load = useCallback(async () => {
    if (!id) return;
    setLoading(true);
    clearLineDetailCache();
    try {
      const res = await partnerStatementService.get(Number(id));
      setData(res);
      // 工作中副本唯一由 hydrate 写入；有未保存改数时禁止用接口回包覆盖
      if (!linesDirtyRef.current) {
        hydrateWorkingLinesFromStatement(res);
      }
    } catch (e: any) {
      message.error(e?.message || t('common.loadFailed'));
    } finally {
      setLoading(false);
    }
  }, [clearLineDetailCache, hydrateWorkingLinesFromStatement, id, message, t]);

  useEffect(() => {
    if (!id) {
      setData(null);
      setLocalLines([]);
      setLocalSummary(null);
      setLinesDirty(false);
      return;
    }
    let cancelled = false;
    (async () => {
      setLoading(true);
      clearLineDetailCache();
      try {
        const res = await partnerStatementService.get(Number(id));
        if (cancelled) return;
        setData(res);
        hydrateWorkingLinesFromStatement(res);
        setLinesDirty(false);
      } catch (e: unknown) {
        if (!cancelled) {
          const err = e as { message?: string };
          message.error(err?.message || t('common.loadFailed'));
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [clearLineDetailCache, hydrateWorkingLinesFromStatement, id, message, t]);

  const storedAttachments = useMemo(
    () => documentAttachmentsFromRecord(data ?? undefined),
    [data],
  );

  useEffect(() => {
    attachmentForm.setFieldsValue({
      attachments: mapAttachmentsToUploadList(storedAttachments),
    });
  }, [attachmentForm, data?.id, storedAttachments]);

  const handleSaveAttachments = async () => {
    if (!data) return;
    try {
      const values = await attachmentForm.validateFields();
      setAttachmentsSaving(true);
      const updated = await partnerStatementService.updateAttachments(
        data.id,
        normalizeDocumentAttachments(values.attachments),
      );
      setData(updated);
      message.success(t('app.uniDetail.attachmentCenter.attachmentsSaved'));
    } catch (e: unknown) {
      if ((e as { errorFields?: unknown })?.errorFields) return;
      const err = e as { message?: string };
      message.error(err?.message || t('common.saveFailed'));
    } finally {
      setAttachmentsSaving(false);
    }
  };

  const reviewEditable =
    !data?.review_status ||
    ['草稿', 'draft', '驳回', '已驳回', 'rejected'].includes(String(data.review_status).trim());
  const linesEditable =
    !!data &&
    (data.status === 'Draft' || data.status === 'Disputed') &&
    reviewEditable &&
    statementPerms.canUpdate;

  /** 未业务确认前：可改明细金额；已确认只展示撤销确认，不并列「确认金额」。 */
  const businessAmountEditable =
    !!data &&
    (data.status === 'Draft' || data.status === 'Disputed') &&
    reviewEditable &&
    statementPerms.canUpdate;

  useEffect(() => {
    if (!data || businessAmountEditable) return;
    if (linesDirtyRef.current) {
      hydrateWorkingLinesFromStatement(data);
      setLinesDirty(false);
    }
  }, [businessAmountEditable, data, hydrateWorkingLinesFromStatement]);

  const handleStatementAmountChange = useCallback(
    (lineKey: string, amount: number) => {
      setLinesDirty(true);
      setLocalLines((prev) => {
        let hit = false;
        const patched = prev.map((ln, idx) => {
          if (previewLineKey(ln, idx) !== lineKey) return ln;
          hit = true;
          return patchLineStatementAmount(ln, amount);
        });
        if (!hit) return prev;
        const opening = Number(
          localSummary?.opening_balance ??
            data?.transaction_details?.summary?.opening_balance ??
            data?.opening_balance ??
            0,
        );
        const recalc = recalcPartnerStatementLines(opening, patched);
        setLocalSummary({
          opening_balance: opening,
          debit_total: recalc.debitTotal,
          credit_total: recalc.creditTotal,
          closing_balance: recalc.closingBalance,
        });
        return recalc.lines;
      });
    },
    [
      data?.opening_balance,
      data?.transaction_details?.summary?.opening_balance,
      localSummary?.opening_balance,
    ],
  );

  const handleReconciliationCompleteChange = useCallback(
    (lineKey: string, complete: boolean) => {
      setLinesDirty(true);
      setLocalLines((prev) =>
        prev.map((ln, idx) => {
          if (previewLineKey(ln, idx) !== lineKey) return ln;
          return patchLineReconciliationComplete(ln, complete);
        }),
      );
    },
    [],
  );

  const lineKeyFn = useCallback(
    (ln: PartnerStatementLine, idx?: number) => previewLineKey(ln, idx),
    [],
  );

  const lines = localLines;
  const periodStatementTotal = useMemo(
    () => sumPartnerStatementPeriodAmount(lines),
    [lines],
  );
  const snap = data?.transaction_details?.partner_snapshot || {};

  const { openFinanceVoucherDetail } = useFinanceVoucherDetail();

  const handleDocCodeClick = useCallback(
    (line: PartnerStatementLine) => {
      const target = resolvePartnerStatementVoucherTarget(line);
      if (target) openFinanceVoucherDetail(target);
    },
    [openFinanceVoucherDetail],
  );

  const materialDetailMode = useMemo(
    () => lines.some(isPartnerStatementMaterialTableLine),
    [lines],
  );

  const linesNeedRealign = useMemo(
    () => partnerStatementLinesNeedRealign(lines),
    [lines],
  );

  const partnerKind = useMemo((): PartnerStatementPartnerKind => {
    const pt = String(data?.partner_type || '').trim();
    if (pt === 'Customer') return 'Customer';
    if (pt === 'Outsource') return 'Outsource';
    return 'Supplier';
  }, [data?.partner_type]);
  const statementBackPath = partnerStatementListPath(
    (lockedPartnerStatementKind(location.pathname)
      || (partnerKind as PartnerStatementKind)),
  );

  const lineColumns = usePartnerStatementLineColumns({
    t,
    editable: businessAmountEditable,
    partnerKind,
    materialDetailMode,
    onStatementAmountChange: handleStatementAmountChange,
    onReconciliationCompleteChange: handleReconciliationCompleteChange,
    lineKey: lineKeyFn,
    onDocCodeClick: handleDocCodeClick,
  });

  const handleLedgerPostingModeChange = useCallback(
    (mode: 'immediate' | 'by_invoice') => {
      if (!data) return;
      if (mode === resolveStatementLedgerMode(data)) {
        return;
      }
      void (async () => {
        setHeaderBusy(true);
        try {
          await partnerStatementService.updateHeader(data.id, { ledger_posting_mode: mode });
          message.success(t('common.saveSuccess'));
          await load();
        } catch (e: unknown) {
          const err = e as { message?: string };
          message.error(err.message || t('common.saveFailed'));
        } finally {
          setHeaderBusy(false);
        }
      })();
    },
    [data, load, t],
  );

  const handleAmountBasisChange = useCallback(
    (next: PartnerStatementAmountBasis) => {
      if (!data) return;
      getAntdModal().confirm({
        title: t(`${PS}.detail.refreshPreviewTitle`),
        content: t(`${PS}.detail.refreshPreviewContent`),
        onOk: async () => {
          setHeaderBusy(true);
          try {
            const res = await partnerStatementService.refreshPreview(data.id, { amount_basis: next });
            if (res.warnings.length > 0) {
              message.warning(res.warnings.join('；'));
            } else {
              message.success(t('common.saveSuccess'));
            }
            setData(res.statement);
            hydrateWorkingLinesFromStatement(res.statement);
            setLinesDirty(false);
          } catch (e: unknown) {
            const err = e as { message?: string };
            message.error(err.message || t('common.saveFailed'));
            throw e;
          } finally {
            setHeaderBusy(false);
          }
        },
      });
    },
    [data, hydrateWorkingLinesFromStatement, t],
  );

  const handleRealignLines = useCallback(() => {
    if (!data) return;
    getAntdModal().confirm({
      title: t(`${PS}.detail.realignLinesTitle`),
      content: t(`${PS}.detail.realignLinesContent`),
      onOk: async () => {
        setRealigningLines(true);
        try {
          const res = await partnerStatementService.realignLines(data.id);
          message.success(t(`${PS}.detail.realignLinesSuccess`));
          setData(res);
          hydrateWorkingLinesFromStatement(res);
          setLinesDirty(false);
        } catch (e: unknown) {
          const err = e as { message?: string };
          message.error(err?.message || t('common.operationFailed'));
          throw e;
        } finally {
          setRealigningLines(false);
        }
      },
    });
  }, [data, hydrateWorkingLinesFromStatement, message, t]);

  const handleSaveLines = async () => {
    if (!data) return;
    setSavingLines(true);
    try {
      await partnerStatementService.updateLines(data.id, buildLineAmountPayload(localLines));
      message.success(t(`${PS}.detail.linesSaved`));
      setLinesDirty(false);
      await load();
    } catch (e: any) {
      message.error(e?.message || t('common.saveFailed'));
    } finally {
      setSavingLines(false);
    }
  };

  const handleDispute = () => {
    if (!data) return;
    let reason = '';
    getAntdModal().confirm({
      title: t(`${PS}.detail.disputeTitle`),
      content: (
        <Input.TextArea
          rows={3}
          placeholder={t(`${PS}.detail.disputePlaceholder`)}
          onChange={(e) => { reason = e.target.value; }}
        />
      ),
      onOk: async () => {
        if (!reason.trim()) {
          message.warning(t(`${PS}.detail.disputeMissing`));
          return Promise.reject();
        }
        await partnerStatementService.dispute(data.id, reason.trim());
        message.success(t(`${PS}.detail.disputeRecorded`));
        load();
      },
    });
  };

  const handleExport = async (format: 'xlsx' | 'pdf') => {
    if (!data) return;
    setExporting(format);
    try {
      const blob = await partnerStatementService.exportFile(data.id, format);
      const ext = format === 'pdf' && blob.type.includes('html') ? 'html' : format;
      downloadBlob(blob, t(`${PS}.detail.exportFilename`, { code: data.statement_code, ext }));
      message.success(t(`${PS}.detail.exportSuccess`));
    } catch (e: any) {
      message.error(e?.message || t('common.exportFailed'));
    } finally {
      setExporting(null);
    }
  };

  const handlePrintPdf = useCallback(async () => {
    if (!data || printingPdf) return;
    setPrintingPdf(true);
    let objectUrl = '';
    let frame: HTMLIFrameElement | null = null;
    let settled = false;
    const cleanup = () => {
      window.setTimeout(() => {
        frame?.remove();
        if (objectUrl) URL.revokeObjectURL(objectUrl);
      }, 60_000);
    };
    try {
      const blob = await partnerStatementService.printPdf(data.id);
      objectUrl = URL.createObjectURL(blob);
      frame = document.createElement('iframe');
      frame.title = t(`${PS}.detail.printTitle`, {
        company: data.company_name || t(`${PS}.detail.ourCompany`),
      });
      frame.style.position = 'fixed';
      frame.style.right = '0';
      frame.style.bottom = '0';
      frame.style.width = '0';
      frame.style.height = '0';
      frame.style.border = '0';
      frame.style.visibility = 'hidden';
      frame.onload = () => {
        if (settled) return;
        settled = true;
        try {
          frame?.contentWindow?.focus();
          frame?.contentWindow?.print();
        } finally {
          setPrintingPdf(false);
          cleanup();
        }
      };
      frame.src = objectUrl;
      document.body.appendChild(frame);
    } catch (e: any) {
      settled = true;
      frame?.remove();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
      setPrintingPdf(false);
      message.error(e?.message || t('common.operationFailed'));
    }
  }, [data, message, printingPdf, t]);

  if (!id) return null;

  const statusMeta = data ? statusEnum[data.status as keyof typeof statusEnum] : null;
  const statusColorMap: Record<string, string> = {
    Draft: 'default',
    Confirmed: 'processing',
    Sent: 'success',
    Disputed: 'warning',
    LedgerPosted: 'success',
  };
  const ledgerModeLabel =
    data?.ledger_posting_mode === 'by_invoice'
      ? t(`${PS}.ledgerPostingMode.byInvoice`)
      : t(`${PS}.ledgerPostingMode.immediate`);
  const amountBasisLabel =
    resolveStatementAmountBasis(data) === 'tax_exclusive'
      ? t(`${PS}.amountBasis.taxExclusive`)
      : t(`${PS}.amountBasis.taxInclusive`);
  const showHeaderSettingReadonly = !linesEditable;

  const headerStatusBadge =
    data &&
    (shouldShowPartnerStatementReviewApprovedBadge(data)
      ? renderDocumentStatusTag(t('reviewStatus.approved'), '已审核')
      : statusMeta ? (
          <MarkerTag color={statusColorMap[data.status] || 'default'}>{statusMeta.text}</MarkerTag>
        ) : null);

  const pageActions = data ? (
    <>
      {businessAmountEditable ? (
        <Button loading={savingLines} disabled={!linesDirty} onClick={() => void handleSaveLines()}>
          {t(`${PS}.detail.saveLines`)}
        </Button>
      ) : null}
      {businessAmountEditable ? (
        <Button loading={realigningLines} onClick={handleRealignLines}>
          {t(`${PS}.detail.realignLines`)}
        </Button>
      ) : null}
      {businessAmountEditable && linesDirty ? (
        <Typography.Text type="warning">{t(`${PS}.detail.unsavedLinesHint`)}</Typography.Text>
      ) : null}
      <UniWorkflowActions
        record={data}
        entityType={PARTNER_STATEMENT_ENTITY}
        auditNodeKey={PARTNER_STATEMENT_ENTITY}
        workflowAuditEnabled={partnerStatementAuditEnabled}
        resourcePrefix={PARTNER_STATEMENT_RESOURCE}
        entityName={t(`${PS}.entityName`)}
        statusField="status"
        reviewStatusField="review_status"
        draftStatuses={['草稿', 'draft']}
        pendingStatuses={['待审核']}
        approvedStatuses={['已审核']}
        rejectedStatuses={['已驳回', '驳回']}
        theme="default"
        size="medium"
        submitButtonType="primary"
        beforeAction={async (action) => {
          if (
            (action === 'submit' || action === 'submit_review') &&
            linesDirty
          ) {
            return t(`${PS}.detail.saveLinesBeforeConfirm`);
          }
          return null;
        }}
        onSuccess={() => void load()}
      />
      {(data.status === 'Sent' || data.status === 'Confirmed') && statementPerms.canUpdate ? (
        <Button danger onClick={handleDispute}>{t(`${PS}.detail.recordDispute`)}</Button>
      ) : null}
      {data.sent_channel ? (
        <Typography.Text type="secondary">
          {t(`${PS}.detail.sentAt`, {
            channel: formatSentChannel(data.sent_channel, t),
            time: data.sent_at ? ` - ${formatDateTimeBySiteSetting(data.sent_at)}` : '',
          })}
        </Typography.Text>
      ) : null}
      {statementPerms.canExport ? (
        <>
          <Button loading={exporting === 'xlsx'} onClick={() => void handleExport('xlsx')}>{t(`${PS}.detail.exportExcel`)}</Button>
          <Button loading={exporting === 'pdf'} onClick={() => void handleExport('pdf')}>{t(`${PS}.detail.exportPdf`)}</Button>
        </>
      ) : null}
      {statementPerms.canPrint ? (
        <Button loading={printingPdf} onClick={() => void handlePrintPdf()}>
          {t('common.print')}
        </Button>
      ) : null}
    </>
  ) : null;

  const pageHeader = (
    <div
      style={{ ...DOCUMENT_DETAIL_PAGE_HEADER_STYLE, marginBottom: 0 }}
    >
      <Space size={12} align="center" wrap>
        <Button
          type="text"
          aria-label={t('common.back')}
          icon={<ArrowLeftOutlined />}
          onClick={() => navigate(statementBackPath)}
        />
        <Typography.Title level={4} style={{ ...DOCUMENT_DETAIL_PAGE_TITLE_STYLE, margin: 0 }}>
          {t(`${PS}.pageTitle`)}
        </Typography.Title>
        {data?.statement_code ? (
          <Typography.Text
            style={{
              fontSize: 20,
              fontWeight: 600,
              lineHeight: 1.4,
              color: 'var(--ant-color-text)',
            }}
          >
            {data.statement_code}
          </Typography.Text>
        ) : null}
        {headerStatusBadge}
      </Space>
      {pageActions ? (
        <Space wrap size={8} align="center">
          {pageActions}
        </Space>
      ) : null}
    </div>
  );

  const renderPage = (body: React.ReactNode) => (
    <div className="partner-statement-detail document-detail-page-layout">
      <DocumentFormPageLayout header={pageHeader} bodyClassName="scrollbar-like-modal">
        {body}
      </DocumentFormPageLayout>
    </div>
  );

  if (loading && !data) {
    return renderPage(
      <div style={{ padding: 48, textAlign: 'center' }}>
        <Spin size="large" />
      </div>,
    );
  }

  if (!data) {
    return renderPage(
      <Typography.Text type="secondary">{t(`${PS}.detailNotFound`)}</Typography.Text>,
    );
  }

  return renderPage(
    <div>
      {linesEditable ? (
        <div style={{ marginBottom: PAGE_SPACING.BLOCK_GAP }}>
          <PartnerStatementHeaderControls
            data={data}
            editable={linesEditable}
            linesDirty={linesDirty}
            headerBusy={headerBusy}
            onLedgerChange={handleLedgerPostingModeChange}
            onAmountBasisChange={handleAmountBasisChange}
          />
        </div>
      ) : null}

      <DetailDrawerSection title={t('app.uniDetail.sectionBasic')}>
        <Descriptions bordered size="small" column={2}>
          <Descriptions.Item label={t(`${PS}.col.code`)}>{data.statement_code}</Descriptions.Item>
          <Descriptions.Item label={t(`${PS}.col.partner`)}>{data.partner_name}</Descriptions.Item>
          {hideStatementTimeField('start_date') && hideStatementTimeField('end_date') ? null : (
            <Descriptions.Item label={t(`${PS}.col.period`)}>
              {(() => {
                const parts: string[] = [];
                if (!hideStatementTimeField('start_date')) parts.push(formatBusinessDateOnly(data.start_date));
                if (!hideStatementTimeField('end_date')) parts.push(formatBusinessDateOnly(data.end_date));
                return `${parts.join(' ~ ')}（${data.statement_period}）`;
              })()}
            </Descriptions.Item>
          )}
          <Descriptions.Item label={t(`${PS}.detail.partnerType`)}>
            {data.partner_type === 'Customer'
              ? t(`${PS}.partnerType.customer`)
              : t(`${PS}.partnerType.supplier`)}
          </Descriptions.Item>
          <Descriptions.Item label={t(`${PS}.col.department`)}>
            {data.department_name || ''}
          </Descriptions.Item>
          <Descriptions.Item label={t(`${PS}.col.owner`)}>
            {data.owner_user_name
              ? data.owner_role === 'salesman'
                ? `${t(`${PS}.col.salesman`)} ${data.owner_user_name}`
                : data.owner_role === 'buyer'
                  ? `${t(`${PS}.col.buyer`)} ${data.owner_user_name}`
                  : data.owner_user_name
              : ''}
          </Descriptions.Item>
          <Descriptions.Item label={t(`${PS}.col.contract`)}>
            {data.contract_code || ''}
          </Descriptions.Item>
          {showHeaderSettingReadonly ? (
            <Descriptions.Item label={t(`${PS}.ledgerPostingMode`)}>{ledgerModeLabel}</Descriptions.Item>
          ) : null}
          {showHeaderSettingReadonly ? (
            <Descriptions.Item label={t(`${PS}.amountBasis`)}>{amountBasisLabel}</Descriptions.Item>
          ) : null}
          {data.ledger_posted_at ? (
            <Descriptions.Item label={t(`${PS}.detail.ledgerPostedAt`)}>
              {formatDateTimeBySiteSetting(data.ledger_posted_at)}
            </Descriptions.Item>
          ) : null}
          {(snap as any).finance_contact_name ? (
            <Descriptions.Item label={t(`${PS}.detail.financeContact`)} span={2}>
              {(snap as any).finance_contact_name} {(snap as any).finance_contact_phone || ''}
            </Descriptions.Item>
          ) : null}
          {data.dispute_reason ? (
            <Descriptions.Item label={t(`${PS}.detail.disputeReason`)} span={2}>
              {data.dispute_reason}
            </Descriptions.Item>
          ) : null}
          {data.notes ? (
            <Descriptions.Item label={t('common.remark')} span={2}>
              {data.notes}
            </Descriptions.Item>
          ) : null}
        </Descriptions>
      </DetailDrawerSection>

      <DetailDrawerSection title={t(`${PS}.detail.sectionLines`)}>
        <Alert type="info" showIcon title={t(`${PS}.dataSourceNote`)} style={{ marginBottom: 12 }} />
        {data.status === 'Confirmed' && !businessAmountEditable ? (
          <Alert
            type="info"
            showIcon
            title={t(`${PS}.detail.amountLockedUntilWithdraw`)}
            style={{ marginBottom: 12 }}
          />
        ) : null}
        {businessAmountEditable && linesNeedRealign ? (
          <Alert
            type="warning"
            showIcon
            title={t(`${PS}.detail.realignLinesWarn`)}
            action={
              <Button size="small" loading={realigningLines} onClick={handleRealignLines}>
                {t(`${PS}.detail.realignLines`)}
              </Button>
            }
            style={{ marginBottom: 12 }}
          />
        ) : null}
        {businessAmountEditable && linesDirty ? (
          <Alert
            type="warning"
            showIcon
            title={t(`${PS}.detail.unsavedLinesHint`)}
            style={{ marginBottom: 12 }}
          />
        ) : null}

        <PartnerStatementLinesTable
          rowKey={previewLineKey}
          dataSource={lines}
          columns={lineColumns}
          summary={() => {
            const baseAmountIndex = lineColumns.findIndex(
              (column) => (column as { dataIndex?: unknown }).dataIndex === 'statement_amount',
            );
            if (baseAmountIndex < 0) return null;
            // expandable 会在第 0 列前插入展开图标列，Summary 的 index 按渲染列计算。
            const amountIndex = baseAmountIndex + 1;
            const trailingCount = lineColumns.length - baseAmountIndex - 1;
            return (
              <Table.Summary>
                <Table.Summary.Row>
                  <Table.Summary.Cell index={0} colSpan={amountIndex} align="left">
                    <span style={{ fontWeight: 600 }}>
                      {t(`${PS}.col.periodStatementTotalRow`)}
                    </span>
                  </Table.Summary.Cell>
                  <Table.Summary.Cell index={amountIndex} align="right">
                    <span style={{ fontWeight: 600, whiteSpace: 'nowrap' }}>
                      {money(periodStatementTotal)}
                    </span>
                  </Table.Summary.Cell>
                  {trailingCount > 0 ? (
                    <Table.Summary.Cell index={amountIndex + 1} colSpan={trailingCount} />
                  ) : null}
                </Table.Summary.Row>
              </Table.Summary>
            );
          }}
          expandable={partnerStatementExpandableProps(lineDetailCache, loadLineDetail)}
        />

        <Typography.Paragraph type="secondary" style={{ marginTop: 16, marginBottom: 0, fontSize: 12 }}>
          {t(`${PS}.detail.footer`)}
        </Typography.Paragraph>
      </DetailDrawerSection>

      <DetailDrawerSection title={t('app.uniDetail.sectionAttachments')}>
        {businessAmountEditable ? (
          <ProForm form={attachmentForm} submitter={false} layout="vertical">
            <DocumentAttachmentsField
              category="partner_statement_attachments"
              label={false}
            />
            <Button
              type="primary"
              loading={attachmentsSaving}
              onClick={() => void handleSaveAttachments()}
            >
              {t('app.uniDetail.attachmentCenter.saveAttachments')}
            </Button>
          </ProForm>
        ) : hasDocumentAttachments(storedAttachments) ? (
          <DocumentAttachmentsReadonly attachments={storedAttachments} />
        ) : (
          <Typography.Text type="secondary">—</Typography.Text>
        )}
      </DetailDrawerSection>
    </div>,
  );
};

export default PartnerStatementDetailPage;

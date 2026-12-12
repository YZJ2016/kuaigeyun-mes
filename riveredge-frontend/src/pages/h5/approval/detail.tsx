import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  App as AntdApp,
  Alert,
  Button,
  Card,
  Empty,
  Input,
  Modal,
  Spin,
  Tag,
} from 'antd';
import { FileOutlined, FilePdfOutlined, LeftOutlined } from '@ant-design/icons';
import {
  ApprovalDocumentLine,
  ApprovalH5DetailResponse,
  ApprovalNodeOverview,
  getH5ApprovalDetail,
  performApprovalAction,
} from '../../../services/approvalInstance';
import { getFileDownloadUrlWithToken } from '../../../services/file';
import { UniPdfPreview } from '../../../components/uni-preview';
import { formatDateTimeBySiteSetting } from '../../../utils/format';
import './index.less';

function attachmentUid(entry: Record<string, any>): string {
  return String(entry?.uid || entry?.uuid || entry?.file_uuid || entry?.fileUuid || '').trim();
}

function attachmentName(entry: Record<string, any>): string {
  return String(entry?.name || entry?.original_name || entry?.originalName || '').trim();
}

function attachmentExtension(name: string): string {
  const index = name.lastIndexOf('.');
  return index >= 0 ? name.slice(index + 1).toLowerCase() : '';
}

function isImageAttachment(name: string): boolean {
  return ['png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp'].includes(attachmentExtension(name));
}

function isPdfAttachment(name: string): boolean {
  return attachmentExtension(name) === 'pdf';
}

function statusColor(status?: string): string {
  if (status === 'approved') return 'green';
  if (status === 'rejected') return 'red';
  if (status === 'cancelled') return 'default';
  return 'processing';
}

const H5ApprovalAttachment: React.FC<{ entry: Record<string, any> }> = ({ entry }) => {
  const { t } = useTranslation();
  const { message } = AntdApp.useApp();
  const uid = attachmentUid(entry);
  const rawName = attachmentName(entry);
  const name = rawName || t('pages.h5Approval.unnamedAttachment');
  const image = isImageAttachment(rawName);
  const pdf = isPdfAttachment(rawName);
  const [thumbUrl, setThumbUrl] = useState('');
  const [previewUrl, setPreviewUrl] = useState('');
  const [previewOpen, setPreviewOpen] = useState(false);
  const [pdfOpen, setPdfOpen] = useState(false);
  const [pdfBlobUrl, setPdfBlobUrl] = useState('');
  const [pdfDownloadUrl, setPdfDownloadUrl] = useState('');
  const [pdfLoading, setPdfLoading] = useState(false);
  const [pdfError, setPdfError] = useState('');
  const [opening, setOpening] = useState(false);

  useEffect(() => {
    return () => {
      if (pdfBlobUrl) {
        URL.revokeObjectURL(pdfBlobUrl);
      }
    };
  }, [pdfBlobUrl]);

  const closePdfPreview = () => {
    setPdfOpen(false);
    setPdfError('');
    if (pdfBlobUrl) {
      URL.revokeObjectURL(pdfBlobUrl);
      setPdfBlobUrl('');
    }
  };

  useEffect(() => {
    let cancelled = false;
    if (!uid || !image) return undefined;
    getFileDownloadUrlWithToken(uid, { size: 128 })
      .then((url) => {
        if (!cancelled) setThumbUrl(url);
      })
      .catch(() => {
        if (!cancelled) setThumbUrl('');
      });
    return () => {
      cancelled = true;
    };
  }, [image, uid]);

  const openAttachment = async () => {
    if (opening) return;
    setOpening(true);
    try {
      let url = '';
      if (uid) {
        url = await getFileDownloadUrlWithToken(uid);
      } else {
        url = String(entry?.url || '').trim();
      }
      if (!url) {
        message.error(t('pages.h5Approval.attachmentLoadFailed'));
        return;
      }
      if (image) {
        setPreviewUrl(url);
        setPreviewOpen(true);
        return;
      }
      if (pdf) {
        setPdfDownloadUrl(url);
        setPdfError('');
        setPdfOpen(true);
        setPdfLoading(true);
        try {
          const response = await fetch(url, { method: 'GET' });
          if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
          }
          const blob = await response.blob();
          const objectUrl = URL.createObjectURL(blob);
          setPdfBlobUrl((prev) => {
            if (prev) URL.revokeObjectURL(prev);
            return objectUrl;
          });
        } catch {
          setPdfError(t('pages.h5Approval.attachmentLoadFailed'));
        } finally {
          setPdfLoading(false);
        }
        return;
      }
      const popup = window.open(url, '_blank', 'noopener,noreferrer');
      if (!popup) {
        window.location.href = url;
      }
    } catch {
      message.error(t('pages.h5Approval.attachmentLoadFailed'));
    } finally {
      setOpening(false);
    }
  };

  return (
    <>
      <button type="button" className="h5-approval-attachment" onClick={() => void openAttachment()}>
        {image && thumbUrl ? (
          <img className="h5-approval-attachment-thumb" src={thumbUrl} alt={name} />
        ) : (
          <span className="h5-approval-attachment-icon">
            {pdf ? <FilePdfOutlined /> : <FileOutlined />}
          </span>
        )}
        <span className="h5-approval-attachment-name" title={name}>{name}</span>
        <span>{opening ? t('common.loading') : t('pages.h5Approval.openFile')}</span>
      </button>
      <Modal
        open={previewOpen}
        title={t('pages.h5Approval.imagePreview')}
        footer={null}
        width="min(96vw, 1100px)"
        destroyOnHidden
        onCancel={() => setPreviewOpen(false)}
      >
        <div className="h5-approval-image-modal">
          {previewUrl ? <img src={previewUrl} alt={name} /> : null}
        </div>
      </Modal>
      {pdf ? (
        <UniPdfPreview
          open={pdfOpen}
          onClose={closePdfPreview}
          title={name}
          src={pdfBlobUrl}
          loading={pdfLoading}
          error={pdfError}
          inset={0}
          a11yTitle={name}
          onDownload={
            pdfDownloadUrl
              ? () => {
                  const popup = window.open(pdfDownloadUrl, '_blank', 'noopener,noreferrer');
                  if (!popup) {
                    window.location.href = pdfDownloadUrl;
                  }
                }
              : undefined
          }
        />
      ) : null}
    </>
  );
};

const H5ApprovalDetailPage: React.FC = () => {
  const { t } = useTranslation();
  const { message } = AntdApp.useApp();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const uuid = String(searchParams.get('uuid') || '').trim();
  const [detail, setDetail] = useState<ApprovalH5DetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [actionType, setActionType] = useState<'approve' | 'reject' | null>(null);
  const [comment, setComment] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const statusLabel = useCallback(
    (status?: string) => {
      if (status === 'approved') return t('pages.system.approvalInstances.statusApproved');
      if (status === 'rejected') return t('pages.system.approvalInstances.statusRejected');
      if (status === 'cancelled') return t('pages.system.approvalInstances.statusCancelled');
      return t('pages.system.approvalInstances.statusPending');
    },
    [t],
  );

  const nodeStatusLabel = useCallback(
    (status?: string) => {
      if (status === 'pending') return t('pages.h5Approval.nodePending');
      if (status === 'approved') return t('pages.h5Approval.nodeApproved');
      if (status === 'rejected') return t('pages.h5Approval.nodeRejected');
      if (status === 'skipped') return t('pages.h5Approval.nodeSkipped');
      if (status === 'not_triggered') return t('pages.h5Approval.nodeNotTriggered');
      return t('pages.h5Approval.nodeWaiting');
    },
    [t],
  );

  const load = useCallback(async () => {
    if (!uuid) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const data = await getH5ApprovalDetail(uuid);
      setDetail(data);
    } catch {
      setDetail(null);
      message.error(t('pages.h5Approval.loadFailed'));
    } finally {
      setLoading(false);
    }
  }, [message, t, uuid]);

  useEffect(() => {
    void load();
  }, [load]);

  const submitAction = async () => {
    if (!actionType || !uuid) return;
    const trimmed = comment.trim();
    if (actionType === 'reject' && !trimmed) {
      message.warning(t('pages.h5Approval.rejectCommentRequired'));
      return;
    }
    setSubmitting(true);
    try {
      await performApprovalAction(uuid, {
        action: actionType,
        comment: trimmed || undefined,
      });
      message.success(t('pages.h5Approval.actionSuccess'));
      setActionType(null);
      setComment('');
      await load();
    } catch {
      message.error(t('pages.h5Approval.actionFailed'));
    } finally {
      setSubmitting(false);
    }
  };

  const documentView = detail?.instance.document;
  const nodes = useMemo(() => detail?.nodes_overview || [], [detail]);
  const canAct = Boolean(
    detail?.instance.status === 'pending' &&
      (detail.viewer_actions?.approve || detail.viewer_actions?.reject),
  );

  const renderLine = (line: ApprovalDocumentLine) => (
    <Card key={line.id} className="h5-approval-card" styles={{ body: { padding: 12 } }}>
      <div className="h5-approval-line-title">{line.title}</div>
      {line.meta ? <div className="h5-approval-line-meta">{line.meta}</div> : null}
      {line.qty_text ? <div className="h5-approval-line-meta">{line.qty_text}</div> : null}
      {line.fields?.length ? (
        <div className="h5-approval-line-fields">
          {line.fields.map((field) => (
            <div key={`${line.id}-${field.key}`}>
              <div className="h5-approval-field-label">{field.label}</div>
              <div className="h5-approval-field-value">{field.value || '—'}</div>
            </div>
          ))}
        </div>
      ) : null}
    </Card>
  );

  const renderNode = (node: ApprovalNodeOverview) => {
    const pendingNames = node.status === 'pending'
      ? node.eligible_approvers.map((item) => item.name).filter(Boolean)
      : [];
    return (
      <Card key={node.node_id} className="h5-approval-card" styles={{ body: { padding: 12 } }}>
        <div className="h5-approval-card-title-row">
          <div className="h5-approval-node-title">{node.label}</div>
          <Tag color={node.status === 'rejected' ? 'red' : node.status === 'approved' ? 'green' : node.status === 'pending' ? 'processing' : 'default'}>
            {nodeStatusLabel(node.status)}
          </Tag>
        </div>
        {pendingNames.length ? (
          <div className="h5-approval-node-meta">
            {t('pages.h5Approval.currentPendingUsers')}：{pendingNames.join('、')}
          </div>
        ) : null}
        {node.executions?.length ? (
          <div className="h5-approval-executions">
            {node.executions.map((execution, index) => (
              <div className="h5-approval-execution" key={`${node.node_id}-${index}`}>
                <div>
                  {execution.action_label || execution.action || '—'}
                  {execution.action_by_name ? `　${execution.action_by_name}` : ''}
                </div>
                <div className="h5-approval-execution-meta">
                  {execution.action_at ? formatDateTimeBySiteSetting(execution.action_at) : '—'}
                </div>
                {execution.comment ? (
                  <div className="h5-approval-comment">
                    {t('pages.h5Approval.comment')}：{execution.comment}
                  </div>
                ) : null}
              </div>
            ))}
          </div>
        ) : (
          <div className="h5-approval-node-meta">{t('pages.h5Approval.noExecutions')}</div>
        )}
      </Card>
    );
  };

  if (!uuid) {
    return (
      <div className="h5-approval-page">
        <div className="h5-approval-container">
          <Alert type="error" title={t('pages.h5Approval.missingUuid')} />
        </div>
      </div>
    );
  }

  return (
    <div className="h5-approval-page">
      <div className="h5-approval-container">
        <div className="h5-approval-header">
          <div>
            <h1 className="h5-approval-title">{t('pages.h5Approval.detailTitle')}</h1>
            {detail?.process?.name ? (
              <div className="h5-approval-subtitle">
                {t('pages.h5Approval.process')}：{detail.process.name}
              </div>
            ) : null}
          </div>
          <Button icon={<LeftOutlined />} onClick={() => navigate('/h5/approval/my')}>
            {t('pages.h5Approval.backToMyApplications')}
          </Button>
        </div>

        {loading ? (
          <div className="h5-approval-error"><Spin /></div>
        ) : !detail ? (
          <Empty description={t('pages.h5Approval.loadFailed')} />
        ) : (
          <>
            <Card className="h5-approval-card h5-approval-section">
              <div className="h5-approval-card-title-row">
                <div className="h5-approval-card-title">{detail.instance.title}</div>
                <Tag color={statusColor(detail.instance.status)}>{statusLabel(detail.instance.status)}</Tag>
              </div>
              <div className="h5-approval-meta">
                <span>
                  {t('pages.h5Approval.submittedAt')}：{formatDateTimeBySiteSetting(detail.instance.submitted_at)}
                </span>
                {detail.instance.completed_at ? (
                  <span>
                    {t('pages.h5Approval.completedAt')}：{formatDateTimeBySiteSetting(detail.instance.completed_at)}
                  </span>
                ) : null}
                {detail.instance.current_node_label || detail.instance.current_node ? (
                  <span>
                    {t('pages.h5Approval.currentNode')}：{detail.instance.current_node_label || detail.instance.current_node}
                  </span>
                ) : null}
              </div>
              {detail.instance.content ? (
                <div className="h5-approval-comment" style={{ marginTop: 10 }}>{detail.instance.content}</div>
              ) : null}
            </Card>

            <div className="h5-approval-section">
              <h2 className="h5-approval-section-title">{t('pages.h5Approval.documentInfo')}</h2>
              {detail.instance.document_error ? (
                <Alert type="warning" title={detail.instance.document_error} />
              ) : documentView ? (
                <Card className="h5-approval-card">
                  <div className="h5-approval-card-title-row">
                    <div className="h5-approval-card-title">{documentView.entity_name} {documentView.code}</div>
                    {documentView.status ? <Tag>{documentView.status}</Tag> : null}
                  </div>
                  <div className="h5-approval-field-grid" style={{ marginTop: 12 }}>
                    {(documentView.header || []).map((field) => (
                      <div key={field.key}>
                        <div className="h5-approval-field-label">{field.label}</div>
                        <div className="h5-approval-field-value">{field.value || '—'}</div>
                      </div>
                    ))}
                  </div>
                </Card>
              ) : (
                <Empty description={t('pages.h5Approval.noDocument')} />
              )}
            </div>

            <div className="h5-approval-section">
              <h2 className="h5-approval-section-title">{t('pages.h5Approval.documentLines')}</h2>
              {documentView?.lines?.length ? (
                <div className="h5-approval-line-list">{documentView.lines.map(renderLine)}</div>
              ) : (
                <Empty description={t('pages.h5Approval.noLines')} />
              )}
            </div>

            <div className="h5-approval-section">
              <h2 className="h5-approval-section-title">{t('pages.h5Approval.attachments')}</h2>
              {documentView?.attachments?.length ? (
                <Card className="h5-approval-card">
                  <div className="h5-approval-attachments">
                    {documentView.attachments.map((entry, index) => (
                      <H5ApprovalAttachment key={attachmentUid(entry) || index} entry={entry} />
                    ))}
                  </div>
                </Card>
              ) : (
                <Empty description={t('pages.h5Approval.noAttachments')} />
              )}
            </div>

            <div className="h5-approval-section">
              <h2 className="h5-approval-section-title">{t('pages.h5Approval.flow')}</h2>
              {nodes.length ? (
                <div className="h5-approval-flow-list">{nodes.map(renderNode)}</div>
              ) : (
                <Empty description={t('pages.h5Approval.noFlow')} />
              )}
            </div>
          </>
        )}
      </div>

      {canAct ? (
        <div className="h5-approval-action-bar">
          <div className="h5-approval-action-inner">
            {detail?.viewer_actions?.reject ? (
              <Button
                danger
                block
                size="large"
                style={!detail?.viewer_actions?.approve ? { gridColumn: '1 / -1' } : undefined}
                onClick={() => setActionType('reject')}
              >
                {t('pages.h5Approval.reject')}
              </Button>
            ) : <span />}
            {detail?.viewer_actions?.approve ? (
              <Button
                type="primary"
                block
                size="large"
                style={!detail?.viewer_actions?.reject ? { gridColumn: '1 / -1' } : undefined}
                onClick={() => setActionType('approve')}
              >
                {t('pages.h5Approval.approve')}
              </Button>
            ) : <span />}
          </div>
        </div>
      ) : null}

      <Modal
        open={actionType !== null}
        title={actionType === 'reject' ? t('pages.h5Approval.rejectTitle') : t('pages.h5Approval.approveTitle')}
        okText={t('common.confirm')}
        cancelText={t('common.cancel')}
        confirmLoading={submitting}
        destroyOnHidden
        onOk={() => void submitAction()}
        onCancel={() => {
          if (!submitting) {
            setActionType(null);
            setComment('');
          }
        }}
      >
        <Input.TextArea
          rows={4}
          value={comment}
          placeholder={t('pages.h5Approval.actionCommentPlaceholder')}
          onChange={(event) => setComment(event.target.value)}
        />
      </Modal>
    </div>
  );
};

export default H5ApprovalDetailPage;

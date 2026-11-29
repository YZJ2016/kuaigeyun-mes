/**
 * 研发项目体系归档八类（R-01 #70）
 */

import React, { useCallback, useMemo, useRef, useState } from 'react';
import {
  App,
  Button,
  Descriptions,
  Modal,
  Space,
  Table,
  Tag,
  Typography,
} from 'antd';
import {
  CheckOutlined,
  CloseOutlined,
  CloudUploadOutlined,
  ExclamationCircleOutlined,
  FileSearchOutlined,
  LinkOutlined,
} from '@ant-design/icons';
import {
  ProFormTextArea,
  ProFormUploadDragger,
} from '@ant-design/pro-components';
import { useTranslation } from 'react-i18next';
import { FormModalTemplate } from '../../../components/layout-templates';
import { ActionConfirmPopconfirm } from '../../../components/action-confirm';
import { uploadMultipleFiles } from '../../../services/file';
import {
  acceptSystemArchiveItem,
  clearSystemArchiveItem,
  linkSystemArchiveTarget,
  markSystemArchiveMissing,
  rejectSystemArchiveItem,
  uploadSystemArchiveFile,
  withdrawSystemArchiveAcceptance,
  type RdProjectDeliverable,
  type RdProjectSystemArchiveItem,
  type RdProjectSystemArchiveList,
} from '../services/rd-project';
import { DeliverableSystemArchiveLinkFormFields } from './DeliverableSystemArchiveLinkFormFields';
import { buildSystemArchiveLinkPayload } from '../utils/deliverableSystemArchiveLinkForm';
import { SystemArchiveCapabilitiesTags } from './SystemArchiveCapabilitiesTags';

const FILE_CATEGORY = 'kuaiplm-rd-project-system-archive';

const FILL_COLOR: Record<string, string> = {
  empty: 'default',
  uploaded: 'processing',
  linked: 'blue',
  missing_marked: 'warning',
};

const ACCEPT_COLOR: Record<string, string> = {
  none: 'default',
  pending: 'processing',
  accepted: 'success',
  rejected: 'error',
};

export interface RdProjectSystemArchivePanelProps {
  projectId: number;
  projectCode?: string;
  archive?: RdProjectSystemArchiveList | null;
  projectDeliverables?: RdProjectDeliverable[];
  canUpdate: boolean;
  onChanged: () => void;
}

/** 合并态验收态：优先 acceptance_status，其次交付物 status 推导 */
export function archiveAcceptanceStatus(row: RdProjectSystemArchiveItem): string {
  const acc = String(row.acceptance_status ?? '').trim().toLowerCase();
  if (acc && acc !== 'none') return acc;
  const status = String(row.status ?? '').trim().toUpperCase();
  if (status === 'APPROVED') return 'accepted';
  if (status === 'REJECTED') return 'rejected';
  return 'none';
}

export const RdProjectSystemArchivePanel: React.FC<RdProjectSystemArchivePanelProps> = ({
  projectId,
  projectCode,
  archive,
  projectDeliverables,
  canUpdate,
  onChanged,
}) => {
  const { t } = useTranslation();
  const { message: messageApi } = App.useApp();
  const [uploadOpen, setUploadOpen] = useState(false);
  const [linkOpen, setLinkOpen] = useState(false);
  const [missingOpen, setMissingOpen] = useState(false);
  const [rejectOpen, setRejectOpen] = useState(false);
  const [activeItem, setActiveItem] = useState<RdProjectSystemArchiveItem | null>(null);
  const [templateOpen, setTemplateOpen] = useState(false);
  const uploadFormRef = useRef<any>(null);
  const linkFormRef = useRef<any>(null);
  const missingFormRef = useRef<any>(null);
  const rejectFormRef = useRef<any>(null);

  const summary = archive?.summary;
  const items = useMemo(
    () =>
      [...(archive?.items ?? [])].sort(
        (a, b) =>
          (a.system_archive_sort_order ?? 99999) -
          (b.system_archive_sort_order ?? 99999),
      ),
    [archive],
  );

  const fillLabel = useCallback(
    (status: string) => t(`app.kuaiplm.rdProjects.systemArchive.fillStatus.${status}`, status),
    [t],
  );
  const acceptLabel = useCallback(
    (status: string) => t(`app.kuaiplm.rdProjects.systemArchive.acceptanceStatus.${status}`, status),
    [t],
  );

  const columns = useMemo(
    () => [
      {
        title: t('app.kuaiplm.rdProjects.systemArchive.columns.type'),
        dataIndex: 'system_archive_type_name',
        width: 160,
        render: (v: string, row: RdProjectSystemArchiveItem) => v || row.name || '-',
      },
      {
        title: t('app.kuaiplm.rdProjects.systemArchive.columns.fill'),
        dataIndex: 'fill_status',
        width: 100,
        render: (v: string) => <Tag color={FILL_COLOR[v] ?? 'default'}>{fillLabel(v)}</Tag>,
      },
      {
        title: t('app.kuaiplm.rdProjects.systemArchive.columns.content'),
        key: 'content',
        ellipsis: true,
        render: (_: unknown, row: RdProjectSystemArchiveItem) => {
          if (row.fill_status === 'missing_marked') {
            return row.missing_notes || t('app.kuaiplm.rdProjects.systemArchive.pendingSupplement');
          }
          if (row.file_name) return row.file_name;
          if (row.linked_target_name) {
            return `${row.linked_target_code ?? ''} ${row.linked_target_name}`.trim();
          }
          return '-';
        },
      },
      {
        title: t('app.kuaiplm.rdProjects.systemArchive.columns.acceptance'),
        key: 'acceptance',
        width: 100,
        render: (_: unknown, row: RdProjectSystemArchiveItem) => {
          const v = archiveAcceptanceStatus(row);
          return <Tag variant="filled" color={ACCEPT_COLOR[v] ?? 'default'}>{acceptLabel(v)}</Tag>;
        },
      },
      {
        title: t('common.actions'),
        key: 'actions',
        width: 280,
        render: (_: unknown, row: RdProjectSystemArchiveItem) => (
          <Space size={4} wrap>
            {row.upload_template ? (
              <Button
                type="link"
                size="small"
                icon={<FileSearchOutlined />}
                onClick={() => {
                  setActiveItem(row);
                  setTemplateOpen(true);
                }}
              >
                {t('app.kuaiplm.rdProjects.systemArchive.viewTemplate')}
              </Button>
            ) : null}
            {canUpdate && row.modes?.includes('upload') ? (
              <Button
                type="link"
                size="small"
                icon={<CloudUploadOutlined />}
                onClick={() => {
                  setActiveItem(row);
                  setUploadOpen(true);
                }}
              >
                {t('common.upload')}
              </Button>
            ) : null}
            {canUpdate && row.modes?.includes('link') ? (
              <Button
                type="link"
                size="small"
                icon={<LinkOutlined />}
                onClick={() => {
                  setActiveItem(row);
                  setLinkOpen(true);
                }}
              >
                {row.fill_status === 'linked'
                  ? t('app.kuaiplm.rdProjects.systemArchive.relink')
                  : t('app.kuaiplm.rdProjects.systemArchive.link')}
              </Button>
            ) : null}
            {canUpdate && row.fill_status === 'empty' ? (
              <Button
                type="link"
                size="small"
                icon={<ExclamationCircleOutlined />}
                onClick={() => {
                  setActiveItem(row);
                  setMissingOpen(true);
                }}
              >
                {t('app.kuaiplm.rdProjects.systemArchive.markMissing')}
              </Button>
            ) : null}
            {canUpdate &&
            archiveAcceptanceStatus(row) !== 'accepted' &&
            row.fill_status !== 'empty' ? (
              <>
                <Button
                  type="link"
                  size="small"
                  icon={<CheckOutlined />}
                  onClick={async () => {
                    await acceptSystemArchiveItem(projectId, row.id!, {});
                    messageApi.success(t('app.kuaiplm.rdProjects.systemArchive.acceptSuccess'));
                    onChanged();
                  }}
                >
                  {t('app.kuaiplm.rdProjects.systemArchive.accept')}
                </Button>
                <Button
                  type="link"
                  size="small"
                  danger
                  icon={<CloseOutlined />}
                  onClick={() => {
                    setActiveItem(row);
                    setRejectOpen(true);
                  }}
                >
                  {t('app.kuaiplm.rdProjects.systemArchive.reject')}
                </Button>
              </>
            ) : null}
            {canUpdate && row.fill_status !== 'empty' ? (
              <ActionConfirmPopconfirm
                title={t('app.kuaiplm.rdProjects.systemArchive.clearConfirm')}
                onConfirm={async () => {
                  await clearSystemArchiveItem(projectId, row.id!);
                  messageApi.success(t('common.success'));
                  onChanged();
                }}
              >
                <Button type="link" size="small" danger>
                  {t('common.clear')}
                </Button>
              </ActionConfirmPopconfirm>
            ) : null}
            {canUpdate && archiveAcceptanceStatus(row) === 'accepted' ? (
              <ActionConfirmPopconfirm
                title={t('app.kuaiplm.rdProjects.systemArchive.withdrawAcceptanceConfirm')}
                onConfirm={async () => {
                  await withdrawSystemArchiveAcceptance(projectId, row.id!);
                  messageApi.success(
                    t('app.kuaiplm.rdProjects.systemArchive.withdrawAcceptanceSuccess'),
                  );
                  onChanged();
                }}
              >
                <Button type="link" size="small">
                  {t('app.kuaiplm.rdProjects.systemArchive.withdrawAcceptance')}
                </Button>
              </ActionConfirmPopconfirm>
            ) : null}
          </Space>
        ),
      },
    ],
    [canUpdate, fillLabel, acceptLabel, messageApi, onChanged, projectId, t],
  );

  return (
    <>
      <Space orientation="vertical" size={12} style={{ width: '100%' }}>
        {summary ? (
          <Typography.Text type="secondary">
            {summary?.capabilities ? (
              <div style={{ marginBottom: 8 }}>
                <SystemArchiveCapabilitiesTags capabilities={summary.capabilities} />
              </div>
            ) : null}
            {t('app.kuaiplm.rdProjects.systemArchive.summaryLine', {
              filled: summary.filled,
              total: summary.total,
              missing: summary.missing_marked,
              accepted: summary.accepted,
            })}
          </Typography.Text>
        ) : null}
        <Table
          rowKey="id"
          size="small"
          pagination={false}
          columns={columns}
          dataSource={items}
          scroll={{ x: 960 }}
        />
      </Space>

      <Modal
        open={templateOpen}
        title={activeItem?.upload_template?.title ?? activeItem?.system_archive_type_name ?? activeItem?.name}
        onCancel={() => setTemplateOpen(false)}
        footer={null}
        destroyOnHidden
      >
        {activeItem?.upload_template ? (
          <>
            <Typography.Paragraph>{activeItem.upload_template.hint}</Typography.Paragraph>
            <Descriptions column={1} size="small" bordered>
              {activeItem.upload_template.columns.map((col) => (
                <Descriptions.Item key={col} label={col}>
                  {t('app.kuaiplm.rdProjects.systemArchive.templateFieldPlaceholder')}
                </Descriptions.Item>
              ))}
            </Descriptions>
          </>
        ) : null}
      </Modal>

      <FormModalTemplate
        title={t('app.kuaiplm.rdProjects.systemArchive.uploadTitle', {
          name: activeItem?.system_archive_type_name ?? activeItem?.name ?? '',
        })}
        open={uploadOpen}
        onClose={() => {
          setUploadOpen(false);
          setActiveItem(null);
        }}
        formRef={uploadFormRef}
        onFinish={async (values) => {
          const files = values.file_upload as Array<{
            response?: { uuid?: string; name?: string; original_name?: string; file_path?: string };
          }>;
          const file = files?.[0]?.response;
          if (!file?.uuid) {
            messageApi.error(t('app.kuaiplm.rdProjects.systemArchive.uploadRequired'));
            return;
          }
          await uploadSystemArchiveFile(projectId, activeItem!.id!, {
            file_uuid: file.uuid,
            file_name: file.original_name || file.name,
            file_url: file.file_path,
            notes: values.notes,
          });
          messageApi.success(t('common.success'));
          setUploadOpen(false);
          setActiveItem(null);
          onChanged();
        }}
      >
        {activeItem?.upload_template ? (
          <Typography.Paragraph type="secondary">
            {activeItem.upload_template.hint}
          </Typography.Paragraph>
        ) : null}
        <ProFormUploadDragger
          name="file_upload"
          label={t('common.attachments')}
          max={1}
          rules={[{ required: true }]}
          fieldProps={{
            multiple: false,
            maxCount: 1,
            customRequest: async (options) => {
              try {
                const res = await uploadMultipleFiles([options.file as File], {
                  category: FILE_CATEGORY,
                });
                options.onSuccess?.(res[0], options.file as any);
              } catch (err) {
                options.onError?.(err as Error);
              }
            },
          }}
        />
        <ProFormTextArea name="notes" label={t('common.remark')} />
      </FormModalTemplate>

      <FormModalTemplate
        title={t('app.kuaiplm.rdProjects.systemArchive.linkTitle', {
          name: activeItem?.system_archive_type_name ?? activeItem?.name ?? '',
        })}
        open={linkOpen}
        onClose={() => {
          setLinkOpen(false);
          setActiveItem(null);
        }}
        formRef={linkFormRef}
        onFinish={async (values) => {
          const payload = buildSystemArchiveLinkPayload(values as Record<string, unknown>);
          if (!payload.linked_target_id && !payload.linked_target_uuid) {
            messageApi.error(t('app.kuaiplm.rdProjects.systemArchive.linkTargetId'));
            return;
          }
          await linkSystemArchiveTarget(projectId, activeItem!.id!, payload);
          messageApi.success(t('common.success'));
          setLinkOpen(false);
          setActiveItem(null);
          onChanged();
        }}
      >
        <DeliverableSystemArchiveLinkFormFields
          key={`${activeItem?.id ?? 'new'}-${String(linkOpen)}`}
          linkTargetTypes={activeItem?.link_target_types}
          projectId={projectId}
          projectCode={projectCode}
          archiveTypeCode={activeItem?.system_archive_type_code ?? undefined}
          projectDeliverables={projectDeliverables}
          formRef={linkFormRef}
        />
      </FormModalTemplate>

      <FormModalTemplate
        title={t('app.kuaiplm.rdProjects.systemArchive.missingTitle', {
          name: activeItem?.system_archive_type_name ?? activeItem?.name ?? '',
        })}
        open={missingOpen}
        onClose={() => {
          setMissingOpen(false);
          setActiveItem(null);
        }}
        formRef={missingFormRef}
        onFinish={async (values) => {
          await markSystemArchiveMissing(projectId, activeItem!.id!, values);
          messageApi.success(t('common.success'));
          setMissingOpen(false);
          setActiveItem(null);
          onChanged();
        }}
      >
        <ProFormTextArea
          name="missing_notes"
          label={t('app.kuaiplm.rdProjects.systemArchive.missingNotes')}
          rules={[{ required: true }]}
        />
      </FormModalTemplate>

      <FormModalTemplate
        title={t('app.kuaiplm.rdProjects.systemArchive.rejectTitle')}
        open={rejectOpen}
        onClose={() => {
          setRejectOpen(false);
          setActiveItem(null);
        }}
        formRef={rejectFormRef}
        onFinish={async (values) => {
          await rejectSystemArchiveItem(projectId, activeItem!.id!, values);
          messageApi.success(t('common.success'));
          setRejectOpen(false);
          setActiveItem(null);
          onChanged();
        }}
      >
        <ProFormTextArea
          name="acceptance_notes"
          label={t('app.kuaiplm.rdProjects.systemArchive.rejectNotes')}
          rules={[{ required: true }]}
        />
      </FormModalTemplate>
    </>
  );
};

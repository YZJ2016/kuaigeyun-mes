import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ArrowUpOutlined } from '@ant-design/icons';
import { App, Button, Mentions, Typography } from 'antd';
import { useDebounceFn } from 'ahooks';
import { useTranslation } from 'react-i18next';
import { useCurrentUser } from '../../../../../../hooks/useCurrentUser';
import { searchUserDisplay, type UserDisplayItem } from '../../../../../../services/user';
import { userIsExternalPartner } from '../../../../../../utils/externalPartner';
import { formatDateTimeBySiteSetting } from '../../../../../../utils/format';
import { formatUserDisplayLabel } from '../../../../../../utils/userDisplay';
import {
  createSalesOrderStaffComment,
  deleteSalesOrderStaffComment,
  listSalesOrderStaffComments,
  type DocumentStaffComment,
} from '../../../../services/documentStaffComment';

function mentionToken(item: UserDisplayItem): string {
  const name = String(item.full_name ?? '').trim();
  if (name && !/\s/.test(name)) return name;
  const login = String(item.username ?? '').trim();
  if (login && !/\s/.test(login)) return login;
  return `user${item.id}`;
}

function mentionMenuOpen(): boolean {
  return Array.from(document.querySelectorAll('.ant-mentions-dropdown')).some(
    (node) => !node.classList.contains('ant-mentions-dropdown-hidden'),
  );
}

function mentionIdsInText(text: string, picked: Map<string, number>): number[] {
  const ids: number[] = [];
  for (const [token, id] of picked) {
    if (text.includes(`@${token}`)) ids.push(id);
  }
  return [...new Set(ids)];
}

export function SalesOrderStaffComments({ salesOrderId }: { salesOrderId: number }) {
  const { t } = useTranslation();
  const { message: messageApi } = App.useApp();
  const currentUser = useCurrentUser();
  const [rows, setRows] = useState<DocumentStaffComment[]>([]);
  const [loading, setLoading] = useState(false);
  const [draft, setDraft] = useState('');
  const [posting, setPosting] = useState(false);
  const [mentionOptions, setMentionOptions] = useState<{ value: string; key: string; label: string }[]>([]);
  const pickedMentions = useRef(new Map<string, number>());
  const listRef = useRef<HTMLDivElement>(null);

  const external = userIsExternalPartner(currentUser);
  const userReady = currentUser != null;

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const list = await listSalesOrderStaffComments(salesOrderId);
      setRows(Array.isArray(list) ? list : []);
    } catch (error: unknown) {
      const msg = error instanceof Error ? error.message : t('app.kuaizhizao.salesOrder.detailPage.commentLoadFailed');
      messageApi.error(msg);
    } finally {
      setLoading(false);
    }
  }, [messageApi, salesOrderId, t]);

  const { run: searchMentions } = useDebounceFn(async (keyword: string) => {
    try {
      const res = await searchUserDisplay({
        keyword: keyword.trim() || undefined,
        page: 1,
        page_size: 20,
        is_active: true,
        host_resource: 'kuaizhizao:sales-order',
      });
      setMentionOptions(
        (res.items ?? []).map((item) => ({
          value: mentionToken(item),
          key: String(item.id),
          label: formatUserDisplayLabel(item),
        })),
      );
    } catch (error: unknown) {
      setMentionOptions([]);
      const msg = error instanceof Error ? error.message : t('app.kuaizhizao.salesOrder.detailPage.commentMentionSearchFailed');
      messageApi.error(msg);
    }
  }, { wait: 200 });

  useEffect(() => {
    if (!userReady || external) return;
    void load();
  }, [external, load, userReady]);

  useEffect(() => {
    const el = listRef.current;
    if (!el) return;
    el.scrollTop = el.scrollHeight;
  }, [rows]);

  if (!userReady || external) return null;

  const submit = async () => {
    const text = draft.trim();
    if (!text) {
      messageApi.warning(t('app.kuaizhizao.salesOrder.detailPage.commentRequired'));
      return;
    }
    setPosting(true);
    try {
      const created = await createSalesOrderStaffComment(salesOrderId, text, mentionIdsInText(text, pickedMentions.current));
      setRows((prev) => [...prev, created]);
      setDraft('');
      pickedMentions.current.clear();
    } catch (error: unknown) {
      const msg = error instanceof Error ? error.message : t('app.kuaizhizao.salesOrder.detailPage.commentPostFailed');
      messageApi.error(msg);
    } finally {
      setPosting(false);
    }
  };

  const remove = async (commentId: number) => {
    try {
      await deleteSalesOrderStaffComment(salesOrderId, commentId);
      setRows((prev) => prev.filter((row) => row.id !== commentId));
    } catch (error: unknown) {
      const msg = error instanceof Error ? error.message : t('app.kuaizhizao.salesOrder.detailPage.commentDeleteFailed');
      messageApi.error(msg);
    }
  };

  return (
    <div className="sales-order-comment-panel">
      <div className="sales-order-comment-list" ref={listRef}>
        {loading && rows.length === 0 ? (
          <Typography.Text type="secondary">{t('common.loading')}</Typography.Text>
        ) : null}
        {!loading && rows.length === 0 ? (
          <Typography.Text type="secondary">{t('app.kuaizhizao.salesOrder.detailPage.commentEmpty')}</Typography.Text>
        ) : null}
        {rows.map((row) => (
          <div className="sales-order-comment-item" key={row.id}>
            <div className="sales-order-comment-meta">
              <span className="sales-order-comment-author">{row.created_by_name || ''}</span>
              <span className="sales-order-comment-time">{formatDateTimeBySiteSetting(row.created_at)}</span>
              {row.created_by != null && row.created_by === currentUser.id ? (
                <Button type="link" danger size="small" className="sales-order-comment-delete" onClick={() => void remove(row.id)}>
                  {t('common.delete')}
                </Button>
              ) : null}
            </div>
            <div className="sales-order-comment-body">{row.body}</div>
          </div>
        ))}
      </div>
      <div className="sales-order-comment-composer">
        <Mentions
          className="sales-order-comment-mentions"
          variant="borderless"
          value={draft}
          onChange={setDraft}
          onSearch={(text) => void searchMentions(text)}
          onSelect={(option) => {
            const id = Number(option.key);
            if (Number.isFinite(id) && id > 0) pickedMentions.current.set(String(option.value), id);
          }}
          onKeyDown={(event) => {
            if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return;
            if (mentionMenuOpen()) return;
            event.preventDefault();
            if (!draft.trim() || posting) return;
            void submit();
          }}
          options={mentionOptions}
          prefix="@"
          filterOption={false}
          rows={2}
          maxLength={2000}
          placeholder={t('app.kuaizhizao.salesOrder.detailPage.commentPlaceholder')}
          getPopupContainer={() => document.body}
        />
        <Button
          type="primary"
          shape="circle"
          className="sales-order-comment-send"
          icon={<ArrowUpOutlined />}
          aria-label={t('app.kuaizhizao.salesOrder.detailPage.commentSubmit')}
          loading={posting}
          disabled={!draft.trim() || posting}
          onClick={() => void submit()}
        />
      </div>
    </div>
  );
}

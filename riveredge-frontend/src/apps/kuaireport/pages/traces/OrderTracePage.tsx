/**
 * 单据全链路追溯页（spec 231 / kuaireport 批次 5B）。
 *
 * - 销售订单 / 采购订单共用：顶部检索选单 →
 *   GET /apps/kuaizhizao/document-relations/{type}/{id}/trace →
 *   上游/下游链转换为 TraceProfile 复用 TraceSankeyChart 桑基穿透；
 * - 上游边方向为 子节点→父节点（上游流向根单据），下游边为 父→子；
 * - 不新建第二套追溯接口，锚点切换即整链重取。
 */

import React, { useCallback, useMemo, useState } from 'react';
import { Card, Empty, Segmented, Select, Space, Spin, Typography, message } from 'antd';
import { useTranslation } from 'react-i18next';
import { ListPageTemplate } from '../../../../components/layout-templates';
import {
  getDocumentRelationTrace,
  type DocumentTraceNode,
  type DocumentTraceResponse,
  type DocumentRelationTraceDirection,
} from '../../../../services/documentRelations';
import type {
  TraceEdge,
  TraceNode,
  TraceProfile,
} from '../../../kuaizhizao/services/traceability';
import TraceSankeyChart from '../../../kuaizhizao/pages/quality-management/components/TraceSankeyChart';

export type OrderTraceKind = 'sales' | 'purchase';

const TRACE_HEIGHT = 520;

type OrderOption = { value: number; label: string };

function nodeKey(docType: string, docId: number, code?: string | null): string {
  return `${docType}:${(code ?? '').trim() || docId}`;
}

function pushNode(
  nodes: Map<string, TraceNode>,
  documentType: string,
  documentId: number,
  code?: string | null,
  name?: string | null,
): string {
  const id = nodeKey(documentType, documentId, code);
  if (!nodes.has(id)) {
    nodes.set(id, {
      id,
      label: name || code || `#${documentId}`,
      type: documentType,
      data: {
        document_type: documentType,
        document_code: code || name || String(documentId),
      },
    });
  }
  return id;
}

function traceResponseToProfile(
  res: DocumentTraceResponse,
  direction: DocumentRelationTraceDirection,
): TraceProfile {
  const nodes = new Map<string, TraceNode>();
  const edges: TraceEdge[] = [];
  const rootId = pushNode(
    nodes,
    res.document_type,
    res.document_id,
    res.document_code,
    res.document_name,
  );
  const edgeSeen = new Set<string>();
  const addEdge = (source: string, target: string) => {
    const key = `${source}->${target}`;
    if (edgeSeen.has(key) || source === target) return;
    edgeSeen.add(key);
    edges.push({ source, target });
  };
  const walk = (items: DocumentTraceNode[], parentId: string, upstream: boolean) => {
    for (const item of items) {
      const id = pushNode(
        nodes,
        item.document_type,
        item.document_id,
        item.document_code,
        item.document_name,
      );
      // 上游链：子节点流向父节点；下游链：父节点流向子节点
      if (upstream) addEdge(id, parentId);
      else addEdge(parentId, id);
      walk(item.children || [], id, upstream);
    }
  };
  walk(res.upstream_chain || [], rootId, true);
  walk(res.downstream_chain || [], rootId, false);
  const directionMap: Record<DocumentRelationTraceDirection, TraceProfile['summary']['direction']> = {
    upstream: 'backward',
    downstream: 'forward',
    both: 'both',
  };
  return {
    anchor: {
      identifierType: res.document_type,
      code: res.document_code || String(res.document_id),
    },
    summary: {
      eventCount: 0,
      nodeCount: nodes.size,
      edgeCount: edges.length,
      direction: directionMap[direction] ?? 'both',
    },
    events: [],
    nodes: Array.from(nodes.values()),
    edges,
  };
}

export default function OrderTracePage({ kind }: { kind: OrderTraceKind }) {
  const { t } = useTranslation();
  const [options, setOptions] = useState<OrderOption[]>([]);
  const [searching, setSearching] = useState(false);
  const [docId, setDocId] = useState<number | null>(null);
  const [direction, setDirection] = useState<DocumentRelationTraceDirection>('both');
  const [loading, setLoading] = useState(false);
  const [profile, setProfile] = useState<TraceProfile | null>(null);

  const isSales = kind === 'sales';
  const title = isSales
    ? t('app.kuaireport.menu.reports.sales-order-full-trace')
    : t('app.kuaireport.menu.reports.purchase-order-full-trace');

  const searchOrders = useCallback(
    async (keyword: string) => {
      setSearching(true);
      try {
        if (isSales) {
          const { listSalesOrders } = await import('../../../kuaizhizao/services/sales');
          const rows = await listSalesOrders({ keyword: keyword || undefined, limit: 20 });
          setOptions(
            (rows || [])
              .filter((row: any) => row?.id != null)
              .map((row: any) => ({
                value: Number(row.id),
                label: String(row.order_code || row.id),
              })),
          );
        } else {
          const { listPurchaseOrders } = await import('../../../kuaizhizao/services/purchase');
          const res = await listPurchaseOrders({ keyword: keyword || undefined, limit: 20 });
          setOptions(
            (res.data || [])
              .filter((row: any) => row?.id != null)
              .map((row: any) => ({
                value: Number(row.id),
                label: String(row.order_code || row.id),
              })),
          );
        }
      } catch (e: any) {
        message.error(e?.message || t('app.kuaireport.trace.searchFailed'));
      } finally {
        setSearching(false);
      }
    },
    [isSales, t],
  );

  const runTrace = useCallback(
    async (id: number, dir: DocumentRelationTraceDirection) => {
      setLoading(true);
      try {
        const res = await getDocumentRelationTrace(
          isSales ? 'sales_order' : 'purchase_order',
          id,
          { direction: dir, max_depth: 10 },
        );
        setProfile(traceResponseToProfile(res, dir));
      } catch (e: any) {
        message.error(e?.message || t('app.kuaireport.trace.loadFailed'));
        setProfile(null);
      } finally {
        setLoading(false);
      }
    },
    [isSales, t],
  );

  const handleSelect = useCallback(
    (value: number) => {
      setDocId(value);
      void runTrace(value, direction);
    },
    [direction, runTrace],
  );

  const handleDirection = useCallback(
    (value: string | number) => {
      const dir = value as DocumentRelationTraceDirection;
      setDirection(dir);
      if (docId != null) void runTrace(docId, dir);
    },
    [docId, runTrace],
  );

  const summary = useMemo(
    () =>
      profile
        ? t('app.kuaireport.trace.summary', {
            nodes: profile.summary.nodeCount,
            edges: profile.summary.edgeCount,
          })
        : '',
    [profile, t],
  );

  return (
    <ListPageTemplate>
      <Card>
        <Space orientation="vertical" size={12} style={{ width: '100%' }}>
          <Space wrap>
            <Typography.Title level={4} style={{ margin: 0 }}>
              {title}
            </Typography.Title>
            <Select
              showSearch
              filterOption={false}
              style={{ minWidth: 280 }}
              placeholder={t('app.kuaireport.trace.orderPlaceholder')}
              loading={searching}
              onSearch={searchOrders}
              onFocus={() => {
                if (options.length === 0) void searchOrders('');
              }}
              onChange={(value) => handleSelect(Number(value))}
              options={options}
              value={docId ?? undefined}
            />
            <Segmented
              value={direction}
              onChange={handleDirection}
              options={[
                { value: 'both', label: t('app.kuaireport.trace.direction.both') },
                { value: 'upstream', label: t('app.kuaireport.trace.direction.upstream') },
                { value: 'downstream', label: t('app.kuaireport.trace.direction.downstream') },
              ]}
            />
            {summary ? (
              <Typography.Text type="secondary">{summary}</Typography.Text>
            ) : null}
          </Space>
          <Spin spinning={loading}>
            {profile ? (
              <TraceSankeyChart profile={profile} height={TRACE_HEIGHT} />
            ) : (
              <Empty
                style={{ padding: '80px 0' }}
                description={t('app.kuaireport.trace.emptyHint')}
              />
            )}
          </Spin>
        </Space>
      </Card>
    </ListPageTemplate>
  );
}

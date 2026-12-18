import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Input,
  Space,
  Select,
  Empty,
  Spin,
  message,
  Descriptions,
  Button,
  Typography,
  Table,
  Segmented,
  ConfigProvider,
} from 'antd';
import type { ProDescriptionsItemProps } from '@ant-design/pro-components';
import { FilePdfOutlined } from '@ant-design/icons';
import { useRequest } from 'ahooks';
import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { GraphSuspense, LazyFlowGraph } from '../../../../../components/common/lazyAntGraphs';
import { NodeEvent, type Graph } from '@antv/g6';
import {
  CANVAS_FLOW_GRAPH_GRID_STYLE,
  CANVAS_VISUAL_BASE,
} from '../../../../../components/layout-templates/constants';
import {
  DetailDrawerTemplate,
  ListPageTemplate,
  DRAWER_CONFIG,
  useDetailDrawerDescriptionItems,
} from '../../../../../components/layout-templates';
import { MarkerTag } from '../../../../../constants/statusBadges';
import { alignDescriptionColumns } from '../../sales-management/shared/documentFieldAlignment';
import {
  buildTraceabilityNodePath,
  formatTraceEventRemark,
  formatTraceGraphNodeLabel,
  getTraceabilityNodeStyle,
  getTraceabilityNodeTypeLabel,
} from '../components/inspectionTemplateUtils';
import { renderQualityQualityStatusTag } from '../components/qualityMeta';
import TraceSankeyChart from '../components/TraceSankeyChart';
import { dropDirectedSankeyCycles } from '../components/traceToSankey';
import { traceabilityApi, type TraceDirection, type TraceProfile } from '../../../services/traceability';
import { canOpenLinkedDocumentDetail } from '../../../utils/linkedDocumentDetail';
import { useOptionalLinkedDocumentDetail } from '../../../../../components/linked-document-detail';
import { useResourcePermissions } from '../../../../../hooks/useResourcePermissions';
import { formatDateTimeBySiteSetting } from '../../../../../utils/format';

const TRACE_RESOURCE = 'kuaizhizao:quality-management-traceability';

/** 最近查询仅存本次浏览器会话（sessionStorage），不写服务端 */
const TRACE_RECENT_QUERIES_KEY = 'kuaizhizao.traceability.recentQueries';
const TRACE_RECENT_QUERIES_MAX = 10;
const TRACE_DIRECTIONS: TraceDirection[] = ['forward', 'backward', 'both'];

type TraceRecentQuery = { code: string; direction: TraceDirection };

function loadTraceRecentQueries(): TraceRecentQuery[] {
  try {
    const raw = sessionStorage.getItem(TRACE_RECENT_QUERIES_KEY);
    const parsed = raw ? (JSON.parse(raw) as unknown) : [];
    if (!Array.isArray(parsed)) return [];
    return parsed
      .map((item) => {
        const code = String((item as TraceRecentQuery)?.code ?? '').trim();
        const direction = (item as TraceRecentQuery)?.direction;
        if (!code || !TRACE_DIRECTIONS.includes(direction)) return null;
        return { code, direction };
      })
      .filter((item): item is TraceRecentQuery => item !== null);
  } catch {
    return [];
  }
}

function pushTraceRecentQuery(entry: TraceRecentQuery): TraceRecentQuery[] {
  const next = [entry, ...loadTraceRecentQueries().filter((q) => q.code !== entry.code)].slice(
    0,
    TRACE_RECENT_QUERIES_MAX,
  );
  try {
    sessionStorage.setItem(TRACE_RECENT_QUERIES_KEY, JSON.stringify(next));
  } catch {
    /* 隐私模式写失败时仅不落记忆 */
  }
  return next;
}

export type TraceabilityPageProps = {
  /** 权限资源前缀；默认质量追溯，快报表物料生命周期可覆盖 */
  permissionResource?: string;
};

type TraceGraphViewMode = 'sankey' | 'flow';

const TRACE_CANVAS_HEIGHT = 480;

const TRACE_GRAPH_VIEWPORT_PADDING = 36;
const TRACE_GRAPH_FIT_ANIM = { duration: 420, easing: 'cubic-in-out' } as const;
const TRACE_GRAPH_MIN_NODE_WIDTH = 120;
const TRACE_GRAPH_MAX_NODE_WIDTH = 260;
const TRACE_GRAPH_NODE_HEIGHT = 48;

function estimateTraceNodeWidth(label: string): number {
  const text = (label || '').trim();
  const estimated = text.length * 7 + 28;
  return Math.min(TRACE_GRAPH_MAX_NODE_WIDTH, Math.max(TRACE_GRAPH_MIN_NODE_WIDTH, estimated));
}

type FlowGraphNodeClickEvt = {
  target?: { id?: string };
  item?: { getModel?: () => { id?: string } };
};

function resolveClickedNodeId(evt: FlowGraphNodeClickEvt): string | undefined {
  const tid = evt.target?.id;
  if (tid) return String(tid);
  const legacyId = evt.item?.getModel?.()?.id;
  return legacyId != null ? String(legacyId) : undefined;
}

const TraceabilityPage: React.FC<TraceabilityPageProps> = ({
  permissionResource = TRACE_RESOURCE,
}) => {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const tracePerms = useResourcePermissions(permissionResource);
  const linkedDocDetail = useOptionalLinkedDocumentDetail();

  const [direction, setDirection] = useState<TraceDirection>('both');
  const [searchCode, setSearchCode] = useState('');
  const [recentQueries, setRecentQueries] = useState<TraceRecentQuery[]>([]);
  const [detailVisible, setDetailVisible] = useState(false);
  const [selectedNode, setSelectedNode] = useState<TraceProfile['nodes'][0] | null>(null);
  const [exporting, setExporting] = useState(false);
  const [graphView, setGraphView] = useState<TraceGraphViewMode>('flow');
  const [graphViewportReady, setGraphViewportReady] = useState(false);
  const graphRef = useRef<Graph | null>(null);
  const viewportFitKeyRef = useRef('');
  const profileNodesRef = useRef<TraceProfile['nodes']>([]);

  const { data, loading, run } = useRequest(
    async (code: string, dir: TraceDirection) => traceabilityApi.getProfile(code, dir),
    {
      manual: true,
      onSuccess: (_data, params) => {
        const [code, dir] = params;
        if (code) {
          setRecentQueries(pushTraceRecentQuery({ code, direction: dir }));
        }
      },
      onError: (err) => {
        message.error(
          t('app.kuaizhizao.quality.traceability.messages.loadFailed', {
            message: err?.message || String(err),
          }),
        );
      },
    },
  );

  const runSearch = useCallback(
    (code: string, dir: TraceDirection) => {
      const trimmed = code.trim();
      if (!trimmed) return;
      viewportFitKeyRef.current = '';
      setGraphViewportReady(false);
      setDirection(dir);
      setSearchCode(trimmed);
      run(trimmed, dir);
    },
    [run],
  );

  const handleSearch = (value: string) => {
    runSearch(value, direction);
  };

  // 本次浏览器最近一次查询：返回页面时按该条件重查，不冻结旧结果
  const restoredRef = useRef(false);
  useEffect(() => {
    if (restoredRef.current) return;
    restoredRef.current = true;
    const recent = loadTraceRecentQueries();
    setRecentQueries(recent);
    const last = recent[0];
    if (last) {
      runSearch(last.code, last.direction);
    }
  }, [runSearch]);

  const handleExport = async () => {
    if (!searchCode) return;
    setExporting(true);
    try {
      await traceabilityApi.downloadReport(searchCode, direction);
      message.success(t('app.kuaizhizao.quality.traceability.messages.exportSuccess'));
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : String(err);
      message.error(t('app.kuaizhizao.quality.traceability.messages.exportFailed', { message: msg }));
    } finally {
      setExporting(false);
    }
  };

  const handleNodeClick = useCallback((evt: unknown) => {
    const nodeId = resolveClickedNodeId(evt as FlowGraphNodeClickEvt);
    if (!nodeId) return;
    const originalNode = profileNodesRef.current.find((n) => n.id === nodeId);
    if (originalNode) {
      setSelectedNode(originalNode);
      setDetailVisible(true);
    }
  }, []);

  const graphBundle = useMemo(() => {
    if (!data?.nodes?.length) {
      return { flowKey: 'empty', config: null as Record<string, unknown> | null };
    }

    profileNodesRef.current = data.nodes;

    const nodes = data.nodes.map((n) => {
      const style = getTraceabilityNodeStyle(n.type);
      const label = formatTraceGraphNodeLabel(n, t);
      const width = estimateTraceNodeWidth(label);
      return {
        id: n.id,
        style: {
          size: [width, TRACE_GRAPH_NODE_HEIGHT] as [number, number],
          fill: style.fill,
          stroke: style.stroke,
          lineWidth: 1.5,
          radius: 6,
          labelText: label,
          labelFill: '#334155',
          labelFontSize: 11,
          labelPlacement: 'center' as const,
          labelWordWrap: true,
          labelMaxWidth: width - 16,
        },
        data: {
          label,
          nodeType: n.type,
        },
      };
    });

    // 去重 + 去环：dagre 遇有向环也会递归爆栈（与桑基图同类问题）
    const rawEdges = (data.edges || []).reduce<Array<{ source: string; target: string }>>(
      (acc, e) => {
        if (!e.source || !e.target || e.source === e.target) return acc;
        const key = `${e.source}\n${e.target}`;
        if (acc.some((x) => `${x.source}\n${x.target}` === key)) return acc;
        acc.push({ source: e.source, target: e.target });
        return acc;
      },
      [],
    );
    const edges = dropDirectedSankeyCycles(
      rawEdges.map((e) => ({ ...e, value: 1 })),
    ).map(({ source, target }) => ({ source, target }));

    const flowKey = `${searchCode}-${direction}-${nodes.length}-${edges.length}`;

    const config: Record<string, unknown> = {
      padding: TRACE_GRAPH_VIEWPORT_PADDING,
      background: 'transparent',
      plugins: [
        {
          type: 'background',
          key: 'traceability-flow-bg',
          ...CANVAS_FLOW_GRAPH_GRID_STYLE,
        },
      ],
      labelField: 'label',
      data: { nodes, edges },
      layout: {
        type: 'dagre',
        rankdir: 'LR',
        nodesep: 28,
        ranksep: 56,
      },
      behaviors: ['drag-canvas', 'zoom-canvas', 'drag-node'],
      node: {
        type: 'rect',
        style: {
          size: [TRACE_GRAPH_MAX_NODE_WIDTH, TRACE_GRAPH_NODE_HEIGHT],
        },
      },
      edge: {
        type: 'polyline',
        style: {
          stroke: '#64748b',
          lineWidth: 1.5,
          endArrow: true,
          radius: 16,
        },
      },
      onReady: (graph: Graph) => {
        graphRef.current = graph;
        graph.off(NodeEvent.CLICK, handleNodeClick);
        graph.on(NodeEvent.CLICK, handleNodeClick);

        if (viewportFitKeyRef.current === flowKey) {
          setGraphViewportReady(true);
          return;
        }
        viewportFitKeyRef.current = flowKey;

        const runFitView = () => {
          if (graph.destroyed) return;
          void graph
            .fitView({ when: 'always', direction: 'both' }, TRACE_GRAPH_FIT_ANIM)
            .then(() => {
              if (!graph.destroyed) setGraphViewportReady(true);
            });
        };
        queueMicrotask(() => requestAnimationFrame(runFitView));
      },
    };

    return { flowKey, config };
  }, [data, direction, searchCode, handleNodeClick, t]);

  const openTimelineDocument = useCallback(
    (ev: TraceProfile['events'][number]) => {
      const docId = Number(ev.documentId);
      const docType = String(ev.documentType || '');
      if (
        Number.isFinite(docId) &&
        docId > 0 &&
        linkedDocDetail &&
        canOpenLinkedDocumentDetail(docType) &&
        linkedDocDetail.openLinkedDocumentDetail(docType, docId)
      ) {
        return;
      }
      const path = buildTraceabilityNodePath({
        type: docType,
        data: {
          document_type: docType,
          document_code: ev.documentCode,
          document_id: ev.documentId,
          inspection_id: docType.includes('inspection') ? ev.documentId : undefined,
          defect_id: docType === 'defect_record' ? ev.documentId : undefined,
          work_order_id: docType === 'work_order' ? ev.documentId : undefined,
          work_order_code: docType === 'work_order' ? ev.documentCode : undefined,
        },
      });
      if (path) {
        navigate(path);
      } else {
        message.info(t('app.kuaizhizao.quality.traceability.messages.noDetailPage'));
      }
    },
    [linkedDocDetail, navigate, t],
  );

  const canOpenTimelineDocument = useCallback(
    (ev: TraceProfile['events'][number]) => {
      const docId = Number(ev.documentId);
      const docType = String(ev.documentType || '');
      if (
        Number.isFinite(docId) &&
        docId > 0 &&
        linkedDocDetail &&
        canOpenLinkedDocumentDetail(docType)
      ) {
        return true;
      }
      return (
        buildTraceabilityNodePath({
          type: docType,
          data: {
            document_type: docType,
            document_id: ev.documentId,
            inspection_id: docType.includes('inspection') ? ev.documentId : undefined,
            defect_id: docType === 'defect_record' ? ev.documentId : undefined,
            work_order_id: docType === 'work_order' ? ev.documentId : undefined,
          },
        }) !== null
      );
    },
    [linkedDocDetail],
  );

  const timelineEvents = useMemo(() => {
    if (!data?.events) return [];
    return data.events.filter(
      (e) =>
        !(
          (e.documentType === 'serial' || e.documentType === 'batch') &&
          e.documentCode === data.anchor.code
        ),
    );
  }, [data]);

  const anchorSummaryItems = useMemo(() => {
    if (!data?.anchor) return [];
    const anchor = data.anchor;
    return [
      {
        key: 'code',
        label: t('app.kuaizhizao.quality.traceability.nodeId'),
        children: anchor.code,
      },
      {
        key: 'type',
        label: t('app.kuaizhizao.quality.traceability.nodeType'),
        children: getTraceabilityNodeTypeLabel(anchor.identifierType, t),
      },
      {
        key: 'materialCode',
        label: t('app.kuaizhizao.quality.traceability.materialCode'),
        children: anchor.materialCode || '-',
      },
      {
        key: 'materialName',
        label: t('app.kuaizhizao.quality.traceability.materialName'),
        children: anchor.materialName || '-',
      },
    ];
  }, [data?.anchor, t]);

  const navigateFromNode = (node: { type?: string; id?: string; data?: Record<string, unknown> }) => {
    const path = buildTraceabilityNodePath(node);
    if (!path) {
      message.info(t('app.kuaizhizao.quality.traceability.messages.noDetailPage'));
      return;
    }
    setDetailVisible(false);
    setSelectedNode(null);
    navigate(path);
  };

  const getNavigateButtonLabel = (nodeType?: string) => {
    if (nodeType === 'work_order') return t('app.kuaizhizao.quality.traceability.viewWorkOrder');
    if (nodeType === 'defect_record') return t('app.kuaizhizao.quality.traceability.viewDefectRecord');
    if (nodeType === 'inbound' || nodeType === 'outbound') {
      return t('app.kuaizhizao.quality.traceability.viewDocument');
    }
    return t('app.kuaizhizao.quality.traceability.viewInspectionDetail');
  };

  const nodePath = selectedNode ? buildTraceabilityNodePath(selectedNode) : null;

  const nodeDetail = selectedNode
    ? {
        node_id: selectedNode.id,
        node_type: selectedNode.type,
        material_name:
          selectedNode.data?.material_name != null ? String(selectedNode.data.material_name) : undefined,
        material_code:
          selectedNode.data?.material_code != null ? String(selectedNode.data.material_code) : undefined,
        operation_name:
          selectedNode.data?.operation_name != null ? String(selectedNode.data.operation_name) : undefined,
        quality_status:
          selectedNode.data?.quality_status != null ? String(selectedNode.data.quality_status) : undefined,
      }
    : null;

  const nodeBasicColumns = useMemo<ProDescriptionsItemProps<NonNullable<typeof nodeDetail>>[]>(
    () =>
      alignDescriptionColumns([
        {
          title: t('app.kuaizhizao.quality.traceability.nodeType'),
          dataIndex: 'node_type',
          render: (_, record) =>
            record.node_type ? (
              <MarkerTag color="processing">{getTraceabilityNodeTypeLabel(record.node_type, t)}</MarkerTag>
            ) : (
              '-'
            ),
        },
        {
          title: t('app.kuaizhizao.quality.traceability.nodeId'),
          dataIndex: 'node_id',
          render: (_, record) =>
            record.node_id ? (
              <Typography.Text copyable={{ text: String(record.node_id) }}>{record.node_id}</Typography.Text>
            ) : (
              '-'
            ),
        },
        {
          title: t('app.kuaizhizao.quality.traceability.materialName'),
          dataIndex: 'material_name',
        },
        {
          title: t('app.kuaizhizao.quality.traceability.materialCode'),
          dataIndex: 'material_code',
          render: (_, record) =>
            record.material_code ? (
              <Typography.Text copyable={{ text: String(record.material_code) }}>
                {record.material_code}
              </Typography.Text>
            ) : (
              '-'
            ),
        },
        {
          title: t('app.kuaizhizao.quality.traceability.operationName'),
          dataIndex: 'operation_name',
        },
        {
          title: t('app.kuaizhizao.quality.traceability.qualityStatus'),
          dataIndex: 'quality_status',
          render: (_, record) =>
            record.quality_status ? renderQualityQualityStatusTag(t, record.quality_status) : '-',
        },
      ]),
    [t],
  );

  const showEmpty = !loading && !data;
  const showNoGraph = !loading && data && !graphBundle.config;
  const showFlowLoading =
    graphView === 'flow' && (loading || (graphBundle.config && !graphViewportReady));
  const showSankeyLoading = graphView === 'sankey' && loading;

  const timeconfigBasicItems = useDetailDrawerDescriptionItems(
    nodeBasicColumns, nodeDetail
  );

  return (
    <ListPageTemplate>
      <div style={{ margin: -16, padding: 16 }}>
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'flex-start',
            gap: 16,
            marginBottom: 16,
            flexWrap: 'wrap',
          }}
        >
          <Space wrap>
            <Input.Search
              placeholder={t('app.kuaizhizao.quality.traceability.searchPlaceholder')}
              enterButton
              value={searchCode}
              onChange={(e) => setSearchCode(e.target.value)}
              onSearch={handleSearch}
              style={{ width: 400 }}
              allowClear
            />
            <Select
              value={direction}
              style={{ width: 150 }}
              onChange={(val) => setDirection(val)}
              options={[
                { value: 'forward', label: t('app.kuaizhizao.quality.traceability.forward') },
                { value: 'backward', label: t('app.kuaizhizao.quality.traceability.backward') },
                { value: 'both', label: t('app.kuaizhizao.quality.traceability.both') },
              ]}
            />
            {recentQueries.length > 0 && (
              <Select
                placeholder={t('app.kuaizhizao.quality.traceability.recentQueries')}
                style={{ width: 220 }}
                value={null}
                options={recentQueries.map((q) => ({ value: q.code, label: q.code }))}
                onChange={(code) => {
                  const hit = recentQueries.find((q) => q.code === code);
                  runSearch(String(code), hit?.direction ?? direction);
                }}
              />
            )}
            {(tracePerms.canPrint || tracePerms.canExport) && (
              <Button
                icon={<FilePdfOutlined />}
                loading={exporting}
                disabled={!searchCode || !data}
                onClick={handleExport}
              >
                {t('app.kuaizhizao.quality.traceability.exportReport')}
              </Button>
            )}
          </Space>
          {data?.nodes?.length ? (
            <Segmented<TraceGraphViewMode>
              value={graphView}
              onChange={(val) => {
                setGraphView(val);
                if (val === 'flow') {
                  viewportFitKeyRef.current = '';
                  setGraphViewportReady(false);
                }
              }}
              options={[
                { label: t('app.kuaizhizao.quality.traceability.viewSankey'), value: 'sankey' },
                { label: t('app.kuaizhizao.quality.traceability.viewFlowGraph'), value: 'flow' },
              ]}
            />
          ) : null}
        </div>

        {data?.anchor && (
          <ConfigProvider
            theme={{
              token: {
                colorSplit: CANVAS_VISUAL_BASE.BORDER_COLOR,
                lineWidth: 1,
              },
            }}
          >
            <Descriptions
              size="small"
              bordered
              column={4}
              items={anchorSummaryItems}
              styles={{
                root: {
                  marginBottom: 16,
                  borderRadius: CANVAS_VISUAL_BASE.BORDER_RADIUS,
                  overflow: 'hidden',
                },
                label: {
                  fontWeight: 600,
                  textAlign: 'center',
                  display: 'block',
                  width: '100%',
                },
              }}
            />
          </ConfigProvider>
        )}

        <div
          style={{
            minHeight: TRACE_CANVAS_HEIGHT,
            border: `1px solid ${CANVAS_VISUAL_BASE.BORDER_COLOR}`,
            position: 'relative',
            borderRadius: CANVAS_VISUAL_BASE.BORDER_RADIUS,
            overflow: 'hidden',
            marginBottom: 16,
            ...CANVAS_FLOW_GRAPH_GRID_STYLE,
          }}
        >
          {(showFlowLoading || showSankeyLoading) && (
            <div
              style={{
                position: 'absolute',
                top: '50%',
                left: '50%',
                transform: 'translate(-50%, -50%)',
                zIndex: 100,
              }}
            >
              <Spin size="large" />
            </div>
          )}

          {showEmpty && (
            <Empty description={t('app.kuaizhizao.quality.traceability.empty')} style={{ paddingTop: 150 }} />
          )}

          {showNoGraph && (
            <Empty description={t('app.kuaizhizao.quality.traceability.noGraphData')} style={{ paddingTop: 150 }} />
          )}

          {!showEmpty && !showNoGraph && data && graphView === 'sankey' && (
            <div style={{ height: TRACE_CANVAS_HEIGHT, width: '100%', padding: '8px 12px', boxSizing: 'border-box' }}>
              <TraceSankeyChart profile={data} height={TRACE_CANVAS_HEIGHT - 16} />
            </div>
          )}

          {!showEmpty && !showNoGraph && graphView === 'flow' && graphBundle.config && (
            <div
              style={{
                height: TRACE_CANVAS_HEIGHT,
                width: '100%',
                opacity: graphViewportReady ? 1 : 0,
                transition: graphViewportReady ? 'opacity 0.28s ease-out' : 'none',
              }}
            >
              <GraphSuspense>
                <LazyFlowGraph
                  key={graphBundle.flowKey}
                  {...(graphBundle.config as object)}
                  containerStyle={{ height: '100%', width: '100%' }}
                />
              </GraphSuspense>
            </div>
          )}
        </div>

        {data && timelineEvents.length > 0 && (
          <>
            <Typography.Title level={5} style={{ marginTop: 0, marginBottom: 12 }}>
              {t('app.kuaizhizao.quality.traceability.eventTimeline')}
            </Typography.Title>
            <div
              style={{
                border: `1px solid ${CANVAS_VISUAL_BASE.BORDER_COLOR}`,
                borderRadius: CANVAS_VISUAL_BASE.BORDER_RADIUS,
                overflow: 'hidden',
              }}
            >
              <Table
                size="small"
                rowKey="eventId"
                pagination={{ pageSize: 10, showSizeChanger: true }}
                dataSource={timelineEvents}
                columns={[
                {
                  title: t('app.kuaizhizao.quality.traceability.eventTime'),
                  dataIndex: 'eventTime',
                  width: 170,
                  render: (v) => (
                    <span style={{ whiteSpace: 'nowrap' }}>
                      {v ? formatDateTimeBySiteSetting(String(v)) : '-'}
                    </span>
                  ),
                },
                {
                  title: t('app.kuaizhizao.quality.traceability.documentType'),
                  dataIndex: 'documentType',
                  width: 120,
                  render: (v) => getTraceabilityNodeTypeLabel(String(v), t),
                },
                {
                  title: t('app.kuaizhizao.quality.traceability.documentCode'),
                  dataIndex: 'documentCode',
                  ellipsis: true,
                  render: (v, record) =>
                    v ? (
                      <Typography.Text copyable={{ text: String(v) }}>
                        {canOpenTimelineDocument(record) ? (
                          <Typography.Link onClick={() => openTimelineDocument(record)}>
                            {String(v)}
                          </Typography.Link>
                        ) : (
                          String(v)
                        )}
                      </Typography.Text>
                    ) : (
                      '-'
                    ),
                },
                {
                  title: t('app.kuaizhizao.quality.traceability.materialName'),
                  dataIndex: 'materialName',
                  ellipsis: true,
                },
                {
                  title: t('app.kuaizhizao.quality.traceability.materialModel'),
                  dataIndex: 'materialModel',
                  width: 110,
                  ellipsis: true,
                  render: (v) => v || '-',
                },
                {
                  title: t('app.kuaizhizao.quality.traceability.materialSpec'),
                  dataIndex: 'materialSpec',
                  width: 120,
                  ellipsis: true,
                  render: (v) => v || '-',
                },
                {
                  title: t('app.kuaizhizao.quality.traceability.quantity'),
                  dataIndex: 'quantity',
                  width: 90,
                  render: (v) => (v != null && v !== '' ? String(v) : '-'),
                },
                {
                  title: t('app.kuaizhizao.quality.traceability.materialUnit'),
                  dataIndex: 'materialUnit',
                  width: 80,
                  render: (v) => v || '-',
                },
                {
                  title: t('app.kuaizhizao.quality.traceability.warehouseName'),
                  dataIndex: 'warehouseName',
                  width: 110,
                  ellipsis: true,
                  render: (v) => v || '-',
                },
                {
                  title: t('app.kuaizhizao.quality.traceability.locationCode'),
                  dataIndex: 'locationCode',
                  width: 100,
                  ellipsis: true,
                  render: (v) => v || '-',
                },
                {
                  title: t('app.kuaizhizao.quality.traceability.qualityStatus'),
                  dataIndex: 'qualityStatus',
                  width: 100,
                  render: (v) => (v ? renderQualityQualityStatusTag(t, String(v)) : '-'),
                },
                {
                  title: t('common.remark'),
                  dataIndex: 'remark',
                  ellipsis: true,
                  render: (v) => formatTraceEventRemark(v != null ? String(v) : undefined, t),
                },
              ]}
              />
            </div>
          </>
        )}

        <DetailDrawerTemplate
          title={t('app.kuaizhizao.quality.traceability.details')}
          open={detailVisible}
          onClose={() => {
            setDetailVisible(false);
            setSelectedNode(null);
          }}
          size={DRAWER_CONFIG.HALF_WIDTH}
          basic={
            nodeDetail ? (
              <Descriptions
                column={3}
                size="small"
                items={timeconfigBasicItems}
              />
            ) : (
              <div style={{ minHeight: 80 }} />
            )
          }
          supplementaryTitle={t('app.kuaizhizao.quality.traceability.businessNav')}
          supplementaryVisible={Boolean(nodeDetail && nodePath)}
          supplementary={
            nodeDetail && nodePath && selectedNode ? (
              <Button type="primary" block onClick={() => navigateFromNode(selectedNode)}>
                {getNavigateButtonLabel(selectedNode.type)}
              </Button>
            ) : undefined
          }
        />
      </div>
    </ListPageTemplate>
  );
};

export default TraceabilityPage;

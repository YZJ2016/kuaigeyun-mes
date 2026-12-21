/**
 * 单据关联展示组件
 *
 * 用于在单据详情页面展示上下游关联单据，支持点击跳转到关联单据详情。
 *
 * @author Luigi Lu
 * @date 2025-01-14
 */

import React, { useCallback } from 'react';
import { Card, Table, Tag, Button } from 'antd';
import { EyeOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import { useTranslation } from 'react-i18next';
import { UniPushToolbarButton, type UniPushMenuItem } from '../uni-push';
import { useOptionalLinkedDocumentDetail } from '../linked-document-detail/LinkedDocumentDetailContext';
import { canOpenLinkedDocumentDetail } from '../../apps/kuaizhizao/utils/linkedDocumentDetail';
import { renderDocumentStatusTag } from '../../utils/documentLifecycleStatusTag';
import { formatBusinessDateOnly, formatCurrencyAmount, formatQuantity } from '../../utils/format';
import { renderDocumentAmountDisplay } from '../../apps/kuaizhizao/utils/documentFieldDisplay';
import {
  KUAICAIWU_PURCHASE_INVOICE_FIELD_RESOURCE,
  KUAICAIWU_SALES_INVOICE_FIELD_RESOURCE,
} from '../../constants/fieldPermissionResources';

/** 关联单据金额：发票类按单据类型走发票字段权限，其他单据维持原展示 */
const RELATION_AMOUNT_FIELD_RESOURCE: Record<string, string> = {
  purchase_invoice: KUAICAIWU_PURCHASE_INVOICE_FIELD_RESOURCE,
  sales_invoice: KUAICAIWU_SALES_INVOICE_FIELD_RESOURCE,
};

function renderRelatedDocumentAmount(
  record: RelatedDocument,
  value: number | string | null | undefined,
): React.ReactNode {
  if (value == null || value === '') return null;
  const resource = RELATION_AMOUNT_FIELD_RESOURCE[String(record.document_type ?? '')];
  if (!resource) return formatCurrencyAmount(value, '');
  return renderDocumentAmountDisplay(value, resource, 'total_amount');
}

/**
 * 关联单据项
 */
export interface RelatedDocument {
  document_type: string;
  document_id: number;
  document_code?: string;
  document_name?: string;
  status?: string;
  created_at?: string;
  /** 对端单据业务日期。空着，不用 created_at 填。 */
  document_date?: string | null;
  quantity?: number | string | null;
  amount?: number | string | null;
  relation_desc?: string;
  /** 对端单据已软删除或不存在 */
  is_deleted?: boolean;
  /** 当前用户可读且对端未删除 */
  can_open?: boolean;
}

export interface DocumentRelationPushConfig {
  sourceDocument: { type: string; id: number };
  menuItems: UniPushMenuItem[];
  pushTargets?: Record<string, string | string[]>;
}

/**
 * 单据关联数据
 */
export interface DocumentRelationData {
  upstream_documents?: RelatedDocument[];
  downstream_documents?: RelatedDocument[];
  upstream_count?: number;
  downstream_count?: number;
}

/**
 * 单据关联展示组件Props
 */
export interface DocumentRelationDisplayProps {
  /** 关联数据 */
  relations: DocumentRelationData | null;
  /** 点击关联单据时的回调 */
  onDocumentClick?: (documentType: string, documentId: number) => void;
  /** 是否显示空状态。上下游都为空时始终不渲染。 */
  showEmpty?: boolean;
  /** 自定义样式 */
  style?: React.CSSProperties;
  /** 标题 */
  title?: string;
  /** 为 false 时不包 Card，交给外层分区标题 */
  framed?: boolean;
  /** 已登记的来源下推。组件只打开 UniPushToolbarButton，不创建目标单据。 */
  push?: DocumentRelationPushConfig | null;
}

/**
 * 单据类型显示名称映射
 */
const DOCUMENT_TYPE_NAMES: Record<string, string> = {
  demand: '需求',
  demand_computation: '需求计算',
  work_order: '工单',
  purchase_order: '采购单',
  sales_order: '销售订单',
  sales_forecast: '销售预测',
  sales_delivery: '销售出库',
  purchase_receipt: '采购入库',
  finished_goods_inspection: '成品检验',
  process_inspection: '过程检验',
  incoming_inspection: '来料检验',
  accounts_payable: '应付单',
  accounts_receivable: '应收单',
  after_sales_ticket: '售后工单',
  install_execution: '安装执行',
  service_asset: '装机档案',
  repair_order: '维修单',
  service_dispatch: '服务派工',
  spare_part_requisition: '备件申领',
  service_settlement: '服务结算',
  customer_return_visit: '客户回访',
};

/**
 * 获取单据类型显示名称
 */
const getDocumentTypeName = (type: string): string => {
  return DOCUMENT_TYPE_NAMES[type] || type;
};

/**
 * 单据关联展示组件
 */
function presentText(value: string | number | null | undefined): string | null {
  if (value == null || value === '') return null;
  return String(value);
}

function canNavigateRelatedDocument(record: RelatedDocument): boolean {
  if (record.is_deleted || record.can_open !== true) return false;
  const id = Number(record.document_id);
  return Number.isFinite(id) && id > 0 && canOpenLinkedDocumentDetail(record.document_type);
}

const DocumentRelationDisplay: React.FC<DocumentRelationDisplayProps> = ({
  relations,
  onDocumentClick,
  style,
  title = '单据关联',
  framed = true,
  push = null,
}) => {
  const { t } = useTranslation();
  const linked = useOptionalLinkedDocumentDetail();
  const upstream = relations?.upstream_documents ?? [];
  const downstream = relations?.downstream_documents ?? [];

  const openDocument = useCallback(
    (record: RelatedDocument) => {
      if (!canNavigateRelatedDocument(record)) return;
      if (onDocumentClick) {
        onDocumentClick(record.document_type, record.document_id);
        return;
      }
      linked?.openLinkedDocumentDetail(record.document_type, record.document_id);
    },
    [linked, onDocumentClick],
  );

  if (!relations || (upstream.length === 0 && downstream.length === 0)) {
    return null;
  }

  const columns: ColumnsType<RelatedDocument> = [
    {
      title: '单据类型',
      dataIndex: 'document_type',
      width: 120,
      render: (type: string) => getDocumentTypeName(type),
    },
    {
      title: '单据编号',
      dataIndex: 'document_code',
      width: 150,
      ellipsis: true,
      render: (code: string | undefined, record: RelatedDocument) => {
        const text = presentText(code);
        if (!text) return null;
        return (
          <span style={{ textDecoration: record.is_deleted ? 'line-through' : undefined }}>
            {text}
            {record.is_deleted ? (
              <Tag color="error" style={{ marginInlineStart: 8 }}>
                {t('components.uniPush.pushedDocDeleted')}
              </Tag>
            ) : null}
          </span>
        );
      },
    },
    {
      title: '单据名称',
      dataIndex: 'document_name',
      width: 150,
      ellipsis: true,
      render: (name: string | undefined) => presentText(name),
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 100,
      render: (status: string | undefined) => {
        const text = presentText(status);
        return text ? renderDocumentStatusTag(text, text) : null;
      },
    },
    {
      title: t('components.documentRelation.date'),
      dataIndex: 'document_date',
      width: 120,
      render: (value: string | null | undefined) => {
        const text = presentText(value);
        return text ? formatBusinessDateOnly(text, '') : null;
      },
    },
    {
      title: t('components.documentRelation.quantity'),
      dataIndex: 'quantity',
      width: 100,
      align: 'right',
      render: (value: number | string | null | undefined) =>
        value == null || value === '' ? null : formatQuantity(value),
    },
    {
      title: t('components.documentRelation.amount'),
      dataIndex: 'amount',
      width: 120,
      align: 'right',
      render: (value: number | string | null | undefined, record: RelatedDocument) =>
        renderRelatedDocumentAmount(record, value),
    },
    {
      title: '操作',
      width: 80,
      fixed: 'right',
      render: (_: unknown, record: RelatedDocument) =>
        canNavigateRelatedDocument(record) ? (
          <Button
            type="link"
            size="small"
            icon={<EyeOutlined />}
            onClick={() => openDocument(record)}
          >
            查看
          </Button>
        ) : null,
    },
  ];

  const pushButton =
    push && push.menuItems.length > 0 && push.sourceDocument.id > 0 ? (
      <UniPushToolbarButton
        menuItems={push.menuItems}
        pushTargets={push.pushTargets}
        sourceDocument={push.sourceDocument}
        size="small"
      />
    ) : null;

  const groups = (
    <>
      {upstream.length > 0 ? (
        <div style={{ marginBottom: downstream.length > 0 ? 16 : 0 }}>
          <div style={{ marginBottom: 8, fontWeight: 'bold', display: 'flex', alignItems: 'center', gap: 8 }}>
            <span>上游单据 ({upstream.length})</span>
          </div>
          <Table
            size="small"
            columns={columns}
            dataSource={upstream}
            pagination={false}
            rowKey={(record) => `up-${record.document_type}-${record.document_id}`}
            bordered
          />
        </div>
      ) : null}
      {downstream.length > 0 ? (
        <div>
          <div style={{ marginBottom: 8, fontWeight: 'bold', display: 'flex', alignItems: 'center', gap: 8 }}>
            <span>下游单据 ({downstream.length})</span>
            {pushButton}
          </div>
          <Table
            size="small"
            columns={columns}
            dataSource={downstream}
            pagination={false}
            rowKey={(record) => `down-${record.document_type}-${record.document_id}`}
            bordered
          />
        </div>
      ) : null}
      {downstream.length === 0 ? pushButton : null}
    </>
  );

  if (!framed) {
    return <div style={style}>{groups}</div>;
  }

  return (
    <Card title={title} style={style}>
      {groups}
    </Card>
  );
};

// 同时提供命名导出和默认导出，以兼容不同的导入方式
export { DocumentRelationDisplay };
export default DocumentRelationDisplay;

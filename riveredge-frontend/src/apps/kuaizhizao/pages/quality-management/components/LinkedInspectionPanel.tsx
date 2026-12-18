import React, { useEffect } from 'react';
import { Button, Space, Tag, Typography } from 'antd';
import { useRequest } from 'ahooks';
import { useTranslation } from 'react-i18next';
import { useResourcePermissions } from '../../../../../hooks/useResourcePermissions';
import { qualityApi } from '../../../services/quality-execution';
import { qualityImprovementApi } from '../../../services/quality-improvement';
import { normalizeQualityInspectionListResponse } from '../../../utils/qualityInspectionListCore';
import { renderQualityDocStatusTag, renderQualityQualityStatusTag } from './qualityMeta';

const IQC_RESOURCE = 'kuaizhizao:quality-management-incoming-inspection';
const OQC_RESOURCE = 'kuaizhizao:quality-management-oqc-inspection';

const { Text } = Typography;

interface LinkedIqcPanelProps {
  purchaseReceiptId?: number;
  receiptNoticeId?: number;
  customerMaterialRegistrationId?: number;
  active?: boolean;
  hideWhenEmpty?: boolean;
  sectionTitle?: string;
  onAvailability?: (availability: { loading: boolean; count: number }) => void;
  onNavigate: (path: string) => void;
}

export const LinkedIqcPanel: React.FC<LinkedIqcPanelProps> = ({
  purchaseReceiptId,
  receiptNoticeId,
  customerMaterialRegistrationId,
  active,
  hideWhenEmpty = false,
  sectionTitle,
  onAvailability,
  onNavigate,
}) => {
  const { t } = useTranslation();
  const iqcPerms = useResourcePermissions(IQC_RESOURCE);
  const canRead = iqcPerms.canRead;
  const sourceId = purchaseReceiptId ?? receiptNoticeId ?? customerMaterialRegistrationId;
  const { data, loading } = useRequest(
    () =>
      qualityApi.incomingInspection.list({
        limit: 50,
        ...(purchaseReceiptId ? { purchase_receipt_id: purchaseReceiptId } : {}),
        ...(receiptNoticeId ? { receipt_notice_id: receiptNoticeId } : {}),
        ...(customerMaterialRegistrationId
          ? { customer_material_registration_id: customerMaterialRegistrationId }
          : {}),
      }),
    {
      ready: !!sourceId && active !== false && (!hideWhenEmpty || canRead),
      refreshDeps: [purchaseReceiptId, receiptNoticeId, customerMaterialRegistrationId, active, hideWhenEmpty, canRead],
    },
  );

  const rows = ((!hideWhenEmpty || canRead) ? (data as any)?.items || [] : []) as Array<{
    id: number;
    inspection_code: string;
    status: string;
    quality_status?: string;
  }>;
  const visibleCount = !sourceId || (hideWhenEmpty && !canRead) ? 0 : loading ? 0 : rows.length;

  useEffect(() => {
    onAvailability?.({
      loading: Boolean(sourceId && (!hideWhenEmpty || canRead) && loading),
      count: visibleCount,
    });
  }, [canRead, hideWhenEmpty, loading, onAvailability, sourceId, visibleCount]);

  const gotoIqcList = () => {
    if (purchaseReceiptId != null) {
      onNavigate(
        `/apps/kuaizhizao/quality-management/incoming-inspection?purchase_receipt_id=${purchaseReceiptId}`,
      );
      return;
    }
    if (receiptNoticeId != null) {
      onNavigate(
        `/apps/kuaizhizao/quality-management/incoming-inspection?receipt_notice_id=${receiptNoticeId}`,
      );
      return;
    }
    if (customerMaterialRegistrationId != null) {
      onNavigate(
        `/apps/kuaizhizao/quality-management/incoming-inspection?customer_material_registration_id=${customerMaterialRegistrationId}`,
      );
      return;
    }
    onNavigate('/apps/kuaizhizao/quality-management/incoming-inspection');
  };

  if (!sourceId) return null;
  if (hideWhenEmpty) {
    if (!canRead || loading || rows.length === 0) return null;
  } else {
    if (loading) return <Text type="secondary">{t('app.kuaizhizao.quality.linked.loadingIqc')}</Text>;
    if (rows.length === 0) {
      return (
        <Space>
          <Text type="secondary">{t('app.kuaizhizao.quality.linked.noLinkedIqc')}</Text>
          <Button type="link" size="small" onClick={gotoIqcList}>
            {t('app.kuaizhizao.quality.linked.gotoIqc')}
          </Button>
        </Space>
      );
    }
  }

  return (
    <Space orientation="vertical" style={{ width: '100%' }}>
      {sectionTitle ? <Typography.Text strong>{sectionTitle}</Typography.Text> : null}
      {rows.map((row) => (
        <Space key={row.id}>
          <Button
            type="link"
            size="small"
            onClick={() =>
              onNavigate(`/apps/kuaizhizao/quality-management/incoming-inspection?incoming_inspection_id=${row.id}`)
            }
          >
            {row.inspection_code}
          </Button>
          {renderQualityDocStatusTag(t, row.status)}
          {row.quality_status ? renderQualityQualityStatusTag(t, row.quality_status) : null}
        </Space>
      ))}
    </Space>
  );
};

interface LinkedOqcPanelProps {
  shipmentNoticeId?: number;
  salesDeliveryId?: number;
  active?: boolean;
  sectionTitle?: string;
  onAvailability?: (availability: { loading: boolean; count: number }) => void;
  onNavigate: (path: string) => void;
}

export const LinkedOqcPanel: React.FC<LinkedOqcPanelProps> = ({
  shipmentNoticeId,
  salesDeliveryId,
  active,
  sectionTitle,
  onAvailability,
  onNavigate,
}) => {
  const { t } = useTranslation();
  const oqcPerms = useResourcePermissions(OQC_RESOURCE);
  const sourceId = shipmentNoticeId ?? salesDeliveryId;
  const canRead = oqcPerms.canRead;
  const { data, loading } = useRequest(
    () =>
      qualityImprovementApi.oqc.list({
        limit: 50,
        ...(shipmentNoticeId ? { shipment_notice_id: shipmentNoticeId } : {}),
        ...(salesDeliveryId ? { sales_delivery_id: salesDeliveryId } : {}),
      }),
    {
      ready: !!sourceId && active !== false && canRead,
      refreshDeps: [shipmentNoticeId, salesDeliveryId, active, canRead],
    },
  );

  const rows = (canRead ? normalizeQualityInspectionListResponse(data).data : []) as Array<{
    id: number;
    inspection_code: string;
    status: string;
    quality_status?: string;
    release_decision?: string;
  }>;
  const visibleCount = !sourceId || !canRead ? 0 : loading ? 0 : rows.length;

  useEffect(() => {
    onAvailability?.({
      loading: Boolean(sourceId && canRead && loading),
      count: visibleCount,
    });
  }, [canRead, loading, onAvailability, sourceId, visibleCount]);

  if (!sourceId || !canRead || loading || rows.length === 0) return null;

  return (
    <Space orientation="vertical" style={{ width: '100%' }}>
      {sectionTitle ? <Typography.Text strong>{sectionTitle}</Typography.Text> : null}
      {rows.map((row) => (
          <Space key={row.id}>
            <Button
              type="link"
              size="small"
              onClick={() =>
                onNavigate(`/apps/kuaizhizao/quality-management/oqc-inspection?oqc_inspection_id=${row.id}`)
              }
            >
              {row.inspection_code}
            </Button>
            {renderQualityDocStatusTag(t, row.status)}
            {row.release_decision === 'released' ? <Tag color="success">{t('app.kuaizhizao.quality.linked.released')}</Tag> : null}
            {row.quality_status ? renderQualityQualityStatusTag(t, row.quality_status) : null}
          </Space>
      ))}
    </Space>
  );
};

interface LinkedFqcPanelProps {
  workOrderId?: number;
  active?: boolean;
  onNavigate: (path: string) => void;
}

export const LinkedFqcPanel: React.FC<LinkedFqcPanelProps> = ({ workOrderId, active, onNavigate }) => {
  const { t } = useTranslation();
  const { data, loading } = useRequest(
    () => qualityApi.finishedGoodsInspection.list({ limit: 50, work_order_id: workOrderId }),
    { ready: !!workOrderId && active !== false, refreshDeps: [workOrderId, active] },
  );

  const rows = (data as any)?.items || [];

  if (!workOrderId) return null;
  if (loading) return <Text type="secondary">{t('app.kuaizhizao.quality.linked.loadingFqc')}</Text>;
  if (rows.length === 0) {
    return (
      <Space>
        <Text type="secondary">{t('app.kuaizhizao.quality.linked.noLinkedFqc')}</Text>
        <Button
          type="link"
          size="small"
          onClick={() =>
            onNavigate(
              `/apps/kuaizhizao/quality-management/finished-goods-inspection?work_order_id=${workOrderId}`,
            )
          }
        >
          {t('app.kuaizhizao.quality.linked.gotoFqc')}
        </Button>
      </Space>
    );
  }

  return (
    <Space orientation="vertical" style={{ width: '100%' }}>
      {rows.map((row: { id: number; inspection_code: string; status: string; quality_status?: string }) => (
        <Space key={row.id}>
          <Button
            type="link"
            size="small"
            onClick={() =>
              onNavigate(
                `/apps/kuaizhizao/quality-management/finished-goods-inspection?finished_goods_inspection_id=${row.id}`,
              )
            }
          >
            {row.inspection_code}
          </Button>
          {renderQualityDocStatusTag(t, row.status)}
          {row.quality_status ? renderQualityQualityStatusTag(t, row.quality_status) : null}
        </Space>
      ))}
    </Space>
  );
};

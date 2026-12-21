/**
 * 工序委外「工序发料」：只填本次发料的产品数量并开工，不展 BOM、不选仓批、不扣库存，可分批发料
 */

import React, { useCallback, useEffect, useState } from 'react';
import { App, Col, DatePicker, Form, InputNumber, Row, Spin, Typography } from 'antd';
import type { Dayjs } from 'dayjs';
import dayjs from 'dayjs';
import type { TFunction } from 'i18next';
import { FormModalTemplate, MODAL_CONFIG } from '../../../components/layout-templates';
import { PAGE_SPACING } from '../../../components/layout-templates/constants';
import { outsourceOrderApi } from '../services/production';
import { getApiErrorMessage } from '../../../utils/errorHandler';
import { toApiBusinessDocumentDateTime } from '../../../utils/formDate';
import { formatDateTimeBySiteSetting, formatQuantity } from '../../../utils/format';
import { formatOutsourceIssueSupplierBrief } from './OutsourceIssueFormContent';
import {
  OutboundEntryOperatorField,
  OutboundEntryRemarksSection,
  ReadOnlyFormValue,
  useOutboundOperatorSelect,
} from '../pages/warehouse-management/outbound/outboundEntryShared';
import type { OutsourceOrderProgressRecord } from './OutsourceOrderProgressKit';

type Props = {
  open: boolean;
  record: OutsourceOrderProgressRecord | null;
  onClose: () => void;
  onSaved: (record: OutsourceOrderProgressRecord) => void;
  t: TFunction;
};

type IssueBrief = {
  code: string;
  product_name: string;
  quantity: number;
  supplier_code?: string;
  supplier_name?: string;
  planned_start_date?: string | null;
  planned_end_date?: string | null;
  issued_batch_quantity: number;
  pending_batch_quantity: number;
  suggested_batch_quantity: number;
};

function formatPlannedDateLabel(value: string | null | undefined): string {
  if (!value) return '-';
  return formatDateTimeBySiteSetting(value);
}

export function OutsourceOrderProcessIssueModal({ open, record, onClose, onSaved, t }: Props) {
  const { message: messageApi, modal: modalApi } = App.useApp();
  const operatorHook = useOutboundOperatorSelect();
  const [loading, setLoading] = useState(false);
  const [brief, setBrief] = useState<IssueBrief | null>(null);
  const [issueQuantity, setIssueQuantity] = useState<number | null>(null);
  const [notes, setNotes] = useState('');
  const [issueTime, setIssueTime] = useState<Dayjs | null>(null);

  const resetState = useCallback(() => {
    setBrief(null);
    setIssueQuantity(null);
    setNotes('');
    setIssueTime(null);
  }, []);

  useEffect(() => {
    if (!open || record?.id == null) {
      resetState();
      return;
    }
    let cancelled = false;
    setLoading(true);
    void (async () => {
      try {
        const preview = (await outsourceOrderApi.issuePreview(String(record.id))) as
          | Record<string, unknown>
          | null
          | undefined;
        if (cancelled) return;
        const quantity = Number(preview?.quantity ?? record.outsource_quantity ?? 0);
        const issued = Number(preview?.issued_batch_quantity ?? 0);
        const pending = Number(preview?.pending_batch_quantity ?? Math.max(0, quantity - issued));
        const suggested = Number(
          preview?.suggested_batch_quantity ?? (pending > 0 ? pending : 0),
        );
        setBrief({
          code: String(preview?.outsource_order_code ?? record.code ?? ''),
          product_name: String(preview?.product_name ?? ''),
          quantity,
          supplier_code: (preview?.supplier_code as string | null | undefined) ?? undefined,
          supplier_name: (preview?.supplier_name as string | null | undefined) ?? undefined,
          planned_start_date:
            (preview?.planned_start_date as string | null | undefined) ?? null,
          planned_end_date: (preview?.planned_end_date as string | null | undefined) ?? null,
          issued_batch_quantity: issued,
          pending_batch_quantity: pending,
          suggested_batch_quantity: suggested,
        });
        setIssueQuantity(suggested > 0 ? suggested : null);
        setIssueTime(dayjs().startOf('day'));
      } catch (error: unknown) {
        if (!cancelled) {
          modalApi.error({
            title: t('common.loadFailed'),
            content: getApiErrorMessage(error, t('app.kuaizhizao.outsourceOrder.processIssueFailed')),
          });
          onClose();
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [modalApi, onClose, open, record?.code, record?.id, record?.outsource_quantity, resetState, t]);

  const handleFinish = useCallback(async () => {
    if (record?.id == null) return;
    const qty = Number(issueQuantity);
    if (!(qty > 0)) {
      messageApi.warning(t('app.kuaizhizao.outsourceOrder.processIssueQtyRequired'));
      return;
    }
    try {
      await outsourceOrderApi.issueBatch(record.id, {
        outsource_order_id: record.id,
        outsource_order_code: String(record.code ?? brief?.code ?? ''),
        quantity: qty,
        ...(issueTime?.isValid() ? { issued_at: toApiBusinessDocumentDateTime(issueTime) } : {}),
        issued_by: operatorHook.receiverId,
        issued_by_name: operatorHook.receiverName.trim() || undefined,
        remarks: notes.trim() || undefined,
      });
      const refreshed = await outsourceOrderApi.get(String(record.id));
      onSaved(refreshed as OutsourceOrderProgressRecord);
      onClose();
    } catch (error: unknown) {
      messageApi.error(getApiErrorMessage(error, t('app.kuaizhizao.outsourceOrder.processIssueFailed')));
      throw error;
    }
  }, [
    brief?.code,
    issueQuantity,
    issueTime,
    messageApi,
    notes,
    onClose,
    onSaved,
    operatorHook.receiverId,
    operatorHook.receiverName,
    record,
    t,
  ]);

  const plannedStart = brief?.planned_start_date ?? null;
  const plannedEnd = brief?.planned_end_date ?? null;

  return (
    <FormModalTemplate
      title={t('app.kuaizhizao.outsourceOrder.processIssueModalTitle', {
        code: record?.code ?? '',
      })}
      open={open}
      onClose={onClose}
      onFinish={handleFinish}
      width={MODAL_CONFIG.LARGE_WIDTH}
      grid={false}
      loading={loading}
      submitText={t('common.confirm')}
    >
      <Spin spinning={loading}>
        <Row gutter={16}>
          <Col xs={24} sm={12} lg={8}>
            <Form.Item label={t('app.kuaizhizao.warehouseOutbound.entry.outsourceCode')}>
              <ReadOnlyFormValue value={brief?.code ?? '-'} />
            </Form.Item>
          </Col>
          <Col xs={24} sm={12} lg={8}>
            <Form.Item label={t('app.kuaizhizao.outsourceOrder.fieldSupplier')}>
              <ReadOnlyFormValue value={formatOutsourceIssueSupplierBrief(brief ?? {})} />
            </Form.Item>
          </Col>
          <Col xs={24} sm={12} lg={8}>
            <Form.Item label={t('app.kuaizhizao.warehouseOutbound.entry.product')}>
              <ReadOnlyFormValue value={brief?.product_name || '-'} />
            </Form.Item>
          </Col>
          <Col xs={24} sm={12} lg={8}>
            <Form.Item label={t('app.kuaizhizao.outsourceWorkOrder.outsourceQty')}>
              <ReadOnlyFormValue
                value={brief?.quantity != null ? formatQuantity(brief.quantity) : '-'}
              />
            </Form.Item>
          </Col>
          <Col xs={24} sm={12} lg={8}>
            <Form.Item label={t('app.kuaizhizao.outsourceOrder.colIssuedBatchQty')}>
              <ReadOnlyFormValue
                value={
                  brief?.issued_batch_quantity != null
                    ? formatQuantity(brief.issued_batch_quantity)
                    : '-'
                }
              />
            </Form.Item>
          </Col>
          <Col xs={24} sm={12} lg={8}>
            <Form.Item label={t('app.kuaizhizao.outsourceOrder.fieldPendingIssueQty')}>
              <ReadOnlyFormValue
                value={
                  brief?.pending_batch_quantity != null
                    ? formatQuantity(brief.pending_batch_quantity)
                    : '-'
                }
              />
            </Form.Item>
          </Col>
          <Col xs={24} sm={12} lg={8}>
            <Form.Item label={t('app.kuaizhizao.outsourceOrder.fieldPlannedStart')}>
              <ReadOnlyFormValue value={formatPlannedDateLabel(plannedStart)} />
            </Form.Item>
          </Col>
          <Col xs={24} sm={12} lg={8}>
            <Form.Item label={t('app.kuaizhizao.outsourceOrder.fieldPlannedEnd')}>
              <ReadOnlyFormValue value={formatPlannedDateLabel(plannedEnd)} />
            </Form.Item>
          </Col>
          <Col xs={24} sm={12} lg={8}>
            <OutboundEntryOperatorField hook={operatorHook} />
          </Col>
          <Col xs={24} sm={12} lg={8}>
            <Form.Item label={t('app.kuaizhizao.warehouseOutbound.field.documentDate')}>
              <DatePicker
                value={issueTime}
                onChange={(v) => setIssueTime(v ? v.startOf('day') : null)}
                style={{ width: '100%' }}
                placeholder={t('app.kuaizhizao.warehouseOutbound.field.documentDate')}
              />
            </Form.Item>
          </Col>
          <Col xs={24} sm={12} lg={8}>
            <Form.Item
              label={t('app.kuaizhizao.outsourceOrder.fieldIssueQty')}
              required
            >
              <InputNumber
                value={issueQuantity}
                onChange={(v) => setIssueQuantity(v == null ? null : Number(v))}
                min={0}
                max={brief?.pending_batch_quantity ?? undefined}
                style={{ width: '100%' }}
                placeholder={t('app.kuaizhizao.outsourceOrder.fieldIssueQty')}
              />
            </Form.Item>
          </Col>
        </Row>
        <Typography.Text type="secondary" style={{ display: 'block', marginBottom: 8 }}>
          {t('app.kuaizhizao.outsourceOrder.processIssueBatchHint')}
        </Typography.Text>
        <Row gutter={16} style={{ marginTop: PAGE_SPACING.BLOCK_GAP }}>
          <Col span={24}>
            <OutboundEntryRemarksSection value={notes} onChange={setNotes} />
          </Col>
        </Row>
      </Spin>
    </FormModalTemplate>
  );
}

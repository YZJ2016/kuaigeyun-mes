/**
 * 发起叫料时的来源仓 / 目标线边仓
 * - 预览接口按工单解析出的仓库用来预填（显式 → 工单关联仓 → 租户唯一候选，与后端建单同一规则）；
 *   解析不出时提示原因，可以不选——完成备料时再按同一规则解析，仍定不了会报错让用户在叫料单上指定。
 * - 来源仓只列启用的普通仓，目标线边仓只列启用的线边仓。
 */
import React, { useEffect } from 'react'
import { useQuery } from '@tanstack/react-query'
import type { SelectProps } from 'antd'
import { Col, Row, Typography } from 'antd'
import { ProFormSelect } from '@ant-design/pro-components'
import { useTranslation } from 'react-i18next'
import {
  warehouseApi,
  type MaterialCallWarehousePreview,
  type MaterialCallWarehousePreviewItem,
} from '../../../../services/warehouse-execution'
import { warehouseApi as masterWarehouseApi } from '../../../../../master-data/services/warehouse'

/** 下拉层挂在 Modal 内容区内，避免默认挂 body 时与页面滚动条锁竞争导致背后列表横向抖动 */
export function getPopupContainerInModal(trigger: HTMLElement): HTMLElement {
  const el = trigger.closest('.ant-modal-content') ?? trigger.closest('.ant-modal-wrap')
  return (el as HTMLElement) ?? document.body
}

/** Modal 内 Select 下拉选项左对齐（避免弹层继承居中导致选项文字居中） */
export const materialCallSelectPopupStyles: NonNullable<SelectProps['styles']> = {
  popup: {
    list: { textAlign: 'left' },
    listItem: { justifyContent: 'flex-start', textAlign: 'left' },
  },
}

const warehouseSelectFieldProps = {
  optionFilterProp: 'label',
  getPopupContainer: getPopupContainerInModal,
  styles: materialCallSelectPopupStyles,
}

async function fetchWarehouseOptions(warehouseType: 'normal' | 'line_side') {
  const res = await masterWarehouseApi.list({ warehouse_type: warehouseType, is_active: true, limit: 200 })
  return (res.items ?? []).map((wh) => ({
    value: wh.id,
    label: `${wh.name || ''}${wh.code ? ` / ${wh.code}` : ''}`.trim() || String(wh.id),
  }))
}

/** 按工单预览叫料单会落到的来源仓 / 目标线边仓；只在弹窗打开时取，取一次不在后台刷新（免得盖掉用户手选的仓） */
export function useMaterialCallWarehousePreview(workOrderId: number, enabled: boolean) {
  return useQuery({
    queryKey: ['materialCallWarehousePreview', workOrderId],
    queryFn: () => warehouseApi.materialCall.warehousePreview(workOrderId),
    enabled: enabled && workOrderId > 0,
    staleTime: 0,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  })
}

/** 把预览结果预填进表单：只填解析到的，解析不到的留给用户选 */
export function applyMaterialCallWarehousePreview(
  form: { setFieldsValue: (values: Record<string, unknown>) => void },
  preview: MaterialCallWarehousePreview,
) {
  form.setFieldsValue({
    source_warehouse_id: preview.source_warehouse.resolved ? preview.source_warehouse.warehouse_id : undefined,
    target_warehouse_id: preview.target_warehouse.resolved ? preview.target_warehouse.warehouse_id : undefined,
  })
}

/** 弹窗打开、预览回来后预填进表单 */
export function useApplyMaterialCallWarehousePreview(
  form: { setFieldsValue: (values: Record<string, unknown>) => void },
  preview: MaterialCallWarehousePreview | undefined,
  open: boolean,
) {
  useEffect(() => {
    if (!open || !preview) return
    applyMaterialCallWarehousePreview(form, preview)
  }, [form, open, preview])
}

export const MaterialCallWarehouseFields: React.FC = () => {
  const { t } = useTranslation()
  return (
    <Row gutter={16}>
      <Col span={12}>
        <ProFormSelect
          name="source_warehouse_id"
          label={t('app.kuaizhizao.workOrder.formCallSourceWarehouse')}
          placeholder={t('app.kuaizhizao.workOrder.formCallSourceWarehousePlaceholder')}
          allowClear
          showSearch
          fieldProps={warehouseSelectFieldProps}
          request={() => fetchWarehouseOptions('normal')}
        />
      </Col>
      <Col span={12}>
        <ProFormSelect
          name="target_warehouse_id"
          label={t('app.kuaizhizao.workOrder.formCallTargetWarehouse')}
          placeholder={t('app.kuaizhizao.workOrder.formCallTargetWarehousePlaceholder')}
          allowClear
          showSearch
          fieldProps={warehouseSelectFieldProps}
          request={() => fetchWarehouseOptions('line_side')}
        />
      </Col>
    </Row>
  )
}

/** 仓库没能自动确定时的提示（关联了多个仓 / 没配） */
export const MaterialCallWarehousePreviewHint: React.FC<{ preview?: MaterialCallWarehousePreview }> = ({
  preview,
}) => {
  const { t } = useTranslation()
  if (!preview) return null
  const missing: MaterialCallWarehousePreviewItem[] = [preview.source_warehouse, preview.target_warehouse].filter(
    (item) => !item.resolved,
  )
  if (!missing.length) return null
  return (
    <Typography.Text type="warning" style={{ fontSize: 12, display: 'block', marginBottom: 8 }}>
      {t('app.kuaizhizao.workOrder.materialCallWarehouseUnresolved', {
        messages: missing
          .map((item) => item.message)
          .filter(Boolean)
          .join('；'),
      })}
    </Typography.Text>
  )
}

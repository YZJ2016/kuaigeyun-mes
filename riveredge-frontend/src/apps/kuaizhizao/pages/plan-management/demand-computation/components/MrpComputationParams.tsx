/**
 * MRP 运算参数窗共享模块
 *
 * 新建计算、执行/重新计算、需求/销售单据直接下推 MRP 共用同一套参数表单与参数窗，
 * 禁止在页面里复制第二套。
 */

import React from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  Input,
  InputNumber,
  Row,
  Col,
  Select,
  Switch,
  Table,
  Typography,
  theme,
  Space,
} from 'antd'
import { ProForm, ProFormTextArea, ProFormDependency } from '@ant-design/pro-components'
import { useTranslation } from 'react-i18next'
import type { TFunction } from 'i18next'
import { MaterialStackedCell } from '../../../../../../components/uni-table/stackedPrimaryColumn'
import { ThemedSegmented } from '../../../../../../components/themed-segmented'
import {
  MODAL_CONFIG,
  FormModalTemplate,
} from '../../../../../../components/layout-templates'
import { getBusinessConfig } from '../../../../../../services/businessConfig'
import { bomApi } from '../../../../../master-data/services/material'
import { warehouseApi } from '../../../../../master-data/services/warehouse'
import { getDemand } from '../../../../services/demand'

export function getMrpSuggestionSegmentedOptions(t: TFunction) {
  return [
    { label: t('app.kuaizhizao.demandComputation.suggestionNet'), value: 'net' as const },
    { label: t('app.kuaizhizao.demandComputation.suggestionGross'), value: 'gross' as const },
  ]
}

export function getScheduleDirectionSegmentedOptions(t: TFunction) {
  return [
    {
      label: t('app.kuaizhizao.demandComputation.scheduleDirectionBackward'),
      value: 'backward' as const,
    },
    {
      label: t('app.kuaizhizao.demandComputation.scheduleDirectionForward'),
      value: 'forward' as const,
    },
  ]
}

/** 物料 BOM 版本选项 */
export interface BomVersionOption {
  version: string
  isDefault: boolean
}

/** 物料信息（用于按物料指定 BOM 版本） */
export interface MaterialInfo {
  material_id: number
  material_code: string
  material_name: string
  bomVersions?: BomVersionOption[]
}


export const PARAM_DEFAULTS: Record<string, any> = {
  include_safety_stock: true,
  include_in_transit: true,
  include_reserved: true,
  /** 建议工单/采购/委外量：net=净需求 gross=毛需求 */
  mrp_suggestion_basis: 'net' as 'net' | 'gross',
  apply_lot_sizing: true,
  bom_version: undefined,
  material_bom_versions: {} as Record<number, string>,
  planning_horizon: undefined as number | undefined,
  /** BOM 展开最大层级，默认 10 */
  bom_expand_level: 10,
  /** 在物料来源提前期基础上，开工/请购日再整体前置的天数（中小企业排程缓冲） */
  schedule_buffer_days: 0,
  /** 排程方向：backward=交期倒排 forward=尽早开工正排 */
  schedule_direction: 'backward' as 'backward' | 'forward',
  /** 工作日历：提前期按工作日推算 */
  use_work_calendar: true,
  /** 计划时间栏（天）：栏内新计划自动确认；0=关闭 */
  planning_fence_days: 7,
}


/** 净需求模式下的供需净算默认（与 PARAM_DEFAULTS 一致） */
const NETTING_DEFAULTS_FOR_NET: Pick<
  Record<string, any>,
  'include_safety_stock' | 'include_in_transit' | 'include_reserved'
> = {
  include_safety_stock: true,
  include_in_transit: true,
  include_reserved: true,
}

/** 毛需求模式：建议量不按净缺口，供需净算三项关闭（与隐藏 UI 一致） */
export const NETTING_WHEN_GROSS: Pick<
  Record<string, any>,
  'include_safety_stock' | 'include_in_transit' | 'include_reserved'
> = {
  include_safety_stock: false,
  include_in_transit: false,
  include_reserved: false,
}

export function mergeComputationParamsForSuggestionBasis(
  prev: Record<string, any>,
  basis: 'net' | 'gross'
): Record<string, any> {
  if (basis === 'gross') {
    return { ...prev, mrp_suggestion_basis: 'gross', ...NETTING_WHEN_GROSS }
  }
  return { ...prev, mrp_suggestion_basis: 'net', ...NETTING_DEFAULTS_FOR_NET }
}


/** 库存参数表单（新建计算/执行计算；无 Collapse，双栏） */
export const InventoryParamsForm: React.FC<{
  value?: Record<string, any>
  onChange?: (v: Record<string, any>) => void
  bomMultiVersionAllowed?: boolean
  materials?: MaterialInfo[]
  normalWarehouseIds?: number[]
  warehouseOptions?: { label: string; value: number }[]
  /** 下推/新建 MRP 参数窗：四栏并展开全部参数 */
  expandedFourColumn?: boolean
}> = ({
  value,
  onChange,
  bomMultiVersionAllowed = false,
  materials = [],
  normalWarehouseIds = [],
  warehouseOptions = [],
  expandedFourColumn = false,
}) => {
  const { t } = useTranslation()
  const { token } = theme.useToken()
  const params = { ...PARAM_DEFAULTS, ...value }
  const handleChange = (key: string, val: any) => {
    onChange?.({ ...params, [key]: val })
  }
  const handleMaterialVersionChange = (materialId: number, version: string) => {
    const next = { ...(params.material_bom_versions || {}) }
    if (version) {
      next[materialId] = version
    } else {
      delete next[materialId]
    }
    handleChange('material_bom_versions', next)
  }
  const materialBomVersions = params.material_bom_versions || {}

  React.useEffect(() => {
    if (!onChange || !normalWarehouseIds.length) return
    const v = value || {}
    if (v && Object.prototype.hasOwnProperty.call(v, 'warehouse_ids')) return
    onChange({ ...params, warehouse_ids: [...normalWarehouseIds] })
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 仅在首次缺少 warehouse_ids 时补默认普通仓
  }, [normalWarehouseIds.join(',')])

  const whValue = Array.isArray(params.warehouse_ids) ? params.warehouse_ids : normalWarehouseIds
  const useGrossSuggestion = params.mrp_suggestion_basis === 'gross'

  const sectionBox: React.CSSProperties = {
    background: token.colorFillAlter,
    border: `1px solid ${token.colorBorderSecondary}`,
    borderRadius: token.borderRadiusLG,
    padding: token.paddingMD,
    height: '100%',
  }

  const fieldLabel = (text: string) => (
    <Typography.Text style={{ display: 'block', marginBottom: token.marginXXS }}>{text}</Typography.Text>
  )

  const switchRow = (label: string, key: string, checked: boolean, nowrap = false) => (
    <div
      style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: nowrap ? token.marginXS : token.marginSM,
        minHeight: 32,
      }}
    >
      <Typography.Text
        style={{
          flex: 1,
          minWidth: 0,
          fontSize: nowrap ? token.fontSizeSM : undefined,
          whiteSpace: nowrap ? 'nowrap' : undefined,
        }}
      >
        {label}
      </Typography.Text>
      <Switch checked={checked} onChange={c => handleChange(key, c)} />
    </div>
  )

  const bomByMaterialTable = bomMultiVersionAllowed && materials.length > 0 && (
    <>
      <div
        style={{
          display: 'flex',
          alignItems: 'flex-end',
          justifyContent: 'space-between',
          gap: token.marginSM,
          flexWrap: 'wrap',
          marginTop: token.marginMD,
          marginBottom: token.marginSM,
        }}
      >
        <Typography.Title level={5} style={{ margin: 0 }}>
          {t('app.kuaizhizao.demandComputation.paramsBomByMaterial')}
        </Typography.Title>
        <Typography.Text type="secondary" style={{ fontSize: token.fontSizeSM }}>
          {t('app.kuaizhizao.demandComputation.paramsBomByMaterialHint')}
        </Typography.Text>
      </div>
      <div style={{ overflowX: 'auto' }}>
        <Table
          size="small"
          dataSource={materials}
          rowKey="material_id"
          pagination={false}
          scroll={{ x: 'max-content' }}
          columns={[
            {
              title: t('app.kuaizhizao.demandComputation.colMaterial'),
              key: 'material',
              width: 220,
              render: (_: unknown, record: MaterialInfo) => (
                <MaterialStackedCell
                  material_name={record.material_name}
                  material_code={record.material_code}
                />
              ),
            },
            {
              title: t('app.kuaizhizao.demandComputation.colBomVersion'),
              dataIndex: 'material_id',
              render: (materialId: number, record: MaterialInfo) => {
                const versions = record.bomVersions || []
                const currentVal = materialBomVersions[materialId] ?? ''
                if (versions.length > 1) {
                  return (
                    <Select
                      placeholder={t('app.kuaizhizao.demandComputation.placeholderSelectVersion')}
                      value={currentVal || undefined}
                      onChange={v => handleMaterialVersionChange(materialId, v || '')}
                      allowClear
                      style={{ width: 140 }}
                      options={versions.map(v => ({
                        value: v.version,
                        label: v.isDefault ? `${v.version}${t('app.kuaizhizao.demandComputation.bomVersionDefault')}` : v.version,
                      }))}
                    />
                  )
                }
                return (
                  <Input
                    placeholder={t('app.kuaizhizao.demandComputation.placeholderBomVersionExample')}
                    value={currentVal}
                    onChange={e =>
                      handleMaterialVersionChange(materialId, e.target.value?.trim() || '')
                    }
                    allowClear
                    style={{ width: 120 }}
                  />
                )
              },
            },
          ]}
        />
      </div>
    </>
  )

  if (expandedFourColumn) {
    const expandedCol = { xs: 24, sm: 12, xl: 6 } as const
    const workCalendarLabel = t('app.kuaizhizao.performance.workCalendar.pageTitle')
    const bomExpandLevelLabel = t('app.kuaizhizao.demandComputation.paramsBomExpandLevel')
    return (
      <div>
        <Row gutter={[16, 16]}>
          {!useGrossSuggestion ? (
            <>
              <Col {...expandedCol}>
                {switchRow(t('app.kuaizhizao.demandComputation.paramsIncludeSafetyStock'), 'include_safety_stock', params.include_safety_stock !== false, true)}
              </Col>
              <Col {...expandedCol}>
                {switchRow(t('app.kuaizhizao.demandComputation.paramsIncludeInTransit'), 'include_in_transit', params.include_in_transit === true, true)}
              </Col>
              <Col {...expandedCol}>
                {switchRow(t('app.kuaizhizao.demandComputation.paramsIncludeReserved'), 'include_reserved', params.include_reserved === true, true)}
              </Col>
            </>
          ) : (
            <Col xs={24} sm={12} xl={12}>
              <Typography.Text type="secondary" style={{ fontSize: token.fontSizeSM }}>
                {t('app.kuaizhizao.demandComputation.paramsGrossHint')}
              </Typography.Text>
            </Col>
          )}
          <Col {...expandedCol}>
            {switchRow(t('app.kuaizhizao.demandComputation.paramsApplyLotSizing'), 'apply_lot_sizing', params.apply_lot_sizing !== false, true)}
          </Col>
          <Col {...expandedCol}>
            {switchRow(workCalendarLabel, 'use_work_calendar', params.use_work_calendar !== false, true)}
          </Col>
        </Row>
        <Row gutter={[16, 16]} style={{ marginTop: token.marginMD }}>
          <Col {...expandedCol}>
            {fieldLabel(t('app.kuaizhizao.demandComputation.paramsScheduleDirection'))}
            <ThemedSegmented
              block
              value={params.schedule_direction === 'forward' ? 'forward' : 'backward'}
              options={getScheduleDirectionSegmentedOptions(t)}
              onChange={v =>
                handleChange('schedule_direction', v === 'forward' ? 'forward' : 'backward')
              }
            />
            <Typography.Text
              type="secondary"
              style={{ display: 'block', marginTop: token.marginXXS, fontSize: token.fontSizeSM }}
            >
              {params.schedule_direction === 'forward'
                ? t('app.kuaizhizao.demandComputation.scheduleDirectionForwardHint')
                : t('app.kuaizhizao.demandComputation.scheduleDirectionBackwardHint')}
            </Typography.Text>
          </Col>
        </Row>
        <Row gutter={[16, 16]} style={{ marginTop: token.marginMD }}>
          <Col {...expandedCol}>
            {fieldLabel(t('app.kuaizhizao.demandComputation.paramsScheduleBufferDays'))}
            <InputNumber
              min={0}
              max={365}
              style={{ width: '100%' }}
              placeholder={t('app.kuaizhizao.demandComputation.placeholderScheduleBuffer')}
              value={params.schedule_buffer_days ?? 0}
              onChange={v => handleChange('schedule_buffer_days', v === null ? 0 : v)}
            />
          </Col>
          <Col {...expandedCol}>
            {fieldLabel(t('app.kuaizhizao.demandComputation.paramsPlanningFenceDays'))}
            <InputNumber
              min={0}
              max={365}
              style={{ width: '100%' }}
              placeholder={t('app.kuaizhizao.demandComputation.placeholderPlanningFenceDays')}
              value={params.planning_fence_days ?? 7}
              onChange={v => handleChange('planning_fence_days', v === null ? 7 : v)}
            />
          </Col>
          <Col {...expandedCol}>
            {fieldLabel(t('app.kuaizhizao.demandComputation.paramsPlanningHorizon'))}
            <InputNumber
              min={1}
              max={3650}
              style={{ width: '100%' }}
              placeholder={t('app.kuaizhizao.demandComputation.placeholderPlanningHorizon')}
              value={params.planning_horizon}
              onChange={v => handleChange('planning_horizon', v === null ? undefined : v)}
            />
          </Col>
          <Col {...expandedCol}>
            {fieldLabel(bomExpandLevelLabel)}
            <InputNumber
              min={1}
              max={100}
              style={{ width: '100%' }}
              value={params.bom_expand_level ?? 10}
              onChange={v => handleChange('bom_expand_level', v === null ? 10 : v)}
            />
          </Col>
        </Row>
        <Row gutter={[16, 16]} style={{ marginTop: token.marginMD }}>
          <Col {...expandedCol}>
            {fieldLabel(t('app.kuaizhizao.demandComputation.paramsOutsourceLeadTime'))}
            <InputNumber
              min={0}
              max={3650}
              style={{ width: '100%' }}
              placeholder={t('app.kuaizhizao.demandComputation.placeholderOutsourceLeadTime')}
              value={params.outsource_lead_time_days ?? undefined}
              onChange={v => handleChange('outsource_lead_time_days', v === null ? undefined : v)}
            />
          </Col>
        </Row>
        <Row gutter={[16, 16]} style={{ marginTop: token.marginMD }}>
          <Col span={24}>
            <div style={sectionBox}>
              <Typography.Title level={5} style={{ marginTop: 0, marginBottom: token.marginSM }}>
                {t('app.kuaizhizao.demandComputation.paramsWarehouses')}
              </Typography.Title>
              <div style={{ display: 'flex', flexDirection: 'column', gap: token.marginSM }}>
                <Select
                  mode="multiple"
                  allowClear
                  placeholder={t('app.kuaizhizao.demandComputation.placeholderWarehouses')}
                  style={{ width: '100%' }}
                  options={warehouseOptions}
                  value={whValue}
                  onChange={ids => handleChange('warehouse_ids', Array.isArray(ids) ? ids : [])}
                />
                {bomMultiVersionAllowed && materials.length === 0 && (
                  <div>
                    {fieldLabel(t('app.kuaizhizao.demandComputation.paramsGlobalBomVersion'))}
                    <Input
                      placeholder={t('app.kuaizhizao.demandComputation.placeholderGlobalBomVersion')}
                      value={params.bom_version ?? ''}
                      onChange={e => handleChange('bom_version', e.target.value || undefined)}
                      allowClear
                    />
                  </div>
                )}
              </div>
              {bomByMaterialTable}
            </div>
          </Col>
        </Row>
      </div>
    )
  }

  return (
    <div>
      <Row gutter={[16, 16]} align="stretch">
        <Col xs={24} md={12}>
          <div style={sectionBox}>
            <Typography.Title level={5} style={{ marginTop: 0, marginBottom: token.marginSM }}>
              {useGrossSuggestion ? t('app.kuaizhizao.demandComputation.paramsSuggestionRules') : t('app.kuaizhizao.demandComputation.paramsSupplyNetting')}
            </Typography.Title>
            {!useGrossSuggestion ? (
              <div style={{ display: 'grid', gap: token.marginXS }}>
                {switchRow(t('app.kuaizhizao.demandComputation.paramsIncludeSafetyStock'), 'include_safety_stock', params.include_safety_stock !== false)}
                {switchRow(t('app.kuaizhizao.demandComputation.paramsIncludeInTransit'), 'include_in_transit', params.include_in_transit === true)}
                {switchRow(t('app.kuaizhizao.demandComputation.paramsIncludeReserved'), 'include_reserved', params.include_reserved === true)}
              </div>
            ) : (
              <Typography.Paragraph
                type="secondary"
                style={{ marginBottom: token.marginSM, marginTop: 0, fontSize: token.fontSizeSM }}
              >
                {t('app.kuaizhizao.demandComputation.paramsGrossHint')}
              </Typography.Paragraph>
            )}
            <div style={{ display: 'grid', gap: token.marginXS }}>
              {switchRow(t('app.kuaizhizao.demandComputation.paramsApplyLotSizing'), 'apply_lot_sizing', params.apply_lot_sizing !== false)}
            </div>
          </div>
        </Col>
        <Col xs={24} md={12}>
          <div style={sectionBox}>
            <Typography.Title level={5} style={{ marginTop: 0, marginBottom: token.marginSM }}>
              {t('app.kuaizhizao.demandComputation.paramsTimeWindow')}
            </Typography.Title>
            <Row gutter={[16, 16]}>
              <Col xs={24} sm={8}>
                {fieldLabel(t('app.kuaizhizao.demandComputation.paramsPlanningHorizon'))}
                <InputNumber
                  min={1}
                  max={3650}
                  style={{ width: '100%' }}
                  placeholder={t('app.kuaizhizao.demandComputation.placeholderPlanningHorizon')}
                  value={params.planning_horizon}
                  onChange={v => handleChange('planning_horizon', v === null ? undefined : v)}
                />
              </Col>
              <Col xs={24} sm={8}>
                {fieldLabel(t('app.kuaizhizao.demandComputation.paramsScheduleBufferDays'))}
                <InputNumber
                  min={0}
                  max={365}
                  style={{ width: '100%' }}
                  placeholder={t('app.kuaizhizao.demandComputation.placeholderScheduleBuffer')}
                  value={params.schedule_buffer_days ?? 0}
                  onChange={v => handleChange('schedule_buffer_days', v === null ? 0 : v)}
                />
              </Col>
              <Col xs={24} sm={8}>
                {fieldLabel(t('app.kuaizhizao.demandComputation.paramsPlanningFenceDays'))}
                <InputNumber
                  min={0}
                  max={365}
                  style={{ width: '100%' }}
                  placeholder={t('app.kuaizhizao.demandComputation.placeholderPlanningFenceDays')}
                  value={params.planning_fence_days ?? 7}
                  onChange={v => handleChange('planning_fence_days', v === null ? 7 : v)}
                />
              </Col>
              <Col xs={24}>
                {fieldLabel(t('app.kuaizhizao.demandComputation.paramsScheduleDirection'))}
                <ThemedSegmented
                  block
                  value={params.schedule_direction === 'forward' ? 'forward' : 'backward'}
                  options={getScheduleDirectionSegmentedOptions(t)}
                  onChange={v =>
                    handleChange('schedule_direction', v === 'forward' ? 'forward' : 'backward')
                  }
                />
                <Typography.Text
                  type="secondary"
                  style={{ display: 'block', marginTop: token.marginXXS, fontSize: token.fontSizeSM }}
                >
                  {params.schedule_direction === 'forward'
                    ? t('app.kuaizhizao.demandComputation.scheduleDirectionForwardHint')
                    : t('app.kuaizhizao.demandComputation.scheduleDirectionBackwardHint')}
                </Typography.Text>
              </Col>
            </Row>
          </div>
        </Col>
        <Col xs={24}>
          <div style={sectionBox}>
            <Typography.Title level={5} style={{ marginTop: 0, marginBottom: token.marginSM }}>
              {t('app.kuaizhizao.demandComputation.paramsWarehouses')}
            </Typography.Title>
            <div style={{ display: 'flex', flexDirection: 'column', gap: token.marginSM }}>
              <Select
                mode="multiple"
                allowClear
                placeholder={t('app.kuaizhizao.demandComputation.placeholderWarehouses')}
                style={{ width: '100%' }}
                options={warehouseOptions}
                value={whValue}
                onChange={ids => handleChange('warehouse_ids', Array.isArray(ids) ? ids : [])}
              />
              {bomMultiVersionAllowed && materials.length === 0 && (
                <div>
                  {fieldLabel(t('app.kuaizhizao.demandComputation.paramsGlobalBomVersion'))}
                  <Input
                    placeholder={t('app.kuaizhizao.demandComputation.placeholderGlobalBomVersion')}
                    value={params.bom_version ?? ''}
                    onChange={e => handleChange('bom_version', e.target.value || undefined)}
                    allowClear
                  />
                </div>
              )}
            </div>
            {bomByMaterialTable}
          </div>
        </Col>
      </Row>
    </div>
  )
}



/** 按需求 ID 列表加载物料（含 BOM 版本），供参数窗按物料指定 BOM 版本 */
export async function loadMaterialInfosForDemandIds(demandIds: number[]): Promise<MaterialInfo[]> {
  const demands = await Promise.all(demandIds.map(id => getDemand(id, true)))
  const seen = new Set<number>()
  const materials: MaterialInfo[] = []
  for (const d of demands) {
    for (const item of d.items || []) {
      if (item.material_id && !seen.has(item.material_id)) {
        seen.add(item.material_id)
        materials.push({
          material_id: item.material_id,
          material_code: item.material_code || '',
          material_name: item.material_name || '',
        })
      }
    }
  }
  return Promise.all(
    materials.map(async m => {
      try {
        const boms = await bomApi.getByMaterial(m.material_id, undefined, true)
        const versionMap = new Map<string, boolean>()
        for (const b of boms) {
          if (b.version) versionMap.set(b.version, !!b.isDefault || !!versionMap.get(b.version))
        }
        const bomVersions: BomVersionOption[] = Array.from(versionMap.entries()).map(
          ([version, isDefault]) => ({ version, isDefault: !!isDefault })
        )
        return { ...m, bomVersions }
      } catch {
        return { ...m, bomVersions: [] }
      }
    })
  )
}

export interface MrpParamsSubmitPayload {
  computationParams: Record<string, any>
  notes?: string
  values: any
}

/**
 * MRP 运算参数窗（XL 四栏 expandedFourColumn）
 *
 * 新建计算与直接下推链路共用：点保存/确认后才由调用方创建运算，取消不创建。
 * 仓库选项与 BOM 多版本配置在窗内自取（react-query 缓存共享），调用方只传物料与提交逻辑。
 */
export const MrpParamsModal: React.FC<{
  open: boolean
  onClose: () => void
  title: string
  materials?: MaterialInfo[]
  /** 额外字段（如新建计算的需求多选），渲染在参数之前 */
  children?: React.ReactNode
  initialNotes?: string
  loading?: boolean
  formRef?: React.MutableRefObject<any>
  onSubmit: (payload: MrpParamsSubmitPayload) => Promise<void> | void
}> = ({
  open,
  onClose,
  title,
  materials = [],
  children,
  initialNotes,
  loading = false,
  formRef,
  onSubmit,
}) => {
  const { t } = useTranslation()

  const { data: warehouseRows = [] } = useQuery({
    queryKey: ['warehouses', 'mrp-demand-computation'],
    queryFn: async () => {
      const r = await warehouseApi.list({ limit: 500, is_active: true })
      return r?.items ?? []
    },
  })
  const normalWarehouseIds = React.useMemo(
    () =>
      warehouseRows
        .filter((w: any) => (w.warehouseType || w.warehouse_type) === 'normal')
        .map((w: any) => Number(w.id))
        .filter((id: number) => !Number.isNaN(id)),
    [warehouseRows],
  )
  const warehouseSelectOptions = React.useMemo(
    () =>
      warehouseRows.map((w: any) => ({
        value: Number(w.id),
        label: `${w.code || ''} ${w.name || ''}`.trim() || String(w.id),
      })),
    [warehouseRows],
  )

  const { data: bizConfig } = useQuery({
    queryKey: ['businessConfig', 'mrp-params-modal'],
    queryFn: getBusinessConfig,
  })
  const bomMultiVersionAllowed = bizConfig?.parameters?.bom?.bom_multi_version_allowed !== false

  const innerFormRef = React.useRef<any>(null)
  const effectiveFormRef = formRef || innerFormRef

  /** 物料 BOM 版本加载完成后，预填各物料默认 BOM 版本 */
  React.useEffect(() => {
    if (!materials.length || !open) return
    const defaults: Record<number, string> = {}
    for (const m of materials) {
      const def = m.bomVersions?.find(v => v.isDefault)?.version ?? m.bomVersions?.[0]?.version
      if (def) defaults[m.material_id] = def
    }
    if (Object.keys(defaults).length === 0) return
    const current = effectiveFormRef.current?.getFieldValue('computation_params') || {}
    effectiveFormRef.current?.setFieldsValue({
      computation_params: { ...current, material_bom_versions: { ...defaults, ...(current.material_bom_versions || {}) } },
    })
  }, [materials, open])

  return (
    <FormModalTemplate
      title={title}
      open={open}
      onClose={onClose}
      width={MODAL_CONFIG.XL}
      loading={loading}
      formRef={effectiveFormRef}
      initialValues={{
        computation_params: {
          ...PARAM_DEFAULTS,
          material_bom_versions: {},
        },
        notes: initialNotes,
      }}
      onFinish={async (values: any) => {
        const params = values.computation_params || {}
        const materialBomVersions = params.material_bom_versions || {}
        const filteredMaterialBomVersions = Object.fromEntries(
          Object.entries(materialBomVersions).filter(([, v]) => v != null && String(v).trim() !== '')
        )
        const computationParams = { ...params }
        if (Object.keys(filteredMaterialBomVersions).length > 0) {
          computationParams.material_bom_versions = filteredMaterialBomVersions
        } else {
          delete computationParams.material_bom_versions
        }
        if (materials.length > 0) {
          delete computationParams.bom_version
        }
        if (!Array.isArray(computationParams.warehouse_ids)) {
          computationParams.warehouse_ids = [...normalWarehouseIds]
        } else {
          computationParams.warehouse_ids = computationParams.warehouse_ids
            .map((id: unknown) => Number(id))
            .filter((id: number) => Number.isFinite(id) && id > 0)
        }
        await onSubmit({
          computationParams,
          notes: values.notes,
          values,
        })
      }}
    >
      {children}
      <ProForm.Item
        name="computation_params"
        label={
          <Space align="center" wrap size={8}>
            <span>{t('app.kuaizhizao.demandComputation.paramsTitle')}</span>
            <ProFormDependency name={['computation_params']}>
              {({ computation_params: cp }) => {
                const cur = cp || {}
                const segVal = cur.mrp_suggestion_basis === 'gross' ? 'gross' : 'net'
                return (
                  <ThemedSegmented
                    size="small"
                    options={getMrpSuggestionSegmentedOptions(t)}
                    value={segVal}
                    onChange={val =>
                      effectiveFormRef.current?.setFieldsValue({
                        computation_params: mergeComputationParamsForSuggestionBasis(
                          cur,
                          val as 'net' | 'gross'
                        ),
                      })
                    }
                  />
                )
              }}
            </ProFormDependency>
          </Space>
        }
      >
        <InventoryParamsForm
          bomMultiVersionAllowed={bomMultiVersionAllowed}
          materials={materials}
          normalWarehouseIds={normalWarehouseIds}
          warehouseOptions={warehouseSelectOptions}
          expandedFourColumn
        />
      </ProForm.Item>
      <ProFormTextArea name="notes" label={t('common.remark')} placeholder={t('app.kuaizhizao.demandComputation.notesPlaceholder')} />
    </FormModalTemplate>
  )
}

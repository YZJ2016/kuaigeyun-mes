/**
 * 物料详情独立页签（spec 387 + 390）。
 *
 * - 顶栏：返回 + 物料名称 + 编辑。
 * - 左栏：基本信息页签分「基本信息 / 规格与属性 / 物料来源」三段,
 *   另有多单位、编号映射、质检选项、默认值设置四个页签；
 *   下方沿用原抽屉的属性 SKU、关联图纸、自定义字段区块。
 * - 右栏顶部：物料二维码。
 */

import React, { useEffect, useMemo, useState } from 'react';
import {
  App,
  Button,
  Descriptions,
  Result,
  Skeleton,
  Space,
  Spin,
  Table,
  Tabs,
  Tag,
  Typography,
} from 'antd';
import { ArrowLeftOutlined } from '@ant-design/icons';
import { useTranslation } from 'react-i18next';
import type { ProDescriptionsItemProps } from '@ant-design/pro-components';
import {
  DocumentDetailPageLayout,
  DetailDrawerSection,
  detailDrawerDescriptionItems,
} from '../../../../components/layout-templates';
import { DOCUMENT_DETAIL_PAGE_TITLE_STYLE } from '../../../../components/layout-templates/constants';
import {
  CustomFieldsDetailSection,
  hasCustomFieldsDetailContent,
} from '../../../../components/custom-fields';
import type { CustomField } from '../../../../services/customField';
import { useDetailDrawerFeatures } from '../../../../hooks/useDetailDrawerFeatures';
import { buildDetailDrawerEditExtra } from '../../../kuaizhizao/pages/equipment-management/shared/equipmentMasterDataDetail';
import {
  alignDescriptionColumns,
  MASTER_DATA_DETAIL_BASIC_FIELD_RANK,
} from '../../../kuaizhizao/pages/sales-management/shared/documentFieldAlignment';
import { rowActionKind } from '../../../../components/uni-action';
import { QRCodeGenerator } from '../../../../components/qrcode';
import { getApiErrorMessage } from '../../../../utils/errorHandler';
import { customerApi, supplierApi, unwrapSupplyPagedList } from '../../services/supply-chain';
import { materialCodeMappingApi } from '../../services/material';
import { operationApi } from '../../services/process';
import { inspectionPlanApi, unwrapInspectionPlanList } from '../../../kuaizhizao/services/quality-execution';
import type { EngineeringDrawing } from '../../services/drawing';
import type { Customer, Supplier } from '../../types/supply-chain';
import type { Operation } from '../../types/process';
import type {
  Material,
  MaterialCodeAlias,
  MaterialCodeMapping,
  MaterialDefaults,
  MaterialUnits,
} from '../../types/material';
import {
  getMaterialSourceTypeLabel,
  normalizeMaterialSourceType,
} from '../../utils/materialSourceType';
import { translateMaterialInventoryCategory } from '../../utils/materialInventoryCategory';
import { normalizeStagesInput, MATERIAL_STAGE_KEYS } from '../../components/InspectionStagesEditor';
import { MaterialVariantSkusPanel } from '../../components/MaterialVariantSkusPanel';
import { GroupAssignmentRelationPanel } from '../../components/GroupAssignmentRelationPanel';

/** 「基本信息」段字段（其余列归「规格与属性」，物料来源单列一段） */
const BASIC_SECTION_KEYS = new Set([
  'mainCode',
  'name',
  'groupId',
  'baseUnit',
  'inventoryUnit',
  'inventoryCategory',
  'barcode',
  'description',
  'isActive',
  'createdAt',
  'updatedAt',
]);

/** 「物料来源」段：由 basicColumns 拿走 processRouteName，再补 sourceConfig 只读字段 */
const SOURCE_SECTION_KEYS = new Set(['processRouteName']);

const STAGE_LABEL_KEYS: Record<string, string> = {
  iqc: 'app.master-data.materialForm.inspectionStageIqc',
  osqc: 'app.master-data.materialForm.inspectionStageOsqc',
  fqc: 'app.master-data.materialForm.inspectionStageFqc',
  oqc: 'app.master-data.materialForm.inspectionStageOqc',
};

const DEPT_CODE_TYPE_LABEL_KEYS: Record<string, string> = {
  SALE: 'app.master-data.codeMapping.sale',
  DES: 'app.master-data.codeMapping.des',
  PUR: 'app.master-data.codeMapping.pur',
  WH: 'app.master-data.codeMapping.wh',
  PROD: 'app.master-data.codeMapping.prod',
};

const INSPECTION_MODE_LABEL_KEYS: Record<string, string> = {
  none: 'app.master-data.materialForm.inspectionModeNone',
  simple: 'app.master-data.materialForm.inspectionModeSimple',
  plan: 'app.master-data.materialForm.inspectionModePlan',
};

const OVER_REPORT_MODE_LABEL_KEYS: Record<string, string> = {
  none: 'field.operation.overReportModeNone',
  fixed: 'field.operation.overReportModeFixed',
  percent: 'field.operation.overReportModePercent',
};

const PRICE_TYPE_LABEL: Record<string, string> = {
  tax_inclusive: 'app.kuaizhizao.salesOrder.taxInclusive',
  tax_exclusive: 'app.kuaizhizao.salesOrder.taxExclusive',
};

const MATERIAL_PROVIDED_BY_LABEL_KEYS: Record<string, string> = {
  enterprise: 'app.master-data.source.enterpriseProvide',
  supplier: 'app.master-data.source.supplierProvide',
};

const MANUFACTURING_MODE_LABEL_KEYS: Record<string, string> = {
  fabrication: 'app.master-data.materialForm.manufacturingFabrication',
  assembly: 'app.master-data.materialForm.manufacturingAssembly',
};

/** 从物料上取物料来源多选值（sourceTypes / source_types / sourceConfig.source_types / 单值兜底） */
function resolveMaterialSourceTypes(material: Material): string[] {
  const cfg = (material.sourceConfig ?? (material as any).source_config ?? {}) as Record<string, any>;
  const raw =
    material.sourceTypes ??
    (material as any).source_types ??
    cfg.source_types ??
    cfg.sourceTypes ??
    material.sourceType ??
    (material as any).source_type;
  const arr = Array.isArray(raw) ? raw : raw != null && raw !== '' ? [raw] : [];
  return arr.map((v) => normalizeMaterialSourceType(String(v))).filter(Boolean);
}

function cfgValue(cfg: Record<string, any>, key: string): any {
  return cfg[key] ?? cfg[key.replace(/_([a-z])/g, (_, c) => c.toUpperCase())];
}

function defaultsValue(defaults: Record<string, any>, key: string): any {
  const camel = key.replace(/_([a-z])/g, (_, c) => c.toUpperCase());
  return defaults[key] ?? defaults[camel];
}

export interface MaterialDetailPageProps {
  material: Material | null;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
  onBack: () => void;
  onEdit: (material: Material) => void;
  /** 基本信息字段列（沿用原详情抽屉顺序；本组件内按三段拆分） */
  basicColumns: ProDescriptionsItemProps<Material>[];
  getMaterialGroupName: (groupId?: number) => string;
  customFields: CustomField[];
  customFieldValues: Record<string, any>;
  linkedDrawings: EngineeringDrawing[];
  linkedDrawingsLoading: boolean;
  canRead: boolean;
  canReadDrawings: boolean;
  /** 属性 SKU 面板变更后刷新列表 */
  onSkuRefresh: () => void;
}

export const MaterialDetailPage: React.FC<MaterialDetailPageProps> = ({
  material,
  loading,
  error,
  onRetry,
  onBack,
  onEdit,
  basicColumns,
  getMaterialGroupName,
  customFields,
  customFieldValues,
  linkedDrawings,
  linkedDrawingsLoading,
  canRead,
  canReadDrawings,
  onSkuRefresh,
}) => {
  const { t } = useTranslation();
  const { message: messageApi } = App.useApp();
  const { basicUpdatedAtEnabled, timeFieldHidden } = useDetailDrawerFeatures();

  // 编号映射关联（客户/供应商名称）与外部系统编号、委外工序名、检验方案名：按需懒加载
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [operations, setOperations] = useState<Operation[]>([]);
  const [planLabelById, setPlanLabelById] = useState<Record<number, string>>({});
  const [externalCodes, setExternalCodes] = useState<MaterialCodeMapping[]>([]);
  const [externalCodesLoading, setExternalCodesLoading] = useState(false);

  const aliases: MaterialCodeAlias[] = useMemo(
    () => (material?.codeAliases ?? (material as any)?.code_aliases ?? []) as MaterialCodeAlias[],
    [material],
  );
  const needsPartnerLookup = useMemo(
    () =>
      aliases.some(
        (a) =>
          a.externalEntityType === 'customer' ||
          a.externalEntityType === 'supplier' ||
          (a as any).external_entity_type === 'customer' ||
          (a as any).external_entity_type === 'supplier',
      ),
    [aliases],
  );
  const sourceCfg = useMemo(
    () =>
      ((material?.sourceConfig ?? (material as any)?.source_config ?? {}) ||
        {}) as Record<string, any>,
    [material],
  );
  const sourceTypes = useMemo(
    () => (material ? resolveMaterialSourceTypes(material) : []),
    [material],
  );
  const needsOperationLookup = Boolean(cfgValue(sourceCfg, 'outsource_operation'));
  const stages = useMemo(
    () => normalizeStagesInput((material as any)?.inspectionStages ?? (material as any)?.inspection_stages),
    [material],
  );
  const needsPlanLookup = useMemo(
    () =>
      MATERIAL_STAGE_KEYS.some((k) => (stages as any)?.[k]?.mode === 'plan' && (stages as any)?.[k]?.planId),
    [stages],
  );

  useEffect(() => {
    if (!material || !needsPartnerLookup) return;
    let cancelled = false;
    void Promise.allSettled([
      customerApi.list({ limit: 1000, isActive: true }),
      supplierApi.list({ limit: 1000, isActive: true }),
    ]).then(([custRes, suppRes]) => {
      if (cancelled) return;
      if (custRes.status === 'fulfilled') setCustomers(unwrapSupplyPagedList(custRes.value));
      if (suppRes.status === 'fulfilled') setSuppliers(unwrapSupplyPagedList(suppRes.value));
    });
    return () => {
      cancelled = true;
    };
  }, [material, needsPartnerLookup]);

  useEffect(() => {
    if (!material || !needsOperationLookup) return;
    let cancelled = false;
    operationApi
      .list({ limit: 1000 })
      .then((res) => {
        if (!cancelled) setOperations(res.data ?? []);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [material, needsOperationLookup]);

  useEffect(() => {
    if (!material || !needsPlanLookup) return;
    let cancelled = false;
    inspectionPlanApi
      .list({ limit: 500 })
      .then((res) => {
        if (cancelled) return;
        const map: Record<number, string> = {};
        for (const p of unwrapInspectionPlanList(res) as Array<Record<string, any>>) {
          const id = Number(p.id);
          if (!Number.isFinite(id)) continue;
          map[id] =
            `${p.plan_code || p.planCode || ''} ${p.plan_name || p.planName || ''}`.trim() ||
            String(id);
        }
        setPlanLabelById(map);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [material, needsPlanLookup]);

  useEffect(() => {
    if (!material?.uuid) return;
    let cancelled = false;
    setExternalCodesLoading(true);
    materialCodeMappingApi
      .list({ materialUuid: material.uuid, page: 1, pageSize: 1000 })
      .then((res) => {
        if (!cancelled) setExternalCodes(res.items ?? []);
      })
      .catch((err) => {
        if (!cancelled) {
          messageApi.error(getApiErrorMessage(err, t('app.master-data.codeMapping.noMapping')));
        }
      })
      .finally(() => {
        if (!cancelled) setExternalCodesLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [material?.uuid, messageApi, t]);

  // 基本信息三段拆分
  const { basicItems, specItems, sourceColumns } = useMemo(() => {
    const aligned = alignDescriptionColumns(
      basicColumns as ProDescriptionsItemProps<Record<string, unknown>>[],
      MASTER_DATA_DETAIL_BASIC_FIELD_RANK,
    );
    const basics: ProDescriptionsItemProps<Record<string, unknown>>[] = [];
    const specs: ProDescriptionsItemProps<Record<string, unknown>>[] = [];
    const sources: ProDescriptionsItemProps<Record<string, unknown>>[] = [];
    for (const col of aligned) {
      const key = String((col as any).dataIndex ?? (col as any).key ?? '');
      if (SOURCE_SECTION_KEYS.has(key)) sources.push(col);
      else if (BASIC_SECTION_KEYS.has(key)) basics.push(col);
      else specs.push(col);
    }
    return { basicItems: basics, specItems: specs, sourceColumns: sources };
  }, [basicColumns]);

  /** 物料来源段：sourceType 标签 + 各来源类型已配置的参数字段 */
  const sourceItems = useMemo<ProDescriptionsItemProps<Material>[]>(() => {
    const items: ProDescriptionsItemProps<Material>[] = [
      {
        title: t('app.master-data.materialForm.sourceTypeLabel'),
        key: 'sourceTypes',
        render: () =>
          sourceTypes.length
            ? sourceTypes.map((st) => getMaterialSourceTypeLabel(st, t)).join('、')
            : '-',
      },
      ...sourceColumns.map(
        (col) => col as unknown as ProDescriptionsItemProps<Material>,
      ),
    ];
    const push = (titleKey: string, value: React.ReactNode) => {
      items.push({ title: t(titleKey), key: titleKey, render: () => value ?? '-' });
    };
    const num = (v: any) => (v != null && v !== '' ? String(v) : null);
    if (sourceTypes.includes('Make')) {
      const mode = cfgValue(sourceCfg, 'manufacturing_mode');
      push(
        'app.master-data.materialForm.manufacturingMode',
        mode ? t(MANUFACTURING_MODE_LABEL_KEYS[mode] ?? '', { defaultValue: String(mode) }) : '-',
      );
      push('app.master-data.source.productionLeadTime', num(cfgValue(sourceCfg, 'production_lead_time')));
      push('app.master-data.source.minProductionBatch', num(cfgValue(sourceCfg, 'min_production_batch')));
    }
    if (sourceTypes.includes('Buy')) {
      push(
        'app.master-data.source.defaultSupplier',
        cfgValue(sourceCfg, 'default_supplier_name') ??
          (cfgValue(sourceCfg, 'default_supplier_id') != null
            ? String(cfgValue(sourceCfg, 'default_supplier_id'))
            : '-'),
      );
      push('app.master-data.source.purchaseLeadTime', num(cfgValue(sourceCfg, 'purchase_lead_time')));
      push('app.master-data.source.minPurchaseBatch', num(cfgValue(sourceCfg, 'min_purchase_batch')));
      push('app.master-data.source.purchasePrice', num(cfgValue(sourceCfg, 'purchase_price')));
    }
    if (sourceTypes.includes('Outsource')) {
      const opUuid = cfgValue(sourceCfg, 'outsource_operation');
      const op = operations.find((o) => o.uuid === opUuid);
      push(
        'app.master-data.source.outsourceSupplier',
        cfgValue(sourceCfg, 'outsource_supplier_name') ??
          (cfgValue(sourceCfg, 'outsource_supplier_id') != null
            ? String(cfgValue(sourceCfg, 'outsource_supplier_id'))
            : '-'),
      );
      push(
        'app.master-data.source.outsourceOperation',
        op ? `${op.code} - ${op.name}` : opUuid || '-',
      );
      push('app.master-data.source.outsourceLeadTime', num(cfgValue(sourceCfg, 'outsource_lead_time')));
      push('app.master-data.source.minOutsourceBatch', num(cfgValue(sourceCfg, 'min_outsource_batch')));
      push('app.master-data.source.outsourcePrice', num(cfgValue(sourceCfg, 'outsource_price')));
      const providedBy = cfgValue(sourceCfg, 'material_provided_by');
      push(
        'app.master-data.source.materialProvidedBy',
        providedBy
          ? t(MATERIAL_PROVIDED_BY_LABEL_KEYS[providedBy] ?? '', { defaultValue: String(providedBy) })
          : '-',
      );
    }
    return items;
  }, [t, sourceTypes, sourceColumns, sourceCfg, operations]);

  /** 多单位页签 */
  const unitRows = useMemo(() => {
    const units: MaterialUnits | undefined = material?.units;
    return units?.units ?? [];
  }, [material]);

  /** 编号映射页签行 */
  const mappingRows = useMemo(() => {
    const rows: Array<{
      key: string;
      typeLabel: string;
      code: string;
      relation?: React.ReactNode;
      name?: string;
      description?: string;
      extra?: React.ReactNode;
    }> = [];
    aliases.forEach((alias, i) => {
      const codeType = (alias as any).codeType ?? (alias as any).code_type;
      const entityType = (alias as any).externalEntityType ?? (alias as any).external_entity_type;
      const entityId = (alias as any).externalEntityId ?? (alias as any).external_entity_id;
      if (codeType === 'CUSTOMER' || entityType === 'customer') {
        const cust = customers.find((c) => c.id === Number(entityId));
        rows.push({
          key: `cust-${i}`,
          typeLabel: t('app.master-data.codeMapping.customer'),
          code: alias.code,
          relation: cust ? `${cust.code} - ${cust.name}` : entityId != null ? String(entityId) : '-',
          name: (alias as any).name,
          description: alias.description,
        });
      } else if (codeType === 'SUPPLIER' || entityType === 'supplier') {
        const supp = suppliers.find((s) => s.id === Number(entityId));
        rows.push({
          key: `supp-${i}`,
          typeLabel: t('app.master-data.codeMapping.supplier'),
          code: alias.code,
          relation: supp ? `${supp.code} - ${supp.name}` : entityId != null ? String(entityId) : '-',
          name: (alias as any).name,
          description: alias.description,
        });
      } else if (codeType && DEPT_CODE_TYPE_LABEL_KEYS[codeType]) {
        rows.push({
          key: `dept-${i}`,
          typeLabel: t(DEPT_CODE_TYPE_LABEL_KEYS[codeType]),
          code: alias.code,
          relation: alias.department,
          name: (alias as any).name,
          description: alias.description,
        });
      } else {
        rows.push({
          key: `alias-${i}`,
          typeLabel: codeType || '-',
          code: alias.code,
          relation: alias.department,
          name: (alias as any).name,
          description: alias.description,
        });
      }
    });
    externalCodes.forEach((r) => {
      rows.push({
        key: `ext-${r.uuid}`,
        typeLabel: t('app.master-data.codeMapping.external'),
        code: r.externalCode,
        relation: r.externalSystem,
        name: r.internalCode,
        description: r.description,
        extra: (
          <Tag color={r.isActive ? 'success' : 'default'} variant="solid">
            {r.isActive ? t('common.enabled') : t('common.disabled')}
          </Tag>
        ),
      });
    });
    return rows;
  }, [aliases, externalCodes, customers, suppliers, t]);

  /** 质检选项页签 */
  const stageRows = useMemo(
    () =>
      MATERIAL_STAGE_KEYS.map((key) => {
        const policy = (stages as any)?.[key] ?? { mode: 'none' };
        const mode = policy.mode || 'none';
        const planId = policy.planId ?? policy.plan_id ?? null;
        return {
          key,
          stage: t(STAGE_LABEL_KEYS[key] ?? key),
          mode: t(INSPECTION_MODE_LABEL_KEYS[mode] ?? mode),
          plan:
            mode === 'plan'
              ? planId != null
                ? planLabelById[Number(planId)] ??
                  material?.defaultInspectionPlanName ??
                  String(planId)
                : '-'
              : '-',
        };
      }),
    [stages, planLabelById, material, t],
  );

  /** 默认值设置页签 */
  const defaults = useMemo(
    () => ((material?.defaults ?? {}) as MaterialDefaults & Record<string, any>),
    [material],
  );
  const dv = (key: string) => defaultsValue(defaults, key);
  const partnerNames = (list: any[], idKey: string, nameKey: string) =>
    Array.isArray(list)
      ? list
          .map((row) => row?.[nameKey] ?? row?.[nameKey.replace(/([A-Z])/g, '_$1').toLowerCase()])
          .filter(Boolean)
          .join('、')
      : '';
  const priceTypeLabel = (v: any) =>
    v ? t(PRICE_TYPE_LABEL[v] ?? '', { defaultValue: String(v) }) : '-';
  const salePriceMethodLabel = (v: any) =>
    v === 'market'
      ? t('app.master-data.defaults.salePriceMethodMarket')
      : v === 'tier'
        ? t('app.master-data.defaults.salePriceMethodTier')
        : v
          ? t('app.master-data.defaults.salePriceMethodFixed')
          : '-';
  const purchasePriceMethodLabel = (v: any) =>
    v === 'tier'
      ? t('app.master-data.defaults.purchasePriceMethodTier')
      : v
        ? t('app.master-data.defaults.purchasePriceMethodFixed')
        : '-';

  const defaultItems = (
    entries: Array<{ titleKey: string; value: React.ReactNode }>,
  ) =>
    entries.map(({ titleKey, value }) => ({
      key: titleKey,
      label: t(titleKey),
      children: value != null && value !== '' ? value : '-',
    }));

  const contentReady = Boolean(material);
  const showError = Boolean(error) && !contentReady && !loading;
  const showLoading = loading || (!contentReady && !showError);

  const materialUnitsNode = material ? (
    <>
      <Descriptions
        column={2}
        size="small"
        items={[
          {
            key: 'baseUnit',
            label: t('app.master-data.materials.baseUnit'),
            children: material.baseUnit ?? '-',
          },
          {
            key: 'inventoryUnit',
            label: t('app.master-data.materialForm.inventoryUnit'),
            children: material.inventoryUnit ?? (material as any).inventory_unit ?? '-',
          },
        ]}
        style={{ marginBottom: 16 }}
      />
      <Table
        size="small"
        rowKey={(r) => r.unit}
        pagination={false}
        locale={{ emptyText: t('common.noData') }}
        dataSource={unitRows}
        columns={[
          { title: t('app.master-data.materialForm.unitName'), dataIndex: 'unit' },
          {
            title: t('app.master-data.materialForm.conversionType'),
            key: 'conversionType',
            render: (_, r) =>
              r.conversionType === 'floating'
                ? t('app.master-data.materialForm.conversionTypeFloating')
                : t('app.master-data.materialForm.conversionTypeFixed'),
          },
          {
            title: t('app.master-data.materialForm.numerator'),
            key: 'numerator',
            render: (_, r) =>
              r.conversionType === 'floating' ? '-' : (r.numeratorInput ?? r.numerator ?? '-'),
          },
          {
            title: t('app.master-data.materialForm.denominator'),
            key: 'denominator',
            render: (_, r) =>
              r.conversionType === 'floating' ? '-' : (r.denominatorInput ?? r.denominator ?? '-'),
          },
        ]}
      />
    </>
  ) : null;

  const codeMappingNode = material ? (
    <Table
      size="small"
      rowKey="key"
      pagination={false}
      loading={externalCodesLoading}
      locale={{ emptyText: t('app.master-data.codeMapping.noMapping') }}
      dataSource={mappingRows}
      columns={[
        { title: t('app.master-data.codeMapping.mappingType'), dataIndex: 'typeLabel', width: 120 },
        { title: t('app.master-data.codeMapping.code'), dataIndex: 'code', width: 160 },
        { title: t('app.master-data.codeMapping.relation'), dataIndex: 'relation', ellipsis: true },
        { title: t('app.master-data.codeMapping.nameOptional'), dataIndex: 'name', ellipsis: true },
        { title: t('common.remark'), dataIndex: 'description', ellipsis: true },
        { title: t('app.master-data.codeMapping.extra'), dataIndex: 'extra', width: 80 },
      ]}
    />
  ) : null;

  const inspectionNode = material ? (
    <>
      <Table
        size="small"
        rowKey="key"
        pagination={false}
        dataSource={stageRows}
        columns={[
          {
            title: t('app.master-data.materialForm.inspectionStageColumn'),
            dataIndex: 'stage',
            width: 160,
          },
          {
            title: t('app.master-data.materialForm.inspectionMode'),
            dataIndex: 'mode',
            width: 220,
          },
          {
            title: t('app.master-data.operationSequence.inspectionPlan'),
            dataIndex: 'plan',
            ellipsis: true,
          },
        ]}
        style={{ marginBottom: 16 }}
      />
      <Descriptions
        column={2}
        size="small"
        items={[
          {
            key: 'overReportMode',
            label: t('field.operation.overReportMode'),
            children: t(
              OVER_REPORT_MODE_LABEL_KEYS[
                material.overReportMode ?? (material as any).over_report_mode ?? 'none'
              ] ?? 'field.operation.overReportModeNone',
            ),
          },
          ...(material.overReportMode === 'none' &&
          (material as any).over_report_mode !== 'fixed' &&
          (material as any).over_report_mode !== 'percent'
            ? []
            : [
                {
                  key: 'overReportValue',
                  label: t('field.operation.overReportValue'),
                  children: String(
                    material.overReportValue ?? (material as any).over_report_value ?? '-',
                  ),
                },
              ]),
        ]}
      />
    </>
  ) : null;

  const defaultsNode = material ? (
    <>
      <DetailDrawerSection title={t('app.master-data.defaults.finance')}>
        <Descriptions
          column={2}
          size="small"
          items={defaultItems([
            {
              titleKey: 'app.master-data.defaults.defaultTaxRate',
              value: dv('defaultTaxRate') != null ? `${dv('defaultTaxRate')}%` : null,
            },
            { titleKey: 'app.master-data.defaults.defaultAccount', value: dv('defaultAccount') },
          ])}
        />
      </DetailDrawerSection>
      <DetailDrawerSection title={t('app.master-data.defaults.sale')}>
        <Descriptions
          column={2}
          size="small"
          items={defaultItems([
            {
              titleKey: 'app.master-data.defaults.salePriceMethod',
              value: salePriceMethodLabel(dv('salePriceMethod')),
            },
            {
              titleKey: 'app.master-data.defaults.defaultSalePrice',
              value: dv('defaultSalePrice'),
            },
            {
              titleKey: 'app.master-data.defaults.defaultSalePriceType',
              value: priceTypeLabel(dv('defaultSalePriceType')),
            },
            ...(dv('salePriceMethod') === 'market'
              ? [
                  {
                    titleKey: 'app.master-data.defaults.marketBaseMaterial',
                    value: dv('marketBaseQuoteName') ?? dv('marketBaseQuoteCode'),
                  },
                  {
                    titleKey: 'app.master-data.defaults.marketFixedSalePrice',
                    value: dv('marketFixedSalePrice'),
                  },
                  {
                    titleKey: 'app.master-data.defaults.marketFloatFormula',
                    value: dv('marketFloatFormula'),
                  },
                ]
              : []),
            {
              titleKey: 'app.master-data.defaults.defaultCustomers',
              value: partnerNames(dv('defaultCustomers'), 'customerId', 'customerName'),
            },
            { titleKey: 'app.master-data.defaults.defaultSaleUnit', value: dv('defaultSaleUnit') },
          ])}
        />
        {Array.isArray(dv('saleTierPrices')) && dv('saleTierPrices').length ? (
          <Table
            size="small"
            rowKey={(_, i) => `sale-tier-${i}`}
            pagination={false}
            dataSource={dv('saleTierPrices')}
            columns={[
              {
                title: t('app.master-data.priceBook.tierMinQty'),
                dataIndex: 'minQuantity',
                width: 120,
                render: (_, r: any) => r.minQuantity ?? r.min_quantity ?? '-',
              },
              {
                title: t('app.master-data.priceBook.tierMaxQty'),
                dataIndex: 'maxQuantity',
                width: 120,
                render: (_, r: any) => r.maxQuantity ?? r.max_quantity ?? '∞',
              },
              {
                title: t('app.master-data.priceBook.tierUnitPrice'),
                dataIndex: 'unitPrice',
                render: (_, r: any) => r.unitPrice ?? r.unit_price ?? '-',
              },
            ]}
            style={{ marginTop: 8 }}
          />
        ) : null}
      </DetailDrawerSection>
      <DetailDrawerSection title={t('app.master-data.defaults.purchase')}>
        <Descriptions
          column={2}
          size="small"
          items={defaultItems([
            {
              titleKey: 'app.master-data.defaults.purchasePriceMethod',
              value: purchasePriceMethodLabel(dv('purchasePriceMethod')),
            },
            {
              titleKey: 'app.master-data.defaults.defaultPurchasePrice',
              value: dv('defaultPurchasePrice'),
            },
            {
              titleKey: 'app.master-data.defaults.defaultPurchasePriceType',
              value: priceTypeLabel(dv('defaultPurchasePriceType')),
            },
            {
              titleKey: 'app.master-data.defaults.defaultSuppliers',
              value: partnerNames(dv('defaultSuppliers'), 'supplierId', 'supplierName'),
            },
            {
              titleKey: 'app.master-data.defaults.defaultPurchaseLeadTime',
              value: dv('defaultPurchaseLeadTime'),
            },
            {
              titleKey: 'app.master-data.defaults.defaultPurchaseUnit',
              value: dv('defaultPurchaseUnit'),
            },
          ])}
        />
        {Array.isArray(dv('purchaseTierPrices')) && dv('purchaseTierPrices').length ? (
          <Table
            size="small"
            rowKey={(_, i) => `purchase-tier-${i}`}
            pagination={false}
            dataSource={dv('purchaseTierPrices')}
            columns={[
              {
                title: t('app.master-data.priceBook.tierMinQty'),
                dataIndex: 'minQuantity',
                width: 120,
                render: (_, r: any) => r.minQuantity ?? r.min_quantity ?? '-',
              },
              {
                title: t('app.master-data.priceBook.tierMaxQty'),
                dataIndex: 'maxQuantity',
                width: 120,
                render: (_, r: any) => r.maxQuantity ?? r.max_quantity ?? '∞',
              },
              {
                title: t('app.master-data.priceBook.tierUnitPrice'),
                dataIndex: 'unitPrice',
                render: (_, r: any) => r.unitPrice ?? r.unit_price ?? '-',
              },
            ]}
            style={{ marginTop: 8 }}
          />
        ) : null}
      </DetailDrawerSection>
      <DetailDrawerSection title={t('app.master-data.defaults.inventory')}>
        <Descriptions
          column={2}
          size="small"
          items={defaultItems([
            {
              titleKey: 'app.master-data.defaults.defaultWarehouses',
              value: partnerNames(dv('defaultWarehouses'), 'warehouseId', 'warehouseName'),
            },
            { titleKey: 'app.master-data.defaults.defaultLocation', value: dv('defaultLocation') },
            { titleKey: 'app.master-data.defaults.safetyStock', value: dv('safetyStock') },
            { titleKey: 'app.master-data.defaults.maxStock', value: dv('maxStock') },
            { titleKey: 'app.master-data.defaults.minStock', value: dv('minStock') },
            {
              titleKey: 'app.master-data.materialForm.overReceiptTolerancePct',
              value:
                material.overReceiptTolerancePct ??
                (material as any).over_receipt_tolerance_pct ??
                null,
            },
            {
              titleKey: 'app.master-data.materialForm.overIssueTolerancePct',
              value:
                (material as any).overIssueTolerancePct ??
                (material as any).over_issue_tolerance_pct ??
                null,
            },
          ])}
        />
      </DetailDrawerSection>
      <DetailDrawerSection title={t('app.master-data.defaults.production')} marginBottom={0}>
        <Descriptions
          column={2}
          size="small"
          items={defaultItems([
            {
              titleKey: 'app.master-data.source.defaultProcessRoute',
              value:
                material.processRouteName ??
                (material as any).process_route_name ??
                dv('defaultProcessRouteName'),
            },
            {
              titleKey: 'app.master-data.defaults.defaultProductionUnit',
              value: dv('defaultProductionUnit'),
            },
          ])}
        />
      </DetailDrawerSection>
    </>
  ) : null;

  const basicTabNode = material ? (
    <>
      <DetailDrawerSection title={t('app.master-data.materialForm.basicInfo')}>
        <Descriptions
          column={2}
          size="small"
          items={[
            ...detailDrawerDescriptionItems(basicItems, material as any, {
              showUpdatedAt: basicUpdatedAtEnabled,
              timeFieldHidden,
            }),
            {
              key: 'inventoryUnit',
              label: t('app.master-data.materialForm.inventoryUnit'),
              children:
                material.inventoryUnit ?? (material as any).inventory_unit ?? material.baseUnit ?? '-',
            },
            {
              key: 'inventoryCategory',
              label: t('app.master-data.materialForm.inventoryCategory.label'),
              children:
                translateMaterialInventoryCategory(
                  t,
                  material.inventoryCategory ?? (material as any).inventory_category,
                ) || '-',
            },
          ]}
        />
      </DetailDrawerSection>
      <DetailDrawerSection title={t('app.master-data.materials.detailSpecSection')}>
        <Descriptions
          column={2}
          size="small"
          items={detailDrawerDescriptionItems(specItems, material as any, {
            showUpdatedAt: basicUpdatedAtEnabled,
            timeFieldHidden,
          })}
        />
      </DetailDrawerSection>
      <DetailDrawerSection title={t('app.master-data.source.sectionTitle')} marginBottom={0}>
        <Descriptions column={2} size="small" items={sourceItems as any} />
      </DetailDrawerSection>
    </>
  ) : null;

  return (
    <DocumentDetailPageLayout
      header={
        <>
          <Space align="center" size={8}>
            <Button
              type="text"
              icon={<ArrowLeftOutlined />}
              aria-label={t('common.back')}
              onClick={onBack}
            />
            <Typography.Title level={4} style={DOCUMENT_DETAIL_PAGE_TITLE_STYLE}>
              {material?.name || t('app.master-data.materials.materialDetail')}
            </Typography.Title>
          </Space>
          {material
            ? buildDetailDrawerEditExtra(t, true, () => onEdit(material))
            : null}
        </>
      }
      main={
        <div style={{ flex: '1 1 auto', minHeight: 0, overflow: 'auto', padding: 16 }}>
          {showError ? (
            <Result
              status="error"
              title={error ?? undefined}
              extra={
                <Button type="primary" onClick={onRetry}>
                  {t('common.retry', { defaultValue: '重试' })}
                </Button>
              }
            />
          ) : showLoading || !material ? (
            <div style={{ display: 'flex', justifyContent: 'center', padding: 48 }}>
              <Spin />
            </div>
          ) : (
            <>
              <Tabs
                destroyOnHidden={false}
                items={[
                  {
                    key: 'basic',
                    label: t('app.master-data.materialForm.basicInfo'),
                    children: basicTabNode,
                  },
                  {
                    key: 'units',
                    label: t('app.master-data.materialForm.multiUnit'),
                    children: materialUnitsNode,
                  },
                  {
                    key: 'mapping',
                    label: t('app.master-data.materialForm.codeMapping'),
                    children: codeMappingNode,
                  },
                  {
                    key: 'inspection',
                    label: t('app.master-data.materialForm.inspection'),
                    children: inspectionNode,
                  },
                  {
                    key: 'defaults',
                    label: t('app.master-data.materialForm.defaults'),
                    children: defaultsNode,
                  },
                  ...(canRead
                    ? [
                        {
                          key: 'assignment',
                          label: t('app.master-data.groupAssignment.detailTab'),
                          children: (
                            <GroupAssignmentRelationPanel objectType="material" objectUuid={material.uuid} />
                          ),
                        },
                      ]
                    : []),
                ]}
              />
              {material.variantManaged || material.variantAttributes || (material as any).variant_attributes ? (
                <DetailDrawerSection title={t('app.master-data.materials.variantSkusSection', '属性 SKU（预组合）')}>
                  <MaterialVariantSkusPanel masterMaterial={material} onRefresh={onSkuRefresh} />
                </DetailDrawerSection>
              ) : null}
              {canReadDrawings ? (
                <DetailDrawerSection title={t('app.master-data.materials.linkedDrawings')}>
                  {linkedDrawingsLoading ? (
                    <Skeleton active paragraph={{ rows: 3 }} />
                  ) : linkedDrawings.length ? (
                    <Table<EngineeringDrawing>
                      size="small"
                      rowKey="uuid"
                      pagination={false}
                      dataSource={linkedDrawings}
                      columns={[
                        {
                          title: t('app.master-data.drawings.code'),
                          dataIndex: 'code',
                          width: 120,
                        },
                        {
                          title: t('app.master-data.drawings.name'),
                          dataIndex: 'name',
                          ellipsis: true,
                        },
                        {
                          title: t('app.master-data.drawings.revision'),
                          dataIndex: 'revision',
                          width: 72,
                        },
                        {
                          title: t('common.actions'),
                          width: 88,
                          render: (_, row) => (
                            <Button
                              type="link"
                              size="small"
                              {...rowActionKind('read')}
                              onClick={() =>
                                window.open(
                                  `/apps/master-data/process/drawings?uuid=${encodeURIComponent(row.uuid)}`,
                                  '_blank',
                                  'noopener,noreferrer',
                                )
                              }
                            >
                              {t('common.detail')}
                            </Button>
                          ),
                        },
                      ]}
                    />
                  ) : (
                    <Typography.Text type="secondary">
                      {t('app.master-data.materials.noLinkedDrawings')}
                    </Typography.Text>
                  )}
                </DetailDrawerSection>
              ) : null}
              {hasCustomFieldsDetailContent(customFields, customFieldValues) ? (
                <DetailDrawerSection title={t('app.master-data.customFields')} marginBottom={0}>
                  <CustomFieldsDetailSection
                    customFields={customFields}
                    customFieldValues={customFieldValues}
                  />
                </DetailDrawerSection>
              ) : null}
            </>
          )}
        </div>
      }
      rail={
        <div style={{ flex: '0 0 auto', padding: 16, display: 'flex', justifyContent: 'center' }}>
          {material ? (
            <QRCodeGenerator
              qrcodeType="MAT"
              data={{
                material_uuid: material.uuid,
                material_code: material.mainCode || material.code || '',
                material_name: material.name,
              }}
              autoGenerate={true}
              showCardTitle={false}
              size={6}
              noCard={true}
            />
          ) : null}
        </div>
      }
    />
  );
};

export default MaterialDetailPage;

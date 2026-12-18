import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Button, Checkbox, DatePicker, InputNumber, Space, Table, Typography } from 'antd';
import { DeleteOutlined, PlusOutlined, RollbackOutlined } from '@ant-design/icons';
import dayjs from 'dayjs';
import { useTranslation } from 'react-i18next';
import { UniMaterialSelect } from '../../../../components/uni-material-select';
import { MaterialUnitSelect, fetchMaterialForUnitSelectCache } from '../../../../components/material-unit-select';
import { OrderLineVariantAttributesCell } from '../../../master-data/components/OrderLineVariantAttributesCell';
import {
  formatVariantAttributesSummary,
  parseVariantAttributesValue,
} from '../../../master-data/components/VariantAttributeFields';
import type { Material } from '../../../master-data/types/material';
import type { OrderChangeItem } from '../../services/sales-order-change';
import { formatDateTime } from '../../../../utils/format';
import {
  getOrderChangeTypeMarkerColor,
  translateOrderChangeLineType,
} from '../../utils/orderChangeType';
import { renderInlineMarkerTagGroup } from '../../../../components/inline-marker-tag-preview';
import {
  isOrderChangeLineUnitPriceLocked,
  resolveOrderChangeLineAfterUnitPrice,
} from '../../utils/orderChangeLinePricing';
import { computeSimpleDocumentLineTotal } from '../../utils/documentLineAmounts';

export type OrderChangeItemsTablePricing = {
  side: 'sales' | 'purchase';
  partnerId?: number;
  asOf?: string | dayjs.Dayjs;
};

interface OrderChangeItemsTableProps {
  items: OrderChangeItem[];
  editable?: boolean;
  onChange?: (items: OrderChangeItem[]) => void;
  pricing?: OrderChangeItemsTablePricing;
  /** 只读详情没有 pricing 时声明单据侧；税率列只在销售变更显示（采购变更行暂无税率列） */
  side?: OrderChangeItemsTablePricing['side'];
  /** 采购变更传入来源订单价类后，展示含税/不含税单价和已拆好的金额 */
  purchasePriceType?: 'tax_inclusive' | 'tax_exclusive' | null;
  /** 表单页明细限高：表头列固定、表身在区域内纵向滚动 */
  bodyMaxHeight?: number;
}

function resolveRowKey(row: OrderChangeItem): string {
  if (row.id != null) return String(row.id);
  if (row.source_item_id != null) return `src-${row.source_item_id}`;
  // 新建行尚无 id：用行号+物料稳定标识，避免 rowKey(record, index) 触发 antd 弃用警告
  return `new-${row.line_no ?? 0}-${row.material_id ?? row.material_code ?? 'x'}-${row.change_type ?? ''}`;
}

function showStoredAmount(value: number | string | null | undefined): string {
  if (value == null || value === '') return '-';
  return String(value);
}

function calcDelta(row: OrderChangeItem): number {
  const bq = Number(row.before_quantity ?? 0);
  const aq = Number(row.after_quantity ?? 0);
  const bp = Number(row.before_unit_price ?? 0);
  const ap = Number(row.after_unit_price ?? 0);
  return (
    computeSimpleDocumentLineTotal(aq, ap) - computeSimpleDocumentLineTotal(bq, bp)
  );
}

function normAuxQuantityValue(v: number | null | undefined): number | null {
  if (v == null || Number.isNaN(Number(v))) return null;
  return Number(v);
}

function auxQuantityChanged(before?: number | null, after?: number | null): boolean {
  const b = normAuxQuantityValue(before ?? undefined);
  const a = normAuxQuantityValue(after ?? undefined);
  if (b === a) return false;
  if (b == null && a == null) return false;
  return b !== a;
}

/** 变更行副数量：新增行可录（先选副单位）；原有行仅当原单行已启用双计量（变更前有副数量）时可编辑 */
function changeLineAuxEditable(row: OrderChangeItem): boolean {
  if (row.change_type === 'LINE_ADD') return true;
  return normAuxQuantityValue(row.before_aux_quantity ?? undefined) != null;
}

/** 新增行没选副单位时不保留副数量：订单行不能只有副数量、没有副单位 */
function isNewLineAuxUnitMissing(row: OrderChangeItem): boolean {
  return (
    row.change_type === 'LINE_ADD' && !String(row.after_aux_unit ?? '').trim()
  );
}

/** 与后端 diff_sales_item / diff_purchase_item 一致：按 before/after 推断变更维度 */
function inferLineChangeTypes(row: OrderChangeItem): string[] {
  if (row.change_type === 'LINE_ADD') return ['LINE_ADD'];
  if (row.change_type === 'LINE_CANCEL') return ['LINE_CANCEL'];

  const changes: string[] = [];
  if (Number(row.after_quantity ?? 0) !== Number(row.before_quantity ?? 0)) {
    changes.push('QUANTITY');
  }
  if (
    changeLineAuxEditable(row) &&
    auxQuantityChanged(row.before_aux_quantity, row.after_aux_quantity)
  ) {
    changes.push('AUX_QUANTITY');
  }
  if (Number(row.after_unit_price ?? 0) !== Number(row.before_unit_price ?? 0)) {
    changes.push('UNIT_PRICE');
  }
  const beforeDate = row.before_delivery_date ? String(row.before_delivery_date).slice(0, 10) : '';
  const afterDate = row.after_delivery_date ? String(row.after_delivery_date).slice(0, 10) : '';
  if (afterDate !== beforeDate) {
    changes.push('DELIVERY_DATE');
  }
  return changes;
}

/** 落库 change_type：与后端「单维取首项、多维暂记 QUANTITY」一致 */
function inferLineChangeTypeForSave(row: OrderChangeItem): string {
  const types = inferLineChangeTypes(row);
  if (types.length === 0) return row.change_type ?? 'QUANTITY';
  if (types.length === 1) return types[0];
  return 'QUANTITY';
}

export const OrderChangeItemsTable: React.FC<OrderChangeItemsTableProps> = ({
  items,
  editable,
  onChange,
  pricing,
  side: sideProp,
  purchasePriceType,
  bodyMaxHeight,
}) => {
  const { t } = useTranslation();
  const side = pricing?.side ?? sideProp;

  // 行数据的最新值：选完物料后的异步取价回来时，渲染时的 items 已过期，
  // 基于它续写会把刚写进去的物料字段冲掉（表现为选了物料却不显示）
  const latestItemsRef = useRef(items);
  latestItemsRef.current = items;

  // 新增行选料：物料下拉只在绑定表单字段时才回显选中值，本表是状态行，所以选完后用文本回显，
  // 点「更换」再出下拉（此前选完仍显示「选择物料」占位）
  const [repickingMaterialIndex, setRepickingMaterialIndex] = useState<number | null>(null);

  // 属性录入格要按物料对象判断是不是配置件：新增行选中的物料对象留在这里，编辑回填的行按 id 补取
  const [pickedMaterials, setPickedMaterials] = useState<Material[]>([]);
  useEffect(() => {
    if (side !== 'sales' || !editable) return;
    const missing = items.filter(
      (row) =>
        row.change_type === 'LINE_ADD' &&
        row.material_id &&
        !pickedMaterials.some((m) => m.id === Number(row.material_id)),
    );
    if (!missing.length) return;
    let cancelled = false;
    missing.forEach((row) => {
      void fetchMaterialForUnitSelectCache(Number(row.material_id)).then((mat) => {
        if (cancelled || !mat) return;
        setPickedMaterials((prev) =>
          prev.some((m) => m.id === mat.id) ? prev : [...prev, mat],
        );
      });
    });
    return () => {
      cancelled = true;
    };
  }, [editable, items, pickedMaterials, side]);

  const updateItem = (index: number, patch: Partial<OrderChangeItem>) => {
    if (!onChange) return;
    const next = latestItemsRef.current.map((row, i) => {
      if (i !== index) return row;
      const merged = { ...row, ...patch };
      if (!changeLineAuxEditable(merged) || isNewLineAuxUnitMissing(merged)) {
        merged.after_aux_quantity = null;
      }
      const inferredType =
        merged.change_type === 'LINE_ADD' || merged.change_type === 'LINE_CANCEL'
          ? merged.change_type
          : inferLineChangeTypeForSave(merged);
      return {
        ...merged,
        change_type: inferredType,
        delta_amount: calcDelta(merged),
      };
    });
    latestItemsRef.current = next;
    onChange(next);
  };

  const removeNewLine = (index: number) => {
    if (!onChange) return;
    onChange(items.filter((_, i) => i !== index));
  };

  const cancelLine = (index: number) => {
    const row = items[index];
    updateItem(index, {
      change_type: 'LINE_CANCEL',
      after_quantity: 0,
      after_aux_quantity: row.before_aux_quantity ?? null,
      after_unit_price: row.before_unit_price,
      after_delivery_date: row.before_delivery_date,
    });
  };

  const restoreLine = (index: number) => {
    const row = items[index];
    updateItem(index, {
      change_type: 'QUANTITY',
      after_quantity: row.before_quantity,
      after_aux_quantity: row.before_aux_quantity,
      after_unit_price: row.before_unit_price,
      after_delivery_date: row.before_delivery_date,
    });
  };

  const addLine = () => {
    if (!onChange) return;
    const lineNo = items.length + 1;
    onChange([
      ...items,
      {
        line_no: lineNo,
        change_type: 'LINE_ADD',
        before_quantity: 0,
        after_quantity: 1,
        before_unit_price: 0,
        after_unit_price: 0,
        after_is_gift: false,
        after_delivery_date: formatDateTime(dayjs(), 'YYYY-MM-DD'),
        delta_amount: 0,
      },
    ]);
  };

  const repriceLineIfAllowed = useCallback(
    async (index: number, material: Material, quantity: number) => {
      if (!pricing || !onChange) return;
      const row = items[index];
      if (!row || isOrderChangeLineUnitPriceLocked(row)) return;
      if (row.change_type !== 'LINE_ADD') return;
      const partnerId =
        pricing.partnerId != null && Number.isFinite(Number(pricing.partnerId))
          ? Number(pricing.partnerId)
          : undefined;
      try {
        const unitPrice = await resolveOrderChangeLineAfterUnitPrice(
          pricing.side,
          partnerId,
          material,
          quantity,
          pricing.asOf,
        );
        if (unitPrice > 0) {
          updateItem(index, { after_unit_price: unitPrice });
        }
      } catch {
        /* 取价失败保持手工价 */
      }
    },
    [items, onChange, pricing],
  );

  const onMaterialPick = (index: number, material: Material | null) => {
    if (!material) return;
    const row = items[index];
    const qty = Number(row?.after_quantity ?? 1) || 1;
    // 字段名跟物料主数据：规格是 specification、单位是基础单位 baseUnit、编码优先主编码
    // （此前取的是不存在的 spec / unit，新增行落库后没有单位，生效出的订单行也没有单位）
    updateItem(index, {
      material_id: material.id,
      material_code: material.mainCode ?? material.code,
      material_name: material.name,
      material_spec: material.specification,
      material_model: material.model,
      material_unit: material.baseUnit,
      // 换了物料，原先配置的属性组合不再适用
      after_variant_attributes: null,
      // 新增行税率必填：行上还没填时取物料默认税率（与销售订单 / 发货通知的新行同口径）
      ...(row?.tax_rate == null && material.defaults?.defaultTaxRate != null
        ? { tax_rate: material.defaults.defaultTaxRate }
        : {}),
    });
    setPickedMaterials((prev) =>
      prev.some((m) => m.id === material.id) ? prev : [...prev, material],
    );
    void repriceLineIfAllowed(index, material, qty);
  };

  const columns = useMemo(() => {
    const cols: any[] = [
      { title: t('app.kuaizhizao.orderChange.colLineNo'), dataIndex: 'line_no', width: 56 },
      {
        title: t('app.kuaizhizao.orderChange.colMaterial'),
        width: 220,
        render: (_: unknown, row: OrderChangeItem, index: number) => {
          if (row.change_type === 'LINE_ADD' && editable) {
            if (row.material_id && repickingMaterialIndex !== index) {
              return (
                <div style={{ display: 'flex', alignItems: 'center', gap: 6, minWidth: 0 }}>
                  <Typography.Text ellipsis style={{ flex: '1 1 0', minWidth: 0 }}>
                    {String(row.material_code || row.material_name || row.material_id)}
                  </Typography.Text>
                  <Button
                    type="link"
                    size="small"
                    style={{ padding: 0, height: 'auto', flex: 'none' }}
                    onClick={() => setRepickingMaterialIndex(index)}
                  >
                    {t('app.kuaizhizao.orderChange.repickMaterial')}
                  </Button>
                </div>
              );
            }
            return (
              <UniMaterialSelect
                label=""
                placeholder={t('common.selectMaterial')}
                formItemProps={{ style: { margin: 0, width: '100%' } }}
                onChange={(_id, material) => {
                  onMaterialPick(index, material as Material);
                  setRepickingMaterialIndex(null);
                }}
              />
            );
          }
          return (
            <div>
              <div>{row.material_code || '-'}</div>
              <div style={{ color: 'var(--ant-color-text-secondary)', fontSize: 12 }}>{row.material_name}</div>
            </div>
          );
        },
      },
      ...(side === 'sales'
        ? [
            {
              // 原单行的属性在订单行上，变更单不改它；新增行的属性在这里配置，生效时落到新订单行
              title: t('app.kuaizhizao.salesOrder.variantAttributes', '属性'),
              dataIndex: 'after_variant_attributes',
              width: 160,
              render: (_: unknown, row: OrderChangeItem, index: number) => {
                if (row.change_type !== 'LINE_ADD') return '—';
                if (!editable) {
                  const summary = formatVariantAttributesSummary(
                    parseVariantAttributesValue(row.after_variant_attributes),
                  );
                  return summary || '—';
                }
                if (!row.material_id) return '—';
                return (
                  <OrderLineVariantAttributesCell
                    materials={pickedMaterials}
                    materialId={row.material_id}
                    value={row.after_variant_attributes}
                    onValueChange={(next) =>
                      updateItem(index, { after_variant_attributes: next ?? null })
                    }
                  />
                );
              },
            },
          ]
        : []),
      {
        title: t('app.kuaizhizao.orderChange.colMaterialSpec'),
        dataIndex: 'material_spec',
        width: 120,
        ellipsis: true,
        render: (v: string | null | undefined) => {
          const text = String(v ?? '').trim();
          return text ? text : '—';
        },
      },
      {
        title: t('common.unit'),
        dataIndex: 'material_unit',
        width: 64,
        render: (v: string | null | undefined) => String(v ?? '').trim() || '-',
      },
      {
        title: t('app.kuaizhizao.orderChange.colChangeType'),
        dataIndex: 'change_type',
        width: 96,
        render: (_v: string, row: OrderChangeItem) => {
          const types = inferLineChangeTypes(row);
          if (types.length === 0) return '—';
          return renderInlineMarkerTagGroup(
            types.map((type) => ({
              key: type,
              label: translateOrderChangeLineType(t, type),
              color: getOrderChangeTypeMarkerColor(type),
            })),
          );
        },
      },
      {
        title: t('app.kuaizhizao.orderChange.colBeforeQuantity'),
        dataIndex: 'before_quantity',
        width: 96,
        render: (v: number) => v ?? '-',
      },
      {
        title: t('app.kuaizhizao.orderChange.colAfterQuantity'),
        dataIndex: 'after_quantity',
        width: 110,
        render: (v: number, row: OrderChangeItem, index: number) => {
          if (!editable || row.change_type === 'LINE_CANCEL') return v ?? '-';
          return (
            <InputNumber
              min={0}
              value={v}
              style={{ width: '100%' }}
              onChange={(val) => {
                updateItem(index, { after_quantity: val ?? undefined });
                const row = items[index];
                if (
                  row?.change_type === 'LINE_ADD' &&
                  row.material_id &&
                  val != null &&
                  Number(val) > 0
                ) {
                  void fetchMaterialForUnitSelectCache(row.material_id).then((mat) => {
                    if (mat) void repriceLineIfAllowed(index, mat, Number(val));
                  });
                }
              }}
            />
          );
        },
      },
      /* 数量组：变更前 / 变更后副数量（销售、采购变更对称；原单行启用了双计量才有） */
      {
        title: t('app.kuaizhizao.orderChange.colBeforeAuxQuantity'),
        dataIndex: 'before_aux_quantity',
        width: 108,
        render: (v: number | null | undefined) => (v == null ? '-' : v),
      },
      {
        title: t('app.kuaizhizao.orderChange.colAfterAuxQuantity'),
        dataIndex: 'after_aux_quantity',
        // 新增行里放「副单位 + 副数量」两个控件
        width: 196,
        render: (v: number | null | undefined, row: OrderChangeItem, index: number) => {
          if (!editable || row.change_type === 'LINE_CANCEL') {
            const unit = row.change_type === 'LINE_ADD' ? String(row.after_aux_unit ?? '').trim() : '';
            return v == null ? '-' : unit ? `${v} ${unit}` : v;
          }
          if (!changeLineAuxEditable(row)) {
            return '—';
          }
          if (row.change_type === 'LINE_ADD') {
            // 新增行没有原单行可沿用：先选副单位再录副数量，生效时一起落到新订单行
            const unit = String(row.after_aux_unit ?? '').trim();
            return (
              <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                <div style={{ flex: '0 0 92px' }}>
                  <MaterialUnitSelect
                    materialId={row.material_id}
                    value={unit || undefined}
                    size="small"
                    allowCatalogUnits={false}
                    placeholder={t('app.kuaizhizao.salesOrderChange.newLineAuxUnitPlaceholder')}
                    onChange={(value) => updateItem(index, { after_aux_unit: value || undefined })}
                  />
                </div>
                <InputNumber
                  min={0}
                  disabled={!unit}
                  value={v ?? undefined}
                  style={{ flex: 1 }}
                  onChange={(val) =>
                    updateItem(index, {
                      after_aux_quantity: val === null || val === undefined ? null : val,
                    })
                  }
                />
              </div>
            );
          }
          return (
            <InputNumber
              min={0}
              value={v ?? undefined}
              style={{ width: '100%' }}
              onChange={(val) =>
                updateItem(index, {
                  after_aux_quantity: val === null ? null : (val ?? undefined),
                })
              }
            />
          );
        },
      },
      {
        title: purchasePriceType
          ? t(
              purchasePriceType === 'tax_inclusive'
                ? 'app.kuaizhizao.orderChange.colBeforeTaxInclusivePrice'
                : 'app.kuaizhizao.orderChange.colBeforeTaxExclusivePrice',
            )
          : t('app.kuaizhizao.orderChange.colBeforeUnitPrice'),
        dataIndex: 'before_unit_price',
        width: 120,
        render: (v: number) => v ?? '-',
      },
      ...(purchasePriceType
        ? [
            {
              title: t('app.kuaizhizao.orderChange.colBeforeTaxRate'),
              dataIndex: 'before_tax_rate',
              width: 96,
              render: (v: number | string | null | undefined) =>
                v == null || v === '' ? '-' : `${v}%`,
            },
            {
              title: t('app.kuaizhizao.orderChange.colBeforeExclAmount'),
              dataIndex: 'before_excl_amount',
              width: 120,
              render: (v: number | string | null | undefined) => showStoredAmount(v),
            },
            {
              title: t('app.kuaizhizao.orderChange.colBeforeTaxAmount'),
              dataIndex: 'before_tax_amount',
              width: 96,
              render: (v: number | string | null | undefined) => showStoredAmount(v),
            },
            {
              title: t('app.kuaizhizao.orderChange.colBeforeInclAmount'),
              dataIndex: 'before_incl_amount',
              width: 120,
              render: (v: number | string | null | undefined) => showStoredAmount(v),
            },
          ]
        : []),
      {
        title: purchasePriceType
          ? t(
              purchasePriceType === 'tax_inclusive'
                ? 'app.kuaizhizao.orderChange.colAfterTaxInclusivePrice'
                : 'app.kuaizhizao.orderChange.colAfterTaxExclusivePrice',
            )
          : t('app.kuaizhizao.orderChange.colAfterUnitPrice'),
        dataIndex: 'after_unit_price',
        // 销售侧新增行带赠品勾选
        width: side === 'sales' ? 210 : 110,
        render: (v: number, row: OrderChangeItem, index: number) => {
          if (!editable || row.change_type === 'LINE_CANCEL') return v ?? '-';
          if (row.change_type === 'LINE_ADD' && side === 'sales') {
            // 新增行可勾选赠品：赠品行单价 0、金额 0，生效时带赠品标记落到订单行
            const isGift = Boolean(row.after_is_gift);
            return (
              <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                <InputNumber
                  min={0}
                  value={v}
                  disabled={isGift}
                  style={{ flex: 1 }}
                  onChange={(val) => updateItem(index, { after_unit_price: val ?? undefined })}
                />
                <Checkbox
                  checked={isGift}
                  onChange={(e) =>
                    updateItem(index, {
                      after_is_gift: e.target.checked,
                      after_unit_price: e.target.checked ? 0 : undefined,
                    })
                  }
                >
                  {t('app.kuaizhizao.sales.isGift')}
                </Checkbox>
              </div>
            );
          }
          return (
            <InputNumber
              min={0}
              value={v}
              style={{ width: '100%' }}
              onChange={(val) => updateItem(index, { after_unit_price: val ?? undefined })}
            />
          );
        },
      },
      ...(purchasePriceType
        ? [
            {
              title: t('app.kuaizhizao.orderChange.colAfterTaxRate'),
              dataIndex: 'after_tax_rate',
              width: 96,
              render: (v: number | string | null | undefined, row: OrderChangeItem) => {
                const rate = v ?? row.tax_rate;
                return rate == null || rate === '' ? '-' : `${rate}%`;
              },
            },
            {
              title: t('app.kuaizhizao.orderChange.colAfterExclAmount'),
              dataIndex: 'after_excl_amount',
              width: 120,
              render: (v: number | string | null | undefined) => showStoredAmount(v),
            },
            {
              title: t('app.kuaizhizao.orderChange.colAfterTaxAmount'),
              dataIndex: 'after_tax_amount',
              width: 96,
              render: (v: number | string | null | undefined) => showStoredAmount(v),
            },
            {
              title: t('app.kuaizhizao.orderChange.colAfterInclAmount'),
              dataIndex: 'after_incl_amount',
              width: 120,
              render: (v: number | string | null | undefined) => showStoredAmount(v),
            },
          ]
        : []),
      {
        title: t('app.kuaizhizao.orderChange.colAfterDeliveryDate'),
        dataIndex: 'after_delivery_date',
        width: 130,
        render: (v: string, row: OrderChangeItem, index: number) => {
          if (!editable || row.change_type === 'LINE_CANCEL') return v ?? '-';
          return (
            <DatePicker
              value={v ? dayjs(v) : undefined}
              onChange={(val) =>
                updateItem(index, {
                  after_delivery_date: val ? val.format('YYYY-MM-DD') : undefined,
                })
              }
            />
          );
        },
      },
      ...(side === 'sales'
        ? [
            {
              title: t('app.kuaizhizao.salesOrder.taxRate'),
              dataIndex: 'tax_rate',
              width: 96,
              render: (
                v: number | string | null | undefined,
                row: OrderChangeItem,
                index: number,
              ) => {
                if (!editable || row.change_type === 'LINE_CANCEL') {
                  return v == null || v === '' ? '-' : `${v}%`;
                }
                // 新增行生效时直接写入订单行，没有来源行可沿用，必须填写
                const missingRequired = row.change_type === 'LINE_ADD' && (v == null || v === '');
                return (
                  <InputNumber
                    min={0}
                    max={100}
                    precision={2}
                    value={v == null || v === '' ? undefined : Number(v)}
                    status={missingRequired ? 'warning' : undefined}
                    style={{ width: '100%' }}
                    onChange={(val) =>
                      updateItem(index, { tax_rate: val == null ? undefined : val })
                    }
                  />
                );
              },
            },
          ]
        : []),
      {
        title: t('app.kuaizhizao.salesOrderChange.colDeltaAmount'),
        dataIndex: 'delta_amount',
        width: 88,
        render: (_: number, row: OrderChangeItem) =>
          purchasePriceType ? showStoredAmount(row.incl_delta_amount) : calcDelta(row).toFixed(2),
      },
    ];

    if (editable) {
      cols.push({
        title: t('common.actions'),
        width: 120,
        fixed: 'right' as const,
        render: (_: unknown, row: OrderChangeItem, index: number) => (
          <Space size={4}>
            {row.change_type === 'LINE_ADD' ? (
              <Button type="link" size="small" danger icon={<DeleteOutlined />} onClick={() => removeNewLine(index)}>
                {t('common.delete')}
              </Button>
            ) : row.change_type === 'LINE_CANCEL' ? (
              <Button type="link" size="small" icon={<RollbackOutlined />} onClick={() => restoreLine(index)}>
                {t('app.kuaizhizao.orderChange.restore')}
              </Button>
            ) : (
              <Button type="link" size="small" danger onClick={() => cancelLine(index)}>
                {t('app.kuaizhizao.orderChange.cancelLine')}
              </Button>
            )}
          </Space>
        ),
      });
    }

    return cols;
  }, [editable, items, pickedMaterials, pricing, purchasePriceType, repriceLineIfAllowed, side, t]);

  return (
    <div style={{ marginBottom: 24 }}>
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          marginBottom: 12,
        }}
      >
        <Typography.Text strong>{t('app.kuaizhizao.orderChange.itemsSectionTitle')}</Typography.Text>
        {editable ? (
          <Button type="dashed" icon={<PlusOutlined />} onClick={addLine}>
            {t('app.kuaizhizao.orderChange.addLine')}
          </Button>
        ) : null}
      </div>
      <div
        className={bodyMaxHeight != null ? 'order-change-items-table-frame' : undefined}
        style={bodyMaxHeight != null ? { maxHeight: bodyMaxHeight + 48 } : undefined}
      >
        <Table
          rowKey={resolveRowKey}
          size="small"
          pagination={false}
          scroll={{
            // 销售侧多一列税率（96）与属性（160）；副数量两列销售、采购都有（新增行里是副单位 + 副数量）；销售新增行单价带赠品勾选
            x: side === 'purchase' ? 1600 : side === 'sales' ? 2034 : 1688,
            ...(bodyMaxHeight != null ? { y: bodyMaxHeight } : {}),
          }}
          dataSource={items}
          columns={columns}
          rowClassName={(row) => (row.change_type === 'LINE_CANCEL' ? 'order-change-row-cancelled' : '')}
        />
      </div>
      {editable ? (
        <style>{`.order-change-row-cancelled td { opacity: 0.55; text-decoration: line-through; }`}</style>
      ) : null}
    </div>
  );
};

export default OrderChangeItemsTable;

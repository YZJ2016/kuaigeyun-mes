import type { TFunction } from 'i18next';
import type { ColumnType } from 'antd/es/table';
import { Typography } from 'antd';
import {
  buildPullQueryMaterialIdentityColumn,
  type PullQueryMaterialIdentityRow,
} from '../../../components/uni-pull-query';
import {
  formatVariantAttributesSummary,
  parseVariantAttributesValue,
} from '../../master-data/components/VariantAttributeFields';
import { EMPTY_VALUE_PLACEHOLDER } from '../../../utils/format';

type RowWithVariantAttributes = PullQueryMaterialIdentityRow & { variant_attributes?: unknown };

type SplitColumnHost<T> = ColumnType<T> & { uniTableSplitColumns?: ColumnType<T>[] };

/** 取单物料名称格：行属性（配置件）有值时作为第二行弱化显示，不另占一列 */
function PullQueryMaterialNameCell({ name, record }: { name: string; record: RowWithVariantAttributes }) {
  const attrs = formatVariantAttributesSummary(parseVariantAttributesValue(record?.variant_attributes));
  if (!attrs) return <>{name}</>;
  return (
    <span style={{ display: 'flex', flexDirection: 'column', minWidth: 0 }}>
      <span>{name}</span>
      <Typography.Text type="secondary" style={{ fontSize: 12, lineHeight: 1.3 }} title={attrs} ellipsis>
        {attrs}
      </Typography.Text>
    </span>
  );
}

/**
 * 取单：物料名称、编码、规格各一列，行属性（配置件）随名称列第二行显示。
 * 同一物料不同属性是多行，取单时要能分辨；出库取单等弹窗列宽已经到顶，不能再加一列。
 * 在共用物料标识列的基础上只改写名称列的渲染，展开仍由取单弹窗完成。
 */
export function buildPullQueryMaterialIdentityWithVariantAttributes<T extends RowWithVariantAttributes>(
  t: TFunction,
): ColumnType<T> {
  const base = buildPullQueryMaterialIdentityColumn<T>(t) as SplitColumnHost<T>;
  const split = (base.uniTableSplitColumns ?? []).map((col, index) =>
    index === 0
      ? {
          ...col,
          render: (value: unknown, record: T) => (
            <PullQueryMaterialNameCell
              name={String(value ?? '').trim() || EMPTY_VALUE_PLACEHOLDER}
              record={record}
            />
          ),
        }
      : col,
  );
  const withSplit: SplitColumnHost<T> = { ...base, uniTableSplitColumns: split };
  return withSplit;
}

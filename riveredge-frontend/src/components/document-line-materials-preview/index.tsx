/**
 * 单据列表「明细」列契约（全站唯一）：
 * 一行物料文本，超出列宽省略；全文在该行 title 上，悬停可见。
 * 每条为「品名 - 品号 规格 型号」（缺段不补占位），多条用顿号连接。
 *
 * 页面用法：
 *   title={t('app.kuaizhizao.common.colLineMaterials')}
 *   ...DOCUMENT_LINE_MATERIALS_COLUMN_WIDTH_FLAGS
 *   render: (_, r) => renderDocumentLineMaterialsPreview(r.items, t)
 *
 * 列宽片段只挂 RemainderFlex。省略走 UniTable 默认单行策略。
 * 出库 Hub 等已去掉独立「规格型号」列；规格和型号在这一行全文里。
 * renderDocumentLineMaterialSpecsPreview 仅保留给历史列配置兼容，新页勿再挂列。
 *
 * 专用段位（发货/退货等）可覆盖 key/dataIndex，但仍须走本 render。
 */

import type { ReactNode } from 'react';
import type { TFunction } from 'i18next';
import { renderInlineMarkerTagPreview } from '../inline-marker-tag-preview';

/** 列表明细物料预览列身份（rank 29.5，总数量/合计前） */
export const DOCUMENT_LINE_MATERIALS_KEY = 'line_materials';

/** 列表明细规格型号预览列身份（rank 29.6，紧随明细） */
export const DOCUMENT_LINE_MATERIAL_SPECS_KEY = 'line_material_specs';

export type DocumentLineMaterialPreviewItem = {
  material_name?: string | null;
  material_code?: string | null;
  material_spec?: string | null;
  material_model?: string | null;
};

/** 明细单行中的一条：品名 - 品号 规格 型号（缺段不补占位） */
export function formatDocumentLineMaterialSpecTooltipLine(
  it: DocumentLineMaterialPreviewItem,
): string {
  const name = String(it.material_name ?? '').trim();
  const code = String(it.material_code ?? '').trim();
  const spec = String(it.material_spec ?? '').trim();
  const model = String(it.material_model ?? '').trim();
  const head =
    name && code ? `${name} - ${code}` : name || code;
  const tail = [spec, model].filter((part) => part.length > 0).join(' ');
  if (head && tail) return `${head} ${tail}`;
  return head || tail;
}

const DOCUMENT_LINE_MATERIAL_TEXT_JOIN = '、';

/** 明细单元格与 title 共用的全文：每条「品名 - 品号 规格 型号」，多项顿号连接。 */
function formatDocumentLineMaterialsCellText(
  items: DocumentLineMaterialPreviewItem[] | undefined | null,
): string {
  return (items || [])
    .map((it) => formatDocumentLineMaterialSpecTooltipLine(it))
    .filter((line) => line.length > 0)
    .join(DOCUMENT_LINE_MATERIAL_TEXT_JOIN);
}

export function renderDocumentLineMaterialsPreview(
  items: DocumentLineMaterialPreviewItem[] | undefined | null,
  _t: TFunction,
): ReactNode {
  const text = formatDocumentLineMaterialsCellText(items);
  if (!text) return null;
  return (
    <span
      title={text}
      style={{
        display: 'block',
        maxWidth: '100%',
        minWidth: 0,
        overflow: 'hidden',
        textOverflow: 'ellipsis',
        whiteSpace: 'nowrap',
      }}
    >
      {text}
    </span>
  );
}

export function renderDocumentLineMaterialSpecsPreview(
  items: DocumentLineMaterialPreviewItem[] | undefined | null,
  t: TFunction,
): ReactNode {
  const specs = (items || [])
    .map((it) => String(it.material_spec ?? '').trim())
    .filter((text) => text.length > 0);
  return renderInlineMarkerTagPreview(specs, {
    formatMore: (totalCount) => t('app.kuaizhizao.common.linesAndMore', { count: totalCount }),
  });
}

/**
 * UniTable 列声明片段：余量列明细（页面补列标题 + render 数据源）。
 * 省略交给默认单行策略：本列不设 primaryFlex，也不改 whiteSpace。
 */
export const DOCUMENT_LINE_MATERIALS_COLUMN_WIDTH_FLAGS = {
  key: DOCUMENT_LINE_MATERIALS_KEY,
  dataIndex: DOCUMENT_LINE_MATERIALS_KEY,
  minWidth: 160,
  uniTableRemainderFlex: true,
  resizable: false,
  hideInSearch: true,
} as const;

/** UniTable 列声明片段：KeepWidth 规格型号预览（紧随明细） */
export const DOCUMENT_LINE_MATERIAL_SPECS_COLUMN_WIDTH_FLAGS = {
  key: DOCUMENT_LINE_MATERIAL_SPECS_KEY,
  dataIndex: DOCUMENT_LINE_MATERIAL_SPECS_KEY,
  width: 140,
  minWidth: 140,
  uniTableKeepWidth: true,
  resizable: false,
  ellipsis: false,
  hideInSearch: true,
  onCell: () => ({ style: { whiteSpace: 'normal' as const } }),
} as const;

/** 列表行 `items` 明细预览文本拼串，供 Hub/本地关键词二次筛选（与后端明细反查一致） */
export function documentLineMaterialKeywordHaystack(
  row: Record<string, unknown> | { items?: unknown },
): string {
  const items =
    'items' in row && row.items !== undefined
      ? row.items
      : (row as Record<string, unknown>).items;
  if (!Array.isArray(items)) return '';
  return items
    .flatMap((it) => {
      if (!it || typeof it !== 'object') return [];
      const line = it as Record<string, unknown>;
      return [
        line.material_name,
        line.material_code,
        line.material_spec,
        line.material_model,
        line.name,
        line.code,
      ];
    })
    .map((x) => String(x ?? '').toLowerCase())
    .join(' ');
}

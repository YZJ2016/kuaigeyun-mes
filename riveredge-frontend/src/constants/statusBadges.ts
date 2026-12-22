/**
 * 全局业务状态徽章约定。
 *
 * 外观真源：`components/uni-badge-style`（类名 `uni-badge-style`）。
 * `re-status-badge` 只标记「这是状态徽章」，供表格对齐等选择；颜色、字号不写在页面上。
 *
 * 约定（唯一路径，禁止逐页补丁）：
 * - 状态类外观只改 `uni-badge-style.less`：浅底描边，简约与多彩同一套；字号用 `--ant-font-size`
 * - `app.tsx` ConfigProvider 仍 `tag={{ variant: 'solid' }}`，由 `uni-badge-style` 覆盖实心色
 * - 分类 / 模式 / 编组 / 版本 / 计数等**非状态**标识：`MarkerTag`（`variant="filled"`），不挂 `uni-badge-style`
 * - 草稿：`color={RE_STATUS_BADGE_DRAFT}` 或 `resolveStatusTagDisplayProps`；`StatusTag` 自动挂草稿类名
 * - 执行/审核状态色：`constants/documentStatusColors.ts`（唯一语义色板）
 */

import React from 'react';
import { Tag } from 'antd';
import type { TagProps } from 'antd';
import { UNI_BADGE_STYLE_CLASS } from '../components/uni-badge-style';

/** 占位 color：表示使用全局草稿徽章样式类 */
export const RE_STATUS_BADGE_DRAFT = '__re_status_badge_draft__';

/** 草稿状态额外类名，外观仍由 `uni-badge-style` 决定 */
export const RE_STATUS_BADGE_DRAFT_CLASS = 're-status-badge-draft';

/** 状态徽章标记类。外观见 `UNI_BADGE_STYLE_CLASS` */
export const RE_STATUS_BADGE_CLASS = 're-status-badge';

/**
 * 列表徽章统一几何：字号与行高都跟随系统字号 token。
 * 同一行高加同一边框宽度，状态徽章与非状态徽章的边框盒高度一致。
 */
export const RE_BADGE_BASELINE_STYLE: React.CSSProperties = {
  boxSizing: 'border-box',
  fontSize: 'var(--ant-font-size, 14px)',
  lineHeight: 'var(--ant-line-height, 1.5715)',
};

/** Tooltip 等场景包徽章时，外层必须与裸徽章同一中线，禁止再撑一行 */
export const RE_BADGE_INLINE_WRAPPER_STYLE: React.CSSProperties = {
  display: 'inline-flex',
  alignItems: 'center',
  verticalAlign: 'middle',
  lineHeight: 1,
};

function mergeBadgeBaselineStyle(style?: React.CSSProperties): React.CSSProperties {
  return { ...style, ...RE_BADGE_BASELINE_STYLE };
}

export { UNI_BADGE_STYLE_CLASS };

/** 状态徽章类名：外观类 + 标记类，可再拼草稿类或页面追加类 */
export function statusBadgeClassName(...extra: Array<string | undefined | null | false>): string {
  return [UNI_BADGE_STYLE_CLASS, RE_STATUS_BADGE_CLASS, ...extra].filter(Boolean).join(' ');
}

/** 状态类 Tag（与 ConfigProvider 默认一致；可省略） */
export const STATUS_TAG_VARIANT = 'solid' as const;

/** 非状态标识 Tag（模式/编组/版本等）须显式使用，避免抢焦点 */
export const MARKER_TAG_VARIANT = 'filled' as const;

/**
 * 将 { text, color } 转为 Ant Design Tag 的 className / color / variant。
 * 草稿挂草稿类名，配色仍由 uni-badge-style 决定。
 */
export function resolveStatusTagDisplayProps(display: {
  text: string;
  color: string;
}): Pick<TagProps, 'className' | 'color' | 'variant' | 'style'> {
  if (display.color === RE_STATUS_BADGE_DRAFT) {
    return {
      className: statusBadgeClassName(RE_STATUS_BADGE_DRAFT_CLASS),
      variant: STATUS_TAG_VARIANT,
      style: RE_BADGE_BASELINE_STYLE,
    };
  }
  return {
    color: display.color,
    variant: STATUS_TAG_VARIANT,
    className: statusBadgeClassName(),
    style: RE_BADGE_BASELINE_STYLE,
  };
}

/**
 * 状态类徽章（默认 solid，与全局 ConfigProvider 一致）。
 * `color={RE_STATUS_BADGE_DRAFT}` 时自动挂草稿类名，勿把占位符当 antd 预设色。
 */
export function StatusTag({ variant = STATUS_TAG_VARIANT, color, className, style, ...rest }: TagProps) {
  const statusClassName = statusBadgeClassName(
    color === RE_STATUS_BADGE_DRAFT ? RE_STATUS_BADGE_DRAFT_CLASS : undefined,
    className,
  );
  const badgeStyle = mergeBadgeBaselineStyle(style);
  if (color === RE_STATUS_BADGE_DRAFT) {
    return React.createElement(Tag, {
      ...rest,
      variant,
      className: statusClassName,
      style: badgeStyle,
    });
  }
  return React.createElement(Tag, { variant, color, className: statusClassName, ...rest, style: badgeStyle });
}

/**
 * 非状态标识徽章（模式/编组/版本/计数等）：强制 filled，不抢状态列焦点。
 */
export function MarkerTag({ variant: _variant, className, style, ...rest }: TagProps) {
  return React.createElement(Tag, {
    ...rest,
    className: ['re-marker-tag', className].filter(Boolean).join(' ') || undefined,
    variant: MARKER_TAG_VARIANT,
    style: mergeBadgeBaselineStyle(style),
  });
}

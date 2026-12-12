/** 登录页左栏外观与 Logo 展示配置的单一前端真源。 */

export const DEFAULT_LOGIN_THEME_COLOR = '#1890ff';
export const DEFAULT_LOGIN_LEFT_TEXT_COLOR_MODE = 'light' as const;
export const DEFAULT_LOGIN_LEFT_CONTENT_WIDTH = 400;
export const MIN_LOGIN_LEFT_CONTENT_WIDTH = 240;
export const MAX_LOGIN_LEFT_CONTENT_WIDTH = 720;
export const DEFAULT_LOGIN_LOGO_ASPECT_MODE = 'square' as const;
export const DEFAULT_LOGIN_LOGO_HEIGHT = 48;
export const MIN_LOGIN_LOGO_HEIGHT = 24;
export const MAX_LOGIN_LOGO_HEIGHT = 96;

export type LoginLeftTextColorMode = 'light' | 'auto' | 'dark';
export type LoginLogoAspectMode = 'original' | 'square';

export interface LoginLeftTextPalette {
  body: string;
  secondary: string;
  heading: string;
  link: string;
}

export function resolveLoginLeftTextColorMode(value: unknown): LoginLeftTextColorMode {
  return value === 'auto' || value === 'dark' || value === 'light'
    ? value
    : DEFAULT_LOGIN_LEFT_TEXT_COLOR_MODE;
}

export function resolveLoginLogoAspectMode(value: unknown): LoginLogoAspectMode {
  return value === 'original' || value === 'square' ? value : DEFAULT_LOGIN_LOGO_ASPECT_MODE;
}

export function resolveLoginLeftContentWidth(value: unknown): number {
  const numeric = typeof value === 'number' ? value : Number(value);
  if (!Number.isFinite(numeric)) return DEFAULT_LOGIN_LEFT_CONTENT_WIDTH;
  return Math.min(
    MAX_LOGIN_LEFT_CONTENT_WIDTH,
    Math.max(MIN_LOGIN_LEFT_CONTENT_WIDTH, Math.round(numeric)),
  );
}

export function resolveLoginLogoHeight(value: unknown): number {
  const numeric = typeof value === 'number' ? value : Number(value);
  if (!Number.isFinite(numeric)) return DEFAULT_LOGIN_LOGO_HEIGHT;
  return Math.min(MAX_LOGIN_LOGO_HEIGHT, Math.max(MIN_LOGIN_LOGO_HEIGHT, Math.round(numeric)));
}

export function resolveLoginLeftBackgroundColor(
  configuredColor: unknown,
  themeColor: unknown,
): string {
  const configured = typeof configuredColor === 'string' ? configuredColor.trim() : '';
  if (configured) return configured;
  const theme = typeof themeColor === 'string' ? themeColor.trim() : '';
  return theme || DEFAULT_LOGIN_THEME_COLOR;
}

function parseHexColor(color: string): [number, number, number] | null {
  const normalized = color.trim().replace(/^#/, '');
  if (/^[0-9a-fA-F]{3}$/.test(normalized)) {
    return normalized.split('').map((part) => parseInt(part + part, 16)) as [number, number, number];
  }
  if (/^[0-9a-fA-F]{6}$/.test(normalized)) {
    return [
      parseInt(normalized.slice(0, 2), 16),
      parseInt(normalized.slice(2, 4), 16),
      parseInt(normalized.slice(4, 6), 16),
    ];
  }
  return null;
}

function relativeLuminance(color: string): number | null {
  const rgb = parseHexColor(color);
  if (!rgb) return null;
  const channels = rgb.map((channel) => {
    const value = channel / 255;
    return value <= 0.03928 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2];
}

function lightPalette(): LoginLeftTextPalette {
  return {
    body: 'rgba(255, 255, 255, 0.85)',
    secondary: 'rgba(255, 255, 255, 0.72)',
    heading: '#ffffff',
    link: 'rgba(255, 255, 255, 0.95)',
  };
}

function darkPalette(): LoginLeftTextPalette {
  return {
    body: 'rgba(0, 0, 0, 0.78)',
    secondary: 'rgba(0, 0, 0, 0.62)',
    heading: 'rgba(0, 0, 0, 0.88)',
    link: 'rgba(0, 0, 0, 0.88)',
  };
}

/** 自动模式按 WCAG 对比度在浅色/深色文字中取更可辨识的一组；手动模式不被覆盖。 */
export function resolveLoginLeftTextPalette(
  modeValue: unknown,
  backgroundColor: string,
): LoginLeftTextPalette {
  const mode = resolveLoginLeftTextColorMode(modeValue);
  if (mode === 'dark') return darkPalette();
  if (mode === 'light') return lightPalette();
  const luminance = relativeLuminance(backgroundColor);
  if (luminance === null) return lightPalette();
  const whiteContrast = 1.05 / (luminance + 0.05);
  const blackContrast = (luminance + 0.05) / 0.05;
  return blackContrast >= whiteContrast ? darkPalette() : lightPalette();
}

export function resolveLoginLogoDimensions(
  aspectModeValue: unknown,
  heightValue: unknown,
): { height: number; width: number | 'auto' } {
  const height = resolveLoginLogoHeight(heightValue);
  return {
    height,
    width: resolveLoginLogoAspectMode(aspectModeValue) === 'square' ? height : 'auto',
  };
}

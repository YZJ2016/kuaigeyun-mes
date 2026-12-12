import { describe, expect, it } from 'vitest';

import {
  resolveLoginLeftBackgroundColor,
  resolveLoginLeftContentWidth,
  resolveLoginLeftTextPalette,
  resolveLoginLogoDimensions,
} from './loginPageAppearance';

describe('loginPageAppearance', () => {
  it('左栏未配置背景色时使用主题色', () => {
    expect(resolveLoginLeftBackgroundColor(undefined, '#1677ff')).toBe('#1677ff');
    expect(resolveLoginLeftBackgroundColor('', '#1677ff')).toBe('#1677ff');
    expect(resolveLoginLeftBackgroundColor('#111111', '#1677ff')).toBe('#111111');
  });

  it('内容宽度约束在 240 到 720', () => {
    expect(resolveLoginLeftContentWidth(239)).toBe(240);
    expect(resolveLoginLeftContentWidth(400)).toBe(400);
    expect(resolveLoginLeftContentWidth(721)).toBe(720);
  });

  it('自动文字模式按背景对比度选择深色或浅色', () => {
    expect(resolveLoginLeftTextPalette('auto', '#ffffff').heading).not.toBe('#ffffff');
    expect(resolveLoginLeftTextPalette('auto', '#000000').heading).toBe('#ffffff');
    expect(resolveLoginLeftTextPalette('dark', '#000000').heading).not.toBe('#ffffff');
    expect(resolveLoginLeftTextPalette('light', '#ffffff').heading).toBe('#ffffff');
  });

  it('Logo 高度约束并按比例模式计算宽度', () => {
    expect(resolveLoginLogoDimensions('square', 23)).toEqual({ height: 24, width: 24 });
    expect(resolveLoginLogoDimensions('square', 97)).toEqual({ height: 96, width: 96 });
    expect(resolveLoginLogoDimensions('original', 64)).toEqual({ height: 64, width: 'auto' });
  });
});

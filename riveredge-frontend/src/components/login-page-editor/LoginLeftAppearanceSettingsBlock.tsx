import React from 'react';
import { ColorPicker, Form, InputNumber, Switch } from 'antd';
import { useTranslation } from 'react-i18next';
import { ThemedSegmented } from '../themed-segmented';
import {
  MAX_LOGIN_LEFT_CONTENT_WIDTH,
  MIN_LOGIN_LEFT_CONTENT_WIDTH,
} from '../../utils/loginPageAppearance';

/** 登录左栏纯色背景、暗角、文字模式与内容宽度；平台与租户共用同一表单契约。 */
const LoginLeftAppearanceSettingsBlock: React.FC = () => {
  const { t } = useTranslation();

  return (
    <div className="login-page-editor-settings-block">
      <div className="login-page-editor-block-header">
        <span className="login-page-editor-block-header-title">
          {t('pages.system.siteSettings.loginLeftAppearance')}
        </span>
      </div>
      <Form.Item
        name="login_left_background_color"
        label={t('pages.system.siteSettings.loginLeftBackgroundColor')}
        extra={t('pages.system.siteSettings.loginLeftBackgroundColorHint')}
        getValueFromEvent={(color: any) => {
          if (!color || color.cleared) return null;
          return typeof color.toHexString === 'function' ? color.toHexString() : color ?? null;
        }}
      >
        <ColorPicker showText allowClear disabledAlpha />
      </Form.Item>
      <Form.Item
        name="login_left_vignette_enabled"
        label={t('pages.system.siteSettings.loginLeftVignetteEnabled')}
        valuePropName="checked"
      >
        <Switch />
      </Form.Item>
      <Form.Item
        name="login_left_text_color_mode"
        label={t('pages.system.siteSettings.loginLeftTextColorMode')}
      >
        <ThemedSegmented
          options={[
            { label: t('pages.system.siteSettings.loginTextColorLight'), value: 'light' },
            { label: t('pages.system.siteSettings.loginTextColorAuto'), value: 'auto' },
            { label: t('pages.system.siteSettings.loginTextColorDark'), value: 'dark' },
          ]}
        />
      </Form.Item>
      <Form.Item
        name="login_left_content_width"
        label={t('pages.system.siteSettings.loginLeftContentWidth')}
        extra={t('pages.system.siteSettings.loginLeftContentWidthHint', {
          min: MIN_LOGIN_LEFT_CONTENT_WIDTH,
          max: MAX_LOGIN_LEFT_CONTENT_WIDTH,
        })}
        rules={[
          {
            required: true,
            message: t('pages.system.siteSettings.loginLeftContentWidthRangeError', {
              min: MIN_LOGIN_LEFT_CONTENT_WIDTH,
              max: MAX_LOGIN_LEFT_CONTENT_WIDTH,
            }),
          },
          {
            type: 'integer',
            min: MIN_LOGIN_LEFT_CONTENT_WIDTH,
            max: MAX_LOGIN_LEFT_CONTENT_WIDTH,
            message: t('pages.system.siteSettings.loginLeftContentWidthRangeError', {
              min: MIN_LOGIN_LEFT_CONTENT_WIDTH,
              max: MAX_LOGIN_LEFT_CONTENT_WIDTH,
            }),
          },
        ]}
      >
        <InputNumber
          min={MIN_LOGIN_LEFT_CONTENT_WIDTH}
          max={MAX_LOGIN_LEFT_CONTENT_WIDTH}
          precision={0}
          step={10}
          suffix="px"
        />
      </Form.Item>
    </div>
  );
};

export default LoginLeftAppearanceSettingsBlock;

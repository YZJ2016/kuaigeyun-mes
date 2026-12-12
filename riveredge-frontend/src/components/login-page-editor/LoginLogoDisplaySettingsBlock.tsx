import React from 'react';
import { Form, InputNumber, Switch } from 'antd';
import { useTranslation } from 'react-i18next';
import { ThemedSegmented } from '../themed-segmented';
import {
  MAX_LOGIN_LOGO_HEIGHT,
  MIN_LOGIN_LOGO_HEIGHT,
} from '../../utils/loginPageAppearance';

/** 登录 Logo 展示外观：平台与租户共用；Logo 来源仍由各自现有入口维护。 */
const LoginLogoDisplaySettingsBlock: React.FC = () => {
  const { t } = useTranslation();

  return (
    <div className="login-page-editor-settings-block">
      <div className="login-page-editor-block-header">
        <span className="login-page-editor-block-header-title">
          {t('pages.system.siteSettings.loginLogoDisplay')}
        </span>
      </div>
      <Form.Item
        name="login_logo_circle_background_enabled"
        label={t('pages.system.siteSettings.loginLogoCircleBackground')}
        valuePropName="checked"
      >
        <Switch />
      </Form.Item>
      <Form.Item
        name="login_logo_aspect_mode"
        label={t('pages.system.siteSettings.loginLogoAspectMode')}
      >
        <ThemedSegmented
          options={[
            {
              label: t('pages.system.siteSettings.loginLogoAspectOriginal'),
              value: 'original',
            },
            {
              label: t('pages.system.siteSettings.loginLogoAspectSquare'),
              value: 'square',
            },
          ]}
        />
      </Form.Item>
      <Form.Item
        name="login_logo_height"
        label={t('pages.system.siteSettings.loginLogoHeight')}
        extra={t('pages.system.siteSettings.loginLogoHeightHint', {
          min: MIN_LOGIN_LOGO_HEIGHT,
          max: MAX_LOGIN_LOGO_HEIGHT,
        })}
        rules={[
          {
            required: true,
            message: t('pages.system.siteSettings.loginLogoHeightRangeError', {
              min: MIN_LOGIN_LOGO_HEIGHT,
              max: MAX_LOGIN_LOGO_HEIGHT,
            }),
          },
          {
            type: 'integer',
            min: MIN_LOGIN_LOGO_HEIGHT,
            max: MAX_LOGIN_LOGO_HEIGHT,
            message: t('pages.system.siteSettings.loginLogoHeightRangeError', {
              min: MIN_LOGIN_LOGO_HEIGHT,
              max: MAX_LOGIN_LOGO_HEIGHT,
            }),
          },
        ]}
      >
        <InputNumber
          min={MIN_LOGIN_LOGO_HEIGHT}
          max={MAX_LOGIN_LOGO_HEIGHT}
          precision={0}
          step={1}
          suffix="px"
        />
      </Form.Item>
    </div>
  );
};

export default LoginLogoDisplaySettingsBlock;

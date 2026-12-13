import React from 'react';
import type { TFunction } from 'i18next';
import { getAntdMessage, getAntdModal } from '../../../../../utils/antdAppApis';
import { bomApi } from '../../../services/material';
import type { BOM } from '../../../types/material';

export type NewBomVersion = Pick<BOM, 'uuid' | 'version'> & { material: string };

/** 仅传入最终落库的版本行。设计器导入会替换升版时复制的行。 */
export async function confirmBomDefaults(versions: NewBomVersion[], t: TFunction) {
  if (!versions.length) return;
  const confirmed = await getAntdModal().confirm({
    title: t('app.master-data.bom.setDefaultVersionTitle'),
    content: (
      <>
        {t('app.master-data.bom.confirmNewDefaults')}
        <ul style={{ maxHeight: '35vh', overflowY: 'auto', overflowWrap: 'anywhere' }}>
          {versions.map(({ uuid, material, version }) => (
            <li key={uuid}>{material} · {t('app.master-data.bom.versionLabel')} {version}</li>
          ))}
        </ul>
        {t('app.master-data.bom.defaultAfterApproval')}
      </>
    ),
    okText: t('app.master-data.bom.setDefault'),
    cancelText: t('app.master-data.bom.keepDefaults'),
  });
  if (!confirmed) return;

  const failed: string[] = [];
  for (const { uuid, material, version } of versions) {
    try {
      await bomApi.update(uuid, { isDefault: true });
    } catch {
      failed.push(`${material} (${version})`);
    }
  }
  if (failed.length) {
    getAntdMessage().error(t('app.master-data.bom.defaultUpdateFailed', { versions: failed.join('、') }));
  } else {
    getAntdMessage().success(t('app.master-data.bom.setDefaultSuccess'));
  }
}

import React from 'react';
import { useTranslation } from 'react-i18next';
import InboundHub from '../../warehouse-management/inbound';

const PRODUCTION_RETURN_SCOPED = [
  'production_return',
] as const;

const ProductionReturnPage: React.FC = () => {
  const { t } = useTranslation();
  return (
    <InboundHub
      scopedReceiptTypes={PRODUCTION_RETURN_SCOPED}
      headerTitle={t('app.kuaizhizao.menu.production-execution.production-returns')}
      columnPersistenceId="apps.kuaizhizao.pages.production-execution.production-returns-width-v1"
    />
  );
};

export default ProductionReturnPage;

/**
 * 工序委外：从工单工序加载源后的新建表单体（双栏栅格，与 FormModal grid 配合）
 */

import React from 'react';
import type { ProFormInstance } from '@ant-design/pro-components';
import {
  ProFormDatePicker,
  ProFormDigit,
  ProFormItem,
  ProFormSelect,
  ProFormText,
  ProFormTextArea,
} from '@ant-design/pro-components';
import { Alert, Col, Row, Typography } from 'antd';
import type { TFunction } from 'i18next';
import type { NavigateFunction } from 'react-router-dom';
import { DetailDrawerSection, FormModalGridBlock } from '../../../components/layout-templates';
import { UniDropdown } from '../../../components/uni-dropdown';
import DocumentAttachmentsField from './DocumentAttachmentsField';
import { buildPayableLedgerRecognitionOptions } from '../../../utils/documentLedgerRecognition';
import { buildFutureDateShortcutFieldProps } from '../../../utils/futureDatePickerShortcuts';
import { KUAIZHIZAO_OUTSOURCE_ORDER_FIELD_RESOURCE } from '../constants/fieldPermissionResources';
import {
  OutsourceDateFields,
  OutsourceDepartmentField,
  OutsourcePriceFields,
  OutsourcePriorityField,
  OutsourceSupplierContactFields,
  OutsourceTaxAmountFields,
  outsourceDateText,
} from './OutsourceHeaderFields';
import type { FormItemProps } from 'antd';

export type OutsourceCreateLockedOperation = {
  operation_name?: string;
  operation_code?: string;
  work_order_operation_id?: number;
};

export type OutsourceCreateWorkOrder = {
  code?: string;
  name?: string;
  /** 来源工单的产品与销售快照：建单时由后端从工单原样带到委外单上，表单只读展示 */
  product_code?: string;
  product_name?: string;
  product_spec?: string;
  product_model?: string;
  required_date?: string | null;
  customer_name?: string | null;
  sales_order_code?: string | null;
  /** 来源工单的优先级：新建表单的缺省值（清空不传时建单仍取工单的） */
  priority?: string | null;
};

type SupplierOption = { id: number; code?: string; name?: string };

/** FormModal grid 一行五列；与既有五列单据表头一致使用精确五分之一宽 */
const COL_FIFTH = { flex: '0 0 20%', style: { minWidth: 0 } } as const;

const fullWidthControlStyle = { width: '100%' } as const;

export interface OutsourceOrderCreateFromSourceFormProps {
  t: TFunction;
  navigate: NavigateFunction;
  workOrder: OutsourceCreateWorkOrder;
  lockedOperation: OutsourceCreateLockedOperation;
  maxOutsourceQty: number;
  supplierList: SupplierOption[];
  formRef: React.MutableRefObject<ProFormInstance | undefined | null>;
  formDateFormItemProps: FormItemProps;
  /** 选中供应商后回填表头（立账策略 / 联系人 / 币种汇率），由页面按采购单据同一规则实现 */
  onSupplierChange?: (supplier: SupplierOption | null) => void;
  /** 优先级下拉选项（页面经 useOutsourcePriorityOptions 取自工单优先级字典；不传则下拉无选项） */
  priorityOptions?: Array<{ label: string; value: string }>;
  priorityLoading?: boolean;
}

export function OutsourceOrderCreateFromSourceForm({
  t,
  navigate,
  workOrder,
  lockedOperation,
  maxOutsourceQty,
  supplierList,
  formRef,
  formDateFormItemProps,
  onSupplierChange,
  priorityOptions = [],
  priorityLoading = false,
}: OutsourceOrderCreateFromSourceFormProps) {
  const operationLabel = `${lockedOperation.operation_name || '—'} (${lockedOperation.operation_code || '—'})`;
  const infoCell = (label: string, value: React.ReactNode) => (
    <Col span={8}>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        {label}
      </Typography.Text>
      <div>{value || '—'}</div>
    </Col>
  );
  const productLabel = [workOrder.product_code, workOrder.product_name].filter(Boolean).join(' - ');
  const customerLabel = [workOrder.customer_name, workOrder.sales_order_code].filter(Boolean).join(' / ');

  return (
    <>
      <FormModalGridBlock style={{ marginBottom: 16 }}>
        <Alert type="info" showIcon title={t('app.kuaizhizao.outsourceOrder.formSourceLocked')} />
      </FormModalGridBlock>

      <FormModalGridBlock>
        <DetailDrawerSection titleAccent={false} title={t('app.kuaizhizao.outsourceOrder.sourceInfo')}>
          <Row gutter={[16, 4]}>
            {infoCell(t('app.kuaizhizao.outsourceOrder.colWorkOrderCode'), workOrder.code)}
            {infoCell(t('app.kuaizhizao.workReporting.colWorkOrderName'), workOrder.name)}
            {infoCell(t('app.kuaizhizao.outsourceOrder.colOperationName'), operationLabel)}
          </Row>
          <Row gutter={[16, 4]}>
            {infoCell(t('app.kuaizhizao.outsourceWorkOrder.colProduct'), productLabel)}
            {infoCell(t('app.kuaizhizao.outsourceHeader.requiredDate'), outsourceDateText(workOrder.required_date))}
            {infoCell(t('app.kuaizhizao.outsourceHeader.customer'), customerLabel)}
          </Row>
        </DetailDrawerSection>
      </FormModalGridBlock>

      <ProFormText name="work_order_operation_id" hidden />

      {/* UniDropdown 非 ProForm 内置字段，colProps 不进 Col；须 FormModalGridBlock（与交付项目 CustomerSelect 一致） */}
      <FormModalGridBlock flex="0 0 20%" style={{ minWidth: 0 }}>
        <ProFormItem
          name="supplier_id"
          label={t('app.kuaizhizao.outsourceOrder.fieldSupplier')}
          rules={[{ required: true, message: t('app.kuaizhizao.outsourceOrder.ruleSelectSupplier') }]}
        >
          <UniDropdown
            placeholder={t('app.kuaizhizao.outsourceOrder.placeholderSupplier')}
            showSearch
            allowClear
            size="medium"
            style={fullWidthControlStyle}
            options={supplierList.map((s) => ({
              label: `${s.code} - ${s.name}`,
              value: s.id,
            }))}
            onChange={(value) =>
              onSupplierChange?.(supplierList.find((s) => Number(s.id) === Number(value)) ?? null)
            }
            quickCreate={{
              label: t('app.kuaizhizao.outsourceOrder.supplierManage'),
              onClick: () => navigate('/apps/master-data/supply-chain/suppliers'),
            }}
          />
        </ProFormItem>
      </FormModalGridBlock>
      <OutsourceSupplierContactFields t={t} colProps={COL_FIFTH} />

      <ProFormDigit
        name="outsource_quantity"
        label={t('app.kuaizhizao.outsourceOrder.fieldOutsourceQty')}
        placeholder={t('app.kuaizhizao.outsourceOrder.placeholderOutsourceQty')}
        colProps={COL_FIFTH}
        rules={[
          { required: true, message: t('app.kuaizhizao.outsourceOrder.ruleEnterOutsourceQty') },
          {
            validator: async (_, value) => {
              if (value == null || value === '') return;
              const qty = Number(value);
              if (!Number.isFinite(qty) || qty <= 0) {
                throw new Error(t('app.kuaizhizao.outsourceOrder.ruleEnterOutsourceQty'));
              }
              if (qty > maxOutsourceQty) {
                throw new Error(t('app.kuaizhizao.outsourceOrder.ruleEnterOutsourceQty'));
              }
            },
          },
        ]}
        min={0}
        max={maxOutsourceQty > 0 ? maxOutsourceQty : undefined}
        tooltip={`${t('app.kuaizhizao.salesOrder.colPushableQty')}: ${maxOutsourceQty}`}
        fieldProps={{ precision: 2, style: fullWidthControlStyle }}
      />

      <ProFormDigit
        name="unit_price"
        label={t('app.kuaizhizao.outsourceOrder.fieldUnitPrice')}
        placeholder={t('app.kuaizhizao.outsourceOrder.placeholderUnitPrice')}
        colProps={COL_FIFTH}
        min={0}
        fieldProps={{ precision: 2, style: fullWidthControlStyle }}
      />

      <ProFormSelect
        name="payable_recognition"
        label={t('field.document.ledgerRecognition')}
        colProps={COL_FIFTH}
        fieldProps={{ style: fullWidthControlStyle }}
        options={buildPayableLedgerRecognitionOptions(t).map((opt) =>
          opt.value === 'on_receipt'
            ? { ...opt, label: t('app.kuaizhizao.outsourceOrder.payableOnReceiptOrReport') }
            : opt.value === 'on_purchase_invoice'
              ? { ...opt, label: t('app.kuaizhizao.outsourceOrder.payableOnInvoice') }
              : opt.value === 'on_partner_statement'
                ? { ...opt, label: t('app.kuaizhizao.outsourceOrder.payableOnMonthlyStatement') }
                : opt,
        )}
        rules={[{ required: true, message: t('field.document.ledgerRecognitionRequired') }]}
      />
      <OutsourcePriceFields colProps={COL_FIFTH} />
      <OutsourceTaxAmountFields
        resource={KUAIZHIZAO_OUTSOURCE_ORDER_FIELD_RESOURCE}
        quantityName="outsource_quantity"
        unitPriceName="unit_price"
        colProps={COL_FIFTH}
      />
      <OutsourceDateFields t={t} colProps={COL_FIFTH} />
      <OutsourceDepartmentField colProps={COL_FIFTH} />
      <OutsourcePriorityField
        t={t}
        colProps={COL_FIFTH}
        options={priorityOptions}
        loading={priorityLoading}
        initialValue={workOrder.priority ?? undefined}
      />

      <ProFormDatePicker
        name="planned_start_date"
        label={t('app.kuaizhizao.outsourceOrder.fieldPlannedStart')}
        placeholder={t('app.kuaizhizao.outsourceOrder.placeholderPlannedStart')}
        colProps={COL_FIFTH}
        formItemProps={formDateFormItemProps}
        fieldProps={{ showTime: true, style: fullWidthControlStyle }}
      />

      <ProFormDatePicker
        name="planned_end_date"
        label={t('app.kuaizhizao.outsourceOrder.fieldPlannedEnd')}
        placeholder={t('app.kuaizhizao.outsourceOrder.placeholderPlannedEnd')}
        colProps={COL_FIFTH}
        formItemProps={formDateFormItemProps}
        fieldProps={buildFutureDateShortcutFieldProps({
          getForm: () => formRef.current,
          fieldName: 'planned_end_date',
          baseFieldName: 'planned_start_date',
          t,
          fieldProps: { showTime: true, style: fullWidthControlStyle },
        })}
      />

      <FormModalGridBlock>
        <DetailDrawerSection titleAccent={false} title={t('app.uniDetail.sectionLines')}>
          <ProFormTextArea
            name="remarks"
            label={t('common.remark')}
            placeholder={t('app.kuaizhizao.outsourceOrder.placeholderRemarks')}
            colProps={{ span: 24 }}
            fieldProps={{ rows: 2 }}
          />
        </DetailDrawerSection>
      </FormModalGridBlock>

      <FormModalGridBlock>
        <DetailDrawerSection
          titleAccent={false}
          title={t('app.uniDetail.sectionAttachments')}
          marginBottom={0}
        >
          <DocumentAttachmentsField category="outsource_order_attachments" label={false} />
        </DetailDrawerSection>
      </FormModalGridBlock>
    </>
  );
}
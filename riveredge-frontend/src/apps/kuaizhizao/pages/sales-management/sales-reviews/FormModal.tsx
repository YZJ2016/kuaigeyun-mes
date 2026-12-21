/**
 * 订单评审新建/编辑弹窗
 */

import React, { useEffect, useMemo, useRef, useState, type MutableRefObject } from 'react';
import {
  App,
  Button,
  Col,
  DatePicker,
  Form,
  Input,
  InputNumber,
  Row,
  Space,
  Switch,
  Typography,
} from 'antd';
import { PlusOutlined } from '@ant-design/icons';
import dayjs from 'dayjs';
import { useTranslation } from 'react-i18next';
import { ProForm, type ProFormInstance } from '@ant-design/pro-components';
import { EquipmentPersonSelect, resolveUserUuidById } from '../../../components/EquipmentPersonSelect';
import {
  resolvePurchaseDepartmentFromApplicant,
  resolvePurchaseDepartmentPayload,
  usePurchaseDepartmentOptions,
} from '../../purchase-management/shared/PurchaseDepartmentFormField';
import { useCurrentUser } from '../../../../../hooks/useCurrentUser';
import { normalizeUserDisplayName } from '../../../../../utils/userDisplay';
import type { User } from '../../../../../services/user';
import {
  DetailDrawerSection,
} from '../../../../../components/layout-templates';
import DocumentAttachmentsField from '../../../components/DocumentAttachmentsField';
import {
  mapAttachmentsToUploadList,
  normalizeDocumentAttachments,
} from '../../../utils/documentAttachments';
import { UniDropdown } from '../../../../../components/uni-dropdown';
import { UniMaterialSelect } from '../../../../../components/uni-material-select';
import { ThemedSegmented } from '../../../../../components/themed-segmented';
import { UniTableDetail } from '../../../../../components/uni-table-detail';
import { buildDocumentLineAttachmentsFormColumn } from '../../../components/documentLineAttachmentsColumns';
import {
  DOCUMENT_DETAIL_COL_WIDTH,
  DOCUMENT_DETAIL_CONTROL_SIZE,
  DOCUMENT_DETAIL_TABLE_PROPS,
  DOCUMENT_DETAIL_TEXT_COL,
  DocumentDetailTableStyles,
} from '../../../components/document-detail-table/documentDetailTable';
import { buildDocumentLineDualQuantityPairColumns } from '../../../../../components/quantity-with-unit';
import { pickDocumentLineDualQuantityFields } from '../../../../../utils/materialDualQuantity';
import { DictionarySelect } from '../../../../../components/dictionary-select';
import PriceTypeSwitch from '../../../../../components/price-type-switch/PriceTypeSwitch';
import {
  buildDocumentDetailPartnerMaterialFormColumns,
  buildDocumentDetailSpecModelFormColumns,
  withMaterialLineFillMapping,
} from '../shared/materialLineFormDetail';
import { DEFAULT_SALES_PRICE_TYPE, normalizeSalesPriceType, salesFormPriceType } from '../shared/salesPriceType';
import {
  resolveSalesDocumentExchangeRate,
  SalesDocumentExchangeRateField,
  useApplySalesDocumentExchangeRate,
  useSalesDocumentBaseCurrency,
} from '../shared/salesDocumentExchangeRate';
import {
  KUAIZHIZAO_DOC_HOST,
  loadCustomerFormReferenceList,
  resolveMaterialFormReference,
} from '../../../../../utils/documentFormReferenceLoad';
import {
  normalizeFormListItems,
  resolveFormListFieldForSubmit,
} from '../../../../../utils/formListItems';
import type { FormInstance } from 'antd/es/form';
import { toApiDateString } from '../../../../../utils/formDate';
import { getApiErrorMessage } from '../../../../../utils/errorHandler';
import { useOptionalLinkedDocumentDetail } from '../../../../../components/linked-document-detail';
import { partnerSettlementTermsSelectOptions } from '../../../../master-data/utils/partner-static-labels';
import { applyCustomerFormFields } from '../shared/applyCustomerFormFields';
import { OrderLineVariantAttributesCell } from '../../../../master-data/components/OrderLineVariantAttributesCell';
import { parseVariantAttributesValue } from '../../../../master-data/components/VariantAttributeFields';
import type { Material } from '../../../../master-data/types/material';
import {
  applyGiftToggleToLine,
  mapGiftFieldsForSubmit,
  resolveMaterialGiftable,
} from '../../../utils/giftLineUi';
import {
  generateCode,
  getCodeRulePageConfig,
  testGenerateCode,
} from '../../../../../services/codeRule';
import { resolveUserDisplay } from '../../../../../services/user';
import { getPageRuleCode, isAutoGenerateEnabled } from '../../../../../utils/codeRulePage';
import { SALES_FORM_ROW_GUTTER, salesFormEqualColSpans } from '../shared/salesFormLayout';
import {
  salesReviewApi,
  type SalesReview,
  type SalesReviewCreatePayload,
  type SalesReviewItemInput,
} from '../../../services/sales-review';
import { formatAmount } from '../../../../../utils/format';
import {
  buildSalesReviewRiskSegmentedOptions,
  buildSalesReviewUrgencySegmentedOptions,
  coerceSalesReviewUrgencyForForm,
} from '../../../utils/salesReviewPresentation';
import {
  buildReviewDeptPlanFormRows,
  ReviewDeptPlanFormItem,
  resolveReviewDeptPlanPayload,
  type ReviewDeptPlanFormRow,
} from './ReviewDeptPlanFields';

const SALES_REVIEW_PAGE_CODE = 'kuaizhizao-sales-review';
/** 评审单表头币种默认值（与报价 / 合同建单一致） */
const DEFAULT_SALES_REVIEW_CURRENCY = 'CNY';

/** 每格固定 24 栅格五等分（未满五行时禁止 flex 均分撑宽） */
const SALES_REVIEW_FIFTH_SPANS = salesFormEqualColSpans(5);
const salesReviewFifthCol = (slotIndex: number) => ({
  span: SALES_REVIEW_FIFTH_SPANS[Math.min(slotIndex, 4)],
  style: { minWidth: 0 } as const,
});

const SalesReviewUrgencyCol: React.FC<{ t: (key: string) => string; slotIndex: number }> = ({
  t,
  slotIndex,
}) => (
  <Col {...salesReviewFifthCol(slotIndex)}>
    <Form.Item
      name="urgency"
      label={t('app.kuaizhizao.salesReview.fieldUrgency')}
      initialValue="normal"
    >
      <ThemedSegmented
        className="form-field-segmented"
        style={{ width: 'fit-content', maxWidth: '100%' }}
        options={buildSalesReviewUrgencySegmentedOptions(t)}
      />
    </Form.Item>
  </Col>
);

const SalesReviewRiskCol: React.FC<{ t: (key: string) => string; slotIndex: number }> = ({
  t,
  slotIndex,
}) => (
  <Col {...salesReviewFifthCol(slotIndex)}>
    <Form.Item
      name="risk_level"
      label={t('app.kuaizhizao.salesReview.fieldRiskLevel')}
      initialValue="medium"
    >
      <ThemedSegmented
        className="form-field-segmented"
        style={{ width: 'fit-content', maxWidth: '100%' }}
        options={buildSalesReviewRiskSegmentedOptions(t)}
      />
    </Form.Item>
  </Col>
);

const getCustomerId = (c: any): number | null => {
  const id = Number(c?.id ?? c?.customer_id);
  return Number.isFinite(id) && id > 0 ? id : null;
};

const getCustomerName = (c: any): string => {
  const code = String(c?.code ?? c?.customer_code ?? '').trim();
  const name = String(c?.name ?? c?.customer_name ?? '').trim();
  return `${code} ${name}`.trim() || String(c?.id ?? '');
};

const getCustomerCode = (c: any): string =>
  String(c?.code ?? c?.customer_code ?? '').trim();

/** API settlement_method ↔ 表单 settlement_terms_code（与销售订单同码表） */
function salesReviewSettlementToForm(code?: string | null): string | undefined {
  const raw = String(code ?? '').trim();
  return raw || undefined;
}

/** API payment_cycle ↔ 表单 payment_terms_days（新数据为天数） */
function salesReviewPaymentCycleToFormDays(cycle?: string | null): number | undefined {
  const raw = String(cycle ?? '').trim();
  if (!raw || !/^\d+$/.test(raw)) return undefined;
  const n = Number(raw);
  if (!Number.isFinite(n) || n < 0) return undefined;
  return Math.trunc(n);
}

function salesReviewFormSettlementToApi(code: unknown): string | null {
  const raw = String(code ?? '').trim();
  return raw || null;
}

function salesReviewFormDaysToPaymentCycle(days: unknown): string | null {
  if (days == null || days === '') return null;
  const n = Number(days);
  if (!Number.isFinite(n) || n < 0) return null;
  return String(Math.trunc(n));
}

type DocumentFlowSubmitExtras = {
  documentFlowSourceType?: string;
  documentFlowSourceId?: number;
  documentFlowSourceItemIds?: number[];
};

export type SalesReviewFormModalProps = {
  active: boolean;
  onSuccess?: (row: SalesReview) => void;
  editing?: SalesReview | null;
  /** 上拉/下推 handoff 预填（仅新建） */
  createSeed?: Record<string, unknown> | null;
  documentFlowSubmitExtrasRef?: MutableRefObject<DocumentFlowSubmitExtras | null>;
  /** 供 DocumentFormPageHeaderActions 触发保存 */
  registerSubmit?: (submit: () => void) => void;
};

type LineFormRow = {
  material_id?: number;
  material_code?: string;
  material_name?: string;
  material_spec?: string;
  material_model?: string | null;
  partner_material_code?: string | null;
  partner_material_name?: string | null;
  material_unit?: string;
  quantity?: number;
  unit_price?: number;
  /** 税率（%）；下推销售订单时原样带到订单行 */
  tax_rate?: number;
  /** 行交期；不填时后端取评审头交期落在行上 */
  delivery_date?: string | dayjs.Dayjs;
  amount?: number;
  notes?: string;
  aux_quantity?: number | string | null;
  aux_unit?: string | null;
  unit_conversion_rate?: number | string | null;
  /** 赠品行：单价与金额为 0，正数单价转作参考价（与报价 / 合同 / 销售订单行同规则） */
  is_gift?: boolean;
  gift_ref_unit_price?: number | string | null;
  /** 变体属性（配置件），随评审行带到销售订单行 */
  variant_attributes?: Record<string, unknown> | string | null;
  /** 行附件（来源报价行），随评审行带到销售订单行 */
  attachments?: unknown[] | null;
};

/** 评审行回填到表单：物料快照 + 双计量 + 赠品 / 变体属性 / 行附件（提交时原样带回，下推销售订单沿用） */
function reviewLineToFormRow(row: Record<string, unknown>) {
  return {
    material_model: (row.material_model as string | null) ?? undefined,
    partner_material_code: (row.partner_material_code as string | null) ?? undefined,
    partner_material_name: (row.partner_material_name as string | null) ?? undefined,
    ...pickDocumentLineDualQuantityFields(row),
    is_gift: Boolean(row.is_gift),
    gift_ref_unit_price: (row.gift_ref_unit_price as number | string | null) ?? undefined,
    variant_attributes: parseVariantAttributesValue(row.variant_attributes) ?? undefined,
    attachments: mapAttachmentsToUploadList(
      row.attachments as Parameters<typeof mapAttachmentsToUploadList>[0],
    ),
  };
}

function LineAmountCell({ index }: { index: number }) {
  const row = Form.useWatch(['items', index]) as LineFormRow | undefined;
  const qty = Number(row?.quantity ?? 0);
  const price = Number(row?.unit_price ?? 0);
  const amount = row?.is_gift ? 0 : Number.isFinite(qty) && Number.isFinite(price) ? qty * price : 0;
  return <span>{formatAmount(amount)}</span>;
}

/** 赠品行单价恒为 0（原单价在参考价里），不可改 */
function LineUnitPriceInput({ index }: { index: number }) {
  const isGift = Form.useWatch(['items', index, 'is_gift']);
  return (
    <InputNumber
      min={0}
      style={{ width: '100%' }}
      size={DOCUMENT_DETAIL_CONTROL_SIZE}
      disabled={Boolean(isGift)}
    />
  );
}

function applyCreateSeedToForm(
  form: ReturnType<typeof Form.useForm>[0],
  seed: Record<string, unknown>,
): void {
  const items = seed.items;
  form.setFieldsValue({
    customer_id: seed.customer_id,
    customer_code: seed.customer_code,
    customer_name: seed.customer_name,
    customer_contact: seed.customer_contact,
    customer_phone: seed.customer_phone,
    project_name: seed.project_name,
    review_date: seed.review_date ? dayjs(String(seed.review_date)) : dayjs(),
    delivery_date: seed.delivery_date ? dayjs(String(seed.delivery_date)) : undefined,
    urgency: coerceSalesReviewUrgencyForForm(seed.urgency),
    risk_level: seed.risk_level || 'medium',
    salesman_id: seed.salesman_id as number | undefined,
    salesman_name: seed.salesman_name as string | undefined,
    department_id: seed.department_id as number | undefined,
    department_name: seed.department_name as string | undefined,
    settlement_terms_code: salesReviewSettlementToForm(seed.settlement_method as string | undefined),
    payment_terms_days: salesReviewPaymentCycleToFormDays(seed.payment_cycle as string | undefined),
    delivery_location: seed.delivery_location,
    transport_method: seed.transport_method,
    remarks: seed.remarks,
    // 价格口径沿用来源报价；没带即按销售默认（含税 / CNY / 1）
    price_type: normalizeSalesPriceType(seed.price_type),
    currency_code: (seed.currency_code as string | undefined) ?? DEFAULT_SALES_REVIEW_CURRENCY,
    exchange_rate:
      seed.exchange_rate != null && Number(seed.exchange_rate) > 0
        ? Number(seed.exchange_rate)
        : 1,
    items: Array.isArray(items)
      ? items.map((it) => {
          const row = it as Record<string, unknown>;
          return {
            material_id: row.material_id,
            material_code: row.material_code,
            material_name: row.material_name,
            material_spec: row.material_spec ?? undefined,
            ...reviewLineToFormRow(row),
            material_unit: row.material_unit ?? undefined,
            quantity: Number(row.quantity) || 1,
            unit_price: Number(row.unit_price) || 0,
            tax_rate: Number(row.tax_rate) || 0,
            delivery_date: row.delivery_date ? dayjs(String(row.delivery_date)) : undefined,
            notes: row.notes ?? undefined,
          };
        })
      : undefined,
  });
}

export const SalesReviewFormModal: React.FC<SalesReviewFormModalProps> = ({
  active,
  onSuccess,
  editing = null,
  createSeed = null,
  documentFlowSubmitExtrasRef,
  registerSubmit,
}) => {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const linkedDetail = useOptionalLinkedDocumentDetail();
  const [form] = Form.useForm();
  const [customers, setCustomers] = useState<any[]>([]);
  // 物料行缓存：赠品开关看物料是否可赠送、属性组合看物料是否配置件（选料与回填两条路都并入）
  const [materials, setMaterials] = useState<Material[]>([]);
  const materialsRef = useRef(materials);
  materialsRef.current = materials;
  const [submitting, setSubmitting] = useState(false);
  const [previewCode, setPreviewCode] = useState<string | null>(null);
  const [effectiveRuleCode, setEffectiveRuleCode] = useState<string | null>(null);
  const [effectiveAutoGen, setEffectiveAutoGen] = useState<boolean | null>(null);
  const customerDropdownRef = useRef<any>(null);
  const initiatorDepartmentUuidRef = useRef<string | undefined>();
  const formRef = useRef<ProFormInstance | undefined>(undefined);
  formRef.current = form as unknown as ProFormInstance;
  const currentUser = useCurrentUser();
  const {
    options: departmentOptions,
    loading: departmentOptionsLoading,
    resolveName: resolveDepartmentName,
  } = usePurchaseDepartmentOptions();
  const isEdit = Boolean(editing);
  const reviewBaseCurrency = useSalesDocumentBaseCurrency();
  const watchedPriceType = Form.useWatch('price_type', form);
  const applyReviewExchangeRate = useApplySalesDocumentExchangeRate({
    formRef,
    baseCurrency: reviewBaseCurrency,
    dateField: 'review_date',
    defaultCurrency: DEFAULT_SALES_REVIEW_CURRENCY,
  });

  const customerOptions = useMemo(
    () =>
      customers
        .map((c) => {
          const id = getCustomerId(c);
          if (id == null) return null;
          return { label: getCustomerName(c), value: id, code: getCustomerCode(c), name: String(c?.name ?? c?.customer_name ?? '').trim() };
        })
        .filter(Boolean) as Array<{ label: string; value: number; code: string; name: string }>,
    [customers],
  );

  useEffect(() => {
    let cancelled = false;
    void loadCustomerFormReferenceList(KUAIZHIZAO_DOC_HOST.salesReview).then((list) => {
      if (!cancelled) setCustomers(list);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const baseSettlementTermsOptions = useMemo(
    () => partnerSettlementTermsSelectOptions(t),
    [t],
  );

  const mergeMaterialsCache = React.useCallback((rows: Material[]) => {
    if (!rows.length) return;
    setMaterials((prev) => {
      const byId = new Map<number, Material>();
      for (const m of prev) {
        const id = Number(m.id);
        if (Number.isFinite(id) && id > 0) byId.set(id, m);
      }
      for (const m of rows) {
        const id = Number(m.id);
        if (Number.isFinite(id) && id > 0) byId.set(id, m);
      }
      return Array.from(byId.values());
    });
  }, []);

  /** 回填的行（编辑 / 取单草稿）物料不在缓存里时按 id 补齐 */
  const ensureMaterialsByIds = React.useCallback(
    async (ids: number[]) => {
      const known = new Set(
        materialsRef.current
          .map((m) => Number(m.id))
          .filter((id) => Number.isFinite(id) && id > 0),
      );
      const missing = [
        ...new Set(
          ids
            .map((id) => Number(id))
            .filter((id) => Number.isFinite(id) && id > 0 && !known.has(id)),
        ),
      ];
      if (!missing.length) return;
      mergeMaterialsCache(await resolveMaterialFormReference(KUAIZHIZAO_DOC_HOST.salesReview, missing));
    },
    [mergeMaterialsCache],
  );

  const applyDepartmentFromInitiator = (user: User | User[] | undefined) => {
    const picked = Array.isArray(user) ? user[0] : user;
    const deptUuid = picked?.department_uuid || picked?.department?.uuid;
    if (!deptUuid) {
      initiatorDepartmentUuidRef.current = undefined;
      form.setFieldsValue({ department_id: undefined, department_name: undefined });
      return;
    }
    initiatorDepartmentUuidRef.current = deptUuid;
    const payload = resolvePurchaseDepartmentFromApplicant(deptUuid, departmentOptions);
    if (payload.department_id == null) {
      form.setFieldsValue({ department_id: undefined, department_name: undefined });
      return;
    }
    form.setFieldsValue(payload);
  };

  useEffect(() => {
    const deptUuid = initiatorDepartmentUuidRef.current;
    if (!deptUuid || !departmentOptions.length) return;
    const payload = resolvePurchaseDepartmentFromApplicant(deptUuid, departmentOptions);
    if (payload.department_id != null) {
      form.setFieldsValue(payload);
    }
  }, [departmentOptions, form]);

  const settlementTermsOptions = useMemo(() => {
    const legacy = String(
      editing?.settlement_method ?? (createSeed?.settlement_method as string | undefined) ?? '',
    ).trim();
    if (!legacy || baseSettlementTermsOptions.some((o) => o.value === legacy)) {
      return baseSettlementTermsOptions;
    }
    return [...baseSettlementTermsOptions, { value: legacy, label: legacy }];
  }, [baseSettlementTermsOptions, editing?.settlement_method, createSeed]);

  useEffect(() => {
    if (!active) return;
    let cancelled = false;
    if (editing) {
      setPreviewCode(null);
      setEffectiveRuleCode(null);
      setEffectiveAutoGen(null);
      const planRows = buildReviewDeptPlanFormRows(editing.review_dept_plan);
      form.setFieldsValue({
        review_code: editing.review_code,
        customer_id: editing.customer_id,
        customer_name: editing.customer_name,
        customer_code: editing.customer_code,
        customer_contact: editing.customer_contact,
        customer_phone: editing.customer_phone,
        project_name: editing.project_name,
        review_date: editing.review_date ? dayjs(editing.review_date) : undefined,
        delivery_date: editing.delivery_date ? dayjs(editing.delivery_date) : undefined,
        urgency: coerceSalesReviewUrgencyForForm(editing.urgency),
        risk_level: editing.risk_level || 'medium',
        settlement_terms_code: salesReviewSettlementToForm(editing.settlement_method),
        payment_terms_days: salesReviewPaymentCycleToFormDays(editing.payment_cycle),
        price_type: normalizeSalesPriceType(editing.price_type),
        currency_code: editing.currency_code ?? DEFAULT_SALES_REVIEW_CURRENCY,
        exchange_rate:
          editing.exchange_rate != null && Number(editing.exchange_rate) > 0
            ? Number(editing.exchange_rate)
            : 1,
        remarks: editing.remarks,
        attachments: mapAttachmentsToUploadList(editing.attachments),
        review_dept_plan_rows: planRows,
        salesman_id: editing.salesman_id ?? undefined,
        salesman_name: editing.salesman_name ?? undefined,
        department_id: editing.department_id ?? undefined,
        department_name: editing.department_name ?? undefined,
        items: (editing.items || []).map((it) => ({
          material_id: it.material_id ?? undefined,
          material_code: it.material_code,
          material_name: it.material_name,
          material_spec: it.material_spec ?? undefined,
          material_model: it.material_model ?? undefined,
          partner_material_code: it.partner_material_code ?? undefined,
          partner_material_name: it.partner_material_name ?? undefined,
          ...pickDocumentLineDualQuantityFields(it as unknown as Record<string, unknown>),
          is_gift: Boolean(it.is_gift),
          gift_ref_unit_price: it.gift_ref_unit_price ?? undefined,
          variant_attributes: parseVariantAttributesValue(it.variant_attributes) ?? undefined,
          attachments: mapAttachmentsToUploadList(it.attachments),
          material_unit: it.material_unit ?? undefined,
          quantity: Number(it.quantity) || 1,
          unit_price: Number(it.unit_price) || 0,
          tax_rate: Number(it.tax_rate) || 0,
          delivery_date: it.delivery_date ? dayjs(String(it.delivery_date)) : undefined,
          notes: it.notes ?? undefined,
        })),
      });
      void ensureMaterialsByIds(
        (editing.items || [])
          .map((it) => Number(it.material_id))
          .filter((id) => Number.isFinite(id) && id > 0),
      );
      const reviewerIds = planRows
        .map((r) => r.assigned_reviewer_id)
        .filter((id): id is number => typeof id === 'number' && id > 0);
      if (editing.salesman_id) {
        void resolveUserUuidById(editing.salesman_id).then((uuid) => {
          if (cancelled || !uuid) return;
          form.setFieldsValue({ initiator_uuid: uuid });
        });
      }
      if (reviewerIds.length) {
        void resolveUserDisplay({ user_ids: reviewerIds }).then((users) => {
          if (cancelled) return;
          const uuidById = new Map(users.map((u) => [u.id, u.uuid]));
          const hydrated: ReviewDeptPlanFormRow[] = planRows.map((r) => ({
            ...r,
            reviewer_uuid:
              r.assigned_reviewer_id != null ? uuidById.get(r.assigned_reviewer_id) : undefined,
          }));
          form.setFieldsValue({ review_dept_plan_rows: hydrated });
        });
      }
      return () => {
        cancelled = true;
      };
    }
    setPreviewCode(null);
    const initiatorId = Number(currentUser?.id);
    const initiatorName = normalizeUserDisplayName(
      currentUser?.full_name || currentUser?.username || currentUser?.name,
    );
  form.setFieldsValue({
      review_code: undefined,
      urgency: 'normal',
      risk_level: 'medium',
      review_date: dayjs(),
      price_type: DEFAULT_SALES_PRICE_TYPE,
      currency_code: DEFAULT_SALES_REVIEW_CURRENCY,
      exchange_rate: 1,
      review_dept_plan_rows: [],
      initiator_uuid: currentUser?.uuid,
      salesman_id: Number.isFinite(initiatorId) && initiatorId > 0 ? initiatorId : undefined,
      salesman_name: initiatorName || undefined,
      items: [
        {
          material_id: undefined,
          material_code: '',
          material_name: '',
          quantity: 1,
          unit_price: 0,
          tax_rate: 0,
        },
      ],
    });
    void (async () => {
      let ruleCode = getPageRuleCode(SALES_REVIEW_PAGE_CODE);
      let autoGen = isAutoGenerateEnabled(SALES_REVIEW_PAGE_CODE);
      try {
        const pageConfig = await getCodeRulePageConfig(SALES_REVIEW_PAGE_CODE);
        if (cancelled) return;
        if (pageConfig?.ruleCode) {
          ruleCode = pageConfig.ruleCode;
          autoGen = !!pageConfig.autoGenerate;
        }
      } catch {
        // 配置加载失败时沿用页面默认编码规则
      }
      if (cancelled) return;
      setEffectiveRuleCode(ruleCode ?? null);
      setEffectiveAutoGen(autoGen);
      if (autoGen && ruleCode) {
        try {
          const codeResponse = await testGenerateCode({ rule_code: ruleCode });
          if (cancelled) return;
          const preview = codeResponse.code ?? null;
          setPreviewCode(preview);
          form.setFieldsValue({ review_code: preview ?? undefined });
        } catch {
          if (!cancelled) setPreviewCode(null);
        }
      } else {
        setPreviewCode(null);
      }
      if (createSeed && !cancelled) {
        applyCreateSeedToForm(form, createSeed);
        const seedItems = createSeed.items;
        if (Array.isArray(seedItems)) {
          void ensureMaterialsByIds(
            seedItems
              .map((it) => Number((it as Record<string, unknown>).material_id))
              .filter((id) => Number.isFinite(id) && id > 0),
          );
        }
      }
      if (!cancelled && currentUser) {
        applyDepartmentFromInitiator(currentUser);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [active, editing, form, createSeed, currentUser, departmentOptions]);

  useEffect(() => {
    if (!active || !registerSubmit) return;
    registerSubmit(() => {
      void submit();
    });
  }, [active, registerSubmit]); // eslint-disable-line react-hooks/exhaustive-deps

  const buildItems = (rawItems: unknown): SalesReviewItemInput[] =>
    normalizeFormListItems<LineFormRow>(rawItems)
      .map((it) => {
        const material_code = String(it.material_code ?? '').trim();
        const material_name = String(it.material_name ?? '').trim();
        if (!material_code || !material_name) return null;
        const quantity = Number(it.quantity);
        if (!Number.isFinite(quantity) || quantity <= 0) return null;
        const giftFields = mapGiftFieldsForSubmit(it as unknown as Record<string, unknown>);
        const unitPrice = Number(it.unit_price ?? 0);
        return {
          material_id: it.material_id != null ? Number(it.material_id) : null,
          material_code,
          material_name,
          material_spec: it.material_spec || null,
          material_model: it.material_model || null,
          partner_material_code: it.partner_material_code || null,
          partner_material_name: it.partner_material_name || null,
          material_unit: it.material_unit || null,
          quantity,
          is_gift: giftFields.is_gift,
          gift_ref_unit_price: giftFields.is_gift ? giftFields.gift_ref_unit_price : undefined,
          unit_price: giftFields.is_gift
            ? 0
            : Number.isFinite(unitPrice) && unitPrice >= 0
              ? unitPrice
              : 0,
          tax_rate: Number(it.tax_rate ?? 0) || 0,
          delivery_date: toApiDateString(it.delivery_date) || null,
          notes: it.notes || null,
          ...pickDocumentLineDualQuantityFields(it as unknown as Record<string, unknown>),
          // 赠品标记 / 参考价 / 变体属性 / 行附件随评审行带到销售订单行
          variant_attributes: parseVariantAttributesValue(it.variant_attributes) ?? null,
          attachments: normalizeDocumentAttachments(
            it.attachments as Parameters<typeof normalizeDocumentAttachments>[0],
          ),
        } as SalesReviewItemInput;
      })
      .filter(Boolean) as SalesReviewItemInput[];

  const submit = async () => {
    const values = await form.validateFields();
    const items = buildItems(resolveFormListFieldForSubmit({ current: form }, values, 'items'));
    if (!items.length) {
      message.error(t('app.kuaizhizao.salesReview.itemsRequired'));
      return;
    }
    const planRows = (values.review_dept_plan_rows || []) as ReviewDeptPlanFormRow[];
    if (!planRows.length || planRows.some((r) => !r?.dept_code || !r?.reviewer_uuid)) {
      message.error(
        planRows.length
          ? t('app.kuaizhizao.salesReview.reviewerRequired')
          : t('app.kuaizhizao.salesReview.deptPlanRequired'),
      );
      return;
    }
    let reviewDeptPlan: Awaited<ReturnType<typeof resolveReviewDeptPlanPayload>>;
    try {
      reviewDeptPlan = await resolveReviewDeptPlanPayload(planRows);
    } catch {
      message.error(t('app.kuaizhizao.salesReview.reviewerRequired'));
      return;
    }
    if (!reviewDeptPlan.length || reviewDeptPlan.length !== planRows.length) {
      message.error(t('app.kuaizhizao.salesReview.reviewerRequired'));
      return;
    }
    let reviewCode = String(values.review_code || '').trim() || undefined;
    if (!isEdit) {
      const submitRuleCode = effectiveRuleCode || getPageRuleCode(SALES_REVIEW_PAGE_CODE);
      const submitAutoEnabled = effectiveAutoGen ?? isAutoGenerateEnabled(SALES_REVIEW_PAGE_CODE);
      if (submitAutoEnabled && submitRuleCode && (reviewCode === previewCode || !reviewCode)) {
        try {
          const codeResponse = await generateCode({ rule_code: submitRuleCode });
          reviewCode = codeResponse.code || undefined;
        } catch (err) {
          message.error(getApiErrorMessage(err, t('app.kuaizhizao.salesReview.generateCodeFailed')));
          return;
        }
      }
      if (!reviewCode) {
        message.error(t('app.kuaizhizao.salesReview.codeRequired'));
        return;
      }
    }

    const customerOpt = customerOptions.find((o) => o.value === Number(values.customer_id));
    // 汇率：本位币恒为 1；外币必须是正数
    const exchangeRate = resolveSalesDocumentExchangeRate({
      currencyCode: values.currency_code,
      exchangeRate: values.exchange_rate,
      baseCurrency: reviewBaseCurrency,
    });
    if (exchangeRate == null) {
      message.error(t('app.kuaizhizao.salesOrder.exchangeRateRequired'));
      return;
    }
    const flowExtras = documentFlowSubmitExtrasRef?.current;
    const seed = createSeed;
    const payload: SalesReviewCreatePayload = {
      ...(isEdit ? {} : { review_code: reviewCode }),
      customer_id: Number(values.customer_id),
      customer_code: values.customer_code || customerOpt?.code || null,
      customer_name: values.customer_name || customerOpt?.name || customerOpt?.label || '',
      customer_contact: values.customer_contact || null,
      customer_phone: values.customer_phone || null,
      project_name: String(values.project_name || '').trim(),
      review_date: toApiDateString(values.review_date) || null,
      delivery_date: toApiDateString(values.delivery_date) || null,
      urgency: values.urgency || 'normal',
      risk_level: values.risk_level || 'medium',
      settlement_method: salesReviewFormSettlementToApi(values.settlement_terms_code),
      payment_cycle: salesReviewFormDaysToPaymentCycle(values.payment_terms_days),
      price_type: salesFormPriceType(values.price_type),
      currency_code: String(values.currency_code ?? '').trim() || DEFAULT_SALES_REVIEW_CURRENCY,
      exchange_rate: exchangeRate,
      delivery_location: values.delivery_location || (seed?.delivery_location as string | undefined) || null,
      transport_method: values.transport_method || (seed?.transport_method as string | undefined) || null,
      remarks: values.remarks || null,
      attachments: normalizeDocumentAttachments(values.attachments),
      quotation_id: (seed?.quotation_id as number | undefined) ?? null,
      quotation_code: (seed?.quotation_code as string | undefined) ?? null,
      salesman_id: values.salesman_id != null ? Number(values.salesman_id) : null,
      salesman_name: String(values.salesman_name ?? '').trim() || null,
      ...resolvePurchaseDepartmentPayload(
        values.department_id,
        resolveDepartmentName,
        values.department_name,
      ),
      items,
      review_dept_plan: reviewDeptPlan,
      ...(flowExtras?.documentFlowSourceType
        ? {
            documentFlowSourceType: flowExtras.documentFlowSourceType,
            documentFlowSourceId: flowExtras.documentFlowSourceId,
            documentFlowSourceItemIds: flowExtras.documentFlowSourceItemIds,
          }
        : {}),
    };
    if (!payload.customer_name) {
      message.error(t('app.kuaizhizao.salesReview.customerRequired'));
      return;
    }
    setSubmitting(true);
    try {
      const row = editing
        ? await salesReviewApi.update(editing.id, payload)
        : await salesReviewApi.create(payload);
      message.success(t('common.saveSuccess'));
      onSuccess?.(row);
    } catch (err) {
      message.error(getApiErrorMessage(err, t('common.saveFailed')));
    } finally {
      setSubmitting(false);
    }
  };

  if (!active) return null;

  return (
    <div className="form-modal-content-inner">
    <ProForm form={form} layout="vertical" submitter={false} scrollToFirstError onFinish={() => void submit()}>
      <DetailDrawerSection titleAccent title={t('app.uniDetail.sectionBasic')}>
        <div className="document-form-untitled-groups">
          <div className="document-form-untitled-group">
            <Form.Item name="customer_code" hidden>
              <Input />
            </Form.Item>
            <Form.Item name="customer_name" hidden>
              <Input />
            </Form.Item>
            <Form.Item name="department_name" hidden>
              <Input />
            </Form.Item>
            <Row gutter={SALES_FORM_ROW_GUTTER} wrap={false}>
              <Col {...salesReviewFifthCol(0)}>
                <Form.Item
                  name="review_code"
                  label={t('app.kuaizhizao.salesReview.fieldReviewCode')}
                  rules={
                    isEdit
                      ? undefined
                      : [{ required: true, whitespace: true, message: t('app.kuaizhizao.salesReview.codeRequired') }]
                  }
                >
                  <Input
                    maxLength={120}
                    disabled={isEdit}
                    placeholder={
                      (effectiveAutoGen ?? isAutoGenerateEnabled(SALES_REVIEW_PAGE_CODE))
                        ? t('app.kuaizhizao.quotation.form.codeAutoGenerate')
                        : t('app.kuaizhizao.salesReview.codeRequired')
                    }
                  />
                </Form.Item>
              </Col>
              <Col {...salesReviewFifthCol(1)}>
                <Form.Item
                  name="customer_id"
                  label={t('app.kuaizhizao.salesReview.fieldCustomer')}
                  rules={[{ required: true, message: t('common.required') }]}
                >
                  <UniDropdown
                    ref={customerDropdownRef}
                    showSearch
                    optionFilterProp="label"
                    options={customerOptions}
                    onChange={(val) => {
                      const id = Number(val);
                      const opt = customerOptions.find((o) => o.value === id);
                      const full =
                        customers.find((c) => getCustomerId(c) === id) ?? null;
                      applyCustomerFormFields(
                        { current: form as unknown as ProFormInstance },
                        full,
                        { customerList: customers, paymentTermsOptions: [] },
                      );
                      form.setFieldsValue({
                        customer_code: opt?.code,
                        customer_name: opt?.name || opt?.label,
                      });
                    }}
                  />
                </Form.Item>
              </Col>
              <Col {...salesReviewFifthCol(2)}>
                <Form.Item
                  name="project_name"
                  label={t('app.kuaizhizao.salesReview.fieldProjectName')}
                  rules={[{ required: true, message: t('common.required') }]}
                >
                  <Input maxLength={200} />
                </Form.Item>
              </Col>
              <Col {...salesReviewFifthCol(3)}>
                <Form.Item name="customer_contact" label={t('app.kuaizhizao.salesReview.fieldContact')}>
                  <Input maxLength={100} />
                </Form.Item>
              </Col>
              <Col {...salesReviewFifthCol(4)}>
                <Form.Item name="customer_phone" label={t('app.kuaizhizao.salesReview.fieldPhone')}>
                  <Input maxLength={50} />
                </Form.Item>
              </Col>
            </Row>
            <Row gutter={SALES_FORM_ROW_GUTTER} wrap={false}>
              <Col {...salesReviewFifthCol(0)}>
                <EquipmentPersonSelect
                  uuidFieldName="initiator_uuid"
                  idFieldName="salesman_id"
                  nameFieldName="salesman_name"
                  label={t('app.kuaizhizao.salesReview.fieldReviewInitiator')}
                  formRef={formRef}
                  required
                  onUserChange={applyDepartmentFromInitiator}
                />
              </Col>
              <Col {...salesReviewFifthCol(1)}>
                <Form.Item
                  name="department_id"
                  label={t('app.kuaizhizao.salesReview.fieldInitiatorDepartment')}
                  rules={[{ required: true, message: t('app.kuaizhizao.salesReview.initiatorDepartmentRequired') }]}
                >
                  <UniDropdown
                    showSearch
                    optionFilterProp="label"
                    allowClear
                    loading={departmentOptionsLoading}
                    options={departmentOptions}
                    placeholder={t('app.kuaizhizao.materialBorrow.field.selectDepartment')}
                    style={{ width: '100%' }}
                    onChange={(val) => {
                      const id = val != null && val !== '' ? Number(val) : undefined;
                      form.setFieldsValue({
                        department_name: id ? resolveDepartmentName(id) : undefined,
                      });
                    }}
                  />
                </Form.Item>
              </Col>
              <Col {...salesReviewFifthCol(2)}>
                <Form.Item name="review_date" label={t('app.kuaizhizao.salesReview.fieldReviewDate')}>
                  <DatePicker
                    style={{ width: '100%' }}
                    onChange={() => {
                      void applyReviewExchangeRate();
                    }}
                  />
                </Form.Item>
              </Col>
              <Col {...salesReviewFifthCol(3)}>
                <Form.Item name="delivery_date" label={t('app.kuaizhizao.salesReview.fieldDeliveryDate')}>
                  <DatePicker style={{ width: '100%' }} />
                </Form.Item>
              </Col>
              <Col {...salesReviewFifthCol(4)}>
                <Form.Item
                  name="settlement_terms_code"
                  label={t('app.kuaizhizao.salesOrder.settlementTerms')}
                >
                  <UniDropdown
                    allowClear
                    showSearch
                    optionFilterProp="label"
                    options={settlementTermsOptions}
                    placeholder={t('app.kuaizhizao.salesOrder.selectSettlementTerms')}
                    style={{ width: '100%' }}
                  />
                </Form.Item>
              </Col>
            </Row>
            {/* 价格口径：币种 / 汇率（价类开关在明细表标题左侧）；下推销售订单沿用 */}
            <Form.Item name="price_type" hidden>
              <Input />
            </Form.Item>
            {/* 17-49：付款周期、收货地址、发货方式、币种汇率、紧急程度同一行；有关联报价时币种汇率排第五格，紧急程度 / 风险等级顺延下一行 */}
            <Row gutter={SALES_FORM_ROW_GUTTER} wrap={false}>
              <Col {...salesReviewFifthCol(0)}>
                <Form.Item
                  name="payment_terms_days"
                  label={t('app.kuaizhizao.salesOrder.paymentCycle')}
                  tooltip={t('app.kuaizhizao.salesOrder.paymentCycleDaysHint')}
                >
                  <InputNumber
                    min={0}
                    precision={0}
                    style={{ width: '100%' }}
                    placeholder={t('app.kuaizhizao.salesOrder.paymentCycleDaysPlaceholder')}
                  />
                </Form.Item>
              </Col>
              {/* 交付：送货地点 / 运输方式随报价带来，下推销售订单落到收货地址 / 发货方式 */}
              <Col {...salesReviewFifthCol(1)}>
                <Form.Item
                  name="delivery_location"
                  label={t('app.kuaizhizao.salesOrder.shippingAddress')}
                >
                  <Input maxLength={200} />
                </Form.Item>
              </Col>
              <Col {...salesReviewFifthCol(2)}>
                <DictionarySelect
                  dictionaryCode="SHIPPING_METHOD"
                  name="transport_method"
                  label={t('app.kuaizhizao.salesOrder.shippingMethod')}
                  placeholder={t('app.kuaizhizao.salesOrder.selectShippingMethod')}
                  formRef={formRef}
                  valueEqualsLabel={false}
                />
              </Col>
              {editing?.quotation_code ? (
                <Col {...salesReviewFifthCol(3)}>
                  <Form.Item label={t('app.kuaizhizao.customerFollowUp.fieldLinkedQuotation')}>
                    {editing.quotation_id ? (
                      <Typography.Link
                        onClick={() => linkedDetail?.openLinkedDocumentDetail('quotation', editing.quotation_id!)}
                      >
                        {editing.quotation_code}
                      </Typography.Link>
                    ) : (
                      <Typography.Text>{editing.quotation_code}</Typography.Text>
                    )}
                  </Form.Item>
                </Col>
              ) : null}
              {/* 币种与汇率合占一格 */}
              <Col {...salesReviewFifthCol(editing?.quotation_code ? 4 : 3)}>
                <Row gutter={8} wrap={false}>
                  <Col flex="1 1 0" style={{ minWidth: 0 }}>
                    <DictionarySelect
                      dictionaryCode="CURRENCY"
                      name="currency_code"
                      label={t('app.kuaizhizao.quotation.form.currency')}
                      placeholder={t('app.kuaizhizao.quotation.form.selectCurrency')}
                      formRef={formRef}
                      valueEqualsLabel={false}
                      onChange={(value) => {
                        void applyReviewExchangeRate(value);
                      }}
                    />
                  </Col>
                  <Col flex="1 1 0" style={{ minWidth: 0 }}>
                    <SalesDocumentExchangeRateField baseCurrency={reviewBaseCurrency} />
                  </Col>
                </Row>
              </Col>
              {editing?.quotation_code ? null : (
                <SalesReviewUrgencyCol t={t} slotIndex={4} />
              )}
            </Row>
            <Row gutter={SALES_FORM_ROW_GUTTER} wrap={false}>
              {editing?.quotation_code ? (
                <>
                  <SalesReviewUrgencyCol t={t} slotIndex={0} />
                  <SalesReviewRiskCol t={t} slotIndex={1} />
                </>
              ) : (
                <SalesReviewRiskCol t={t} slotIndex={0} />
              )}
            </Row>
          </div>
          <div className="document-form-untitled-group">
            <ReviewDeptPlanFormItem />
          </div>
        </div>
      </DetailDrawerSection>

      <DetailDrawerSection titleAccent title={t('app.uniDetail.sectionLines')}>
      <DocumentDetailTableStyles />
      <UniTableDetail
        name="items"
        title={t('app.kuaizhizao.salesReview.itemsTitle')}
        required
        requiredMessage={t('app.kuaizhizao.salesReview.itemsRequired')}
        leftExtra={
          <PriceTypeSwitch
            checked={salesFormPriceType(watchedPriceType) === 'tax_inclusive'}
            onChange={(next) => {
              form.setFieldValue('price_type', next ? 'tax_inclusive' : 'tax_exclusive');
            }}
          />
        }
        headerExtra={
          <Space size={8}>
            <Button
              type="default"
              icon={<PlusOutlined />}
              onClick={() => {
                const items = [
                  ...normalizeFormListItems<Record<string, unknown>>(form.getFieldValue('items')),
                ];
                items.push({
                  material_id: undefined,
                  material_code: '',
                  material_name: '',
                  quantity: 1,
                  unit_price: 0,
                  tax_rate: 0,
                });
                form.setFieldsValue({ items });
              }}
            >
              {t('common.addDetail')}
            </Button>
          </Space>
        }
        disabledAdd
        minRows={1}
        initialValue={{
          material_id: undefined,
          material_code: '',
          material_name: '',
          quantity: 1,
          unit_price: 0,
          tax_rate: 0,
        }}
        tableProps={DOCUMENT_DETAIL_TABLE_PROPS}
        columns={[
          /* 物料组（评审裁剪价税，保留规格型号） */
          {
            title: t('app.kuaizhizao.salesReview.colMaterial'),
            dataIndex: 'material_id',
            width: DOCUMENT_DETAIL_COL_WIDTH.material,
            ...DOCUMENT_DETAIL_TEXT_COL,
            render: (_: unknown, __: unknown, index: number) => (
              <>
                <UniMaterialSelect
                  name={[index, 'material_id']}
                  label=""
                  placeholder={t('app.kuaizhizao.salesReview.selectMaterial')}
                  required
                  size={DOCUMENT_DETAIL_CONTROL_SIZE}
                  listFieldKey={index}
                  listFieldName="items"
                  fillMapping={withMaterialLineFillMapping({
                    material_unit: 'baseUnit',
                  })}
                  formItemProps={{ style: { margin: 0 } }}
                  showAdvancedSearch
                  onChange={(_val, material) => {
                    if (material && !Array.isArray(material)) mergeMaterialsCache([material]);
                  }}
                />
                <Form.Item name={[index, 'material_code']} hidden>
                  <Input />
                </Form.Item>
                <Form.Item name={[index, 'material_name']} hidden>
                  <Input />
                </Form.Item>
                <Form.Item name={[index, 'material_spec']} hidden>
                  <Input />
                </Form.Item>
                <Form.Item name={[index, 'material_unit']} hidden>
                  <Input />
                </Form.Item>
              </>
            ),
          },
          /* 物料组：变体属性（配置件），随评审行带到销售订单行 */
          {
            title: t('app.kuaizhizao.salesOrder.variantAttributes'),
            dataIndex: 'variant_attributes',
            width: 240,
            ...DOCUMENT_DETAIL_TEXT_COL,
            render: (_: unknown, __: unknown, index: number) => (
              <OrderLineVariantAttributesCell
                form={form as unknown as FormInstance}
                rowIndex={index}
                materials={materials}
              />
            ),
          },
          ...buildDocumentDetailSpecModelFormColumns(t, {
            includeTotalStock: true,
            textCol: DOCUMENT_DETAIL_TEXT_COL,
          }),
          /* 物料组：客户料号 / 品名（报价带入或保存时按客户映射补全，下推销售订单沿用） */
          ...buildDocumentDetailPartnerMaterialFormColumns(t, 'customer', {
            textCol: DOCUMENT_DETAIL_TEXT_COL,
          }),
          /* 数量组 */
          ...buildDocumentLineDualQuantityPairColumns({
            t,
            getForm: () => form as unknown as ProFormInstance,
            quantityField: 'quantity',
            unitField: 'material_unit',
            scenario: 'sale',
            width: 168,
            columnSpread: DOCUMENT_DETAIL_TEXT_COL,
          }),
          /* 价格组（简化）：赠品行单价为 0、不可改，原单价转作参考价 */
          {
            title: t('app.kuaizhizao.salesReview.colUnitPrice'),
            dataIndex: 'unit_price',
            width: 120,
            render: (_: unknown, __: unknown, index: number) => (
              <Form.Item name={[index, 'unit_price']} style={{ margin: 0 }}>
                <LineUnitPriceInput index={index} />
              </Form.Item>
            ),
          },
          /* 价格组：行税率随行下推到销售订单，不再由下游写死 */
          {
            title: t('app.kuaizhizao.salesOrder.taxRate'),
            dataIndex: 'tax_rate',
            width: 104,
            render: (_: unknown, __: unknown, index: number) => (
              <Form.Item name={[index, 'tax_rate']} style={{ margin: 0 }}>
                <InputNumber
                  min={0}
                  max={100}
                  precision={2}
                  addonAfter="%"
                  style={{ width: '100%' }}
                  size={DOCUMENT_DETAIL_CONTROL_SIZE}
                />
              </Form.Item>
            ),
          },
          {
            title: t('app.kuaizhizao.salesReview.colAmount'),
            dataIndex: 'amount',
            width: 110,
            render: (_: unknown, __: unknown, index: number) => <LineAmountCell index={index} />,
          },
          /* 时效组：行交期，不填取评审头交期 */
          {
            title: t('app.kuaizhizao.salesOrder.lineDeliveryDate'),
            dataIndex: 'delivery_date',
            width: 150,
            render: (_: unknown, __: unknown, index: number) => (
              <Form.Item name={[index, 'delivery_date']} style={{ margin: 0 }}>
                <DatePicker style={{ width: '100%' }} size={DOCUMENT_DETAIL_CONTROL_SIZE} />
              </Form.Item>
            ),
          },
          /* 价格组：赠品开关（物料可赠送才可开），随评审行带到销售订单行 */
          {
            title: t('app.kuaizhizao.sales.isGift'),
            dataIndex: 'is_gift',
            width: 72,
            align: 'center' as const,
            render: (_: unknown, __: unknown, index: number) => (
              <Form.Item noStyle shouldUpdate={(prev: any, curr: any) => prev?.items !== curr?.items}>
                {({ getFieldValue }) => {
                  const items = normalizeFormListItems<LineFormRow>(getFieldValue('items'));
                  const row = items[index] ?? {};
                  const material = materials.find((m) => m.id === Number(row.material_id));
                  const giftable = resolveMaterialGiftable(material);
                  return (
                    <Form.Item name={[index, 'is_gift']} valuePropName="checked" style={{ margin: 0 }}>
                      <Switch
                        size="small"
                        disabled={!row.material_id || !giftable}
                        title={
                          row.material_id && !giftable
                            ? t('app.kuaizhizao.sales.materialNotGiftable')
                            : undefined
                        }
                        onChange={(checked) => {
                          const nextItems = [...items];
                          nextItems[index] = applyGiftToggleToLine(row, checked, material);
                          form.setFieldsValue({ items: nextItems });
                        }}
                      />
                    </Form.Item>
                  );
                }}
              </Form.Item>
            ),
          },
          /* 行说明：行附件（来源报价行随行带来），随评审行带到销售订单行 */
          buildDocumentLineAttachmentsFormColumn(t, 'sales_review_attachments'),
        ]}
      />
        <Form.Item name="remarks" label={t('common.remark')} style={{ marginTop: 16, marginBottom: 0 }}>
          <Input.TextArea rows={3} maxLength={1000} showCount />
        </Form.Item>
      </DetailDrawerSection>

      <DetailDrawerSection titleAccent title={t('app.uniDetail.sectionAttachments')} marginBottom={0}>
        <DocumentAttachmentsField category="sales_review_attachments" label={false} />
      </DetailDrawerSection>
    </ProForm>
    </div>
  );
};

export default SalesReviewFormModal;

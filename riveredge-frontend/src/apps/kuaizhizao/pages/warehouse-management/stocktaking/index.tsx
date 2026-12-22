/**
 * 库存盘点管理页面
 *
 * 提供库存盘点单的管理功能，包括创建盘点单、执行盘点、处理差异等。
 *
 * Author: Luigi Lu
 * Date: 2026-01-15
 */

import React, { useRef, useState, useCallback, useMemo, useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import {
  useWarehouseTrackingFlags,
} from '../shared/warehouseTrackingFlags';
import { useNumericPrecisionPlaces, buildNumericInputNumberProps } from '../../../../../hooks/useNumericPrecision';
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { useInvalidateMenuBadgeCounts } from '../../../../../hooks/useInvalidateMenuBadgeCounts';
import { useResourcePermissions } from '../../../../../hooks/useResourcePermissions';
import {
  ActionType,
  ProColumns,
  ProDescriptionsItemProps,
  ProForm,
  ProFormSelect,
  ProFormText,
  ProFormDatePicker,
  ProFormTextArea,
  ProFormDigit,
  ProFormSwitch,
  type ProFormInstance,
} from '@ant-design/pro-components';
import { App, Button, Tag, Space, Modal, Spin, Table, Row, Col, InputNumber, Descriptions, Typography, Form, Select } from 'antd';
import { ArrowLeftOutlined, PlusOutlined, EyeOutlined, PlayCircleOutlined, CheckCircleOutlined, DatabaseOutlined, RollbackOutlined, SaveOutlined } from '@ant-design/icons';
import { rowActionKind, rowActionLabelKeep } from '../../../../../components/uni-action';
import { ActionConfirmPopconfirm } from '../../../../../components/action-confirm';
import { useNewShortcut } from '../../../../../hooks/useNewShortcut';
import { withSingleNewShortcutHint } from '../../../../../utils/globalNewShortcut';
import { UniTable, type UniTableRequestMeta } from '../../../../../components/uni-table';
import {
  UniTableStackedPrimaryCell,
} from '../../../../../components/uni-table/stackedPrimaryColumn';
import { UNI_TABLE_MARKER_BADGE_COLUMN_DEFAULTS } from '../../../../../utils/uniTableLayoutColumns';
import {
  DOCUMENT_LINE_MATERIALS_COLUMN_WIDTH_FLAGS,
  renderDocumentLineMaterialsPreview,
} from '../../sales-management/shared/documentLineMaterialsPreview';
import { UniWarehouseSelect } from '../../../../../components/uni-warehouse-select';
import CodeField from '../../../../../components/code-field';
import { UniMaterialSelect } from '../../../../../components/uni-material-select';
import {
  DOCUMENT_DETAIL_PAGE_TITLE_STYLE,
  DocumentFormPageHeaderActions,
  DocumentFormPageLayout,
  ListPageTemplate,
  FormModalTemplate,
  DetailDrawerTemplate,
  useDetailDrawerDescriptionItems,
  detailDrawerBasicColumn,
  MODAL_CONFIG,
  DRAWER_CONFIG,
  WAREHOUSE_DETAIL_TABLE_STYLES,
} from '../../../../../components/layout-templates';
import { useLeaveFormTab } from '../../../../../components/uni-tabs/navigateClosingTab';
import { useSubmitShortcut } from '../../../../../hooks/useSubmitShortcut';
import { STOCKTAKING_LIST_PATH, stocktakingCreatePath } from './stocktakingPaths';
import { stocktakingApi, inventoryReportApi } from '../../../services/stocktaking';
import { getStocktakingLifecycle } from '../../../utils/stocktakingLifecycle';
import { UniLifecycle, UniLifecycleStepper } from '../../../../../components/uni-lifecycle';
import dayjs from 'dayjs';
import DocumentAttachmentsField from '../../../components/DocumentAttachmentsField';
import { normalizeDocumentAttachments } from '../../../utils/documentAttachments';
import { formatDateTime, formatQuantity, formatCurrencyAmount } from '../../../../../utils/format';
import {
  encodeSingleOrInQuery,
  pickProTableFilterValues,
  withColumnHeaderFilters,
} from '../../../../../utils/proTableColumnFilters';
import { getAntdModal } from '../../../../../utils/antdAppApis';
import { formatQuantityWithUnit } from '../../../../../utils/materialUnitDisplay';
import { formDateRangeFormItemProps, toApiDateTimeString, nowSiteDateTimeString } from '../../../../../utils/formDate';
import { alignDescriptionColumns, alignProColumns } from '../../sales-management/shared/documentFieldAlignment';
import { WAREHOUSE_DOC_LIST_FIELD_RANK } from '../shared/warehouseDocListFieldRank';
import { renderStocktakingTypeMarkerTag } from '../shared/warehouseMarkerTags';
import { buildDocumentAuditColumns } from '../../shared/documentAuditColumns';
import {
  WAREHOUSE_DOC_PINNED_STATUS_FIELD,
  buildStocktakingTypeValueEnum,
  buildWarehouseWorkflowStatusValueEnum,
  normalizeWarehouseListResponse,
  resolveStocktakingListParams,
} from '../../../utils/warehouseListCore';
import { buildDocumentListHelpViewConfig, DOCUMENT_LIST_HELP_KEYS } from '../../../../../components/page-help-wiki';
import { useToolbarSyncPushFlags } from '../../../../../hooks/useToolbarSyncPushFlags';
import { SyncPushHubButton } from '../../../../../components/sync-push-hub';
import StocktakingSurplusDocumentPushPanel from './StocktakingSurplusDocumentPushPanel';
import { useCustomFields } from '../../../../../hooks/useCustomFields';
import { useCustomFieldsForList } from '../../../../../hooks/useCustomFieldsForList';
import {
  CustomFieldsFormSection,
  CustomFieldsDetailSection,
  hasCustomFieldsDetailContent,
} from '../../../../../components/custom-fields';
import { useWarehouseDepartmentOptions } from '../shared/warehouseDepartmentOptions';
import { useWarehouseLocationOptions } from '../../../hooks/useWarehouseLocationOptions';
import { formatApiErrorDetail } from '../../../../../services/api';

const STOCKTAKING_CUSTOM_FIELD_TABLE = 'apps_kuaizhizao_stocktakings';

interface Stocktaking {
  id?: number;
  uuid?: string;
  code?: string;
  kingdee_surplus_bill_no?: string | null;
  kingdee_deficit_bill_no?: string | null;
  warehouse_id?: number;
  warehouse_name?: string;
  /** 经办部门（id + 名称快照；没传时取制单人所在部门） */
  department_id?: number;
  department_name?: string;
  stocktaking_date?: string;
  status?: string;
  stocktaking_type?: string;
  line_granularity?: string;
  include_zero_stock?: boolean;
  total_items?: number;
  counted_items?: number;
  total_differences?: number;
  total_difference_amount?: number;
  remarks?: string;
  created_at?: string;
  updated_at?: string;
  items?: StocktakingItem[];
}

interface StocktakingItem {
  id?: number;
  uuid?: string;
  stocktaking_id?: number;
  line_no?: number;
  material_id?: number;
  material_code?: string;
  material_name?: string;
  material_spec?: string;
  material_unit?: string;
  warehouse_id?: number;
  location_id?: number;
  /** null = 旧明细没记库位；'' = 快照时该批次行未分库位 */
  location_code?: string | null;
  batch_no?: string;
  /** 所盘点批次的生产日期 / 有效期快照 */
  production_date?: string;
  expiry_date?: string;
  book_quantity?: number;
  actual_quantity?: number;
  difference_quantity?: number;
  unit_price?: number;
  difference_amount?: number;
  counted_by?: number;
  counted_by_name?: string;
  counted_at?: string;
  status?: string;
  remarks?: string;
}

const STOCKTAKING_RESOURCE = 'kuaizhizao:warehouse-management-stocktaking';

const granularityLabel = (value: string | undefined, t: (key: string) => string) =>
  value === 'material' ? t('app.kuaizhizao.stocktaking.granularityMaterial') : t('app.kuaizhizao.stocktaking.granularityBatch');

const StocktakingPage: React.FC = () => {
  const { t } = useTranslation();
  const trackingFlags = useWarehouseTrackingFlags();
  const quantityDecimals = useNumericPrecisionPlaces('quantity');
  const navigate = useNavigate();
  const location = useLocation();
  const isCreatePage = location.pathname.endsWith('/stocktaking/new');
  const isFormPage = isCreatePage;
  const leaveStocktakingFormPage = useLeaveFormTab(STOCKTAKING_LIST_PATH);
  const formPageInitRef = useRef<string | null>(null);
  const [formSubmitting, setFormSubmitting] = useState(false);
  const [searchParams] = useSearchParams();
  const { message: messageApi } = App.useApp();
  const actionRef = useRef<ActionType>(null);
  const deepLinkOpenedRef = useRef(false);
  const { canCreate, canUpdate, canDelete, canAction } = useResourcePermissions(STOCKTAKING_RESOURCE);
  const canRevoke = canAction?.('revoke') ?? false;
  const canExecuteStocktaking = canAction?.('execute') ?? false;
  /** 开始盘点：后端 create/update 任一即可；仅 create 时也应能启动刚建的单据 */
  const canStartStocktaking = canUpdate || canCreate;
  const toolbarSyncPush = useToolbarSyncPushFlags(STOCKTAKING_RESOURCE);
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([]);
  const listRowsRef = useRef<Map<string, Stocktaking>>(new Map());
  const selectedStocktakingIdsForDocumentPush = useMemo(
    () =>
      selectedRowKeys
        .map((key) => listRowsRef.current.get(String(key)))
        .filter((row): row is Stocktaking => row != null && Number(row.id) > 0)
        .map((row) => Number(row.id)),
    [selectedRowKeys],
  );

  const invalidateMenuBadgeCounts = useInvalidateMenuBadgeCounts();
  const [itemModalVisible, setItemModalVisible] = useState(false);
  const [inventoryPickerVisible, setInventoryPickerVisible] = useState(false);
  const formRef = useRef<ProFormInstance | undefined>(undefined);
  const itemFormRef = useRef<any>(null);

  const {
    customFields: stocktakingFormCustomFields,
    customFieldValues: stocktakingFormCustomFieldValues,
    extractFormValues: extractStocktakingFormValues,
    saveCustomFieldValues: saveStocktakingCustomFieldValues,
    resetFieldValues: resetStocktakingFormFieldValues,
  } = useCustomFields({
    tableName: STOCKTAKING_CUSTOM_FIELD_TABLE,
    loadWhenOpen: true,
    open: isFormPage,
  });

  const {
    customFields: stocktakingListCustomFields,
    generateCustomFieldColumns: generateStocktakingCustomFieldColumns,
    enrichRecordsWithCustomFields: enrichStocktakingRecordsWithCustomFields,
    customFieldValues: stocktakingDetailCustomFieldValues,
    loadFieldValuesForDetail: loadStocktakingFieldValuesForDetail,
    resetDetailFieldValues: resetStocktakingDetailFieldValues,
  } = useCustomFieldsForList<Stocktaking>({ tableName: STOCKTAKING_CUSTOM_FIELD_TABLE });

  const stocktakingCustomFieldColumns = generateStocktakingCustomFieldColumns();

  // Drawer 相关状态
  const [detailDrawerVisible, setDetailDrawerVisible] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [currentStocktaking, setCurrentStocktaking] = useState<Stocktaking | null>(null);
  const [savingItemId, setSavingItemId] = useState<number | null>(null);
  const [bulkSaving, setBulkSaving] = useState(false);
  const [editingActualQty, setEditingActualQty] = useState<Record<number, number>>({});
  /** 没记库位的旧盘点明细：按库位分行记账的批次，完成盘点前在此补录库位 */
  const [editingLocation, setEditingLocation] = useState<Record<number, { id?: number; code?: string }>>({});
  const {
    options: departmentOptions,
    loading: departmentLoading,
  } = useWarehouseDepartmentOptions(isFormPage);
  const { locationOptionsFor } = useWarehouseLocationOptions();

  const [currentStocktakingForItem, setCurrentStocktakingForItem] = useState<Stocktaking | null>(null);
  const [inventoryRows, setInventoryRows] = useState<any[]>([]);
  const [inventoryLoading, setInventoryLoading] = useState(false);
  const [selectedInventoryKeys, setSelectedInventoryKeys] = useState<React.Key[]>([]);

  /**
   * 处理创建盘点单
   */
  useEffect(() => {
    if (!isFormPage) {
      formPageInitRef.current = null;
      return;
    }
    const initKey = 'create';
    if (formPageInitRef.current === initKey) return;
    formPageInitRef.current = initKey;
    resetStocktakingFormFieldValues();
    formRef.current?.resetFields();
    formRef.current?.setFieldsValue({
      stocktaking_date: dayjs(),
      stocktaking_type: 'full',
      line_granularity: 'batch',
      include_zero_stock: false,
    });
  }, [isFormPage, resetStocktakingFormFieldValues]);

  const handleCreate = () => {
    navigate(stocktakingCreatePath());
  };
  useNewShortcut(handleCreate);
  const createButtonLabel = useMemo(
    () => withSingleNewShortcutHint(t('app.kuaizhizao.stocktaking.createButton')),
    [t],
  );

  /**
   * 处理提交创建盘点单
   */
  const handleCreateSubmit = async (values: any) => {
    try {
      const { standardValues, customData } = extractStocktakingFormValues(values);
      const created = await stocktakingApi.create({
        code: standardValues.code,
        warehouse_id: standardValues.warehouse_id,
        // 名称以后端按 warehouse_id 解析为准；有值时一并提交作首选
        ...(standardValues._warehouse_name ? { warehouse_name: standardValues._warehouse_name } : {}),
        stocktaking_date: toApiDateTimeString(standardValues.stocktaking_date) ?? nowSiteDateTimeString(),
        stocktaking_type: standardValues.stocktaking_type || 'full',
        line_granularity: standardValues.line_granularity || 'batch',
        include_zero_stock: Boolean(standardValues.include_zero_stock),
        department_id:
          standardValues.department_id != null && Number(standardValues.department_id) > 0
            ? Number(standardValues.department_id)
            : undefined,
        remarks: standardValues.remarks,
        attachments: normalizeDocumentAttachments(standardValues.attachments),
      });
      const recordId = Number((created as { id?: number })?.id ?? 0);
      if (recordId > 0) {
        await saveStocktakingCustomFieldValues(recordId, customData);
      }
      messageApi.success(t('app.kuaizhizao.stocktaking.msgCreateSuccess'));
      resetStocktakingFormFieldValues();
      formRef.current?.resetFields();
      invalidateMenuBadgeCounts();
      actionRef.current?.reload();
      leaveStocktakingFormPage();
    } catch (error: any) {
      messageApi.error(error.message || t('app.kuaizhizao.stocktaking.msgCreateFailed'));
      throw error;
    }
  };

  const refreshCurrentDetail = useCallback(async (stocktakingId: number) => {
    const detail = await stocktakingApi.get(stocktakingId.toString());
    setCurrentStocktaking(detail);
    setEditingActualQty({});
    return detail;
  }, []);

  const resolveItemActualQty = useCallback(
    (item: StocktakingItem): number => {
      if (!item.id) return 0;
      const raw = editingActualQty[item.id] ?? item.actual_quantity ?? item.book_quantity ?? 0;
      return Number(raw);
    },
    [editingActualQty],
  );

  const pendingStocktakingItems = useMemo(() => {
    if (currentStocktaking?.status !== 'in_progress') return [];
    return (currentStocktaking.items ?? []).filter(
      (item): item is StocktakingItem & { id: number } =>
        item.status === 'pending' && typeof item.id === 'number',
    );
  }, [currentStocktaking]);

  const handleDetail = useCallback(async (record: Stocktaking) => {
    if (record.id == null) return;
    setDetailDrawerVisible(true);
    setDetailLoading(true);
    setCurrentStocktaking(null);
    setEditingActualQty({});
    setEditingLocation({});
    resetStocktakingDetailFieldValues();
    try {
      await refreshCurrentDetail(record.id);
      await loadStocktakingFieldValuesForDetail(record.id);
    } catch (error: any) {
      messageApi.error(error.message || t('app.kuaizhizao.stocktaking.msgGetDetailFailed'));
      setDetailDrawerVisible(false);
    } finally {
      setDetailLoading(false);
    }
  }, [loadStocktakingFieldValuesForDetail, messageApi, refreshCurrentDetail, resetStocktakingDetailFieldValues, t]);

  useEffect(() => {
    const idRaw = searchParams.get('id')?.trim();
    const uuidRaw = searchParams.get('uuid')?.trim();
    if (!idRaw && !uuidRaw) {
      deepLinkOpenedRef.current = false;
      return;
    }
    if (deepLinkOpenedRef.current) {
      actionRef.current?.reload();
      return;
    }
    deepLinkOpenedRef.current = true;
    void (async () => {
      try {
        if (idRaw) {
          const id = Number(idRaw);
          if (Number.isFinite(id) && id > 0) {
            await handleDetail({ id });
            return;
          }
        }
        if (uuidRaw) {
          const result = await stocktakingApi.list({ keyword: uuidRaw, limit: 100 });
          const { data } = normalizeWarehouseListResponse(result);
          const hit = data.find((row: Stocktaking) => String(row.uuid) === uuidRaw);
          if (hit) {
            await handleDetail(hit);
          }
        }
      } catch {
        messageApi.error(t('app.kuaizhizao.stocktaking.msgGetDetailFailed'));
      } finally {
    actionRef.current?.reload();
      }
    })();
  }, [searchParams, handleDetail, messageApi, t]);

  /**
   * 处理开始盘点
   */
  const executeStart = async (record: Stocktaking) => {
    try {
          await stocktakingApi.start(record.id!.toString(), {
            line_granularity: record.line_granularity,
            include_zero_stock: record.include_zero_stock,
          });
          messageApi.success(t('app.kuaizhizao.stocktaking.msgStartSuccess'));
          invalidateMenuBadgeCounts();
    actionRef.current?.reload();
          await refreshCurrentDetail(record.id!);
          setDetailDrawerVisible(true);
        } catch (error: any) {
          messageApi.error(error.message || t('app.kuaizhizao.stocktaking.msgStartFailed'));
        }
  };

  const isPartialType = (record?: Stocktaking | null) =>
    record?.stocktaking_type === 'partial' || record?.stocktaking_type === 'cycle';

  /**
   * 处理添加盘点明细（抽盘手工加行）
   */
  const handleAddItem = (record: Stocktaking) => {
    setCurrentStocktakingForItem(record);
    setItemModalVisible(true);
    itemFormRef.current?.resetFields();
  };

  const loadInventoryPicker = async (record: Stocktaking) => {
    if (!record.warehouse_id) {
      messageApi.error(t('app.kuaizhizao.stocktaking.msgNoWarehouse'));
      return;
    }
    setInventoryLoading(true);
    try {
      const params = {
        warehouse_id: record.warehouse_id,
        include_zero_stock: false,
        current: 1,
        page_size: 500,
      };
      const result = record.line_granularity === 'material'
        ? await inventoryReportApi.materialBalances(params)
        : await inventoryReportApi.batchLines(params);
      setInventoryRows(result.items || result.data || []);
      setSelectedInventoryKeys([]);
      setInventoryPickerVisible(true);
    } catch (error: any) {
      messageApi.error(error.message || t('app.kuaizhizao.stocktaking.msgLoadInventoryFailed'));
    } finally {
      setInventoryLoading(false);
    }
  };

  const handleInventoryPickerSubmit = async () => {
    if (!currentStocktaking?.id) return;
    const selected = inventoryRows.filter((row) => selectedInventoryKeys.includes(row.id));
    if (!selected.length) {
      messageApi.warning(t('app.kuaizhizao.stocktaking.msgSelectInventory'));
      return;
    }
    try {
      await stocktakingApi.bulkCreateItems(
        currentStocktaking.id.toString(),
        selected.map((row) => ({
          stocktaking_id: currentStocktaking.id,
          material_id: row.material_id,
          material_code: row.material_code,
          material_name: row.material_name,
          batch_no: row.batch_no,
          unit_price: 0,
        })),
      );
      messageApi.success(t('app.kuaizhizao.stocktaking.msgBulkAddSuccess', { count: selected.length }));
      setInventoryPickerVisible(false);
      invalidateMenuBadgeCounts();
      actionRef.current?.reload();
      await refreshCurrentDetail(currentStocktaking.id);
    } catch (error: any) {
      messageApi.error(error.message || t('app.kuaizhizao.stocktaking.msgBulkAddFailed'));
    }
  };

  /**
   * 处理提交添加盘点明细
   */
  const handleAddItemSubmit = async (values: any) => {
    try {
      if (!currentStocktakingForItem?.id) {
        messageApi.error(t('app.kuaizhizao.stocktaking.msgStocktakingIdNotFound'));
        return;
      }

      const materialCode = String(values.material_code || '').trim();
      const materialName = String(values.material_name || '').trim();
      if (!values.material_id || !materialCode) {
        messageApi.error(t('app.kuaizhizao.warehouseCommon.materialNotFound'));
        return;
      }

      await stocktakingApi.createItem(currentStocktakingForItem.id.toString(), {
        stocktaking_id: currentStocktakingForItem.id,
        material_id: values.material_id,
        material_code: materialCode,
        material_name: materialName,
        material_unit: String(values.material_unit || '').trim(),
        warehouse_id: currentStocktakingForItem.warehouse_id,
        location_code: values.location_code,
        batch_no: values.batch_no,
        unit_price: values.unit_price || 0,
        remarks: values.remarks,
      });
      const stocktakingId = currentStocktakingForItem.id;
      messageApi.success(t('app.kuaizhizao.stocktaking.msgAddItemSuccess'));
      setItemModalVisible(false);
      setCurrentStocktakingForItem(null);
      itemFormRef.current?.resetFields();
      invalidateMenuBadgeCounts();
      actionRef.current?.reload();
      if (currentStocktaking?.id === stocktakingId) {
        await refreshCurrentDetail(stocktakingId);
      }
    } catch (error: any) {
      messageApi.error(error.message || t('app.kuaizhizao.stocktaking.msgAddItemFailed'));
      throw error;
    }
  };

  /** 没记库位的旧明细上补录的库位先落库：完成盘点按库位编码定位要调整的台账行 */
  const persistEditedLocation = useCallback(
    async (item: StocktakingItem) => {
      const draft = item.id != null ? editingLocation[item.id] : undefined;
      if (!currentStocktaking?.id || item.id == null || !draft) return;
      await stocktakingApi.updateItem(currentStocktaking.id.toString(), item.id.toString(), {
        location_id: draft.id,
        location_code: draft.code,
      });
      setEditingLocation((prev) => {
        const next = { ...prev };
        delete next[item.id as number];
        return next;
      });
    },
    [currentStocktaking, editingLocation],
  );

  const handleSaveActualQuantity = async (item: StocktakingItem) => {
    if (!currentStocktaking?.id || !item.id) return;
    const actualQty = resolveItemActualQty(item);
    setSavingItemId(item.id);
    try {
      await persistEditedLocation(item);
      await stocktakingApi.executeItem(
        currentStocktaking.id.toString(),
        item.id.toString(),
        actualQty,
        item.remarks,
      );
      messageApi.success(t('app.kuaizhizao.stocktaking.msgSaveActualSuccess'));
      invalidateMenuBadgeCounts();
      actionRef.current?.reload();
      await refreshCurrentDetail(currentStocktaking.id);
    } catch (error: any) {
      messageApi.error(error.message || t('app.kuaizhizao.stocktaking.msgSaveActualFailed'));
    } finally {
      setSavingItemId(null);
    }
  };

  const handleBulkSaveActualQuantities = async () => {
    if (!currentStocktaking?.id || !canUpdate) return;
    const pending = pendingStocktakingItems;
    if (pending.length === 0) {
      messageApi.info(t('app.kuaizhizao.stocktaking.msgBulkSaveNoPending'));
      return;
    }
    const stocktakingId = currentStocktaking.id;
    setBulkSaving(true);
    let successCount = 0;
    let failCount = 0;
    try {
      for (const item of pending) {
        try {
          await persistEditedLocation(item);
          await stocktakingApi.executeItem(
            stocktakingId.toString(),
            item.id.toString(),
            resolveItemActualQty(item),
            item.remarks,
          );
          successCount += 1;
        } catch {
          failCount += 1;
        }
      }
      if (successCount > 0) {
        invalidateMenuBadgeCounts();
    actionRef.current?.reload();
        await refreshCurrentDetail(stocktakingId);
      }
      if (failCount === 0) {
        messageApi.success(
          t('app.kuaizhizao.stocktaking.msgBulkSaveSuccess', { count: successCount }),
        );
      } else if (successCount > 0) {
        messageApi.warning(
          t('app.kuaizhizao.stocktaking.msgBulkSavePartial', {
            success: successCount,
            failed: failCount,
          }),
        );
      } else {
        messageApi.error(t('app.kuaizhizao.stocktaking.msgBulkSaveFailed'));
      }
    } finally {
      setBulkSaving(false);
    }
  };

  const canComplete = (record?: Stocktaking | null) =>
    record?.status === 'in_progress'
    && (record.total_items ?? 0) > 0
    && record.counted_items === record.total_items;

  const executeComplete = async (record: Stocktaking) => {
    try {
          await stocktakingApi.complete(record.id!.toString());
          messageApi.success(t('app.kuaizhizao.stocktaking.msgCompleteSuccess'));
          invalidateMenuBadgeCounts();
    actionRef.current?.reload();
          if (detailDrawerVisible && currentStocktaking?.id === record.id) {
            await refreshCurrentDetail(record.id!);
          }
        } catch (error: any) {
          // 后端的阻断原因要原样透出（如：旧明细没记库位、批次按库位分行记账，需先补录库位）
          messageApi.error(
            formatApiErrorDetail(error?.response?.data?.detail)
              || error.message
              || t('app.kuaizhizao.stocktaking.msgCompleteFailed'),
          );
        }
    };

  const executeWithdraw = async (record: Stocktaking) => {
    try {
          await stocktakingApi.withdraw(record.id!.toString());
          messageApi.success(t('app.kuaizhizao.stocktaking.msgWithdrawSuccess'));
          invalidateMenuBadgeCounts();
    actionRef.current?.reload();
          if (detailDrawerVisible && currentStocktaking?.id === record.id) {
            await refreshCurrentDetail(record.id!);
          }
        } catch (error: any) {
          messageApi.error(error.message || t('app.kuaizhizao.stocktaking.msgWithdrawFailed'));
        }
  };

  const handleComplete = async (record: Stocktaking) => {
    const hasDiff = (record.total_differences ?? 0) > 0;
    getAntdModal().confirm({
      title: t('app.kuaizhizao.stocktaking.msgCompleteTitle'),
      content: hasDiff
        ? t('app.kuaizhizao.stocktaking.msgCompleteWithDiff', {
            code: record.code,
            count: record.total_differences,
          })
        : t('app.kuaizhizao.stocktaking.msgCompleteNoDiff', { code: record.code }),
      onOk: () => executeComplete(record),
    });
  };

  const handleWithdraw = (record: Stocktaking) => {
    getAntdModal().confirm({
      title: t('app.kuaizhizao.stocktaking.msgWithdrawTitle'),
      content: t('app.kuaizhizao.stocktaking.msgWithdrawContent', { code: record.code }),
      okText: t('app.kuaizhizao.stocktaking.actionWithdraw'),
      onOk: () => executeWithdraw(record),
    });
  };

  /**
   * 表格列定义
   */
  const workflowStatusValueEnum = useMemo(() => buildWarehouseWorkflowStatusValueEnum(t), [t]);
  const stocktakingTypeValueEnum = useMemo(() => buildStocktakingTypeValueEnum(t), [t]);
  const stocktakingLifecycleFilterValueEnum = useMemo(
    () => ({
      draft: { text: t('app.kuaizhizao.warehouseCommon.statusDraft') },
      in_progress: { text: t('app.kuaizhizao.stocktaking.statusInProgress') },
      completed: { text: t('app.kuaizhizao.warehouseCommon.statusCompleted') },
      cancelled: { text: t('app.kuaizhizao.warehouseCommon.statusCancelled') },
    }),
    [t],
  );

  const columns: ProColumns<Stocktaking>[] = useMemo(() => alignProColumns<Stocktaking>([
    {
      title: t('common.updatedAt'),
      dataIndex: 'updated_at_range',
      valueType: 'dateRange',
      hideInTable: true,
      formItemProps: formDateRangeFormItemProps,
      search: { order: 10 } as ProColumns['search'],
    },
    {
      title: t('common.status'),
      dataIndex: 'status',
      valueType: 'select',
      valueEnum: workflowStatusValueEnum,
      hideInTable: true,
      search: { order: 20 } as ProColumns['search'],
    },
    {
      title: t('app.kuaizhizao.stocktaking.colStocktakingType'),
      dataIndex: 'stocktaking_type',
      valueType: 'select',
      valueEnum: stocktakingTypeValueEnum,
      hideInTable: true,
      search: { order: 30 } as ProColumns['search'],
    },
    {
      title: t('app.kuaizhizao.stocktaking.colStocktakingDate'),
      dataIndex: 'stocktaking_date_range',
      valueType: 'dateRange',
      hideInTable: true,
      formItemProps: formDateRangeFormItemProps,
      search: { order: 40 } as ProColumns['search'],
    },
    {
      title: t('app.kuaizhizao.stocktaking.colWarehouseAndCode'),
      key: 'code',
      dataIndex: 'code',
      width: 200,
      minWidth: 200,
      uniTableKeepWidth: true,
      resizable: false,
      ellipsis: false,
      fixed: 'left',
      sorter: true,
      search: { order: 50 } as ProColumns['search'],
      render: (_, r) => (
        <UniTableStackedPrimaryCell
          primary={String(r.warehouse_name ?? '')}
          secondary={String(r.code ?? '')}
        />
      ),
    },
    { title: t('app.kuaizhizao.warehouseReports.colStocktakingCode'), dataIndex: 'code', hideInTable: true, hideInSearch: true },
    {
      title: t('app.kuaizhizao.warehouseReports.colWarehouse'),
      dataIndex: 'warehouse_name',
      hideInTable: true,
      hideInSearch: true,
    },
    {
      title: t('app.kuaizhizao.stocktaking.colStocktakingDate'),
      dataIndex: 'stocktaking_date',
      width: 132,
      minWidth: 132,
      uniTableKeepWidth: true,
      resizable: false,
      sorter: true,
      hideInSearch: true,
      valueType: 'date',
    },
    {
      title: t('app.kuaizhizao.stocktaking.colStocktakingType'),
      dataIndex: 'stocktaking_type',
      ...UNI_TABLE_MARKER_BADGE_COLUMN_DEFAULTS,
      sorter: true,
      hideInSearch: true,
      valueEnum: stocktakingTypeValueEnum,
      render: (_, record) => renderStocktakingTypeMarkerTag(t, record.stocktaking_type),
    },
    {
      title: t('app.kuaizhizao.common.colLineMaterials'),
      ...DOCUMENT_LINE_MATERIALS_COLUMN_WIDTH_FLAGS,
      render: (_, r) => renderDocumentLineMaterialsPreview(r.items, t),
    },
    {
      title: t('app.kuaizhizao.stocktaking.colCountedItems'),
      dataIndex: 'counted_items',
      width: 100,
      minWidth: 100,
      uniTableKeepWidth: true,
      resizable: false,
      align: 'right',
      sorter: true,
      hideInSearch: true,
      render: (v: number | null | undefined) => (v != null ? v : '-'),
    },
    {
      title: t('app.kuaizhizao.stocktaking.colTotalDiff'),
      dataIndex: 'total_differences',
      width: 100,
      minWidth: 100,
      uniTableKeepWidth: true,
      resizable: false,
      align: 'right',
      sorter: true,
      hideInSearch: true,
      render: (_, record) => (
        <span style={{ color: record.total_differences! > 0 ? '#ff4d4f' : '#52c41a' }}>
          {record.total_differences || 0}
        </span>
      ),
    },
    {
      title: t('app.kuaizhizao.stocktaking.colTotalDiffAmount'),
      dataIndex: 'total_difference_amount',
      width: 120,
      minWidth: 120,
      uniTableKeepWidth: true,
      resizable: false,
      align: 'right',
      sorter: true,
      hideInSearch: true,
      render: (_, record) => {
        const amount = Number(record.total_difference_amount ?? 0);
        return (
          <span style={{ color: amount > 0 ? '#ff4d4f' : '#52c41a' }}>
            {formatCurrencyAmount(amount)}
          </span>
        );
      },
    },
    ...buildDocumentAuditColumns<Record<string, unknown>>(t),
    ...stocktakingCustomFieldColumns,
    withColumnHeaderFilters(
      {
        title: t('app.kuaizhizao.warehouseCommon.colLifecycle'),
        dataIndex: 'lifecycle_stage',
        fixed: 'right',
        hideInSearch: true,
        render: (_, record) => {
          const lifecycle = getStocktakingLifecycle(record as Record<string, unknown>, t);
          return (
            <UniLifecycle
              percent={lifecycle.percent}
              stageName={lifecycle.stageName}
              status={lifecycle.status}
              subStages={lifecycle.subStages}
              showLabel
              size="small"
              showCircleTooltip={false}
            />
          );
        },
      },
      stocktakingLifecycleFilterValueEnum,
      { filterMultiple: true },
    ),
    {
      title: t('common.actions'),
      key: 'option',
      fixed: 'right',
      hideInSearch: true,
      render: (_, record) => (
        <Space wrap>
          <Button {...rowActionKind('read')} onClick={() => handleDetail(record)} />
          {record.status === 'draft' && canStartStocktaking && (
            <ActionConfirmPopconfirm title={t('app.kuaizhizao.stocktaking.msgStartTitle')} onConfirm={() => executeStart(record)}>
              <Button {...rowActionKind('execute')} {...rowActionLabelKeep()} onClick={(e) => e.stopPropagation()}>
              {t('app.kuaizhizao.stocktaking.actionStart')}
            </Button>
            </ActionConfirmPopconfirm>
          )}
          {record.status === 'draft' && isPartialType(record) && canCreate && (
            <Button {...rowActionKind('create')} {...rowActionLabelKeep()} onClick={() => handleAddItem(record)}>
              {t('app.kuaizhizao.stocktaking.actionAddItem')}
            </Button>
          )}
          {record.status === 'in_progress' && isPartialType(record) && canCreate && (
            <Button {...rowActionKind('create')} {...rowActionLabelKeep()} onClick={() => handleAddItem(record)}>
              {t('app.kuaizhizao.stocktaking.actionAddItem')}
            </Button>
          )}
          {record.status === 'in_progress' && canComplete(record) && canExecuteStocktaking && (
            <ActionConfirmPopconfirm title={t('app.kuaizhizao.stocktaking.msgCompleteTitle')} description={(record.total_differences ?? 0) > 0
        ? t('app.kuaizhizao.stocktaking.msgCompleteWithDiff', {
            code: record.code,
            count: record.total_differences,
          })
        : t('app.kuaizhizao.stocktaking.msgCompleteNoDiff', { code: record.code })} onConfirm={() => executeComplete(record)}>
              <Button {...rowActionKind('complete')} {...rowActionLabelKeep()} onClick={(e) => e.stopPropagation()}>
              {t('app.kuaizhizao.stocktaking.actionComplete')}
            </Button>
            </ActionConfirmPopconfirm>
          )}
          {record.status === 'in_progress' && canRevoke && (
            <ActionConfirmPopconfirm title={t('app.kuaizhizao.stocktaking.msgWithdrawTitle')} description={t('app.kuaizhizao.stocktaking.msgWithdrawContent', { code: record.code })} onConfirm={() => executeWithdraw(record)}>
              <Button {...rowActionKind('revoke')} {...rowActionLabelKeep()} onClick={(e) => e.stopPropagation()}>
              {t('app.kuaizhizao.stocktaking.actionWithdraw')}
            </Button>
            </ActionConfirmPopconfirm>
          )}
        </Space>
      ),
    },
  ], WAREHOUSE_DOC_LIST_FIELD_RANK), [t, canUpdate, canCreate, canStartStocktaking, canRevoke, workflowStatusValueEnum, stocktakingTypeValueEnum, stocktakingLifecycleFilterValueEnum, stocktakingCustomFieldColumns]);

  const detailColumns = useMemo(() => alignDescriptionColumns([
    {
      title: t('app.kuaizhizao.warehouseReports.colStocktakingCode'),
      dataIndex: 'code',
    },
    {
      title: t('app.kuaizhizao.warehouse.field.kingdeeSurplusBillNo'),
      key: 'kingdee_surplus_bill_no',
      dataIndex: 'kingdee_surplus_bill_no',
      render: (_: unknown, entity: Stocktaking) => String(entity.kingdee_surplus_bill_no || '').trim() || '—',
    },
    {
      title: t('app.kuaizhizao.warehouse.field.kingdeeDeficitBillNo'),
      key: 'kingdee_deficit_bill_no',
      dataIndex: 'kingdee_deficit_bill_no',
      render: (_: unknown, entity: Stocktaking) => String(entity.kingdee_deficit_bill_no || '').trim() || '—',
    },
    {
      title: t('app.kuaizhizao.warehouseReports.colWarehouse'),
      dataIndex: 'warehouse_name',
    },
    { title: t('app.kuaizhizao.warehouseCommon.colDepartment'), dataIndex: 'department_name' },
    {
      title: t('app.kuaizhizao.stocktaking.colStocktakingDate'),
      dataIndex: 'stocktaking_date',
      valueType: 'date',
    },
    {
      title: t('app.kuaizhizao.stocktaking.colStocktakingType'),
      dataIndex: 'stocktaking_type',
      render: (_: unknown, entity: Stocktaking) =>
        renderStocktakingTypeMarkerTag(t, entity.stocktaking_type),
    },
    {
      title: t('app.kuaizhizao.stocktaking.formLineGranularity'),
      dataIndex: 'line_granularity',
      render: (_: unknown, entity: Stocktaking) => granularityLabel(entity.line_granularity, t),
    },
    {
      title: t('common.status'),
      dataIndex: 'status',
      valueEnum: {
        draft: { text: t('app.kuaizhizao.warehouseCommon.statusDraft'), status: 'default' },
        in_progress: { text: t('app.kuaizhizao.stocktaking.statusInProgress'), status: 'processing' },
        completed: { text: t('app.kuaizhizao.warehouseCommon.statusCompleted'), status: 'success' },
        cancelled: { text: t('app.kuaizhizao.warehouseCommon.statusCancelled'), status: 'error' },
      },
    },
    { title: t('app.kuaizhizao.stocktaking.colCompletedBy'), dataIndex: 'completed_by_name' },
    { title: t('app.kuaizhizao.stocktaking.colCompletedAt'), dataIndex: 'completed_at', valueType: 'dateTime' },
    { title: t('app.kuaizhizao.stocktaking.colApprovedBy'), dataIndex: 'approved_by_name' },
    { title: t('app.kuaizhizao.stocktaking.colApprovedAt'), dataIndex: 'approved_at', valueType: 'dateTime' },
    {
      title: t('app.kuaizhizao.stocktaking.colTotalItems'),
      dataIndex: 'total_items',
    },
    {
      title: t('app.kuaizhizao.stocktaking.colCountedItems'),
      dataIndex: 'counted_items',
    },
    {
      title: t('app.kuaizhizao.stocktaking.colTotalDiff'),
      dataIndex: 'total_differences',
    },
    {
      title: t('app.kuaizhizao.stocktaking.colTotalDiffAmount'),
      dataIndex: 'total_difference_amount',
      render: (_dom: React.ReactNode, entity: Stocktaking) => formatCurrencyAmount(entity.total_difference_amount),
    },
    {
      title: t('common.remark'),
      dataIndex: 'remarks',
      span: 3,
    },
  ]), [t]);

  const inventoryPickerColumns = useMemo(() => [
    { title: t('app.kuaizhizao.warehouseReports.colMaterialCode'), dataIndex: 'material_code', width: 120 },
    { title: t('app.kuaizhizao.warehouseReports.colMaterialName'), dataIndex: 'material_name', width: 160 },
    { title: t('app.kuaizhizao.warehouseReports.colBatchNo'), dataIndex: 'batch_no', width: 120, render: (v: string) => v || '-' },
    {
      title: t('app.kuaizhizao.warehouseCommon.colSerialNo'),
      dataIndex: 'serial_numbers',
      width: 100,
      render: (v: unknown) => {
        const list = Array.isArray(v) ? v : [];
        return list.length ? String(list.length) : '—';
      },
    },
    {
      title: t('app.kuaizhizao.warehouseReports.colBookQty'),
      dataIndex: 'quantity',
      width: 100,
      align: 'right' as const,
      render: (v: number) => formatQuantity(v),
    },
  ], [t]);

  const detailItemColumns = useMemo(() => [
    {
      title: t('app.kuaizhizao.salesOrder.lineNo'),
      dataIndex: 'line_no',
      width: 56,
    },
    {
      title: t('app.kuaizhizao.warehouseReports.colMaterialCode'),
      dataIndex: 'material_code',
      width: 120,
    },
    {
      title: t('app.kuaizhizao.warehouseReports.colMaterialName'),
      dataIndex: 'material_name',
      width: 150,
    },
    {
      title: t('app.kuaizhizao.warehouseCommon.colSpec'),
      dataIndex: 'material_spec',
      width: 120,
      render: (v: string) => v || '-',
    },
    {
      title: t('common.unit'),
      dataIndex: 'material_unit',
      width: 72,
    },
    {
      title: t('app.kuaizhizao.warehouseReports.colBatchNo'),
      dataIndex: 'batch_no',
      width: 100,
      render: (v: string) => v || '-',
    },
    {
      // 库位是台账行的定位键：同一批次按库位分多行记账时，盘点差异只调整该库位行
      title: t('app.kuaizhizao.warehouseOutbound.col.location'),
      dataIndex: 'location_code',
      width: 150,
      render: (_: unknown, item: StocktakingItem) => {
        const itemId = item.id!;
        const draft = editingLocation[itemId];
        const code = draft ? draft.code : item.location_code;
        // 旧明细没记库位（null）且带批号：盘点中可补录（'' = 该批次不按库位记账）
        const canPickLocation =
          currentStocktaking?.status === 'in_progress' &&
          item.status === 'pending' &&
          canUpdate &&
          !!item.batch_no &&
          item.location_code == null;
        if (!canPickLocation) {
          return code ? <Typography.Text>{code}</Typography.Text> : '-';
        }
        const options = [
          { label: t('app.kuaizhizao.stocktaking.optionUnlocated'), value: '' },
          ...locationOptionsFor(currentStocktaking?.warehouse_id),
        ];
        return (
          <Select
            size="small"
            style={{ width: '100%' }}
            showSearch
            optionFilterProp="label"
            options={options}
            value={draft ? draft.code : undefined}
            placeholder={t('app.kuaizhizao.warehouseOutbound.field.selectLocation')}
            onChange={(value: string) => {
              const picked = options.find((o) => o.value === value);
              setEditingLocation((prev) => ({
                ...prev,
                [itemId]: { code: value, id: picked && 'id' in picked ? picked.id : undefined },
              }));
            }}
          />
        );
      },
    },
    {
      title: t('app.kuaizhizao.warehouseCommon.colProductionDate'),
      dataIndex: 'production_date',
      width: 110,
      render: (v: string) => (v ? String(v).slice(0, 10) : '-'),
    },
    {
      title: t('app.kuaizhizao.warehouseCommon.colExpiryDate'),
      dataIndex: 'expiry_date',
      width: 110,
      render: (v: string) => (v ? String(v).slice(0, 10) : '-'),
    },
    {
      title: t('app.kuaizhizao.warehouseCommon.colSerialNo'),
      dataIndex: 'serial_numbers',
      width: 100,
      render: (v: unknown) => {
        const list = Array.isArray(v) ? v : [];
        return list.length ? String(list.length) : '—';
      },
    },
    {
      title: t('app.kuaizhizao.warehouseReports.colBookQty'),
      dataIndex: 'book_quantity',
      width: 120,
      align: 'right' as const,
      render: (v: number, item: StocktakingItem) => formatQuantityWithUnit(v, item.material_unit),
    },
    {
      title: t('app.kuaizhizao.warehouseReports.colActualQty'),
      dataIndex: 'actual_quantity',
      width: 140,
      align: 'right' as const,
      render: (_: unknown, item: StocktakingItem) => {
        if (currentStocktaking?.status !== 'in_progress' || item.status !== 'pending') {
          return formatQuantityWithUnit(item.actual_quantity, item.material_unit);
        }
        const itemId = item.id!;
        return (
          <InputNumber
            size="small"
            {...buildNumericInputNumberProps('quantity', quantityDecimals, { size: 'small' })}
            value={editingActualQty[itemId] ?? item.actual_quantity ?? item.book_quantity ?? 0}
            onChange={(val) => {
              setEditingActualQty((prev) => ({ ...prev, [itemId]: Number(val ?? 0) }));
            }}
          />
        );
      },
    },
    {
      title: t('app.kuaizhizao.warehouseReports.colDiffQty'),
      dataIndex: 'difference_quantity',
      width: 100,
      align: 'right' as const,
      render: (value: number) => {
        const qty = Number(value ?? 0);
        return (
          <span style={{ color: qty > 0 ? '#ff4d4f' : qty < 0 ? '#1890ff' : '#52c41a' }}>
            {qty > 0 ? '+' : ''}{formatQuantity(qty)}
          </span>
        );
      },
    },
    {
      title: t('app.kuaizhizao.stocktaking.colDiffAmount'),
      dataIndex: 'difference_amount',
      width: 100,
      align: 'right' as const,
      render: (value: number) => {
        const amount = Number(value ?? 0);
        return (
          <span style={{ color: amount > 0 ? '#ff4d4f' : amount < 0 ? '#1890ff' : '#52c41a' }}>
            {formatCurrencyAmount(amount)}
          </span>
        );
      },
    },
    {
      title: t('common.status'),
      dataIndex: 'status',
      width: 100,
      render: (status: string) => {
        const statusMap: Record<string, { text: string; color: string }> = {
          pending: { text: t('app.kuaizhizao.stocktaking.statusItemPending'), color: 'default' },
          counted: { text: t('app.kuaizhizao.stocktaking.statusItemCounted'), color: 'processing' },
          adjusted: { text: t('app.kuaizhizao.stocktaking.statusItemAdjusted'), color: 'success' },
        };
        const statusInfo = statusMap[status] || { text: status, color: 'default' };
        return <Tag color={statusInfo.color}>{statusInfo.text}</Tag>;
      },
    },
    {
      title: t('common.actions'),
      width: 100,
      render: (_: unknown, item: StocktakingItem) => (
        currentStocktaking?.status === 'in_progress' && item.status === 'pending' && canUpdate ? (
          <Button
            type="link"
            size="small"
            loading={savingItemId === item.id}
            disabled={bulkSaving}
            onClick={() => handleSaveActualQuantity(item)}
          >
            {t('common.save')}
          </Button>
        ) : null
      ),
    },
  ], [t, currentStocktaking, editingActualQty, editingLocation, locationOptionsFor, savingItemId, bulkSaving, canUpdate, resolveItemActualQty, quantityDecimals]);

  const detailCollaboration = useMemo(() => {
    if (!currentStocktaking) return undefined;
    const lifecycle = getStocktakingLifecycle(currentStocktaking as Record<string, unknown>, t);
    const mainStages = lifecycle.mainStages ?? [];
    if (!mainStages.length) return undefined;
    return (
      <UniLifecycleStepper
        steps={mainStages}
        status={lifecycle.status}
        showLabels
        nextStepSuggestions={lifecycle.nextStepSuggestions}
      />
    );
  }, [currentStocktaking, t]);

  const timeconfigBasicItems = useDetailDrawerDescriptionItems(
    detailColumns, currentStocktaking,
    'stocktaking',
  );

  const stocktakingFormPageHeader = (
    <>
      <Space align="center">
        <Button
          type="text"
          icon={<ArrowLeftOutlined />}
          aria-label={t('common.back')}
          onClick={leaveStocktakingFormPage}
        />
        <Typography.Title level={4} style={DOCUMENT_DETAIL_PAGE_TITLE_STYLE}>
          {t('app.kuaizhizao.menu.warehouse-management.stocktaking.new')}
        </Typography.Title>
      </Space>
      <DocumentFormPageHeaderActions
        onCancel={leaveStocktakingFormPage}
        onSaveDraft={() => void formRef.current?.submit?.()}
        onPrimarySubmit={() => void formRef.current?.submit?.()}
        isCreatePage
        showSaveDraft={false}
        showCommitSubmit={false}
        primaryLoading={formSubmitting}
        primaryCreateLabel={t('app.kuaizhizao.stocktaking.createButton')}
      />
    </>
  );

  useSubmitShortcut(() => void formRef.current?.submit?.(), isFormPage);

  if (isFormPage) {
    return (
      <DocumentFormPageLayout header={stocktakingFormPageHeader}>
        <Spin spinning={formSubmitting}>
          <div className="form-modal-content-inner">
            <ProForm
              formRef={formRef}
              layout="vertical"
              grid={false}
              submitter={false}
              onFinish={async (values) => {
                setFormSubmitting(true);
                try {
                  await handleCreateSubmit(values);
                } finally {
                  setFormSubmitting(false);
                }
              }}
              onFinishFailed={({ errorFields }) => {
                const first = errorFields?.[0];
                const errText = first?.errors?.filter(Boolean)[0];
                messageApi.error(
                  errText || t('components.layoutTemplates.formModal.checkFormHint'),
                );
              }}
              scrollToFirstError={{ behavior: 'smooth', block: 'center' }}
            >
              <Row gutter={16}>
                <Col span={12}>
                  <CodeField
                    pageCode="kuaizhizao-warehouse-stocktaking"
                    name="code"
                    required
                    formRef={formRef}
                  />
                </Col>
                <Col span={12}>
                  <UniWarehouseSelect
                    name="warehouse_id"
                    label={t('app.kuaizhizao.warehouseReports.colWarehouse')}
                    placeholder={t('app.kuaizhizao.stocktaking.formWarehousePlaceholder')}
                    required
                    onChange={(_value, warehouse) => {
                      const name =
                        (warehouse as { name?: string; warehouse_name?: string } | undefined)?.name
                        || (warehouse as { name?: string; warehouse_name?: string } | undefined)?.warehouse_name
                        || '';
                      formRef.current?.setFieldsValue({ _warehouse_name: name });
                    }}
                  />
                  <ProFormText name="_warehouse_name" hidden />
                </Col>
                <Col span={12}>
                  <ProFormDatePicker
                    name="stocktaking_date"
                    label={t('app.kuaizhizao.stocktaking.colStocktakingDate')}
                    rules={[{ required: true, message: t('app.kuaizhizao.stocktaking.formStocktakingDateRequired') }]}
                    fieldProps={{ style: { width: '100%' } }}
                  />
                </Col>
              </Row>
              <Row gutter={16}>
                <Col span={12}>
                  <ProFormSelect
                    name="stocktaking_type"
                    label={t('app.kuaizhizao.stocktaking.formStocktakingType')}
                    rules={[{ required: true, message: t('app.kuaizhizao.stocktaking.formStocktakingTypeRequired') }]}
                    options={[
                      { label: t('app.kuaizhizao.stocktaking.typeFull'), value: 'full' },
                      { label: t('app.kuaizhizao.stocktaking.typePartial'), value: 'partial' },
                      { label: t('app.kuaizhizao.stocktaking.typeCycle'), value: 'cycle' },
                    ]}
                  />
                </Col>
                <Col span={12}>
                  <ProFormSelect
                    name="line_granularity"
                    label={t('app.kuaizhizao.stocktaking.formLineGranularity')}
                    rules={[{ required: true, message: t('app.kuaizhizao.stocktaking.formLineGranularityRequired') }]}
                    options={[
                      { label: t('app.kuaizhizao.stocktaking.granularityBatch'), value: 'batch' },
                      { label: t('app.kuaizhizao.stocktaking.granularityMaterial'), value: 'material' },
                    ]}
                  />
                </Col>
              </Row>
              <Row gutter={16}>
                <Col span={12}>
                  <ProFormSwitch name="include_zero_stock" label={t('app.kuaizhizao.stocktaking.formIncludeZeroStock')} />
                </Col>
                <Col span={12}>
                  <ProFormSelect
                    name="department_id"
                    label={t('app.kuaizhizao.warehouseCommon.fieldDepartment')}
                    placeholder={t('app.kuaizhizao.warehouseCommon.selectDepartment')}
                    options={departmentOptions}
                    fieldProps={{ loading: departmentLoading, showSearch: true, optionFilterProp: 'label' }}
                    allowClear
                  />
                </Col>
              </Row>
              <CustomFieldsFormSection
                customFields={stocktakingFormCustomFields}
                customFieldValues={stocktakingFormCustomFieldValues}
                gridColumns={2}
              />
              <DocumentAttachmentsField category="stocktaking_attachments" />
              <ProFormTextArea
                name="remarks"
                label={t('common.remark')}
                placeholder={t('app.kuaizhizao.warehouseCommon.placeholderRemarks')}
                fieldProps={{ rows: 3 }}
              />
            </ProForm>
          </div>
        </Spin>
      </DocumentFormPageLayout>
    );
  }

  return (
    <ListPageTemplate>
      <UniTable
        headerTitle={t('app.kuaizhizao.stocktaking.headerTitle')}
        viewTypes={['table', 'help']}
          helpViewConfig={buildDocumentListHelpViewConfig(DOCUMENT_LIST_HELP_KEYS.stocktaking)}
        columnPersistenceId="apps.kuaizhizao.pages.warehouse-management.stocktaking-width-v3"
        actionRef={actionRef}
        rowKey="id"
        columns={columns}
        showAdvancedSearch={true}
        pinnedTabsField={WAREHOUSE_DOC_PINNED_STATUS_FIELD}
        skipFuzzyPinyinClientFilter
        showCreateButton={canCreate}
        createButtonText={createButtonLabel}
        onCreate={canCreate ? handleCreate : undefined}
        request={async (params, sort, filter, searchFormValues, meta?: UniTableRequestMeta) => {
          try {
            const headerStatuses = pickProTableFilterValues(filter, 'lifecycle_stage');
            const mergedSearch = {
              ...(searchFormValues ?? {}),
              ...(headerStatuses.length === 1 ? { status: headerStatuses[0] } : {}),
            };
            const listParams = resolveStocktakingListParams(mergedSearch, sort);
            const result = await stocktakingApi.list({
              skip: (params.current! - 1) * params.pageSize!,
              limit: params.pageSize,
              ...listParams,
              ...encodeSingleOrInQuery('status', headerStatuses),
            });
            const { data: raw, total } = normalizeWarehouseListResponse(result);
            const data = meta?.purpose === 'prefetch'
              ? raw
              : await enrichStocktakingRecordsWithCustomFields(raw);
            return {
              data,
              success: true,
              total,
            };
          } catch (error: any) {
            messageApi.error(error?.message || t('common.loadFailed'));
            return { data: [], success: false, total: 0 };
          }
        }}
        enableRowSelection={canDelete || toolbarSyncPush.pushEnabled}
        onTableDataChange={(rows) => {
          const next = new Map<string, Stocktaking>();
          for (const row of rows) {
            if (row.id != null) next.set(String(row.id), row);
          }
          listRowsRef.current = next;
        }}
        selectedRowKeys={selectedRowKeys}
        onRowSelectionChange={setSelectedRowKeys}
        showSyncButton={toolbarSyncPush.hubVisible && toolbarSyncPush.pushEnabled}
        onSync={() => undefined}
        syncToolbarExtra={
          toolbarSyncPush.hubVisible && toolbarSyncPush.pushEnabled
            ? () => (
                <SyncPushHubButton
                  syncEnabled={false}
                  pushEnabled={toolbarSyncPush.pushEnabled}
                  historySourceType="stocktaking"
                  historyTargetProfiles={['kingdee_im_surplusbill', 'kingdee_im_deficitbill']}
                  size="middle"
                  renderPushPanel={({ active, close }) => (
                    <StocktakingSurplusDocumentPushPanel
                      embedded
                      open={active}
                      onClose={close}
                      stocktakingIds={selectedStocktakingIdsForDocumentPush}
                      onComplete={() => {
                        actionRef.current?.reload?.();
                        close();
                      }}
                    />
                  )}
                />
              )
            : undefined
        }
        showDeleteButton={canDelete}
        deleteButtonText={t('common.delete')}
        onDelete={async (keys) => {
          try {
            for (const id of keys) {
              await stocktakingApi.delete(String(id));
            }
            messageApi.success(t('app.kuaizhizao.warehouseCommon.deleteSuccess', { count: keys.length }));
            invalidateMenuBadgeCounts();
            actionRef.current?.reload();
          } catch (error: any) {
            messageApi.error(error.message || t('common.deleteFailed'));
          }
        }}
        deleteConfirmTitle={(count) => t('app.kuaizhizao.stocktaking.deleteConfirm', { count })}
      />

      {/* 添加盘点明细Modal */}
      <FormModalTemplate
        title={t('app.kuaizhizao.stocktaking.modalAddItem')}
        open={itemModalVisible}
        onClose={() => {
          setItemModalVisible(false);
          setCurrentStocktakingForItem(null);
          itemFormRef.current?.resetFields();
        }}
        onFinish={handleAddItemSubmit}
        formRef={itemFormRef}
        {...MODAL_CONFIG}
      >
        <UniMaterialSelect
          name="material_id"
          label={t('app.kuaizhizao.warehouseCommon.colMaterial')}
          placeholder={t('app.kuaizhizao.warehouseCommon.selectMaterial')}
          required
          fillMapping={{
            material_code: 'mainCode',
            material_name: 'name',
            material_unit: 'baseUnit',
          }}
          showQuickCreate
          showAdvancedSearch
        />
        {/* validateFields 需已注册字段，才能带回 fillMapping 的物料编码/名称/单位 */}
        <Form.Item name="material_code" hidden />
        <Form.Item name="material_name" hidden />
        <Form.Item name="material_unit" hidden />
        <ProFormDigit
          name="unit_price"
          label={t('app.kuaizhizao.warehouseCommon.colUnitPrice')}
          placeholder={t('app.kuaizhizao.warehouseCommon.colUnitPrice')}
          min={0}
          fieldProps={{ precision: 2 }}
        />
        <ProFormText
          name="location_code"
          label={t('app.kuaizhizao.stocktaking.formLocationCodeOptional')}
          placeholder={t('app.kuaizhizao.stocktaking.formLocationCodePlaceholder')}
        />
        {trackingFlags.batchManagement ? (
          <ProFormText
            name="batch_no"
            label={t('app.kuaizhizao.stocktaking.formBatchNoOptional')}
            placeholder={t('app.kuaizhizao.stocktaking.formBatchNoPlaceholder')}
          />
        ) : null}
        <ProFormTextArea
          name="remarks"
          label={t('common.remark')}
          placeholder={t('app.kuaizhizao.warehouseCommon.placeholderRemarks')}
          fieldProps={{ rows: 3 }}
        />
      </FormModalTemplate>

      <Modal
        title={t('app.kuaizhizao.stocktaking.modalInventoryPicker')}
        open={inventoryPickerVisible}
        onCancel={() => setInventoryPickerVisible(false)}
        onOk={handleInventoryPickerSubmit}
        width={MODAL_CONFIG.L}
        okText={t('app.kuaizhizao.stocktaking.modalInventoryPickerOk')}
      >
        <Table
          rowKey="id"
          loading={inventoryLoading}
          dataSource={inventoryRows}
          rowSelection={{
            selectedRowKeys: selectedInventoryKeys,
            onChange: setSelectedInventoryKeys,
          }}
          pagination={false}
          scroll={{ y: 400 }}
          size="small"
          columns={inventoryPickerColumns}
        />
      </Modal>

      {/* 详情Drawer */}
      <DetailDrawerTemplate
        title={`${t('app.kuaizhizao.stocktaking.detailTitle')}${currentStocktaking?.code ? ` - ${currentStocktaking.code}` : ''}`}
        open={detailDrawerVisible}
        loading={detailLoading}
        onClose={() => {
          setDetailDrawerVisible(false);
          setCurrentStocktaking(null);
          setEditingActualQty({});
          setEditingLocation({});
          setBulkSaving(false);
          resetStocktakingDetailFieldValues();
        }}
        size={DRAWER_CONFIG.HALF_WIDTH}
        extra={
          currentStocktaking?.status === 'in_progress' ? (
            <Space wrap>
              {canUpdate && pendingStocktakingItems.length > 0 && (
                <Button
                  type="primary"
                  icon={<SaveOutlined />}
                  loading={bulkSaving}
                  disabled={Boolean(savingItemId)}
                  onClick={() => void handleBulkSaveActualQuantities()}
                >
                  {t('app.kuaizhizao.stocktaking.actionBulkSaveEntries', {
                    count: pendingStocktakingItems.length,
                  })}
                </Button>
              )}
              {isPartialType(currentStocktaking) && canCreate && (
                <>
                  <Button
                    icon={<DatabaseOutlined />}
                    onClick={() => loadInventoryPicker(currentStocktaking)}
                  >
                    {t('app.kuaizhizao.stocktaking.actionPickFromInventory')}
                  </Button>
                  <Button
                    icon={<PlusOutlined />}
                    onClick={() => handleAddItem(currentStocktaking)}
                  >
                    {t('app.kuaizhizao.stocktaking.actionManualAddItem')}
                  </Button>
                </>
              )}
              {canComplete(currentStocktaking) && canUpdate && (
                <Button
                  type="primary"
                  icon={<CheckCircleOutlined />}
                  onClick={() => handleComplete(currentStocktaking)}
                >
                  {t('app.kuaizhizao.stocktaking.actionComplete')}
                </Button>
              )}
              {canRevoke && (
                <Button icon={<RollbackOutlined />} onClick={() => handleWithdraw(currentStocktaking)}>
                  {t('app.kuaizhizao.stocktaking.actionWithdraw')}
                </Button>
              )}
            </Space>
          ) : null
        }
        basic={
          currentStocktaking ? (
            <Descriptions
              column={detailDrawerBasicColumn(false)}
              size="small"
              items={timeconfigBasicItems}
            />
          ) : undefined
        }
        collaboration={detailCollaboration}
        supplementary={
          currentStocktaking &&
          hasCustomFieldsDetailContent(stocktakingListCustomFields, stocktakingDetailCustomFieldValues) ? (
            <CustomFieldsDetailSection
              customFields={stocktakingListCustomFields}
              customFieldValues={stocktakingDetailCustomFieldValues}
            />
          ) : undefined
        }
        traceDocument={
          currentStocktaking?.id
            ? {
                documentType: 'stocktaking',
                documentId: currentStocktaking.id,
                selfDocumentId: currentStocktaking.id,
              }
            : undefined
        }
        linesTitle={t('app.kuaizhizao.stocktaking.detailItemsTitle')}
        lines={
          currentStocktaking ? (
            currentStocktaking.items && currentStocktaking.items.length > 0 ? (
              <>
                <style>{WAREHOUSE_DETAIL_TABLE_STYLES}</style>
                <Table
                  className="warehouse-detail-table"
                  columns={detailItemColumns}
                  dataSource={currentStocktaking.items}
                  rowKey="id"
                  pagination={false}
                  size="small"
                  scroll={{ x: 1000 }}
                />
              </>
            ) : (
              <Typography.Text type="secondary">
                {currentStocktaking.status === 'draft'
                  ? t('app.kuaizhizao.stocktaking.emptyDraftHint')
                  : t('app.kuaizhizao.stocktaking.emptyNoItems')}
              </Typography.Text>
            )
          ) : undefined
        }
      />
    </ListPageTemplate>
  );
};

export default StocktakingPage;

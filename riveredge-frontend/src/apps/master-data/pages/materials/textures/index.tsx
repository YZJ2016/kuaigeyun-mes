/**
 * 材质管理：材质档案（编码 + 显示名）CRUD
 *
 * 物料通过材质档案引用显示名；档案改名后引用物料的材质一起更新（后端按引用级联）。
 */

import React, { useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { App, Button, Popconfirm } from 'antd';
import {
  ActionType,
  ProColumns,
  ProFormDigit,
  ProFormInstance,
  ProFormSwitch,
  ProFormText,
  ProFormTextArea,
} from '@ant-design/pro-components';
import { UniTable } from '../../../../../components/uni-table';
import { rowActionKind } from '../../../../../components/uni-action';
import {
  FormModalTemplate,
  ListPageTemplate,
  MODAL_CONFIG,
} from '../../../../../components/layout-templates';
import { useNewShortcut } from '../../../../../hooks/useNewShortcut';
import { useResourcePermissions } from '../../../../../hooks/useResourcePermissions';
import { NEW_SHORTCUT_HINT } from '../../../../../utils/globalNewShortcut';
import {
  buildMasterCrudActiveValueEnum,
  MASTER_DATA_LIST_FIELD_RANK,
  masterCrudCreatedUpdatedSnakeColumns,
  masterRuleCodeNameSearchColumns,
} from '../../../utils/materialListCore';
import { extractProTableSort } from '../../../../../utils/tableQueryKey';
import { alignProColumns } from '../../../../kuaizhizao/pages/sales-management/shared/documentFieldAlignment';
import { renderMasterActiveTag } from '../../../utils/masterListPresentation';
import { materialTextureApi } from '../../../services/material-texture';
import type { MaterialTexture } from '../../../types/material-texture';

const TexturesPage: React.FC = () => {
  const { t } = useTranslation();
  const { message: messageApi } = App.useApp();
  const perms = useResourcePermissions('master-data:material-texture');
  const actionRef = useRef<ActionType>(null);
  const formRef = useRef<ProFormInstance>(null);
  const [modalVisible, setModalVisible] = useState(false);
  const [isEdit, setIsEdit] = useState(false);
  const [currentUuid, setCurrentUuid] = useState<string | null>(null);
  const [formLoading, setFormLoading] = useState(false);
  const [selectedRowKeys, setSelectedRowKeys] = useState<React.Key[]>([]);

  const activeValueEnum = useMemo(
    () => buildMasterCrudActiveValueEnum(t, 'common.enabled', 'common.disabled'),
    [t],
  );

  const handleCreate = () => {
    setIsEdit(false);
    setCurrentUuid(null);
    setModalVisible(true);
    formRef.current?.resetFields();
  };

  useNewShortcut(handleCreate);

  const handleEdit = async (record: MaterialTexture) => {
    try {
      setIsEdit(true);
      setCurrentUuid(record.uuid);
      setModalVisible(true);
      const detail = await materialTextureApi.get(record.uuid);
      formRef.current?.setFieldsValue({ ...detail });
    } catch (error: any) {
      messageApi.error(error.message || t('app.master-data.textures.getDetailFailed'));
    }
  };

  const handleDelete = async (uuid: string) => {
    try {
      await materialTextureApi.delete(uuid);
      messageApi.success(t('common.deleteSuccess'));
      actionRef.current?.reload();
    } catch (error: any) {
      messageApi.error(error.message || t('common.deleteFailed'));
    }
  };

  const handleBatchDelete = async (keys?: React.Key[]) => {
    const targetKeys = keys ?? selectedRowKeys;
    if (targetKeys.length === 0) {
      messageApi.warning(t('common.selectToDelete'));
      return;
    }
    let successCount = 0;
    let failCount = 0;
    const errors: string[] = [];
    for (const key of targetKeys) {
      try {
        await materialTextureApi.delete(key.toString());
        successCount++;
      } catch (error: any) {
        failCount++;
        errors.push(error.message || t('common.deleteFailed'));
      }
    }
    if (successCount > 0) {
      messageApi.success(t('common.batchDeleteSuccess', { count: successCount }));
    }
    if (failCount > 0) {
      messageApi.error(
        t('common.batchDeletePartial', {
          count: failCount,
          errors: errors.length > 0 ? '：' + errors.join('; ') : '',
        }),
      );
    }
    setSelectedRowKeys([]);
    actionRef.current?.reload();
  };

  const handleSubmit = async (values: any): Promise<void> => {
    try {
      setFormLoading(true);
      if (isEdit && currentUuid) {
        await materialTextureApi.update(currentUuid, values);
        messageApi.success(t('common.updateSuccess'));
      } else {
        await materialTextureApi.create(values);
        messageApi.success(t('common.createSuccess'));
      }
      setModalVisible(false);
      actionRef.current?.reload();
    } catch (error: any) {
      messageApi.error(error.message || (isEdit ? t('common.updateFailed') : t('common.createFailed')));
      throw error;
    } finally {
      setFormLoading(false);
    }
  };

  const columns: ProColumns<MaterialTexture>[] = useMemo(
    () => [
      ...masterRuleCodeNameSearchColumns({
        code: t('app.master-data.textures.code'),
        name: t('app.master-data.textures.name'),
      }),
      {
        title: t('app.master-data.textures.code'),
        dataIndex: 'code',
        width: 140,
        minWidth: 140,
        uniTableKeepWidth: true,
        resizable: false,
        fixed: 'left',
        ellipsis: true,
        sorter: true,
        hideInSearch: true,
      },
      {
        title: t('app.master-data.textures.name'),
        dataIndex: 'name',
        minWidth: 180,
        uniTableRemainderFlex: true,
        uniTablePrimaryFlex: true,
        ellipsis: true,
        sorter: true,
        hideInSearch: true,
      },
      {
        title: t('app.master-data.textures.sortOrder'),
        dataIndex: 'sort_order',
        width: 90,
        minWidth: 90,
        uniTableKeepWidth: true,
        resizable: false,
        sorter: true,
        hideInSearch: true,
      },
      {
        title: t('common.remark'),
        dataIndex: 'description',
        width: 180,
        minWidth: 180,
        uniTableKeepWidth: true,
        resizable: false,
        ellipsis: true,
        hideInSearch: true,
        render: (_, r) => r.description || '—',
      },
      {
        title: t('common.status'),
        dataIndex: 'is_active',
        hideInTable: true,
        order: 20,
        valueType: 'select',
        valueEnum: activeValueEnum,
        fieldProps: { allowClear: true },
      },
      {
        title: t('common.status'),
        dataIndex: 'is_active',
        width: 96,
        minWidth: 96,
        uniTableKeepWidth: true,
        resizable: false,
        fixed: 'right',
        sorter: true,
        hideInSearch: true,
        valueEnum: activeValueEnum,
        render: (_, record) =>
          renderMasterActiveTag(t, record.is_active, 'common.enabled', 'common.disabled'),
      },
      ...masterCrudCreatedUpdatedSnakeColumns<MaterialTexture>(t, { stackedAudit: false }),
      {
        title: t('common.actions'),
        key: 'action',
        fixed: 'right',
        hideInSearch: true,
        render: (_: any, record: MaterialTexture) => [
          perms.canUpdate ? (
            <Button
              key="edit"
              type="link"
              size="small"
              {...rowActionKind('update')}
              onClick={() => handleEdit(record)}
            />
          ) : null,
          perms.canDelete ? (
            <Popconfirm
              key="delete"
              title={t('common.confirmDelete')}
              onConfirm={() => handleDelete(record.uuid)}
              okText={t('common.confirm')}
              cancelText={t('common.cancel')}
            >
              <Button type="link" size="small" {...rowActionKind('delete')} />
            </Popconfirm>
          ) : null,
        ].filter(Boolean),
      },
    ],
    [t, activeValueEnum, perms.canUpdate, perms.canDelete],
  );

  return (
    <>
      <ListPageTemplate>
        <UniTable<MaterialTexture>
          columnPersistenceId="apps.master-data.pages.materials.textures.list-v1"
          headerTitle={t('app.master-data.menu.materials.textures')}
          actionRef={actionRef}
          columns={alignProColumns(columns, MASTER_DATA_LIST_FIELD_RANK)}
          showAdvancedSearch
          skipFuzzyPinyinClientFilter
          request={async (params, sort, _filter, searchFormValues) => {
            try {
              const { current = 1, pageSize = 20 } = params;
              const search = (searchFormValues ?? {}) as Record<string, unknown>;
              const { sortBy, sortOrder } = extractProTableSort(sort ?? {});
              const code = String(search.code ?? '').trim();
              const name = String(search.name ?? '').trim();
              const keyword = [code, name].filter(Boolean).join(' ') || undefined;
              const res = await materialTextureApi.list({
                skip: (current - 1) * pageSize,
                limit: pageSize,
                keyword,
                is_active:
                  search.is_active === 'true' || search.is_active === true
                    ? true
                    : search.is_active === 'false' || search.is_active === false
                      ? false
                      : undefined,
                sort_by: sortBy,
                sort_order: sortOrder as 'asc' | 'desc' | undefined,
              });
              return { data: res.items, success: true, total: res.total };
            } catch (error: any) {
              messageApi.error(error.message || t('app.master-data.textures.listFailed'));
              return { data: [], success: false, total: 0 };
            }
          }}
          rowKey="uuid"
          showCreateButton={perms.canCreate}
          createButtonText={t('app.master-data.textures.createTitle') + NEW_SHORTCUT_HINT}
          onCreate={handleCreate}
          showDeleteButton={perms.canDelete}
          onDelete={handleBatchDelete}
          deleteConfirmTitle={t('common.confirmBatchDelete')}
          deleteConfirmDescription={(count) => t('common.confirmBatchDeleteContent', { count })}
          enableRowSelection={true}
          selectedRowKeys={selectedRowKeys}
          onRowSelectionChange={setSelectedRowKeys}
        />
      </ListPageTemplate>

      <FormModalTemplate
        title={isEdit ? t('app.master-data.textures.editTitle') : t('app.master-data.textures.createTitle')}
        open={modalVisible}
        onClose={() => setModalVisible(false)}
        width={MODAL_CONFIG.STANDARD_WIDTH}
        formRef={formRef}
        loading={formLoading}
        onFinish={handleSubmit}
        grid
      >
        <ProFormText
          name="code"
          label={t('app.master-data.textures.code')}
          placeholder={t('app.master-data.textures.codePlaceholder')}
          rules={[
            { required: true, message: t('app.master-data.textures.codeRequired') },
            { max: 50, message: t('app.master-data.textures.codeMax') },
          ]}
          colProps={{ span: 12 }}
        />
        <ProFormText
          name="name"
          label={t('app.master-data.textures.name')}
          placeholder={t('app.master-data.textures.namePlaceholder')}
          rules={[
            { required: true, message: t('app.master-data.textures.nameRequired') },
            { max: 100, message: t('app.master-data.textures.nameMax') },
          ]}
          colProps={{ span: 12 }}
        />
        <ProFormDigit
          name="sort_order"
          label={t('app.master-data.textures.sortOrder')}
          initialValue={0}
          min={0}
          colProps={{ span: 12 }}
          fieldProps={{ precision: 0 }}
        />
        <ProFormSwitch
          name="is_active"
          label={t('app.master-data.textures.isActiveLabel')}
          initialValue={true}
          colProps={{ span: 12 }}
        />
        <ProFormTextArea
          name="description"
          label={t('common.remark')}
          placeholder={t('app.master-data.textures.descriptionPlaceholder')}
          colProps={{ span: 24 }}
        />
      </FormModalTemplate>
    </>
  );
};

export default TexturesPage;

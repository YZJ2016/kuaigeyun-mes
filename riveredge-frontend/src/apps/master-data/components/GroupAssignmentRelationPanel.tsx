import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Button, Empty, Result, Spin, Table, Typography } from 'antd';
import { useTranslation } from 'react-i18next';
import { getApiErrorMessage, isApiAccessDenied } from '../../../utils/errorHandler';
import { EMPTY_VALUE_PLACEHOLDER, formatDateTime } from '../../../utils/format';
import {
  listGroupRecordAssignments,
  type GroupAssignmentRelationItem,
} from '../../../services/groupAssignment';

type MasterDataGroupAssignmentObjectType = 'material' | 'customer' | 'supplier';

const RELATION_STATUS_LABEL_KEYS: Record<string, string> = {
  active: 'app.master-data.groupAssignment.relationStatus.active',
  released: 'app.master-data.groupAssignment.relationStatus.released',
  cancelled: 'app.master-data.groupAssignment.relationStatus.cancelled',
  canceled: 'app.master-data.groupAssignment.relationStatus.cancelled',
};

export type GroupAssignmentRelationPanelProps = {
  objectType: MasterDataGroupAssignmentObjectType;
  objectUuid?: string | null;
};

/** 主数据详情「分配情况」只读面板。 */
export const GroupAssignmentRelationPanel: React.FC<GroupAssignmentRelationPanelProps> = ({
  objectType,
  objectUuid,
}) => {
  const { t } = useTranslation();
  const requestSeqRef = useRef(0);
  const [items, setItems] = useState<GroupAssignmentRelationItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [forbidden, setForbidden] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const load = useCallback(async () => {
    const seq = requestSeqRef.current + 1;
    requestSeqRef.current = seq;
    setItems([]);
    setForbidden(false);
    setErrorMessage(null);
    if (!objectUuid) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const result = await listGroupRecordAssignments(objectType, objectUuid);
      if (requestSeqRef.current === seq) setItems(result);
    } catch (error) {
      if (requestSeqRef.current !== seq) return;
      if (isApiAccessDenied(error)) {
        setForbidden(true);
      } else {
        setErrorMessage(
          getApiErrorMessage(error, t('app.master-data.groupAssignment.relationLoadFailed')),
        );
      }
    } finally {
      if (requestSeqRef.current === seq) setLoading(false);
    }
  }, [objectType, objectUuid, t]);

  useEffect(() => {
    void load();
  }, [load]);

  if (loading) {
    return (
      <div style={{ display: 'flex', justifyContent: 'center', padding: 48 }}>
        <Spin />
      </div>
    );
  }

  if (forbidden) {
    return (
      <Result
        status="403"
        title={t('app.master-data.groupAssignment.relationNoPermissionTitle')}
        subTitle={t('app.master-data.groupAssignment.relationNoPermissionDescription')}
      />
    );
  }

  if (errorMessage) {
    return (
      <Result
        status="error"
        title={t('app.master-data.groupAssignment.relationLoadFailed')}
        subTitle={errorMessage}
        extra={
          <Button onClick={() => void load()}>{t('common.retry')}</Button>
        }
      />
    );
  }

  if (!items.length) {
    return <Empty description={t('app.master-data.groupAssignment.relationEmpty')} />;
  }

  return (
    <Table<GroupAssignmentRelationItem>
      size="small"
      rowKey={(item) => String(item.assignmentId ?? `${item.targetTenantId ?? 'target'}-${item.targetRecordUuid ?? 'record'}`)}
      pagination={false}
      dataSource={items}
      columns={[
        {
          title: t('app.master-data.groupAssignment.relationTargetOrganization'),
          dataIndex: 'targetTenantName',
          render: (value: string | undefined, item) =>
            value ||
            t('app.master-data.groupAssignment.targetFallback', {
              id: item.targetTenantId == null ? '-' : String(item.targetTenantId),
            }),
        },
        {
          title: t('app.master-data.groupAssignment.relationStatus'),
          dataIndex: 'status',
          width: 120,
          render: (value: string | undefined) => {
            if (!value) return EMPTY_VALUE_PLACEHOLDER;
            const key = RELATION_STATUS_LABEL_KEYS[value.toLowerCase()];
            return key ? t(key) : value;
          },
        },
        {
          title: t('app.master-data.groupAssignment.relationSourceCode'),
          dataIndex: 'sourceRecordCode',
          width: 160,
          render: (value: string | undefined) => value || EMPTY_VALUE_PLACEHOLDER,
        },
        {
          title: t('app.master-data.groupAssignment.relationLockedFields'),
          dataIndex: 'lockedFields',
          render: (value: string[] | undefined) =>
            value?.length ? (
              value.join('、')
            ) : (
              <Typography.Text type="secondary">
                {t('app.master-data.groupAssignment.relationNoLockedFields')}
              </Typography.Text>
            ),
        },
        {
          title: t('app.master-data.groupAssignment.relationUpdatedAt'),
          dataIndex: 'updatedAt',
          width: 180,
          render: (value?: string) => formatDateTime(value),
        },
      ]}
    />
  );
};

export default GroupAssignmentRelationPanel;

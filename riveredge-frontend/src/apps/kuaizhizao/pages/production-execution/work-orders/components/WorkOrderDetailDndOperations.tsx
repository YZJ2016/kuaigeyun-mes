/**
 * 工单详情 — 工序列表拖拽排序（独立 chunk，首屏不加载 @dnd-kit）
 */
import React, { useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { App, Button, Popconfirm, Space, Tag, Typography, theme } from 'antd'
import { formatDateTime } from '../../../../../../utils/format'
import { HolderOutlined } from '@ant-design/icons'
import {
  DndContext,
  closestCenter,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
} from '@dnd-kit/core'
import {
  arrayMove,
  SortableContext,
  sortableKeyboardCoordinates,
  useSortable,
  verticalListSortingStrategy,
} from '@dnd-kit/sortable'
import { CSS } from '@dnd-kit/utilities'
import { workOrderApi } from '../../../../services/production'
export interface WorkOrderOperationsListProps {
  workOrderId?: number
  operations: any[]
  workOrderStatus?: string
  readOnly?: boolean
  /** 已拆分主单等只读原因，展示在工序列表上方 */
  editBlockedReason?: string
  onUpdate: () => Promise<void>
  onEdit: (operation: any) => void
}

interface SortableOperationItemProps {
  operation: any
  canEdit: boolean
  isReported: boolean
  onEdit: () => void
  onDelete: () => void
  statusMap: Record<string, { text: string; color: string }>
}

const SortableOperationItem: React.FC<SortableOperationItemProps> = ({
  operation,
  canEdit,
  isReported,
  onEdit,
  onDelete,
  statusMap,
}) => {
  const { t } = useTranslation()
  const { token } = theme.useToken()
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({
    id: operation.id,
  })

  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
    opacity: isDragging ? 0.5 : 1,
    backgroundColor: isReported ? token.colorFillSecondary : token.colorBgContainer,
    border: '1px solid var(--river-border-color)',
    borderRadius: '4px',
    padding: '12px',
    marginBottom: '8px',
    cursor: canEdit && !isReported ? 'grab' : 'not-allowed',
  }

  const statusConfig = statusMap[operation.status] || { text: operation.status, color: 'default' }

  return (
    <div ref={setNodeRef} style={style}>
      <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
        {canEdit && (
          <div
            {...attributes}
            {...listeners}
            style={{
              cursor: 'grab',
              padding: '4px',
              display: 'flex',
              alignItems: 'center',
            }}
          >
            <HolderOutlined style={{ color: token.colorTextSecondary }} />
          </div>
        )}
        <div style={{ flex: 1 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: 4 }}>
            <span style={{ fontWeight: 'bold', color: isReported ? token.colorTextSecondary : token.colorText }}>
              {operation.sequence}.{' '}
              {(operation.operation_code || operation.code) ? (
                <span style={{ fontWeight: 'normal', color: token.colorTextSecondary, marginRight: 6 }}>
                  {operation.operation_code || operation.code}
                </span>
              ) : null}
              {operation.operation_name || operation.name}
            </span>
            <Tag color={statusConfig.color}>{statusConfig.text}</Tag>
            {isReported && <Tag color="warning">{t('app.kuaizhizao.workOrder.tagReported')}</Tag>}
          </div>
          <OperationAssignmentLine operation={operation} />
        </div>
        {canEdit && (
          <Space>
            <Button type="link" size="small" onClick={onEdit}>
              {t('common.edit')}
            </Button>
            <Popconfirm
              title={t('app.kuaizhizao.workOrder.modalConfirmDeleteOp')}
              description={t('app.kuaizhizao.workOrder.msgOpDeleteConfirm', {
                name: operation.operation_name || operation.name,
              })}
              onConfirm={onDelete}
            >
              <Button type="link" size="small" danger>
                {t('common.delete')}
              </Button>
            </Popconfirm>
          </Space>
        )}
      </div>
    </div>
  )
}

const EDITABLE_WORK_ORDER_STATUSES = ['draft', '草稿', 'released', '已下达', 'in_progress', '执行中', '进行中']

function operationText(value: unknown): string {
  if (value == null) return ''
  return String(value).trim()
}

function operationHours(value: unknown): string {
  if (value == null || value === '') return ''
  return `${value}h`
}

function operationDateTime(value: unknown): string {
  const text = operationText(value)
  if (!text) return ''
  return formatDateTime(text, 'YYYY-MM-DD HH:mm')
}

const OperationAssignmentLine: React.FC<{ operation: any }> = ({ operation }) => {
  const { t } = useTranslation()
  const { token } = theme.useToken()
  const fields: Array<[string, string]> = [
    [t('app.kuaizhizao.workOrder.colWorkshop'), operationText(operation.workshop_name ?? operation.workshopName)],
    [t('app.kuaizhizao.workOrder.colWorkstation'), operationText(operation.assigned_station_name ?? operation.assignedStationName)],
    [t('app.kuaizhizao.workOrder.colEquipment'), operationText(operation.assigned_equipment_name ?? operation.assignedEquipmentName)],
    [t('app.kuaizhizao.workOrder.colOperator'), operationText(operation.assigned_worker_name ?? operation.assignedWorkerName)],
    [t('app.kuaizhizao.workOrder.colStandardTime'), operationHours(operation.standard_time ?? operation.standardTime)],
    [t('app.kuaizhizao.workOrder.colPlannedStart'), operationDateTime(operation.planned_start_date ?? operation.plannedStartDate)],
    [t('app.kuaizhizao.workOrder.colPlannedEnd'), operationDateTime(operation.planned_end_date ?? operation.plannedEndDate)],
  ]
  return (
    <div style={{ fontSize: 12, color: token.colorTextSecondary }}>
      <Space separator={<span>|</span>} wrap>
        {fields.map(([label, value]) => (
          <span key={label}>
            {label}: {value}
          </span>
        ))}
      </Space>
    </div>
  )
}

const WorkOrderOperationsList: React.FC<WorkOrderOperationsListProps> = ({
  workOrderId,
  operations,
  workOrderStatus,
  readOnly = false,
  editBlockedReason,
  onUpdate,
  onEdit,
}) => {
  const { t } = useTranslation()
  const { message: messageApi } = App.useApp()
  const { token } = theme.useToken()
  const [localOperations, setLocalOperations] = useState<any[]>(operations)
  const [, setSaving] = useState(false)

  const statusMap = useMemo(
    () => ({
      pending: { text: t('app.kuaizhizao.workOrder.opStatusPending'), color: 'default' },
      in_progress: { text: t('app.kuaizhizao.workOrder.opStatusInProgress'), color: 'processing' },
      processing: { text: t('app.kuaizhizao.workOrder.opStatusInProgress'), color: 'processing' },
      paused: { text: t('app.kuaizhizao.workOrder.opStatusPaused'), color: 'warning' },
      completed: { text: t('app.kuaizhizao.workOrder.opStatusCompleted'), color: 'success' },
      cancelled: { text: t('app.kuaizhizao.workOrder.opStatusCancelled'), color: 'error' },
    }),
    [t]
  )

  const sensors = useSensors(
    useSensor(PointerSensor),
    useSensor(KeyboardSensor, {
      coordinateGetter: sortableKeyboardCoordinates,
    })
  )

  useEffect(() => {
    setLocalOperations(operations)
  }, [operations])

  const handleDragEnd = async (event: DragEndEvent) => {
    const { active, over } = event

    if (over && active.id !== over.id) {
      const oldIndex = localOperations.findIndex(op => op.id === active.id)
      const newIndex = localOperations.findIndex(op => op.id === over.id)

      if (oldIndex === -1 || newIndex === -1) return

      const movedOperation = localOperations[oldIndex]
      if (movedOperation.status !== 'pending' && movedOperation.status !== 'in_progress') {
        messageApi.warning(t('app.kuaizhizao.workOrder.msgOpCannotReorderReported'))
        return
      }

      const newOperations = arrayMove(localOperations, oldIndex, newIndex)
      const sortedOperations = newOperations.map((op, index) => ({
        ...op,
        sequence: index + 1,
      }))

      setLocalOperations(sortedOperations)

      if (workOrderId) {
        try {
          setSaving(true)
          await workOrderApi.updateOperations(workOrderId.toString(), {
            operations: sortedOperations,
          })
          messageApi.success(t('app.kuaizhizao.workOrder.msgOpOrderUpdated'))
          await onUpdate()
        } catch (error: any) {
          messageApi.error(error.message || t('common.updateFailed'))
          setLocalOperations(operations)
        } finally {
          setSaving(false)
        }
      }
    }
  }

  const handleDelete = async (operation: any) => {
    if (operation.status !== 'pending' && operation.status !== 'in_progress') {
      messageApi.warning(t('app.kuaizhizao.workOrder.msgOpCannotDeleteReported'))
      return
    }
    try {
          if (!workOrderId) return

          const updatedOperations = localOperations
            .filter(op => op.id !== operation.id)
            .map((op, index) => ({
              ...op,
              sequence: index + 1,
            }))

          await workOrderApi.updateOperations(workOrderId.toString(), {
            operations: updatedOperations,
          })

          messageApi.success(t('app.kuaizhizao.workOrder.msgOpDeleteSuccess'))
          await onUpdate()
        } catch (error: any) {
          messageApi.error(error.message || t('common.deleteFailed'))
        }
  };

  const canEdit = !readOnly && !!workOrderStatus && EDITABLE_WORK_ORDER_STATUSES.includes(workOrderStatus)

  const blockedNotice = editBlockedReason ? (
    <Typography.Paragraph type="secondary" style={{ marginBottom: 8 }}>
      {editBlockedReason}
    </Typography.Paragraph>
  ) : null

  if (localOperations.length === 0) {
    return (
      <>
        {blockedNotice}
        <div style={{ padding: '48px 24px', textAlign: 'center', color: token.colorTextSecondary }}>
          {t('app.kuaizhizao.workOrder.msgNoOperations')}
        </div>
      </>
    )
  }

  return (
    <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={handleDragEnd}>
      {blockedNotice}
      <SortableContext
        items={localOperations.map(op => op.id)}
        strategy={verticalListSortingStrategy}
      >
        <div>
          {localOperations.map(operation => {
            const isReported = operation.status !== 'pending' && operation.status !== 'in_progress'
            return (
              <SortableOperationItem
                key={operation.id}
                operation={operation}
                canEdit={!!(canEdit && !isReported)}
                isReported={isReported}
                onEdit={() => onEdit(operation)}
                onDelete={() => handleDelete(operation)}
                statusMap={statusMap}
              />
            )
          })}
        </div>
      </SortableContext>
    </DndContext>
  )
}

export default WorkOrderOperationsList

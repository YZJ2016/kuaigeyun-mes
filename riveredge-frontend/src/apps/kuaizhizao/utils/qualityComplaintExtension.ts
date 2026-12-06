/**
 * 质量投诉 extension_payload（R-11 模板对齐字段）。
 */

import type { QualityComplaint } from '../services/quality-complaint';
import {
  mapAttachmentsToUploadList,
  type DocumentAttachmentFile,
} from './documentAttachments';

export const QUALITY_COMPLAINT_EXTENSION_KEYS = [
  'inspection_qty',
  'defect_qty',
  'defect_rate_pct',
  'used_qty',
  'root_cause_analysis',
  'corrective_action',
  'containment_action',
] as const;

export type QualityComplaintExtensionKey = (typeof QUALITY_COMPLAINT_EXTENSION_KEYS)[number];

export function flattenComplaintForForm(
  row: QualityComplaint | null | undefined,
): Record<string, unknown> {
  if (!row) return {};
  const base: Record<string, unknown> = { ...row };
  const payload = row.extension_payload || {};
  for (const key of QUALITY_COMPLAINT_EXTENSION_KEYS) {
    if (base[key] === undefined && payload[key] !== undefined) {
      base[key] = payload[key];
    }
  }
  base.attachments = mapAttachmentsToUploadList(complaintAttachmentFiles(row.attachments));
  return base;
}

/** 投诉附件：表单标准形状（uid/name）与文件中心 file_uuid/file_name 都读成可打开的文件。 */
export function complaintAttachmentFiles(value: unknown): DocumentAttachmentFile[] {
  if (!Array.isArray(value)) return [];
  const files: DocumentAttachmentFile[] = [];
  for (const item of value) {
    if (!item || typeof item !== 'object') continue;
    const row = item as Record<string, unknown>;
    const fileId = String(row.uuid || row.uid || row.file_uuid || '').trim();
    const name = String(row.name || row.file_name || '').trim();
    if (!fileId && !name) continue;
    files.push({
      uid: fileId || name,
      uuid: fileId || undefined,
      name: name || fileId,
      status: 'done',
      url: typeof row.url === 'string' ? row.url : undefined,
      response: fileId ? { uuid: fileId, original_name: name || undefined } : undefined,
    });
  }
  return files;
}

export function buildComplaintExtensionPayload(
  values: Record<string, unknown>,
): Record<string, unknown> | null {
  const payload: Record<string, unknown> = {};
  for (const key of QUALITY_COMPLAINT_EXTENSION_KEYS) {
    if (key === 'defect_rate_pct') continue;
    const value = values[key];
    if (value !== undefined && value !== null && value !== '') {
      payload[key] = value;
    }
  }
  const inspectionQty = payload.inspection_qty;
  const defectQty = payload.defect_qty;
  if (inspectionQty != null && defectQty != null) {
    const iq = Number(inspectionQty);
    const dq = Number(defectQty);
    if (Number.isFinite(iq) && iq > 0 && Number.isFinite(dq)) {
      payload.defect_rate_pct = Math.round((dq / iq) * 10000) / 100;
    }
  }
  return Object.keys(payload).length ? payload : null;
}

export function getComplaintExtensionValue(
  row: QualityComplaint | Record<string, unknown> | null | undefined,
  key: QualityComplaintExtensionKey,
): unknown {
  if (!row) return undefined;
  const record = row as Record<string, unknown>;
  if (record[key] !== undefined && record[key] !== null && record[key] !== '') {
    return record[key];
  }
  const payload = record.extension_payload as Record<string, unknown> | undefined;
  return payload?.[key];
}

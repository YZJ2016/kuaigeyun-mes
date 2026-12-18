/**
 * 快制造统一打印：打开独立预览页，不再在当前页嵌弹窗。
 */

import { useCallback, useEffect, useRef } from 'react';
import { App } from 'antd';
import {
  buildKuaizhizaoPrintApiPath,
  getKuaizhizaoPrintTitle,
  type KuaizhizaoPrintDocumentType,
} from '../utils/kuaizhizaoPrintConfig';
import {
  DOCUMENT_PRINT_PREVIEW_MESSAGE,
  DOCUMENT_PRINT_PREVIEW_PATH,
  saveDocumentPrintPreview,
} from '../utils/documentPrintPreviewSession';

export interface KuaizhizaoPrintTarget {
  documentType: KuaizhizaoPrintDocumentType | string;
  documentId: number;
  /**
   * 多单批量打印：预览内按单据分别成页展示。
   * 有值时以本数组为准；documentId 可填首个 id。
   */
  documentIds?: number[];
  title?: string;
  printApiPath?: string;
  /** 合并进打印预览/PDF 请求的额外 query（如设备卡批量 uuids） */
  printApiParams?: Record<string, string | number | boolean | Array<string | number>>;
  pdfDownloadFilename?: string;
}

export function useKuaizhizaoPrintModal(options?: {
  onAfterPrint?: (target: KuaizhizaoPrintTarget) => void | Promise<void>;
  onPrinted?: (target: KuaizhizaoPrintTarget) => void | Promise<void>;
}) {
  const { message: messageApi } = App.useApp();
  const openedRef = useRef<{ key: string; target: KuaizhizaoPrintTarget } | null>(null);

  useEffect(() => {
    const onMessage = (event: { origin: string; data: unknown }) => {
      if (event.origin !== window.location.origin) return;
      const data = event.data as { type?: string; key?: string; action?: string } | null;
      if (!data || data.type !== DOCUMENT_PRINT_PREVIEW_MESSAGE) return;
      const opened = openedRef.current;
      if (!opened || data.key !== opened.key) return;
      if (data.action === 'printed') {
        void options?.onPrinted?.(opened.target);
      }
      if (data.action === 'after-print') {
        void options?.onAfterPrint?.(opened.target);
      }
    };
    window.addEventListener('message', onMessage);
    return () => window.removeEventListener('message', onMessage);
  }, [options]);

  const openPrint = useCallback((next: KuaizhizaoPrintTarget) => {
    const batchIds = (next.documentIds ?? [])
      .map((id) => Number(id))
      .filter((id) => Number.isFinite(id) && id > 0);
    const target: KuaizhizaoPrintTarget =
      batchIds.length > 0
        ? {
            ...next,
            documentId: next.documentId > 0 ? next.documentId : batchIds[0],
            documentIds: batchIds,
          }
        : next;
    if (batchIds.length === 0 && !target.documentId) return;
    const key = saveDocumentPrintPreview({
      documentType: target.documentType,
      documentId: target.documentId,
      documentIds: target.documentIds,
      printApiPath:
        target.printApiPath ??
        (batchIds.length > 0 ? undefined : buildKuaizhizaoPrintApiPath(target.documentType, target.documentId)),
      printApiParams: target.printApiParams,
      title: target.title ?? getKuaizhizaoPrintTitle(target.documentType),
      pdfDownloadFilename: target.pdfDownloadFilename,
    });
    openedRef.current = { key, target };
    const previewWindow = window.open(
      `${DOCUMENT_PRINT_PREVIEW_PATH}?key=${encodeURIComponent(key)}`,
      '_blank',
    );
    if (!previewWindow) {
      messageApi.error('浏览器拦截了打印预览页面');
    }
  }, [messageApi]);

  const closePrint = useCallback(() => {
    openedRef.current = null;
  }, []);

  return { openPrint, closePrint, printTarget: null, PrintModal: null };
}

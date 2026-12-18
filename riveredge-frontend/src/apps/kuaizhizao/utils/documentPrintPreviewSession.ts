/**
 * 共用单据打印预览：独立页面与打开它的列表之间传递本次打印目标。
 * 不改打印接口 URL。
 */

export const DOCUMENT_PRINT_PREVIEW_PATH = '/document-print';

export const DOCUMENT_PRINT_PREVIEW_MESSAGE = 'kgy-document-print';

export interface DocumentPrintPreviewSession {
  documentType: string;
  documentId: number;
  documentIds?: number[];
  printApiPath?: string;
  printApiParams?: Record<string, string | number | boolean | Array<string | number>>;
  title?: string;
  pdfDownloadFilename?: string;
}

function storageKey(key: string): string {
  return `kgy-document-print-preview:${key}`;
}

export function saveDocumentPrintPreview(session: DocumentPrintPreviewSession): string {
  const key = window.crypto.randomUUID();
  window.sessionStorage.setItem(storageKey(key), JSON.stringify(session));
  return key;
}

export function loadDocumentPrintPreview(key: string): DocumentPrintPreviewSession | null {
  if (!key) return null;
  const raw = window.sessionStorage.getItem(storageKey(key));
  if (!raw) return null;
  let parsed: DocumentPrintPreviewSession;
  try {
    parsed = JSON.parse(raw) as DocumentPrintPreviewSession;
  } catch {
    throw new Error('打印预览数据无法读取，请从单据重新打开');
  }
  if (!parsed || typeof parsed.documentType !== 'string') return null;
  return parsed;
}

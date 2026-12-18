/**
 * 快制造 — 业务单据打印预览独立页面（模板选择、浏览器打印、PDF、Excel）。
 * 浏览器打印读本页正文，不再嵌在弹窗 iframe 里。
 */

import React, { useMemo, useState } from 'react';
import { App, Button, Select, Space, Spin, theme } from 'antd';
import { FileExcelOutlined, FilePdfOutlined, PrinterOutlined } from '@ant-design/icons';
import { useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { apiRequest } from '../../../services/api';
import { getPrintTemplateList, type PrintTemplate } from '../../../services/printTemplate';
import { DOCUMENT_TYPE_TO_CODE, PRINT_TEMPLATE_SCHEMAS } from '../../../config/printTemplateSchemas';
import { loadKuaizhizaoPrintTemplatePresets } from '../services/print';
import { buildKuaizhizaoPrintApiPath, getPrintTemplateDocumentTypesForPicker } from '../utils/kuaizhizaoPrintConfig';
import { handleError } from '../../../utils/errorHandler';
import {
  downloadPrintPdfFromApiResult,
  joinPrintHtmlDocuments,
  type DocumentPrintApiResult,
  withPrintPreviewScreenPadding,
} from '../../../utils/printResponseHelpers';
import { downloadPrintHtmlExcel } from '../utils/documentPrintExcel';
import {
  DOCUMENT_PRINT_PREVIEW_MESSAGE,
  loadDocumentPrintPreview,
  type DocumentPrintPreviewSession,
} from '../utils/documentPrintPreviewSession';

function readDefaultForDocumentTypes(tpl: PrintTemplate): string[] {
  const raw = tpl.config?.default_for_document_types;
  if (!Array.isArray(raw)) return [];
  return raw.map((x) => String(x || '').trim()).filter(Boolean);
}

function isPrintTemplateDefaultFor(tpl: PrintTemplate, documentType: string): boolean {
  if (readDefaultForDocumentTypes(tpl).includes(documentType)) return true;
  const tplType = String(tpl.config?.document_type || '').trim();
  return Boolean(tpl.is_default && tplType === documentType);
}

function pickDefaultPrintTemplate(
  data: PrintTemplate[],
  documentType: string,
  code: string | undefined,
): PrintTemplate | undefined {
  return (
    data.find((x) => readDefaultForDocumentTypes(x).includes(documentType)) ??
    data.find((x) => isPrintTemplateDefaultFor(x, documentType)) ??
    (code
      ? data.find((x) => x.code === code || x.code?.toUpperCase().startsWith(`${code}_`))
      : undefined) ??
    data[0]
  );
}

function printTemplateOptionLabel(tpl: PrintTemplate, documentType: string): string {
  const tplType = String(tpl.config?.document_type || '').trim();
  const typeHint =
    tplType && tplType !== documentType
      ? `（${PRINT_TEMPLATE_SCHEMAS[tplType]?.name || tplType}）`
      : '';
  const defaultHint = isPrintTemplateDefaultFor(tpl, documentType) ? '（默认）' : '';
  return `${tpl.name}${typeHint}${defaultHint}`;
}

function PrintSheet({ html }: { html: string }) {
  const prepared = withPrintPreviewScreenPadding(html);
  const parsed = useMemo(() => {
    const doc = new window.DOMParser().parseFromString(prepared, 'text/html');
    const styles = Array.from(doc.querySelectorAll('style'))
      .map((node) => node.textContent || '')
      .join('\n');
    return { styles, body: doc.body?.innerHTML ?? '' };
  }, [prepared]);
  return (
    <>
      <style>{parsed.styles}</style>
      <div dangerouslySetInnerHTML={{ __html: parsed.body }} />
    </>
  );
}

function notifyOpener(key: string, action: 'printed' | 'after-print') {
  if (!window.opener || window.opener.closed) return;
  window.opener.postMessage(
    { type: DOCUMENT_PRINT_PREVIEW_MESSAGE, key, action },
    window.location.origin,
  );
}

async function recordPersistedPrintCount(documentType: string, ids: number[]) {
  if (documentType !== 'payment_application' && documentType !== 'other_expense') return;
  for (const id of ids) {
    const path =
      documentType === 'payment_application'
        ? `/apps/kuaizhizao/payment-applications/${id}/print-count`
        : `/apps/kuaicaiwu/other-expenses/${id}/print-count`;
    await apiRequest(path, { method: 'POST' });
  }
}

async function loadTemplates(documentType: string): Promise<{ templates: PrintTemplate[]; defaultId?: string }> {
  try {
    await loadKuaizhizaoPrintTemplatePresets();
  } catch {
    // 无预设加载权限时跳过，仍可使用已有模板
  }
  const typeList = getPrintTemplateDocumentTypesForPicker(documentType);
  const lists = await Promise.all(
    typeList.map((dt) => getPrintTemplateList({ is_active: true, document_type: dt })),
  );
  const byUuid = new Map<string, PrintTemplate>();
  for (const list of lists) {
    for (const tpl of list) {
      if (tpl.uuid && !byUuid.has(tpl.uuid)) byUuid.set(tpl.uuid, tpl);
    }
  }
  let data = Array.from(byUuid.values());
  const code = DOCUMENT_TYPE_TO_CODE[documentType];
  if (!data.length && code) {
    const all = await getPrintTemplateList({ is_active: true });
    data = all.filter(
      (tpl) =>
        tpl.code === code ||
        tpl.code?.toUpperCase().startsWith(`${code}_`) ||
        typeList.includes(String(tpl.config?.document_type || '')),
    );
  }
  return { templates: data, defaultId: pickDefaultPrintTemplate(data, documentType, code)?.uuid };
}

const KuaizhizaoDocumentPrintPage: React.FC = () => {
  const { message: messageApi } = App.useApp();
  const { token } = theme.useToken();
  const [searchParams] = useSearchParams();
  const previewKey = searchParams.get('key') || '';
  const sessionState = useMemo(() => {
    try {
      const loaded = loadDocumentPrintPreview(previewKey);
      if (!loaded) {
        return { session: null as DocumentPrintPreviewSession | null, error: '打印预览已失效，请从单据重新打开' };
      }
      return { session: loaded, error: '' };
    } catch (error) {
      return {
        session: null as DocumentPrintPreviewSession | null,
        error: error instanceof Error ? error.message : '打印预览已失效，请从单据重新打开',
      };
    }
  }, [previewKey]);
  const session = sessionState.session;
  const documentType = session?.documentType ?? '';
  const [pickedTemplate, setPickedTemplate] = useState<{ documentType: string; id: string } | null>(null);
  const [printLoading, setPrintLoading] = useState(false);
  const [pdfLoading, setPdfLoading] = useState(false);
  const [excelLoading, setExcelLoading] = useState(false);

  const printDocIds = useMemo(() => {
    const fromBatch = (session?.documentIds ?? [])
      .map((id) => Number(id))
      .filter((id) => Number.isFinite(id) && id > 0);
    if (fromBatch.length > 0) return Array.from(new Set(fromBatch));
    const single = Number(session?.documentId ?? 0);
    return Number.isFinite(single) && single > 0 ? [single] : [];
  }, [session]);
  const effectiveId = printDocIds[0];
  const isMultiDoc = printDocIds.length > 1;
  const docKey = printDocIds.join(',');
  const resolvedPrintApiPath =
    session?.printApiPath ||
    (effectiveId && documentType && !isMultiDoc
      ? buildKuaizhizaoPrintApiPath(documentType, effectiveId)
      : '');

  const templatesQuery = useQuery({
    queryKey: ['document-print-templates', documentType],
    enabled: Boolean(documentType),
    queryFn: () => loadTemplates(documentType),
  });
  const templates = templatesQuery.data?.templates ?? [];
  const selectedTemplateId =
    pickedTemplate && pickedTemplate.documentType === documentType
      ? pickedTemplate.id
      : templatesQuery.data?.defaultId;

  const previewParamsKey = JSON.stringify(session?.printApiParams ?? null);
  const previewQuery = useQuery({
    queryKey: ['document-print-html', documentType, docKey, selectedTemplateId, resolvedPrintApiPath, previewParamsKey],
    enabled: Boolean(
      selectedTemplateId && printDocIds.length > 0 && (isMultiDoc || resolvedPrintApiPath),
    ),
    queryFn: async () => {
      if (!selectedTemplateId) return '';
      if (isMultiDoc) {
        const htmlParts: string[] = [];
        for (const id of printDocIds) {
          const path = buildKuaizhizaoPrintApiPath(documentType, id);
          const result = await apiRequest<{ content?: string }>(path, {
            method: 'GET',
            params: {
              template_uuid: selectedTemplateId,
              output_format: 'html',
              response_format: 'json',
            },
          });
          if (result?.content) htmlParts.push(result.content);
        }
        return joinPrintHtmlDocuments(htmlParts);
      }
      const result = await apiRequest<{ content?: string }>(resolvedPrintApiPath, {
        method: 'GET',
        params: {
          ...session?.printApiParams,
          template_uuid: selectedTemplateId,
          output_format: 'html',
          response_format: 'json',
        },
      });
      return result?.content ?? '';
    },
  });
  const previewHtml = previewQuery.data ?? '';

  const handlePrint = async () => {
    if (printDocIds.length === 0) {
      messageApi.warning('缺少单据 ID');
      return;
    }
    if (!selectedTemplateId) {
      messageApi.warning('请先选择打印模板');
      return;
    }
    if (!previewHtml) {
      messageApi.warning('请先等待预览加载完成');
      return;
    }
    setPrintLoading(true);
    try {
      window.print();
      await recordPersistedPrintCount(documentType, printDocIds);
      notifyOpener(previewKey, 'printed');
      notifyOpener(previewKey, 'after-print');
    } catch (e) {
      handleError(e as Error, '打印失败');
    } finally {
      setPrintLoading(false);
    }
  };

  const handleSavePdf = async () => {
    if (printDocIds.length === 0) {
      messageApi.warning('缺少单据 ID');
      return;
    }
    if (!selectedTemplateId) {
      messageApi.warning('请先选择打印模板');
      return;
    }
    if (!isMultiDoc && !resolvedPrintApiPath) {
      messageApi.warning('无法解析打印接口');
      return;
    }
    setPdfLoading(true);
    try {
      if (isMultiDoc) {
        let saved = 0;
        for (const id of printDocIds) {
          const path = buildKuaizhizaoPrintApiPath(documentType, id);
          const result = await apiRequest<DocumentPrintApiResult>(path, {
            method: 'GET',
            params: {
              template_uuid: selectedTemplateId,
              output_format: 'pdf',
              response_format: 'json',
            },
          });
          if (!result?.content) continue;
          downloadPrintPdfFromApiResult(result, `${documentType}-${id}.pdf`);
          saved += 1;
        }
        if (saved === 0) {
          messageApi.warning('PDF 内容为空');
          return;
        }
        messageApi.success(`已分别保存 ${saved} 份 PDF`);
      } else {
        const result = await apiRequest<DocumentPrintApiResult>(resolvedPrintApiPath, {
          method: 'GET',
          params: {
            ...session?.printApiParams,
            template_uuid: selectedTemplateId,
            output_format: 'pdf',
            response_format: 'json',
          },
        });
        if (!result?.content) {
          messageApi.warning('PDF 内容为空');
          return;
        }
        const filename =
          session?.pdfDownloadFilename?.trim() || `${documentType}-${effectiveId}.pdf`;
        downloadPrintPdfFromApiResult(result, filename);
        messageApi.success('PDF 已保存');
      }
      notifyOpener(previewKey, 'after-print');
    } catch (e) {
      handleError(e as Error, '保存 PDF 失败');
    } finally {
      setPdfLoading(false);
    }
  };

  const handleSaveExcel = async () => {
    if (!previewHtml) {
      messageApi.warning('请先等待预览加载完成');
      return;
    }
    setExcelLoading(true);
    try {
      const filename = `${documentType}-${effectiveId || 'print'}.xlsx`;
      await downloadPrintHtmlExcel(previewHtml, filename);
      messageApi.success('Excel 已保存');
    } catch (e) {
      handleError(e as Error, '保存 Excel 失败');
    } finally {
      setExcelLoading(false);
    }
  };

  if (sessionState.error) {
    return <div style={{ padding: 24 }}>{sessionState.error}</div>;
  }

  const busy = templatesQuery.isFetching || previewQuery.isFetching || printLoading || pdfLoading || excelLoading;

  return (
    <div style={{ minHeight: '100vh', background: '#f8fafc' }}>
      <style>{`
        @media print {
          .document-print-toolbar { display: none !important; }
          .document-print-page { background: #fff !important; padding: 0 !important; }
        }
      `}</style>
      <div
        className="document-print-toolbar"
        style={{
          position: 'sticky',
          top: 0,
          zIndex: 2,
          display: 'flex',
          gap: 12,
          alignItems: 'center',
          padding: '12px 16px',
          background: token.colorBgContainer,
          borderBottom: `1px solid ${token.colorBorderSecondary}`,
        }}
      >
        <Select
          style={{ flex: 1, minWidth: 220 }}
          placeholder="选择打印模板"
          value={selectedTemplateId}
          onChange={(id) => setPickedTemplate({ documentType, id })}
          options={templates.map((tpl) => ({
            value: tpl.uuid,
            label: printTemplateOptionLabel(tpl, documentType),
          }))}
        />
        <Space>
          <Button type="primary" icon={<PrinterOutlined />} loading={printLoading || previewQuery.isFetching} onClick={() => void handlePrint()}>
            打印
          </Button>
          <Button icon={<FilePdfOutlined />} loading={pdfLoading} onClick={() => void handleSavePdf()}>
            保存为PDF
          </Button>
          <Button icon={<FileExcelOutlined />} loading={excelLoading} onClick={() => void handleSaveExcel()}>
            保存为Excel
          </Button>
        </Space>
      </div>
      <Spin spinning={busy}>
        <div className="document-print-page" style={{ padding: 16 }}>
          {previewQuery.isError ? (
            <div style={{ padding: 24, textAlign: 'center' }}>打印预览失败</div>
          ) : previewHtml ? (
            <PrintSheet html={previewHtml} />
          ) : (
            <div style={{ padding: 24, color: '#94a3b8', textAlign: 'center' }}>选择模板后将显示预览</div>
          )}
        </div>
      </Spin>
    </div>
  );
};

export default KuaizhizaoDocumentPrintPage;

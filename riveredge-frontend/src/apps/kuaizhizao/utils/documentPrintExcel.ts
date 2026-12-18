/**
 * 按当前打印 HTML（已套上模板的页眉、明细、合计）生成 xlsx。
 * 没有数据行的表不导出。
 */

import ExcelJS from 'exceljs';

type PrintExcelBlock =
  | { kind: 'text'; text: string }
  | { kind: 'table'; rows: string[][] };

function cellText(node: { textContent: string | null }): string {
  return (node.textContent || '').replace(/\s+/g, ' ').trim();
}

function collectPrintExcelBlocks(root: HTMLElement): PrintExcelBlock[] {
  const blocks: PrintExcelBlock[] = [];

  const walk = (node: HTMLElement) => {
    if (node.tagName === 'TABLE') {
      const header = Array.from(node.querySelectorAll('thead th')).map(cellText);
      const bodyRows = Array.from(node.querySelectorAll('tbody tr'))
        .map((row) => Array.from(row.querySelectorAll('td')).map(cellText))
        .filter((cells) => cells.some((cell) => cell !== ''));
      if (bodyRows.length === 0) return;
      blocks.push({
        kind: 'table',
        rows: header.some((cell) => cell !== '') ? [header, ...bodyRows] : bodyRows,
      });
      return;
    }
    if (node.querySelector('table')) {
      Array.from(node.children).forEach((child) => {
        if (child instanceof HTMLElement) walk(child);
      });
      return;
    }
    const text = (node.textContent || '').trim();
    if (text) blocks.push({ kind: 'text', text });
  };

  Array.from(root.children).forEach((child) => {
    if (child instanceof HTMLElement && child.tagName !== 'STYLE' && child.tagName !== 'SCRIPT') {
      walk(child);
    }
  });
  return blocks;
}

export function printHtmlHasExcelContent(html: string): boolean {
  const doc = new window.DOMParser().parseFromString(html, 'text/html');
  return collectPrintExcelBlocks(doc.body).length > 0;
}

export async function downloadPrintHtmlExcel(html: string, filename: string): Promise<void> {
  const doc = new window.DOMParser().parseFromString(html, 'text/html');
  const blocks = collectPrintExcelBlocks(doc.body);
  if (blocks.length === 0) {
    throw new Error('当前模板没有可导出的内容');
  }

  const workbook = new ExcelJS.Workbook();
  const sheet = workbook.addWorksheet('打印');
  let rowIndex = 1;
  for (const block of blocks) {
    if (block.kind === 'text') {
      const lines = block.text
        .split(/\n/)
        .map((line) => line.trim())
        .filter((line) => line.length > 0);
      for (const line of lines) {
        sheet.getCell(rowIndex, 1).value = line;
        rowIndex += 1;
      }
    } else {
      for (const cells of block.rows) {
        cells.forEach((value, index) => {
          sheet.getCell(rowIndex, index + 1).value = value;
        });
        rowIndex += 1;
      }
    }
    rowIndex += 1;
  }

  const buffer = await workbook.xlsx.writeBuffer();
  const blob = new window.Blob([buffer], {
    type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  });
  const url = window.URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename.endsWith('.xlsx') ? filename : `${filename}.xlsx`;
  link.click();
  window.URL.revokeObjectURL(url);
}

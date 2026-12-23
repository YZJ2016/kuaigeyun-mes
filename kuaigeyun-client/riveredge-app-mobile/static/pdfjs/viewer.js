import * as pdfjsLib from './pdf.min.mjs';

const asset = (name) => new URL(name, import.meta.url).href;

pdfjsLib.GlobalWorkerOptions.workerSrc = asset('./pdf.worker.min.mjs');

const pagesEl = document.getElementById('pages');
const statusEl = document.getElementById('status');
const titleEl = document.getElementById('docTitle');
const pageInfoEl = document.getElementById('pageInfo');
const zoomLabelEl = document.getElementById('zoomLabel');
const viewerEl = document.getElementById('viewer');

let pdfDocument = null;
let zoom = 1;
let rotation = 0;
let renderVersion = 0;
let resizeTimer = 0;
const activeRenderTasks = new Set();

function hashParams() {
	return new URLSearchParams(window.location.hash.replace(/^#/, ''));
}

function setStatus(message, isError = false) {
	statusEl.textContent = message;
	statusEl.classList.toggle('error', isError);
	statusEl.hidden = message.length === 0;
}

function updateControls() {
	zoomLabelEl.textContent = `${Math.round(zoom * 100)}%`;
}

function cancelActiveRenders() {
	for (const task of activeRenderTasks) {
		try {
			task.cancel();
		} catch (_) {
			// 已结束的渲染任务忽略取消异常。
		}
	}
	activeRenderTasks.clear();
}

function isCancelError(error) {
	return error && (error.name === 'RenderingCancelledException' || error.name === 'AbortException');
}

async function renderPages() {
	if (!pdfDocument) {
		return;
	}
	const version = ++renderVersion;
	cancelActiveRenders();
	pagesEl.replaceChildren();
	setStatus('正在绘制附件');
	updateControls();

	const outputScale = Math.max(1, window.devicePixelRatio || 1);
	const availableWidth = Math.max(280, viewerEl.clientWidth - 24);

	for (let pageNumber = 1; pageNumber <= pdfDocument.numPages; pageNumber += 1) {
		if (version !== renderVersion) {
			return;
		}
		try {
			const page = await pdfDocument.getPage(pageNumber);
			if (version !== renderVersion) {
				return;
			}
			const pageRotation = (page.rotate + rotation + 360) % 360;
			const fitViewport = page.getViewport({ scale: 1, rotation: pageRotation });
			const scale = Math.max(0.2, (availableWidth / fitViewport.width) * zoom);
			const viewport = page.getViewport({ scale, rotation: pageRotation });

			const wrap = document.createElement('section');
			wrap.className = 'page-wrap';
			wrap.dataset.pageNumber = String(pageNumber);
			const canvas = document.createElement('canvas');
			wrap.appendChild(canvas);
			pagesEl.appendChild(wrap);

			canvas.width = Math.max(1, Math.floor(viewport.width * outputScale));
			canvas.height = Math.max(1, Math.floor(viewport.height * outputScale));
			canvas.style.width = `${Math.floor(viewport.width)}px`;
			canvas.style.height = `${Math.floor(viewport.height)}px`;

			const context = canvas.getContext('2d', { alpha: false });
			if (!context) {
				throw new Error('当前浏览器不支持画布');
			}
			const transform = outputScale === 1 ? undefined : [outputScale, 0, 0, outputScale, 0, 0];
			const renderTask = page.render({
				canvasContext: context,
				viewport,
				transform,
			});
			activeRenderTasks.add(renderTask);
			try {
				await renderTask.promise;
			} finally {
				activeRenderTasks.delete(renderTask);
			}
			pageInfoEl.textContent = `第 ${pageNumber} 页，共 ${pdfDocument.numPages} 页`;
		} catch (error) {
			if (isCancelError(error) || version !== renderVersion) {
				return;
			}
			console.error(error);
			setStatus(`第 ${pageNumber} 页绘制失败`, true);
			return;
		}
	}
	if (version === renderVersion) {
		setStatus('');
		pageInfoEl.textContent = `共 ${pdfDocument.numPages} 页`;
	}
}

async function openDocument() {
	const params = hashParams();
	const file = params.get('file') || '';
	const title = params.get('title') || '附件预览';
	titleEl.textContent = title;
	document.title = title;
	if (!file) {
		setStatus('缺少附件地址', true);
		return;
	}
	setStatus('正在加载附件');
	try {
		const task = pdfjsLib.getDocument({
			url: file,
			cMapUrl: asset('./cmaps/'),
			cMapPacked: true,
			standardFontDataUrl: asset('./standard_fonts/'),
			isEvalSupported: false,
		});
		pdfDocument = await task.promise;
		await renderPages();
	} catch (error) {
		console.error(error);
		setStatus('附件加载失败，请检查权限或稍后重试', true);
	}
}

function rerenderSoon() {
	window.clearTimeout(resizeTimer);
	resizeTimer = window.setTimeout(() => {
		renderPages();
	}, 120);
}

document.getElementById('zoomIn').addEventListener('click', () => {
	zoom = Math.min(4, zoom * 1.2);
	renderPages();
});

document.getElementById('zoomOut').addEventListener('click', () => {
	zoom = Math.max(0.5, zoom / 1.2);
	renderPages();
});

document.getElementById('rotate').addEventListener('click', () => {
	rotation = (rotation + 90) % 360;
	renderPages();
});

window.addEventListener('resize', rerenderSoon);
window.addEventListener('orientationchange', rerenderSoon);
window.addEventListener('beforeunload', () => {
	cancelActiveRenders();
	if (pdfDocument) {
		pdfDocument.destroy();
		pdfDocument = null;
	}
});

openDocument();
